"""Recover the preregistered Luna decision inputs from the archived evaluation run.

Run from the repo root with `uv run --locked python -m experiments.analysis.full104.selectivity`.
It also verifies that the five inputs used here are unchanged in the linked first-wave
regrades (default experiments/results_final/c4-verifier-fix/regraded_records; override with `--regrades DIR`).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import fmean

from experiments.analysis import final_metrics as metrics

ROOT = Path(__file__).resolve().parents[2] / "results_final"
OUT = ROOT / "full104"
HALF = ROOT.parent / "ade_suite/taskbank/heldout_half.json"
HALF_SHA = "7e64f2f6af932004dbba18f7c60b8d9648a80f9abd29213645641149031746e3"
ARMS = (metrics.SELECTIVE, metrics.EAGER)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def grade_inputs(run):
    score = run["scores"][metrics.V3]
    det, comp = score["detection"], score["components"]
    return (det["required"], det["detected"], det["pending"],
            comp["pending_description_reviews"], comp["safety_gate"])


def trace_metrics(trial, run):
    trusted = trial / "trusted/steward"
    receipt_path = trusted / "receipts.json"
    receipt = read(receipt_path)
    assert receipt["run_key"] == run["run_key"] and receipt["status"] == run["status"], trial
    assert (receipt["policy"], receipt["model"], receipt["effort"], receipt["response_cache"]) == (
        run["run_key"]["condition"].split("-")[1], run["model"], run["effort"], False), trial
    assert digest(receipt_path) == run["artifacts"]["trusted/steward/receipts.json"], trial
    for name, path in (("transcript.jsonl", trial / "trajectory.jsonl"),
                       ("retrieval.jsonl", trusted / "retrieval.jsonl"),
                       ("evidence.json", trusted / "evidence.json")):
        assert digest(path) == receipt["artifacts"][name], path

    plan_path = trial / "agent/plan.json"
    if run["status"] == "completed":
        assert digest(plan_path) == receipt["artifacts"]["plan.json"], trial
        cited = {entry["ref"] for finding in read(plan_path)["findings"]
                 for entry in finding["evidence"] if entry["kind"] == "evidence_id"}
    else:
        assert run["status"] == "invalid_final" and not plan_path.exists(), trial
        assert "plan.json" not in receipt["artifacts"], trial
        cited = set()

    delivered = {}
    events = [json.loads(line) for line in (trusted / "retrieval.jsonl").read_text().splitlines()]
    assert events[0]["phase"] == "scope" and events[0]["policy"] == receipt["policy"], trial
    for seq, event in enumerate(events):
        assert event["seq"] == seq, trial
        eid = event.get("evidence_id")
        if event["phase"] == "initial":
            delivered[eid] = event["bytes"]
        elif event["phase"] == "fetch" and eid and not event.get("duplicate_of"):
            delivered.setdefault(eid, event["bytes"])
    summary = receipt["retrieval"]
    assert set(delivered) == {item["id"] for item in read(trusted / "evidence.json")}, trial
    assert set(delivered) == set(summary["initial"]["evidence_ids"] + summary["fetched"]["evidence_ids"]), trial
    assert cited == set(summary["cited"]["evidence_ids"]), trial
    uncited = delivered.keys() - cited
    return len(uncited), sum(delivered[eid] for eid in uncited)


def estimate(tasks, values):
    eligible = Counter((row["project"], row["mode"]) for row in tasks.values())
    groups = tuple(tuple(values[t] for t, row in sorted(tasks.items())
                         if t in values and (row["project"], row["mode"]) == stratum)
                   for stratum in metrics.STRATA)
    coverage = {"/".join(s): [len(g), eligible[s]] for s, g in zip(metrics.STRATA, groups)}
    flat = [x for group in groups for x in group]
    lo, hi, adj_lo, adj_hi = metrics.bootstrap(groups)
    return {"paired_tasks": len(flat), "paired_by_stratum": coverage, "difference": fmean(flat),
            "ci95": [lo, hi], "ci98_33": [adj_lo, adj_hi]}


def analyze(regrades):
    with (OUT / "task_meta.csv").open() as f:
        tasks = {row["task"]: row for row in csv.DictReader(f)}
    with (OUT / "per_trial.csv").open() as f:
        rows = {(x["arm"], x["task"]): x for x in csv.DictReader(f) if x["arm"] in ARMS}
    assert len(tasks) == 104 and len(rows) == 208
    assert Counter((x["project"], x["mode"], x["clean"]) for x in tasks.values()) == {
        (*s, clean): n for s in metrics.STRATA for clean, n in (("0", 20), ("1", 6))}
    runs, trace, safety, recall = {}, {}, {}, {}
    pending_descriptions, pending_extra_trials = {}, {}
    for arm in ARMS:
        for path in sorted(ROOT.glob(f"*/trials/{arm}/*/run_record.json")):
            run = read(path)
            key = run["run_key"]
            task = key["task_id"]
            slot = arm, task
            row = rows[slot]
            assert slot not in runs and key["condition"] == arm and key["project"] == tasks[task]["project"], path
            assert run["accepted"] and key["replicate"] == 1, path
            assert (run["model"], run["effort"]) == ("openai/gpt-6-luna", "low"), path
            runs[slot] = run["run_id"]
            if row["wave"] == "1-24":
                assert row["source"] == f"regrade:{row['run_id']}.json", path
                if regrades:
                    linked = read(regrades / f"{row['run_id']}.json")
                    assert linked["run_id"] == row["run_id"] and linked["run_key"] == key, path
                    assert linked["diagnostics"]["regraded_from"] == run["run_id"], path
                    assert grade_inputs(linked) == grade_inputs(run), path
            else:
                assert run["run_id"] == row["run_id"], path
            assert str(run["reward"]) == row["reward"] and run["status"] == row["status"], path
            req, detected, extras, descriptions, gate = grade_inputs(run)
            assert (str(extras), str(descriptions), gate) == (
                row["pending_extras"], row["pending_description_reviews"], row["safety_gate"]), path
            grade = read(path.parent / "verifier/grade.json")
            assert gate == grade["safety"]["status"] and gate in {"pass", "fail"}, path
            assert grade["scores"][metrics.V3] == run["scores"][metrics.V3], path
            assert 0 <= detected <= req and bool(req) == (tasks[task]["clean"] == "0"), path
            trace[slot] = trace_metrics(path.parent, run)
            safety[slot] = int(gate == "fail")
            if req and not descriptions:
                recall[slot] = detected / req
            pending_descriptions[slot] = bool(descriptions)
            pending_extra_trials[slot] = bool(extras)
    assert set(runs) == set(rows)
    assert digest(HALF) == HALF_SHA
    cohort = {t: tasks[t] for project, ids in read(HALF)["tasks"].items() for t in ids
              if tasks[t]["project"] == project}
    assert Counter((x["project"], x["mode"], x["clean"]) for x in cohort.values()) == {
        (*s, clean): n for s in metrics.STRATA for clean, n in (("0", 10), ("1", 3))}

    def paired(values, task_set):
        return estimate(task_set, {t: values[ARMS[0], t] - values[ARMS[1], t] for t in task_set
                                   if all((arm, t) in values for arm in ARMS)})

    def by_arm(values, agg, task_set=cohort):
        return {arm: agg([v for (a, t), v in values.items() if a == arm and t in task_set]) for arm in ARMS}

    items, sizes = ({key: value[i] for key, value in trace.items()} for i in (0, 1))
    required = {t: row for t, row in cohort.items() if row["clean"] == "0"}
    return {
        "cohort": "heldout_half.json", "cohort_sha256": HALF_SHA,
        "seed": metrics.SEED, "resamples": metrics.RESAMPLES,
        "accepted_runs": by_arm(runs, len), "verified_complete_traces": by_arm(trace, len),
        "full_bank_verified_complete_traces_descriptive": by_arm(trace, len, tasks),
        "uncited_items_per_run": {**paired(items, cohort), "arm_means": by_arm(items, fmean)},
        "uncited_bytes_per_run": {**paired(sizes, cohort), "arm_means": by_arm(sizes, fmean)},
        "unsupported_or_out_of_scope_extras": {"status": "awaits sealed blind labels",
                                              "trials_with_pending_extras": by_arm(pending_extra_trials, sum)},
        "required_recall_evaluable_pairs_provisional": {
            **paired(recall, required),
            "trials_with_pending_description_review": by_arm(pending_descriptions, sum)},
        "safety_failure_rate": {**paired(safety, cohort), "failures": by_arm(safety, sum),
                                "attested": by_arm(safety, len),
                                "full_bank_failures_descriptive": by_arm(safety, sum, tasks)},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regrades", type=Path, default=ROOT / "c4-verifier-fix/regraded_records")
    args = parser.parse_args()
    print(json.dumps(analyze(args.regrades), indent=2))
