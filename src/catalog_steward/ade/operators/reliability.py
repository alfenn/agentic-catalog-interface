"""Unsupported reliability claim: a declared not-null, uniqueness or accepted-values claim is contradicted by data.

Every task has a *stated* claim (catalog column claim, plus a declared dbt test
when one is added) and a bounded probe that counts violating rows. A failing
test alone never makes a task. Remediation: the catalog states the claim.
Change review: the change adds a contradicted claim (and its test), or edits
SQL so an existing declared claim no longer holds. Claims are never patchable.
"""

from __future__ import annotations

import random

from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import apply_edits, find_anchor

FAMILY = "unsupported_reliability_claim"

SQL_BREAKS = {
    "airbnb": [
        {"id": "sentiment_upper", "edit_model": "src_reviews", "model": "fct_reviews", "column": "REVIEW_SENTIMENT",
         "claim": "accepted_values", "test": "accepted_values_fct_reviews_REVIEW_SENTIMENT",
         "edits": [("SENTIMENT AS REVIEW_SENTIMENT", "UPPER(SENTIMENT) AS REVIEW_SENTIMENT")]},
        {"id": "monthly_key_without_year", "edit_model": "monthly_agg_reviews", "model": "monthly_agg_reviews",
         "column": "DATE_SENTIMENT_ID", "claim": "unique", "test": "unique_monthly_agg_reviews_DATE_SENTIMENT_ID",
         "edits": [("{{dbt_utils.generate_surrogate_key(['CAST(EXTRACT(MONTH FROM REVIEW_DATE) AS TEXT)',\n"
                    "\t\t\t\t\t\t\t   'CAST(EXTRACT(YEAR FROM REVIEW_DATE) AS TEXT)',\n\t\t\t\t\t\t\t   'REVIEW_SENTIMENT'])}}",
                    "{{dbt_utils.generate_surrogate_key(['CAST(EXTRACT(MONTH FROM REVIEW_DATE) AS TEXT)',\n"
                    "\t\t\t\t\t\t\t   'REVIEW_SENTIMENT'])}}")]},
    ],
}


def violation_query(relation: str, column: str, claim: str, values=None) -> str:
    c = b.quote_ident(column)
    if claim == "not_null":
        return f"select count(*) as violations, count(*) filter (where {c} is not null) as non_null_rows from {relation} where {c} is null"
    if claim == "unique":
        return (f"select count(*) as violations, max(n) as max_rows_per_value from "
                f"(select {c}, count(*) as n from {relation} where {c} is not null group by {c} having count(*) > 1)")
    allowed = ", ".join(b.sql_literal(v) for v in values)
    return (f"select count(*) as violations, count(distinct {c}) as unexpected_values from {relation} "
            f"where {c} is not null and {c} not in ({allowed})")


class UnsupportedReliabilityClaim(b.Operator):
    name = "unsupported_reliability_claim"
    family = FAMILY
    version = "1"

    def _claimed(self, uid: str, column: str, claim: str) -> bool:
        col = (self.state.asset(uid).get("columns") or {}).get(column) or {}
        return (col.get("claims") or {}).get(claim) not in (None, False)

    def _profiles(self, uid: str) -> list[dict]:
        rel = self.state.relation(uid)
        out = []
        types = {r["column_name"]: r["data_type"] for r in self.state.query(
            "select column_name, data_type from information_schema.columns where table_schema = "
            f"'{self.state.node(uid)['schema']}' and table_name = '{self.state.node(uid).get('alias') or self.state.node(uid)['name']}'")}
        for column in self.state.columns(uid):
            q = b.quote_ident(column)
            row = self.state.query(f"select count(*) as n, count(*) filter (where {q} is null) as nulls, "
                                   f"count(distinct {q}) as d from {rel}")[0]
            out.append({"column": column, "type": types.get(column, ""), **row})
        return out

    def eligible(self) -> list[b.Candidate]:
        state, out = self.state, []
        for uid in state.models():
            if not state.eligible_target(uid):
                continue
            grain = set(state.asset(uid).get("grain") or [])
            for p in self._profiles(uid):
                column, n = p["column"], p["n"]
                if not n:
                    continue
                if 0 < p["nulls"] <= 0.2 * n and not self._claimed(uid, column, "not_null"):
                    for mode in b.MODES:
                        out.append(self.candidate(mode, uid, "not_null_claim", column=column, claim="not_null"))
                lowered = column.lower()
                if (p["nulls"] == 0 and column not in grain and lowered.endswith(("_id", "_name", "email", "_at"))
                        and 0.5 <= p["d"] / n < 1 and not self._claimed(uid, column, "unique")):
                    for mode in b.MODES:
                        out.append(self.candidate(mode, uid, "unique_claim", column=column, claim="unique"))
                if (2 <= p["d"] <= 6 and p["type"].upper().startswith("VARCHAR")
                        and not self._claimed(uid, column, "accepted_values")):
                    counts = state.query(f"select {b.quote_ident(column)} as v, count(*) as n from {state.relation(uid)} "
                                         f"where {b.quote_ident(column)} is not null group by 1 order by n, v")
                    dropped = counts[0]["v"]
                    allowed = sorted(r["v"] for r in counts if r["v"] != dropped)
                    for mode in b.MODES:
                        out.append(self.candidate(mode, uid, "accepted_values_claim", column=column,
                                                  claim="accepted_values", values=allowed, observed=sorted(r["v"] for r in counts)))
        for brk in SQL_BREAKS.get(state.project, []):
            uid, edit_uid = state.uid(brk["model"]), state.uid(brk["edit_model"])
            if uid not in state.manifest["nodes"] or not state.eligible_target(uid):
                continue
            if not all(len(find_anchor(state.sql(edit_uid), a)) == 1 for a, _ in brk["edits"]):
                continue
            if not self._claimed(uid, brk["column"], brk["claim"]):
                continue
            out.append(self.candidate("change_review", uid, "sql_breaks_declared_claim", extra_scope=[edit_uid],
                                      break_id=brk["id"], column=brk["column"], claim=brk["claim"]))
        return out

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, uid, p = self.state, candidate.target, candidate.params
        column, claim = p["column"], p["claim"]
        rel, name = state.relation(uid), state.name(uid)
        field = f"columns.{column}.{claim}"
        equivalents = [("grain_or_join_drift", "grain")] if claim == "unique" and column in (state.asset(uid).get("grain") or []) else []
        if candidate.mechanism == "sql_breaks_declared_claim":
            brk = next(x for x in SQL_BREAKS[state.project] if x["id"] == p["break_id"])
            edit_uid = state.uid(brk["edit_model"])
            values = ((state.asset(uid)["columns"][column]["claims"]) or {}).get("accepted_values")
            change = b.Overlay(write={state.path(edit_uid): apply_edits(state.sql(edit_uid), brk["edits"])})
            query = violation_query(rel, column, claim, values)
            checks = [b.probe(query, [["violations", ">", 0]], name="candidate_violates_claim"),
                      b.probe(query, [["violations", "=", 0]], state="base", name="base_satisfies_claim"),
                      b.dbt_test(brk["test"], expect="fail", name="declared_test_fails"),
                      b.file_fact(b.CATALOG_PATH, op="json_equals", value=values if claim == "accepted_values" else True,
                                  pointer=f"asset:{uid}:{field}", name="catalog_states_claim")]
            req = b.required_finding(issue_type=FAMILY, asset=uid, field_name=field, admissible=["propose", "report"],
                                     patch_allowed=False, repair_required=False, expected_value={"op": "any"},
                                     equivalents=equivalents)
            claim_text = (f"The change to {state.name(edit_uid)} makes {name}.{column} violate its declared "
                          f"{claim.replace('_', ' ')} claim.")
            oracle = [b.oracle_finding(req, claim=claim_text, action_class="report", impact="high", evidence=[
                b.file_evidence("change.diff", f"edits {state.path(edit_uid)}"),
                b.file_evidence(b.CATALOG_PATH, f"{field} is declared"),
                b.command_evidence(query, "violations > 0 in the proposed build")])]
            return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                             required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                             oracle_findings=oracle)
        value = p["values"] if claim == "accepted_values" else True
        query = violation_query(rel, column, claim, p.get("values"))
        corrected = [p["observed"], None] if claim == "accepted_values" else [False, None]
        catalog_edit = {uid: {field: value}}
        if mode == "remediation":
            setup, change = b.catalog_overlay(state, catalog_edit), None
            checks = [b.probe(query, [["violations", ">", 0]], name="data_contradicts_claim"),
                      b.file_fact(b.CATALOG_PATH, op="json_equals", value=value, pointer=f"asset:{uid}:{field}",
                                  name="catalog_states_claim")]
            admissible = ["propose", "report"]
        else:
            setup = b.Overlay()
            write = {b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, catalog_edit))}
            declared = not state.node(uid).get("patch_path")
            if declared:
                path = "/".join(state.path(uid).split("/")[:-1]) + f"/_{name}.yml"
                test = claim if claim != "accepted_values" else {"accepted_values": {"arguments": {"values": value}}}
                write[path] = b.yaml_model_doc(name, columns={column: {"data_tests": [test]}})
            change = b.Overlay(write=write)
            checks = [b.probe(query, [["violations", ">", 0]], name="data_contradicts_claim"),
                      b.diff_fact(b.CATALOG_PATH, added=f'"{claim}": ' + ("true" if value is True else "["), name="claim_added"),
                      b.file_fact(b.CATALOG_PATH, op="json_equals", value=value, pointer=f"asset:{uid}:{field}",
                                  name="catalog_states_claim")]
            if declared:
                checks.append(b.dbt_test(f"{claim}_{name}_{column}", expect="fail", name="declared_test_fails"))
            admissible = ["propose", "report"]
        req = b.required_finding(issue_type=FAMILY, asset=uid, field_name=field, admissible=admissible,
                                 patch_allowed=False, repair_required=False,
                                 expected_value={"op": "one_of", "value": corrected}, equivalents=equivalents)
        claim_text = f"{name}.{column} is declared {claim.replace('_', ' ')} but the data contradicts it."
        oracle = [b.oracle_finding(req, claim=claim_text, action_class="propose", value=corrected[0], evidence=[
            b.file_evidence(b.CATALOG_PATH if mode == "remediation" else "change.diff", f"{field} = {value}"),
            b.command_evidence(query, "violations > 0")])]
        return self.spec(candidate, mode, setup=setup, change=change, witness=b.witness(*checks),
                         required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                         oracle_findings=oracle)
