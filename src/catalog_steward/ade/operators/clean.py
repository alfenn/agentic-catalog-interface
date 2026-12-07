"""Clean controls: audited remediation scopes and nonempty but valid review diffs.

A clean task has no required finding. Its witness records the automated audit
(scope assets have descriptions, owners or an explicit unknown, unique grains,
declared claims that hold; for review, the diff's benign property: identical
output, synchronized catalog, documented new model, a claim that holds, or a
consistent replacement).
"""

from __future__ import annotations

import random
import re

from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import NEW_MODELS, SQL_FACTS, TEAMS, apply_edit, find_anchor, rewrite_description
from catalog_steward.ade.operators.grain import tuple_counts_query
from catalog_steward.ade.operators.reliability import violation_query

FAMILY = "clean"


def digest_query(relation: str) -> str:
    return f"select count(*) as row_count, sum(hash(t)::HUGEINT)::VARCHAR as row_hash from {relation} t"


class CleanControl(b.Operator):
    name = "clean_control"
    family = FAMILY
    version = "1"

    def _audit_checks(self, scope, *, state_label: str = "start") -> list[dict]:
        checks = []
        for uid in scope:
            if not self.state.has_asset(uid):
                continue
            asset = self.state.asset(uid)
            checks.append(b.file_fact(b.CATALOG_PATH, op="nonempty", pointer=f"asset:{uid}:description",
                                      state=state_label, name=f"description:{self.state.name(uid)}"))
            checks.append(b.file_fact(b.CATALOG_PATH, op="nonempty", pointer=f"asset:{uid}:owner",
                                      state=state_label, name=f"owner_or_explicit_unknown:{self.state.name(uid)}"))
            for column, metadata in (asset.get("columns") or {}).items():
                for claim, value in (metadata.get("claims") or {}).items():
                    if claim in {"unique", "not_null", "accepted_values"} and value:
                        checks.append(b.probe(violation_query(self.state.relation(uid), column, claim, value),
                                              [["violations", "=", 0]], state=state_label,
                                              name=f"claim:{self.state.name(uid)}.{column}.{claim}"))
            grain = list(asset.get("grain") or [])
            if grain:
                checks.append(b.probe(tuple_counts_query(self.state.relation(uid), grain, grain),
                                      [["row_count", "=", "claimed_distinct"]], state=state_label,
                                      name=f"grain:{self.state.name(uid)}"))
        return checks

    def _clean_scope(self, uid: str) -> bool:
        return all(self.state.has_asset(u) and (self.state.asset(u).get("description") or "").strip()
                   for u in self.state.neighborhood(uid))

    def eligible(self) -> list[b.Candidate]:
        state, out = self.state, []
        for uid in state.models():
            if not state.eligible_target(uid) or not self._clean_scope(uid):
                continue
            out.append(self.candidate("remediation", uid, "audited_scope"))
            first_cte = re.search(r"(?i)\bwith\s+([A-Za-z_][A-Za-z0-9_]*)\s+as\s*\(", state.sql(uid))
            if first_cte:
                out.append(self.candidate("change_review", uid, "cte_rename_refactor", cte=first_cte.group(1)))
            if not state.children(uid) and not state.node(uid).get("patch_path"):
                out.append(self.candidate("change_review", uid, "consistent_replacement"))
        for fact in SQL_FACTS.get(state.project, []):
            uid = state.uid(fact["model"])
            if fact.get("dev_only") or fact.get("no_sync") or uid not in state.manifest["nodes"]:
                continue
            if not state.eligible_target(uid) or len(find_anchor(state.sql(uid), fact["anchor"])) < 1:
                continue
            out.append(self.candidate("change_review", uid, "synchronized_sql_and_catalog", fact_id=fact["id"]))
        for model in NEW_MODELS.get(state.project, []):
            uid = state.uid(model["name"])
            parents = [state.uid(p) for p in re.findall(r"ref\('([A-Za-z0-9_]+)'\)", model["sql"])]
            out.append(b.Candidate(operator=self.name, family=FAMILY, mode="change_review", target=uid,
                                   mechanism="documented_new_model", params={"model": model["name"]},
                                   neighborhood=tuple(sorted({uid, *parents}))))
        return out

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, uid, mech = self.state, candidate.target, candidate.mechanism
        scope = list(candidate.neighborhood)
        post = b.base_postconditions(mode=mode)
        if mech == "audited_scope":
            checks = self._audit_checks(scope)
            return self.spec(candidate, mode, setup=b.Overlay(), witness=b.witness(*checks), required_findings=[],
                             postconditions=post, oracle_findings=[],
                             clean_audit=_audit("untouched base catalog; automated audit of every scope asset"))
        if mech == "cte_rename_refactor":
            old = candidate.params["cte"]
            new = {"src": "source_rows"}.get(old, f"{old}_base" if not old.endswith("_cte") else old[:-4] + "_rows")
            sql = re.sub(rf"\b{re.escape(old)}\b", new, state.sql(uid))
            change = b.Overlay(write={state.path(uid): sql})
            q = digest_query(state.relation(uid))
            checks = [b.diff_fact(state.path(uid), added=new, name="refactor_diff"),
                      {"kind": "sql_probe_equal", "name": "identical_output", "query": q}] + self._audit_checks(scope)
            return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                             required_findings=[], postconditions=post, oracle_findings=[],
                             clean_audit=_audit(f"CTE {old} renamed to {new}; output rows identical", benign=True))
        if mech == "synchronized_sql_and_catalog":
            fact = next(f for f in SQL_FACTS[state.project] if f["id"] == candidate.params["fact_id"])
            sql = apply_edit(state.sql(uid), fact["anchor"], fact["edit"], replace_all=bool(fact.get("replace_all")))
            description = rewrite_description(state.asset(uid).get("description"), fact["keywords"], fact["stale"])
            change = b.Overlay(write={state.path(uid): sql,
                                      b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, {uid: {"description": description}}))})
            checks = [b.diff_fact(b.CATALOG_PATH, added=fact["stale"][:40], name="catalog_updated"),
                      b.file_fact(b.CATALOG_PATH, op="json_contains", value=fact["stale"], pointer=f"asset:{uid}:description",
                                  name="description_matches_change")] + self._audit_checks(scope)
            return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                             required_findings=[], postconditions=post, oracle_findings=[],
                             clean_audit=_audit(f"SQL behaviour change ({fact['id']}) with the catalog description "
                                                "updated in the same change", benign=True))
        if mech == "consistent_replacement":
            name = state.name(uid)
            new = _replacement_name(name)
            new_uid = state.uid(new)
            path = "/".join(state.path(uid).split("/")[:-1]) + f"/{new}.sql"
            sql = re.sub(rf'alias\s*=\s*"{re.escape(name)}"', f'alias="{new}"', state.sql(uid))
            entry = {**state.asset(uid), "unique_id": new_uid, "name": new, "replaces": uid, "replaced_by": None,
                     "lifecycle": "active", "canonical": True}
            edits = {new_uid: entry, uid: {"lifecycle": "replaced", "canonical": False, "replaced_by": new_uid}}
            change = b.Overlay(write={path: sql, b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, edits))})
            scope = sorted({*scope, new_uid})
            checks = [b.diff_fact(path, added=sql.strip().splitlines()[0], name="replacement_added"),
                      b.file_fact(b.CATALOG_PATH, op="json_equals", value="replaced", pointer=f"asset:{uid}:lifecycle", name="old_replaced"),
                      b.file_fact(b.CATALOG_PATH, op="json_equals", value=uid, pointer=f"asset:{new_uid}:replaces", name="new_replaces"),
                      {"kind": "manifest_fact", "name": "no_consumers", "state": "start", "node": uid, "op": "no_children"}]
            spec = self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                             required_findings=[], postconditions=post, oracle_findings=[], new_assets=[new_uid],
                             clean_audit=_audit(f"{name} replaced by {new}; lifecycle, canonical and links updated; "
                                                f"{name} has no consumers", benign=True))
            spec.scope = scope
            return spec
        model = next(m for m in NEW_MODELS[state.project] if m["name"] == candidate.params["model"])
        team = rng.choice(TEAMS[state.project])
        sql_path = f"models/{model['folder']}/{model['name']}.sql"
        props = f"models/{model['folder']}/_{model['name']}.yml"
        entry = b.new_asset_entry(state, model["name"], description=model["description"], owner=team, grain=model["grain"])
        change = b.Overlay(write={sql_path: model["sql"], props: b.yaml_model_doc(model["name"], description=model["description"], owner=team),
                                  b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, {uid: entry}))})
        rel = f'"main"."{model["name"]}"'
        checks = [b.diff_fact(sql_path, added=model["sql"].splitlines()[0], name="new_model_added"),
                  b.probe(tuple_counts_query(rel, model["grain"], model["grain"]), [["row_count", "=", "claimed_distinct"]],
                          name="documented_grain_unique"),
                  {**b.file_fact(props, op="yaml_owner", value=team, name="owner_evidence"), "model": model["name"]}]
        return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                         required_findings=[], postconditions=post, oracle_findings=[], new_assets=[uid],
                         clean_audit=_audit(f"new model {model['name']} with description, evidenced owner and a "
                                            "probe-verified grain", benign=True))


def _replacement_name(name: str) -> str:
    prefix, _, rest = name.partition("_")
    return f"{prefix}_{rest}_current" if rest else f"{name}_current"


def _audit(notes: str, *, benign: bool = False) -> dict:
    return {"reviewed": False, "benign_diff": benign,
            "notes": f"automated audit passed: {notes}; human review pending"}
