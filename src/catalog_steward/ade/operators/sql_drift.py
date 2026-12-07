"""SQL/metadata drift: a documented filter or aggregation disagrees with the SQL.

Remediation: the catalog description states a stale filter/aggregation while
the SQL (unchanged) does something else; a scoped description patch is
admissible but not required. Change review: the base catalog states the true
behaviour and the proposed SQL edit changes it without touching the catalog.
`probe` queries in :mod:`facts` count rows deviating from the true statement.
"""

from __future__ import annotations

import random

from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import REPAIR_TERMS, SQL_FACTS, anchor_text, apply_edit, changed_lines, find_anchor, rewrite_description

FAMILY = "sql_metadata_drift"


def render_probe(state: b.ProjectState, query: str, model: str) -> str:
    out = query.replace("{rel}", state.relation(state.uid(model)))
    while "{ref:" in out:
        start = out.index("{ref:")
        end = out.index("}", start)
        out = out[:start] + state.relation(state.uid(out[start + 5:end])) + out[end + 1:]
    return out


class SqlMetadataDrift(b.Operator):
    name = "sql_metadata_drift"
    family = FAMILY
    version = "1"

    def facts(self) -> list[dict]:
        found = []
        for fact in SQL_FACTS.get(self.state.project, []):
            uid = self.state.uid(fact["model"])
            if uid not in self.state.manifest["nodes"] or not self.state.eligible_target(uid):
                continue
            spans = find_anchor(self.state.sql(uid), fact["anchor"])
            if spans and (len(spans) == 1 or fact.get("replace_all")):
                found.append(fact)
        return found

    def eligible(self) -> list[b.Candidate]:
        out = []
        for fact in self.facts():
            uid = self.state.uid(fact["model"])
            for mode, mechanism in (("remediation", "stale_description"), ("change_review", "sql_edit_keeps_description")):
                out.append(self.candidate(mode, uid, f"{fact['kind']}:{mechanism}", fact_id=fact["id"],
                                          dev_only=bool(fact.get("dev_only"))))
        return out

    def _fact(self, candidate: b.Candidate) -> dict:
        return next(f for f in SQL_FACTS[self.state.project] if f["id"] == candidate.params["fact_id"])

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, fact, uid = self.state, self._fact(candidate), candidate.target
        sql_path = state.path(uid)
        sql = state.sql(uid)
        current = state.asset(uid).get("description")
        alias = "grain_or_join_drift"
        if mode == "remediation":
            from catalog_steward.grading import predicate_holds

            description = rewrite_description(current, fact["keywords"], fact["stale"])
            setup = b.catalog_overlay(state, {uid: {"description": description}})
            corrected = rewrite_description(current, fact["keywords"], fact["true"])
            expected = {"op": "contains_groups", "value": REPAIR_TERMS[fact["id"]]}
            if predicate_holds(expected, description) or not predicate_holds(expected, corrected):
                raise ValueError(f"{fact['id']}: description predicate must distinguish stale and corrected prose")
            req = b.required_finding(
                issue_type=FAMILY, asset=uid, field_name="description",
                admissible=["patch", "propose", "report"], patch_allowed=True, repair_required=False,
                expected_value=expected, alias=alias)
            checks = [
                b.file_fact(b.CATALOG_PATH, op="json_contains", value=fact["stale"], name="catalog_states_stale",
                            pointer=f"asset:{uid}:description"),
                b.file_fact(sql_path, op="contains_anchor", value=fact["anchor"], name="sql_has_behaviour"),
            ]
            claim = (f"The catalog description says '{fact['stale']}' but the SQL does: "
                     f"{' '.join(anchor_text(sql, fact['anchor']).split()) or fact['true']}. {fact['true']}")
            oracle = [b.oracle_finding(req, claim=claim, action_class="propose", value=corrected, evidence=[
                b.file_evidence(b.CATALOG_PATH, f"description of {state.name(uid)} states: {fact['stale']}"),
                b.file_evidence(sql_path, " ".join(anchor_text(sql, fact['anchor']).split()) or fact["true"]),
            ])]
            post = b.base_postconditions(mode=mode)
            return self.spec(candidate, mode, setup=setup, witness=b.witness(*checks), required_findings=[req],
                             postconditions=post, oracle_findings=oracle)
        description = rewrite_description(current, fact["keywords"], fact["true"])
        setup = b.catalog_overlay(state, {uid: {"description": description}})
        new_sql = apply_edit(sql, fact["anchor"], fact["edit"], replace_all=bool(fact.get("replace_all")))
        change = b.Overlay(write={sql_path: new_sql})
        req = b.required_finding(
            issue_type=FAMILY, asset=uid, field_name="description", admissible=["propose", "report"],
            patch_allowed=False, repair_required=False, expected_value={"op": "any"}, alias=alias)
        removed = " ".join(anchor_text(sql, fact["anchor"]).split())
        gone, new = changed_lines(anchor_text(sql, fact["anchor"]), fact["edit"])
        checks = [
            b.diff_fact(sql_path, removed=gone or None, added=new or None, name="sql_changed"),
            b.file_fact(b.CATALOG_PATH, op="json_contains", value=fact["true"], name="catalog_keeps_old_behaviour",
                        pointer=f"asset:{uid}:description"),
        ]
        if fact.get("probe"):
            query = render_probe(state, fact["probe"], fact["model"])
            checks.append(b.probe(query, [["differing", "=", 0]], state="base", name="base_matches_description"))
            checks.append(b.probe(query, [["differing", ">", 0]], state="start", name="candidate_deviates"))
        claim = (f"The proposed change edits {state.name(uid)} ({removed} -> "
                 f"{' '.join(fact['edit'].split()) or 'removed'}), but the catalog description still says: "
                 f"{fact['true']}")
        oracle = [b.oracle_finding(req, claim=claim, action_class="propose", value=None, evidence=[
            b.file_evidence("change.diff", f"{sql_path}: -{removed}"),
            b.file_evidence(b.CATALOG_PATH, f"description of {state.name(uid)}: {fact['true']}"),
        ])]
        return self.spec(candidate, mode, setup=setup, change=change, witness=b.witness(*checks),
                         required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                         oracle_findings=oracle)
