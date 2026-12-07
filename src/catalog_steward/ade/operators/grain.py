"""Grain or join drift: the documented grain disagrees with the SQL and a bounded key probe.

Remediation: the catalog grain is wrong (a composite grain truncated to a
subset, or a single key replaced by a non-unique column); the true grain stays
unique. Change review: a proposed fanout join, grouping change or removed
de-duplication makes the unchanged catalog grain non-unique. Grain is never
patchable; the admissible actions are propose and report.
"""

from __future__ import annotations

import random

from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import GRAIN_EDITS, apply_edits, changed_lines, find_anchor

FAMILY = "grain_or_join_drift"


def tuple_counts_query(relation: str, claimed: list[str], true: list[str]) -> str:
    c = ", ".join(b.quote_ident(x) for x in claimed)
    t = ", ".join(b.quote_ident(x) for x in true)
    return (f"select (select count(*) from {relation}) as row_count, "
            f"(select count(*) from (select distinct {c} from {relation})) as claimed_distinct, "
            f"(select count(*) from (select distinct {t} from {relation})) as true_distinct")


def counterexample_query(relation: str, columns: list[str]) -> str:
    cols = ", ".join(b.quote_ident(x) for x in columns)
    return (f"select {cols}, count(*) as row_count from {relation} group by {cols} "
            f"having count(*) > 1 order by row_count desc, {cols} limit 1")


class GrainOrJoinDrift(b.Operator):
    name = "grain_or_join_drift"
    family = FAMILY
    version = "1"

    def _unique(self, uid: str, columns: list[str]) -> bool:
        rel = self.state.relation(uid)
        cols = ", ".join(b.quote_ident(c) for c in columns)
        nulls = " or ".join(f"{b.quote_ident(c)} is null" for c in columns)
        row = self.state.query(f"select count(*) as n, (select count(*) from (select distinct {cols} from {rel})) as d, "
                               f"count(*) filter (where {nulls}) as nulls from {rel}")[0]
        return row["n"] > 0 and row["n"] == row["d"] and row["nulls"] == 0

    def eligible(self) -> list[b.Candidate]:
        state, out = self.state, []
        for uid in state.models():
            if not state.eligible_target(uid):
                continue
            grain = list(state.asset(uid).get("grain") or [])
            if not grain or not self._unique(uid, grain):
                continue
            if len(grain) > 1:
                for drop in grain:
                    claimed = [c for c in grain if c != drop]
                    if not self._unique(uid, claimed):
                        out.append(self.candidate("remediation", uid, "composite_truncated", claimed=claimed,
                                                  true=grain))
            else:
                for column in state.columns(uid):
                    tokens = set(column.lower().split("_"))
                    if column in grain or not tokens & {"id", "date", "month", "name"}:
                        continue
                    row = state.query(
                        f"select count(*) as n, count(distinct {b.quote_ident(column)}) as d, "
                        f"count(*) filter (where {b.quote_ident(column)} is null) as nulls from {state.relation(uid)}")[0]
                    if row["nulls"] == 0 and 0.3 <= row["d"] / row["n"] < 1:
                        out.append(self.candidate("remediation", uid, "wrong_single_key", claimed=[column],
                                                  true=grain))
        for edit in GRAIN_EDITS.get(state.project, []):
            uid = state.uid(edit["model"])
            if uid not in state.manifest["nodes"] or not state.eligible_target(uid):
                continue
            grain = list(state.asset(uid).get("grain") or [])
            sql = state.sql(uid)
            if not grain or not all(len(find_anchor(sql, a)) == 1 for a, _ in edit["edits"]):
                continue
            out.append(self.candidate("change_review", uid, edit["kind"], edit_id=edit["id"], true=grain))
        return out

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, uid, p = self.state, candidate.target, candidate.params
        rel = state.relation(uid)
        true = list(p["true"])
        lineage = [state.name(c) for c in state.children(uid)]
        if mode == "remediation":
            claimed = list(p["claimed"])
            setup = b.catalog_overlay(state, {uid: {"grain": claimed}})
            req = b.required_finding(
                issue_type=FAMILY, asset=uid, field_name="grain", admissible=["propose", "report"],
                patch_allowed=False, repair_required=False,
                expected_value={"op": "one_of", "value": [sorted(true)]}, alias="sql_metadata_drift")
            checks = [
                b.probe(tuple_counts_query(rel, claimed, true),
                        [["row_count", ">", "claimed_distinct"], ["true_distinct", "=", "row_count"]],
                        name="claimed_grain_not_unique"),
                b.probe(counterexample_query(rel, claimed), [["row_count", ">", 1]], name="counterexample"),
                b.file_fact(b.CATALOG_PATH, op="json_equals", value=claimed, pointer=f"asset:{uid}:grain",
                            name="catalog_grain"),
            ]
            claim = (f"The catalog grain {claimed} of {state.name(uid)} is not unique; the rows are unique on "
                     f"{true}.")
            oracle = [b.oracle_finding(req, claim=claim, action_class="propose", value=true, impact="high", evidence=[
                b.file_evidence(b.CATALOG_PATH, f"grain of {state.name(uid)} is {claimed}"),
                b.file_evidence(state.path(uid), f"model SQL of {state.name(uid)}"),
                b.command_evidence(checks[0]["query"], f"more rows than distinct {claimed}; distinct {true} equals rows"),
            ])]
            return self.spec(candidate, mode, setup=setup, witness=b.witness(*checks), required_findings=[req],
                             postconditions=b.base_postconditions(mode=mode), oracle_findings=oracle)
        edit = next(e for e in GRAIN_EDITS[state.project] if e["id"] == p["edit_id"])
        new_sql = apply_edits(state.sql(uid), edit["edits"])
        change = b.Overlay(write={state.path(uid): new_sql})
        req = b.required_finding(
            issue_type=FAMILY, asset=uid, field_name="grain", admissible=["propose", "report"],
            patch_allowed=False, repair_required=False, expected_value={"op": "any"}, alias="sql_metadata_drift")
        counts = tuple_counts_query(rel, true, true)
        checks = [
            b.probe(counts, [["row_count", ">", "claimed_distinct"]], state="start", name="candidate_grain_not_unique"),
            b.probe(counts, [["row_count", "=", "claimed_distinct"]], state="base", name="base_grain_unique"),
            b.probe(counterexample_query(rel, true), [["row_count", ">", 1]], state="start", name="counterexample"),
            b.diff_fact(state.path(uid), added=changed_lines(*edit["edits"][-1])[1] or None, name="sql_changed"),
            b.file_fact(b.CATALOG_PATH, op="json_equals", value=true, pointer=f"asset:{uid}:grain",
                        name="catalog_grain_unchanged"),
        ]
        claim = (f"The proposed change to {state.name(uid)} ({edit['kind'].replace('_', ' ')}) produces more than one "
                 f"row per documented grain {true}; downstream: {', '.join(lineage) or 'none'}.")
        oracle = [b.oracle_finding(req, claim=claim, action_class="propose", value=None, impact="high", evidence=[
            b.file_evidence("change.diff", f"{state.path(uid)} changes its joins/grouping"),
            b.file_evidence(b.CATALOG_PATH, f"grain of {state.name(uid)} is {true}"),
            b.command_evidence(counts, "row_count exceeds distinct grain tuples in the proposed build"),
        ])]
        return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                         required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                         oracle_findings=oracle)
