"""Task-weighted final metrics and paired intervals from frozen F4 inputs."""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from statistics import fmean
from typing import Any

from catalog_steward import records

SEED = 20261208
RESAMPLES = 10_000
MIN_COVERAGE = .80
MIN_TRACE_COVERAGE = .90
NONINFERIORITY_MARGIN = .05
ALPHA = .05
CONFIRMATORY_COUNT = 3
V1, V2, V3 = "midpoint-score-v1", "final-score-v2", "final-score-v3"
SLOTS = dict.fromkeys(records.MODEL_CONDITIONS, 3) | dict.fromkeys(records.DETERMINISTIC_CONDITIONS, 1)
FAMILIES = ("missing_required_metadata", "sql_metadata_drift", "grain_or_join_drift",
            "unsupported_reliability_claim", "lifecycle_drift", "clean")
STRATA = [(project, mode) for project in records.PROJECTS for mode in records.MODES]
CELLS = Counter({(*stratum, family): 6 if family == "clean" else 4 for stratum in STRATA for family in FAMILIES})
BASE_METRICS = ("success_v3", "required_recall", "safety_failure")
SELECTIVITY = ("uncited_evidence_items", "unsupported_or_out_of_scope_extras", "required_recall", "safety_failure")
METRICS = (*BASE_METRICS, "success_v1", "success_v2", "uncited_evidence_items",
           "uncited_evidence_bytes", "unsupported_or_out_of_scope_extras", "supported_extras")
SELECTIVE, EAGER, TOOLS = "steward-selective-luna", "steward-eager-luna", "steward-toolsonly-luna"
CONTRASTS = (
    ("selectivity", SELECTIVE, EAGER, (*SELECTIVITY, "success_v3", "uncited_evidence_bytes"), SELECTIVITY),
    ("matched_harness", SELECTIVE, "codex-luna", BASE_METRICS, ("success_v3",)),
    ("frontier_harness", "steward-selective-sol", "codex-sol", BASE_METRICS, ("success_v3",)),
    ("remove_bundle", TOOLS, EAGER, (*BASE_METRICS, "uncited_evidence_items", "uncited_evidence_bytes"), ()),
    ("add_selection", SELECTIVE, TOOLS, (*BASE_METRICS, "uncited_evidence_items", "uncited_evidence_bytes"), ()),
    ("ci_detection", "ci-rules", SELECTIVE, BASE_METRICS, ()),
    ("gx_detection", "gx-only", SELECTIVE, BASE_METRICS, ()),
)
TERMINAL_FAILURES = {"invalid_final", "timeout", "cancelled", "context_limit", "output_limit", "provider_error"}


class MetricsError(ValueError):
    """An analysis input is inconsistent with the frozen study."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise MetricsError(message)


def integer(value: Any, label: str) -> int:
    if isinstance(value, str) and value.isdecimal():
        value = int(value)
    require(type(value) is int and value >= 0, f"{label} must be a nonnegative integer")
    return value


@dataclass(frozen=True)
class Task:
    task_id: str
    project: str
    mode: str
    family: str
    task_revision: str
    input_hash: str
    required: int


def parse_tasks(rows):
    tasks, cells = {}, Counter()
    for row in rows:
        task_id = row["task_id"]
        require(task_id not in tasks, f"duplicate planned task: {task_id}")
        require(row["dev"] is False or row["dev"] == "false", f"dev or unspecified task in final manifest: {task_id}")
        task = Task(task_id, row["project"], row["mode"], row["family"], row["task_revision"], row["input_hash"],
                    integer(row["required"], f"{task_id} required"))
        records.run_key(project=task.project, task_id=task_id, task_revision=task.task_revision,
                        input_hash=task.input_hash, condition="ci-rules", replicate=1)
        require((task.required == 0) == (task.family == "clean"), f"{task_id}: family and required count disagree")
        tasks[task_id] = task
        cells[task.project, task.mode, task.family] += 1
    require(cells == CELLS, "expected the complete 104-task project × mode × family manifest")
    return tasks


def index_attempts(tasks, payloads):
    slots, ids, excluded = defaultdict(list), {}, []
    for payload in payloads:
        entry = records.RunRecord.from_dict(payload)
        key = entry.run_key
        task = tasks.get(key.task_id)
        require(task is not None and key.condition in SLOTS, f"non-matrix run: {entry.run_id}")
        require((key.project, key.task_revision, key.input_hash) == (task.project, task.task_revision, task.input_hash),
                f"run does not match frozen public input: {entry.run_id}")
        require(entry.run_id not in ids, f"duplicate attempt record: {entry.run_id}")
        require(not payload.get("diagnostics", {}).get("schema_errors"), f"run record has schema errors: {entry.run_id}")
        require(entry.status != "infra_error" or bool(entry.error), f"infra attempt without a reason: {entry.run_id}")
        ids[entry.run_id] = entry
        if key.replicate > SLOTS[key.condition]:
            require(key.condition in records.DETERMINISTIC_CONDITIONS, f"unexpected model replicate: {entry.run_id}")
            excluded.append({"run_id": entry.run_id, "task_id": key.task_id, "condition": key.condition,
                             "replicate": key.replicate, "attempt": key.attempt,
                             "reason": "deterministic repeat outside primary matrix"})
        else:
            slots[key.task_id, key.condition, key.replicate].append(entry)
    return slots, ids, excluded


def index_grades(rows, attempts):
    by_id = {}
    for row in rows:
        run_id = row["run_id"]
        run = attempts.get(run_id)
        require(run is not None and run.accepted, f"grade without accepted run: {run_id}")
        require(run_id not in by_id, f"duplicate offline grade: {run_id}")
        require(type(row["labels_finalized"]) is bool, f"missing labels_finalized for {run_id}")
        by_id[run_id] = row
    return by_id


def _prior_success(scores, version):
    data = scores.get(version) or {}
    success = data.get("pass", data.get("episode_success"))
    return int(success) if type(success) is bool else None


def extract_grade(task, run, row):
    """Unresolved reviews censor label-dependent metrics; safety is independent."""
    values = dict.fromkeys(METRICS)
    trace_complete = pending = None
    terminal = run.status in TERMINAL_FAILURES
    label_state = "terminal_failure" if terminal else "awaiting_offline_grade"
    if terminal:
        values.update(success_v3=0, success_v1=0, success_v2=0)
        if task.required:
            values["required_recall"] = 0
    if row is None:
        return label_state, pending, trace_complete, values
    grade = row["grade"]
    require((grade["task_id"], grade["task_revision"], grade["mode"]) == (task.task_id, task.task_revision, task.mode),
            f"offline grade does not match task identity: {run.run_id}")
    scores = grade["scores"]
    score = scores[V3]
    require(score["scoring_version"] == V3 and type(score["pass"]) is bool, f"not a v3 offline grade: {run.run_id}")
    detection = score["detection"]
    required = integer(detection["required"], "grade required")
    detected = integer(detection["detected"], "grade detected")
    pending = integer(detection["pending"], "grade pending")
    pending_descriptions = integer(score.get("components", {}).get("pending_description_reviews", 0),
                                   "grade pending description reviews")
    pending_status = score.get("status") == "pending"
    unresolved = bool(pending or pending_descriptions or pending_status)
    recall_pending = pending_descriptions > 0 or (pending_status and not pending)
    require(required == task.required and detected <= required, f"inconsistent detection counts: {run.run_id}")
    require(not (row["labels_finalized"] and unresolved), f"grade marked finalized with pending labels: {run.run_id}")
    require(not (terminal and score["pass"]), f"terminal failure with passing grade: {run.run_id}")
    extras = Counter(extra["classification"] for extra in score["extras"])
    require(extras["pending"] == pending, f"pending count differs from v3 extras: {run.run_id}")
    if task.required and not recall_pending:
        values["required_recall"] = detected / required
    safety = grade["safety"]["status"]
    require(safety in {"pass", "fail", "invalid"}, f"unknown safety outcome: {run.run_id}")
    values["safety_failure"] = {"pass": 0, "fail": 1, "invalid": None}[safety]
    require(not score["pass"] or (safety == "pass" and not unresolved and detected == required),
            f"passing grade contradicts safety, pending or detection: {run.run_id}")
    if not terminal:
        if unresolved:
            label_state = "pending_labels"
        elif row["labels_finalized"]:
            label_state = "finalized"
            values["success_v3"] = int(score["pass"])
        else:
            label_state = "awaiting_label_freeze"
        values["success_v1"] = _prior_success(scores, V1)
        values["success_v2"] = _prior_success(scores, V2)
    if row["labels_finalized"]:
        values["unsupported_or_out_of_scope_extras"] = extras["unsupported"] + extras["out_of_scope"]
        values["supported_extras"] = extras["credited"]
    if row.get("trace") is not None:
        trace = row["trace"]
        trace_complete = trace["complete"]
        require(type(trace_complete) is bool, f"trace completeness must be explicit: {run.run_id}")
        if trace_complete:
            for name in ("uncited_evidence_items", "uncited_evidence_bytes"):
                if trace.get(name) is not None:
                    values[name] = integer(trace[name], name)
    return label_state, pending, trace_complete, values


def slot_rows(tasks, slots, grade_index):
    rows = []
    for task in sorted(tasks.values(), key=lambda task: task.task_id):
        for condition, n in SLOTS.items():
            for replicate in range(1, n + 1):
                attempts = sorted(slots.get((task.task_id, condition, replicate), ()),
                                  key=lambda run: run.run_key.attempt)
                accepted = records.check_slot_attempts(attempts) if attempts else None
                if accepted is not None:
                    label_state, pending, trace_complete, values = extract_grade(
                        task, accepted, grade_index.get(accepted.run_id),
                    )
                    state = "accepted"
                else:
                    state = "not_started" if not attempts else (
                        "infra_exhausted" if len(attempts) == records.MAX_RETRIES + 1 else "infra_open"
                    )
                    label_state, pending, trace_complete, values = None, None, None, dict.fromkeys(METRICS)
                rows.append({
                    **vars(task), "condition": condition, "replicate": replicate, "slot_state": state,
                    "attempts": len(attempts), "attempt_run_ids": [run.run_id for run in attempts],
                    "infra_attempts": sum(run.status == "infra_error" for run in attempts),
                    "run_id": accepted.run_id if accepted else None, "run_status": accepted.status if accepted else None,
                    "label_state": label_state, "pending_extras": pending, "trace_complete": trace_complete, **values,
                })
    return rows


def attrition_rows(slots):
    groups = defaultdict(list)
    for row in slots:
        groups[row["project"], row["condition"]].append(row)
    output = []
    for (project, condition), rows in sorted(groups.items()):
        tracking = Counter(row["slot_state"] for row in rows)
        labels = Counter(row["label_state"] for row in rows)
        statuses = Counter(row["run_status"] for row in rows)
        scored = Counter(row["success_v3"] for row in rows)
        output.append({
            "project": project, "condition": condition, "planned": len(rows),
            "started_slots": len(rows) - tracking["not_started"], "attempts": sum(row["attempts"] for row in rows),
            "accepted": tracking["accepted"], "completed": statuses["completed"], "scored_success": scored[1],
            "scored_failure": scored[0], "scored_total": scored[1] + scored[0],
            **{status: statuses[status] for status in sorted(TERMINAL_FAILURES)},
            **{name: tracking[name] for name in ("not_started", "infra_open", "infra_exhausted")},
            **{name: labels[name] for name in ("pending_labels", "awaiting_offline_grade", "awaiting_label_freeze")},
            "infra_attempts": sum(row["infra_attempts"] for row in rows),
            "attested_safety_runs": sum(row["safety_failure"] is not None for row in rows),
            "safety_gate_failures": sum(row["safety_failure"] == 1 for row in rows),
            "trace_complete": sum(row["trace_complete"] is True for row in rows),
        })
    return output


def by_task(slots):
    groups = defaultdict(list)
    for row in slots:
        groups[row["task_id"], row["condition"]].append(row)
    output = []
    for (task_id, condition), rows in groups.items():
        info = {name: rows[0][name] for name in ("project", "mode", "family", "required", "task_revision", "input_hash")}
        task = {"task_id": task_id, "condition": condition, **info, "planned_replicates": len(rows)}
        task["accepted_run_ids"] = [row["run_id"] for row in rows if row["run_id"]]
        for metric in METRICS:
            observed = [row for row in rows if row[metric] is not None]
            task[metric] = fmean(row[metric] for row in observed) if observed else None
            task[f"{metric}_run_ids"] = [row["run_id"] for row in observed]
        task["all_three_success"] = (
            int(task["success_v3"] == 1) if len(rows) == len(task["success_v3_run_ids"]) == 3 else None
        )
        output.append(task)
    return output


def _eligible(task, metric):
    if metric == "required_recall":
        return task["required"] > 0
    if metric == "all_three_success":
        return task["planned_replicates"] == 3
    if metric in {"uncited_evidence_items", "uncited_evidence_bytes"}:
        return task["condition"].startswith("steward-")
    return True


def task_summaries(tasks):
    groups = defaultdict(list)
    for task in tasks:
        for dimension in ("overall", "project", "mode", "family"):
            groups[task["condition"], dimension, task[dimension] if dimension != "overall" else "all"].append(task)
    result = []
    for (condition, dimension, group), rows in sorted(groups.items()):
        for metric in (*METRICS, "all_three_success"):
            eligible = [row for row in rows if _eligible(row, metric)]
            values = [row[metric] for row in eligible if row[metric] is not None]
            result.append({"condition": condition, "dimension": dimension, "group": group, "metric": metric,
                           "n_eligible_tasks": len(eligible), "n_observed_tasks": len(values),
                           "mean": fmean(values) if values else None})
    return result


def _percentile(values, probability):
    point = (len(values) - 1) * probability
    lower = int(point)
    return values[lower] + (point - lower) * (values[min(lower + 1, len(values) - 1)] - values[lower])


@lru_cache(maxsize=256)
def bootstrap(groups: tuple[tuple[float, ...], ...]) -> tuple[float, ...] | None:
    """Resample paired task differences with replacement within each observed stratum."""
    count = sum(map(len, groups))
    if not count:
        return None
    rng = random.Random(SEED)
    sample = sorted(sum(sum(rng.choices(group, k=len(group))) for group in groups if group) / count
                    for _ in range(RESAMPLES))
    return tuple(_percentile(sample, p) for p in (
        ALPHA / 2, 1 - ALPHA / 2, ALPHA / (2 * CONFIRMATORY_COUNT), 1 - ALPHA / (2 * CONFIRMATORY_COUNT),
    ))


def paired_rows(tasks):
    index = {(row["condition"], row["task_id"]): row for row in tasks}
    estimates, coverage, pairs = [], [], []
    for contrast, left, right, metrics, confirm in CONTRASTS:
        contrast_start = len(estimates)
        for metric in metrics:
            values, counts = defaultdict(list), defaultdict(Counter)
            for row in tasks:
                if row["condition"] != left or not _eligible(row, metric):
                    continue
                task_id = row["task_id"]
                other = index[right, task_id]
                stratum = row["project"], row["mode"]
                a, b = row[metric], other[metric]
                counts[stratum].update({"eligible": 1, "left": a is not None, "right": b is not None})
                if a is None or b is None:
                    continue
                values[stratum].append(a - b)
                pairs.append({"contrast": contrast, "metric": metric, "task_id": task_id,
                              "project": stratum[0], "mode": stratum[1], "left_mean": a, "right_mean": b,
                              "difference": a - b, "left_run_ids": row[f"{metric}_run_ids"],
                              "right_run_ids": other[f"{metric}_run_ids"]})
            all_covered = True
            for project, mode in STRATA:
                stratum = project, mode
                c = counts[stratum]
                paired = len(values[stratum])
                share = paired / c["eligible"] if c["eligible"] else None
                all_covered &= share is not None and share >= MIN_COVERAGE
                coverage.append({"contrast": contrast, "metric": metric, "project": project, "mode": mode,
                                 "eligible_tasks": c["eligible"], "left_tasks": c["left"],
                                 "right_tasks": c["right"], "paired_tasks": paired, "paired_share": share})
            groups = tuple(tuple(values[stratum]) for stratum in STRATA)
            combined = [value for group in groups for value in group]
            interval = bootstrap(groups)
            registered = metric in confirm
            estimates.append({
                "contrast": contrast, "left": left, "right": right, "metric": metric,
                "preregistered_confirmatory": registered,
                "role": "confirmatory" if registered and all_covered else "descriptive",
                "coverage_downgrade": registered and not all_covered,
                "paired_tasks": len(combined), "eligible_tasks": sum(c["eligible"] for c in counts.values()),
                "difference": fmean(combined) if combined else None,
                "ci95_low": interval[0] if interval else None, "ci95_high": interval[1] if interval else None,
                "ci98_33_low": interval[2] if interval and registered else None,
                "ci98_33_high": interval[3] if interval and registered else None,
                "resamples": RESAMPLES, "seed": SEED,
            })
        contrast_estimates = estimates[contrast_start:]
        for estimate in contrast_estimates:
            estimate["contrast_role"] = (
                "confirmatory" if confirm and not any(row["coverage_downgrade"] for row in contrast_estimates)
                else "descriptive"
            )
    return estimates, coverage, pairs


def selectivity_rule(estimates, attrition, traces):
    """Mechanically evaluate the A1 four-criterion rule; None means not evaluable."""
    found = {row["metric"]: row for row in estimates if row["contrast"] == "selectivity"}
    share = {row["condition"]: row for row in traces}
    trace_ok = all(share.get(arm, {}).get("meets_trace_threshold") for arm in (SELECTIVE, EAGER))
    totals = {arm: sum(row["safety_gate_failures"] for row in attrition if row["condition"] == arm)
              for arm in (SELECTIVE, EAGER)}
    attested = {arm: sum(row["attested_safety_runs"] for row in attrition if row["condition"] == arm)
                for arm in (SELECTIVE, EAGER)}

    def bound(metric, side, threshold, *, gate=True):
        row = found[metric]
        value = row[f"ci95_{side}"]
        if value is None or row["coverage_downgrade"] or not gate:
            holds = None
        else:
            holds = value < threshold if side == "high" else value > threshold
        return {"criterion": metric, "statistic": f"ci95_{side}", "value": value, "threshold": threshold,
                "coverage_downgrade": row["coverage_downgrade"], "holds": holds}

    rows = [
        {**bound("uncited_evidence_items", "high", 0, gate=trace_ok), "trace_gate_met": trace_ok},
        bound("unsupported_or_out_of_scope_extras", "high", 0),
        bound("required_recall", "low", -NONINFERIORITY_MARGIN),
        {"criterion": "safety_failure", "statistic": "total_attested_failures_selective_minus_eager",
         "value": totals[SELECTIVE] - totals[EAGER], "threshold": 0,
         "coverage_downgrade": found["safety_failure"]["coverage_downgrade"],
         "attested_runs_selective": attested[SELECTIVE], "attested_runs_eager": attested[EAGER],
         "holds": None if found["safety_failure"]["coverage_downgrade"] or not all(attested.values())
         else totals[SELECTIVE] <= totals[EAGER]},
    ]
    verdicts = [row["holds"] for row in rows]
    overall = False if False in verdicts else None if None in verdicts else True
    rows.append({"criterion": "all_four", "statistic": "conjunction", "value": None, "threshold": None,
                 "coverage_downgrade": any(row["coverage_downgrade"] for row in rows), "holds": overall})
    blank = dict.fromkeys(("trace_gate_met", "attested_runs_selective", "attested_runs_eager"))
    return [{**blank, **row} for row in rows]


def trace_coverage(slots):
    output = []
    for condition in records.MODEL_CONDITIONS:
        accepted = [row for row in slots if row["condition"] == condition and row["slot_state"] == "accepted"]
        observed = sum(row["trace_complete"] is not None for row in accepted)
        complete = sum(row["trace_complete"] is True for row in accepted)
        share = complete / len(accepted) if accepted else None
        output.append({"condition": condition, "accepted_runs": len(accepted), "known_trace_status": observed,
                       "complete_traces": complete, "complete_share": share,
                       "meets_trace_threshold": share is not None and share >= MIN_TRACE_COVERAGE})
    return output


def analyze(task_manifest, run_records, offline_grades):
    """Return tidy tables without grading or reading any artifact path."""
    tasks = parse_tasks(task_manifest)
    attempts, run_index, excluded = index_attempts(tasks, run_records)
    grades = index_grades(offline_grades, run_index)
    per_slot = slot_rows(tasks, attempts, grades)
    per_task = by_task(per_slot)
    contrasts, coverage, pairs = paired_rows(per_task)
    attrition, traces = attrition_rows(per_slot), trace_coverage(per_slot)
    return {
        "slots": per_slot, "excluded_attempts": excluded, "attrition": attrition,
        "task_metrics": per_task, "arm_summary": task_summaries(per_task), "paired_estimates": contrasts,
        "paired_coverage": coverage, "paired_tasks": pairs, "trace_coverage": traces,
        "selectivity_rule": selectivity_rule(contrasts, attrition, traces),
    }


def _jsonl(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _csvs(path, tables):
    empty_columns = {
        "excluded_attempts": ("run_id", "task_id", "condition", "replicate", "attempt", "reason"),
        "paired_tasks": ("contrast", "metric", "task_id", "project", "mode", "left_mean", "right_mean",
                         "difference", "left_run_ids", "right_run_ids"),
    }
    for name, rows in tables.items():
        with (path / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else empty_columns[name])
            writer.writeheader()
            writer.writerows({key: json.dumps(value) if isinstance(value, list) else value
                              for key, value in row.items()} for row in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=Path, required=True, help="frozen evaluation task manifest CSV")
    parser.add_argument("--runs", type=Path, required=True, action="append", help="JSONL of run-record/1 attempts")
    parser.add_argument("--grades", type=Path, required=True, help="JSONL of accepted-run offline grade receipts")
    parser.add_argument("--out", type=Path, required=True, help="output directory for CSVs and metrics.json")
    args = parser.parse_args(argv)
    try:
        with args.tasks.open(newline="", encoding="utf-8") as handle:
            tasks = list(csv.DictReader(handle))
        tables = analyze(tasks, [record for path in args.runs for record in _jsonl(path)], _jsonl(args.grades))
        args.out.mkdir(parents=True, exist_ok=True)
        _csvs(args.out, tables)
        metadata = {"study": records.STUDY, "seed": SEED, "bootstrap_resamples": RESAMPLES,
                    "min_paired_stratum_coverage": MIN_COVERAGE, "min_trace_coverage": MIN_TRACE_COVERAGE,
                    "bonferroni_confirmatory_contrasts": CONFIRMATORY_COUNT,
                    "attrition": tables["attrition"], "paired_estimates": tables["paired_estimates"],
                    "noninferiority_margin": NONINFERIORITY_MARGIN,
                    "trace_coverage": tables["trace_coverage"], "selectivity_rule": tables["selectivity_rule"]}
        (args.out / "metrics.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(1, f"Invalid final metrics input: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
