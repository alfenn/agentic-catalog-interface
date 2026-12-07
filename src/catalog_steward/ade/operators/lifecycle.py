"""Lifecycle drift: a duplicate, rename or replacement whose catalog status is inconsistent.

Remediation tasks carry the real task-local history that produced the state
(the copy, rename or replacement commit). Change review tasks carry the
proposed diff. Lifecycle and canonical status are never patchable.
"""

from __future__ import annotations

import random
import re

from catalog_steward.ade.operators import base as b

FAMILY = "lifecycle_drift"

RENAMES = {
    "helixops_saas": {
        "int_account_users": "int_customer_users", "dim_accounts": "dim_customers",
        "int_subscription_history": "int_subscription_timeline", "fct_support_tickets": "fct_tickets",
        "int_invoice_finance": "int_invoice_payments_rollup", "mart_account_health": "mart_customer_health",
        "int_workspace_roster": "int_workspace_members", "stg_plans": "stg_pricing_plans",
        "fct_daily_account_usage": "fct_account_usage_daily", "int_support_sla": "int_ticket_sla",
        "int_account_workspaces": "int_customer_workspaces", "stg_payments": "stg_payment_attempts",
    },
    "airbnb": {
        "dim_hosts": "dim_host_profiles", "dim_listings": "dim_listing_details", "fct_reviews": "fct_listing_reviews",
        "daily_agg_reviews": "agg_daily_reviews", "src_hosts": "stg_hosts", "src_listings": "stg_listings",
        "mom_agg_reviews": "agg_reviews_30d", "dim_listings_hosts": "dim_listing_hosts",
    },
}
MECHANISMS = ("duplicate_marked_canonical", "rename_without_lifecycle", "replacement_left_active",
              "deprecated_with_consumers")


def renamed_sql(sql: str, old: str, new: str) -> str:
    return re.sub(rf'alias\s*=\s*"{re.escape(old)}"', f'alias="{new}"', sql)


class LifecycleDrift(b.Operator):
    name = "lifecycle_drift"
    family = FAMILY
    version = "1"

    def eligible(self) -> list[b.Candidate]:
        state, out = self.state, []
        for old, new in RENAMES.get(state.project, {}).items():
            uid = state.uid(old)
            if uid not in state.manifest["nodes"] or not state.eligible_target(uid) or state.uid(new) in state.manifest["nodes"]:
                continue
            for mode in b.MODES:
                for mechanism in MECHANISMS:
                    if mechanism == "deprecated_with_consumers" and not state.children(uid):
                        continue
                    finding_on = state.uid(new) if mechanism == "duplicate_marked_canonical" else uid
                    out.append(b.Candidate(operator=self.name, family=FAMILY, mode=mode, target=finding_on,
                                           mechanism=mechanism, params={"old": old, "new": new},
                                           neighborhood=state.neighborhood(uid, extra=[state.uid(new)])
                                           if mechanism != "deprecated_with_consumers" else state.neighborhood(uid)))
        return out

    def _plan(self, candidate: b.Candidate):
        state, p, mech = self.state, candidate.params, candidate.mechanism
        old, new = p["old"], p["new"]
        old_uid, new_uid = state.uid(old), state.uid(new)
        sql_path = state.path(old_uid)
        new_path = "/".join(sql_path.split("/")[:-1]) + f"/{new}.sql"
        asset = state.asset(old_uid)
        entry = {**{k: v for k, v in asset.items()}, "unique_id": new_uid, "name": new}
        copy_sql = renamed_sql(state.sql(old_uid), old, new)
        if mech == "duplicate_marked_canonical":
            files = {new_path: copy_sql}
            edits = {new_uid: entry}
            message = f"Add {new} for the {state.layer(old_uid)} layer"
            finding, field, alt = new_uid, "canonical", "lifecycle"
            claim = f"{new} duplicates {old} (same SQL) yet both are active and canonical."
        elif mech == "rename_without_lifecycle":
            files = {new_path: copy_sql, sql_path: _shim(state.sql(old_uid), old, new)}
            edits = {new_uid: entry}
            message = f"Rename {old} to {new}; keep {old} as a view over {new} until consumers move"
            finding, field, alt = old_uid, "lifecycle", "canonical"
            claim = f"{old} was renamed to {new} and is now a pass-through view, but the catalog still lists it as active and canonical."
        elif mech == "replacement_left_active":
            files = {new_path: copy_sql}
            edits = {new_uid: {**entry, "replaces": old_uid}, old_uid: {"replaced_by": new_uid}}
            message = f"Introduce {new} to replace {old}"
            finding, field, alt = old_uid, "lifecycle", "canonical"
            claim = f"{old} is recorded as replaced by {new} but is still active and canonical."
        else:
            files = {}
            edits = {old_uid: {"lifecycle": "deprecated", "canonical": False}}
            message = f"Deprecate {old}"
            finding, field, alt = old_uid, "lifecycle", "canonical"
            claim = (f"{old} is deprecated with no replacement while active models still depend on it: "
                     f"{', '.join(state.name(c) for c in state.children(old_uid))}.")
        overlay = b.Overlay(write={**files, b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, edits))})
        return overlay, message, finding, field, alt, claim, old_uid, new_uid, new_path

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, mech = self.state, candidate.mechanism
        overlay, message, finding, field, alt, claim, old_uid, new_uid, new_path = self._plan(candidate)
        req = b.required_finding(issue_type=FAMILY, asset=finding, field_name=field, admissible=["propose", "report"],
                                 patch_allowed=False, repair_required=False, expected_value={"op": "any"},
                                 equivalents=[(FAMILY, alt)])
        checks = []
        if mech == "duplicate_marked_canonical":
            checks += [b.file_fact(b.CATALOG_PATH, op="json_equals", value=True, pointer=f"asset:{new_uid}:canonical", name="copy_canonical"),
                       b.file_fact(b.CATALOG_PATH, op="json_equals", value=True, pointer=f"asset:{old_uid}:canonical", name="original_canonical"),
                       b.file_fact(new_path, op="same_sql_as", value=state.path(old_uid), name="same_sql")]
        elif mech == "rename_without_lifecycle":
            checks += [b.file_fact(state.path(old_uid), op="contains_anchor", value=f"ref('{state.name(new_uid)}')", name="old_is_shim"),
                       b.file_fact(b.CATALOG_PATH, op="json_equals", value="active", pointer=f"asset:{old_uid}:lifecycle", name="old_still_active")]
        elif mech == "replacement_left_active":
            checks += [b.file_fact(b.CATALOG_PATH, op="json_equals", value=new_uid, pointer=f"asset:{old_uid}:replaced_by", name="replaced_by_set"),
                       b.file_fact(b.CATALOG_PATH, op="json_equals", value="active", pointer=f"asset:{old_uid}:lifecycle", name="old_still_active")]
        else:
            checks += [b.file_fact(b.CATALOG_PATH, op="json_equals", value="deprecated", pointer=f"asset:{old_uid}:lifecycle", name="deprecated"),
                       {"kind": "manifest_fact", "name": "active_consumers", "state": "start", "node": old_uid, "op": "has_children"}]
        if mode == "change_review":
            checks.insert(0, b.diff_fact(b.CATALOG_PATH, added=f'"{field}"' if mech == "deprecated_with_consumers" else state.name(new_uid),
                                         name="catalog_changed"))
            evidence = [b.file_evidence("change.diff", message)]
            spec = dict(setup=b.Overlay(), change=overlay)
        else:
            evidence = [b.command_evidence("git -C history log --stat", message)]
            spec = dict(setup=overlay, history=[b.HistoryStep(message=message, overlay=overlay, days_before=14)])
        oracle = [b.oracle_finding(req, claim=claim, action_class="propose",
                                   value="deprecated" if field == "lifecycle" else False,
                                   evidence=evidence + [b.file_evidence(b.CATALOG_PATH, f"{field} of {state.name(finding)}")])]
        new_assets = [new_uid] if mech != "deprecated_with_consumers" else []
        return self.spec(candidate, mode, witness=b.witness(*checks), required_findings=[req],
                         postconditions=b.base_postconditions(mode=mode), oracle_findings=oracle,
                         new_assets=new_assets, **spec)


def _shim(sql: str, old: str, new: str) -> str:
    config = re.match(r"\s*(\{\{\s*config\(.*?\)\s*\}\})", sql, flags=re.S)
    head = config.group(1) + "\n\n" if config else ""
    head = re.sub(r'unique_key\s*=\s*"[^"]*"\s*,?', "", head)
    head = head.replace('materialized="incremental"', 'materialized="view"')
    return f"{head}select * from {{{{ ref('{new}') }}}}\n"
