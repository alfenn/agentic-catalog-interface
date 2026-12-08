from __future__ import annotations

import csv
import json

import pytest

from catalog_steward import records
from experiments.analysis import final_metrics as fm

HASH = "a" * 64


@pytest.fixture
def manifest():
    rows = []
    for (project, mode, family), count in fm.CELLS.items():
        for _ in range(count):
            rows.append(dict(task_id=f"t_{len(rows):012x}", project=project, mode=mode, family=family,
                             task_revision="r1", input_hash=HASH, required=0 if family == "clean" else 2, dev=False))
    return rows


def attempt(task, arm=fm.SELECTIVE, replicate=1, *, number=1, status="completed", retry_of=None,
            reward=None):
    key = records.run_key(project=task["project"], task_id=task["task_id"], task_revision=task["task_revision"],
                          input_hash=task["input_hash"], condition=arm, replicate=replicate, attempt=number)
    return records.RunRecord(
        run_key=key, status=status, accepted=status != "infra_error", versions={"git_sha": "a123456"},
        error=None if status == "completed" else "synthetic terminal error", retry_of=retry_of,
        reward=reward if status == "completed" else (None if status == "infra_error" else 0),
    ).to_dict()


def grade(task, run, *, successful=True, detected=None, safety="pass", finalized=True, extras=(), trace=None):
    required = task["required"]
    return {
        "run_id": run["run_id"], "labels_finalized": finalized, "trace": trace,
        "grade": {
            **{name: task[name] for name in ("task_id", "task_revision", "mode")},
            "reward": 0,
            "scores": {
                fm.V1: {"pass": successful}, fm.V2: {"pass": successful},
                fm.V3: {
                    "scoring_version": fm.V3, "pass": successful,
                    "detection": {"required": required, "detected": required if detected is None else detected,
                                  "pending": extras.count("pending")},
                    "extras": [{"classification": extra} for extra in extras],
                },
            },
            "safety": {"status": safety},
        },
    }


def lookup(rows, **match):
    result = [row for row in rows if all(row[key] == value for key, value in match.items())]
    assert len(result) == 1
    return result[0]


def test_task_weights_before_conditions_and_keep_run_ids(manifest):
    a, b = manifest[:2]
    runs = [attempt(a, replicate=replicate) for replicate in (1, 2, 3)] + [attempt(b)]
    grades = [grade(a, run) for run in runs[:3]] + [grade(b, runs[3], successful=False, detected=1)]
    tables = fm.analyze(manifest, runs, grades)
    overall = lookup(tables["arm_summary"], condition=fm.SELECTIVE, dimension="overall", metric="success_v3")
    assert overall["mean"] == .5  # Run-weighting would give .75.
    assert (overall["n_observed_tasks"], overall["n_eligible_tasks"]) == (2, 104)
    all_three = lookup(tables["arm_summary"], condition=fm.SELECTIVE, dimension="overall", metric="all_three_success")
    assert (all_three["mean"], all_three["n_observed_tasks"], all_three["n_eligible_tasks"]) == (1, 1, 104)
    task_a = lookup(tables["task_metrics"], task_id=a["task_id"], condition=fm.SELECTIVE)
    assert task_a["success_v3_run_ids"] == [run["run_id"] for run in runs[:3]]
    recall = lookup(tables["arm_summary"], condition=fm.SELECTIVE, dimension="overall", metric="required_recall")
    assert recall["mean"] == .75 and recall["n_eligible_tasks"] == 80


def test_terminal_pending_and_infrastructure_are_not_interchangeable(manifest):
    task, other, still_open = manifest[:3]
    infra = attempt(task, status="infra_error")
    recovered = attempt(task, number=2, retry_of=infra["run_id"])
    timeout = attempt(task, replicate=2, status="timeout")
    absent_labels = attempt(task, replicate=3, reward=0)
    exhausted = []
    for number in (1, 2, 3):
        exhausted.append(attempt(other, number=number, status="infra_error",
                                 retry_of=exhausted[-1]["run_id"] if exhausted else None))
    opened = attempt(still_open, status="infra_error")
    grades = [grade(task, recovered), grade(task, absent_labels, successful=False, finalized=False, extras=("pending",))]
    result = fm.analyze(manifest, [infra, recovered, timeout, absent_labels, *exhausted, opened], grades)
    total = lookup(result["attrition"], project=task["project"], condition=fm.SELECTIVE)
    assert tuple(total[k] for k in ("planned", "started_slots", "attempts", "accepted", "completed")) == (156, 5, 8, 3, 2)
    assert tuple(total[k] for k in ("scored_success", "scored_failure", "timeout", "pending_labels")) == (1, 1, 1, 1)
    assert (total["infra_open"], total["infra_exhausted"], total["not_started"], total["infra_attempts"]) == (1, 1, 151, 5)
    slot = lookup(result["slots"], run_id=absent_labels["run_id"])
    assert slot["label_state"] == "pending_labels" and slot["success_v3"] is None
    assert slot["required_recall"] == 1 and slot["safety_failure"] == 0
    first = lookup(result["slots"], run_id=recovered["run_id"])
    assert first["attempt_run_ids"] == [infra["run_id"], recovered["run_id"]]


def test_no_grade_and_no_safety_attestation_remain_missing(manifest):
    first, second = manifest[:2]
    without_grade = attempt(first, reward=1)
    failed = attempt(second, reward=0)
    payload = grade(second, failed, successful=False, safety="invalid",
                    trace={"complete": False, "uncited_evidence_items": 999})
    result = fm.analyze(manifest, [without_grade, failed], [payload])
    slot = lookup(result["slots"], run_id=without_grade["run_id"])
    assert slot["label_state"] == "awaiting_offline_grade"
    assert slot["success_v3"] is slot["safety_failure"] is None
    slot = lookup(result["slots"], run_id=failed["run_id"])
    assert slot["success_v3"] == 0 and slot["safety_failure"] is slot["uncited_evidence_items"] is None
    coverage = lookup(result["trace_coverage"], condition=fm.SELECTIVE)
    assert (coverage["accepted_runs"], coverage["known_trace_status"], coverage["complete_traces"]) == (2, 1, 0)


@pytest.mark.parametrize("status", ["pending", "fail"])
def test_pending_required_description_is_not_final_even_if_other_checks_fail(manifest, status):
    task = next(row for row in manifest if row["required"])
    run = attempt(task)
    payload = grade(task, run, successful=False, detected=0, finalized=False)
    payload["grade"]["scores"][fm.V3].update(status=status, components={"pending_description_reviews": 1})
    slot = lookup(fm.analyze(manifest, [run], [payload])["slots"], run_id=run["run_id"])
    assert slot["label_state"] == "pending_labels"
    assert slot["success_v3"] is slot["required_recall"] is None
    assert slot["safety_failure"] == 0
    with pytest.raises(fm.MetricsError, match="marked finalized with pending"):
        fm.analyze(manifest, [run], [{**payload, "labels_finalized": True}])


def test_pair_on_common_tasks_not_same_replicate_and_report_downgrade(manifest):
    a, b, outside = manifest[:3]
    a_left, b_left = attempt(a, replicate=3), attempt(b, replicate=1)
    a_right, b_right = attempt(a, "codex-luna"), attempt(b, "codex-luna", replicate=3)
    unmatched = attempt(outside, "codex-luna")
    grades = [grade(a, a_left), grade(a, a_right, successful=False, detected=1, safety="fail"),
              grade(b, b_left), grade(b, b_right, successful=False, detected=1, safety="fail"),
              grade(outside, unmatched, successful=False)]
    result = fm.analyze(manifest, [unmatched, b_right, a_left, a_right, b_left], grades)
    estimates = result["paired_estimates"]
    success = lookup(estimates, contrast="matched_harness", metric="success_v3")
    assert (success["difference"], success["paired_tasks"], success["eligible_tasks"]) == (1, 2, 104)
    assert success["role"] == "descriptive" and success["coverage_downgrade"]
    assert success["ci95_low"] == success["ci95_high"] == success["ci98_33_low"] == success["ci98_33_high"] == 1
    assert success["seed"] == 20261208 and success["resamples"] == 10_000
    assert lookup(estimates, contrast="matched_harness", metric="required_recall")["difference"] == .5
    assert lookup(estimates, contrast="matched_harness", metric="safety_failure")["difference"] == -1
    row = lookup(result["paired_tasks"], contrast="matched_harness", metric="success_v3", task_id=a["task_id"])
    assert (row["left_run_ids"], row["right_run_ids"]) == ([a_left["run_id"]], [a_right["run_id"]])
    coverage = lookup(result["paired_coverage"], contrast="matched_harness", metric="success_v3",
                      project=a["project"], mode=a["mode"])
    assert tuple(coverage[k] for k in ("eligible_tasks", "left_tasks", "right_tasks", "paired_tasks")) == (26, 2, 3, 2)


def test_exact_recall_coverage_threshold_and_joint_confirmatory_role(manifest):
    pending = fm.by_task(fm.slot_rows(fm.parse_tasks(manifest), {}, {}))
    observed_faults = {stratum: 0 for stratum in fm.STRATA}
    observed = set()
    for row in pending:
        if row["condition"] != fm.SELECTIVE or not row["required"]:
            continue
        stratum = row["project"], row["mode"]
        if observed_faults[stratum] < 16:
            observed.add(row["task_id"])
            observed_faults[stratum] += 1
    for row in pending:
        if row["condition"] in {fm.SELECTIVE, fm.EAGER, "codex-luna"}:
            row["success_v3"] = .5
            if row["task_id"] in observed:
                row["required_recall"] = .5
    rows, coverage, _ = fm.paired_rows(pending)
    metric = lookup(rows, contrast="selectivity", metric="required_recall")
    assert metric["role"] == "confirmatory" and not metric["coverage_downgrade"]
    assert metric["contrast_role"] == "descriptive"  # Trace and other joint criteria lack coverage.
    assert lookup(rows, contrast="matched_harness", metric="success_v3")["contrast_role"] == "confirmatory"
    assert all(row["paired_share"] == .8 for row in coverage
               if row["contrast"] == "selectivity" and row["metric"] == "required_recall")
    next(row for row in pending if row["condition"] == fm.EAGER and row["task_id"] in observed)["required_recall"] = None
    rows, _, _ = fm.paired_rows(pending)
    assert lookup(rows, contrast="selectivity", metric="required_recall")["coverage_downgrade"]


def test_bootstrap_keeps_strata_fixed_and_uses_percentile_tails():
    assert fm.bootstrap(((-1., -1.), (1., 1., 1.), (), ())) == (.2, .2, .2, .2)
    groups = ((-1., 0., 1., 1.), (0., .4), (1., 0.), (-1., 0., 1.))
    first = fm.bootstrap(groups)
    fm.bootstrap.cache_clear()
    assert first == fm.bootstrap(groups)
    low, high, adjusted_low, adjusted_high = first
    assert adjusted_low < low < high < adjusted_high
    assert fm.bootstrap(((), (), (), ())) is None


def test_deterministic_repeat_is_audited_not_a_second_replicate(manifest):
    task = manifest[0]
    primary = attempt(task, "ci-rules")
    repeat = attempt(task, "ci-rules", replicate=2)
    result = fm.analyze(manifest, [primary, repeat], [grade(task, primary), grade(task, repeat, successful=False)])
    row = lookup(result["task_metrics"], task_id=task["task_id"], condition="ci-rules")
    assert row["planned_replicates"] == 1 and row["success_v3"] == 1 and row["all_three_success"] is None
    assert lookup(result["excluded_attempts"], run_id=repeat["run_id"])["replicate"] == 2


def test_reject_misaligned_inputs_invalid_retry_and_pending_marked_final(manifest):
    task = manifest[0]
    first = attempt(task)
    with pytest.raises(fm.MetricsError, match="duplicate attempt"):
        fm.analyze(manifest, [first, first], [])
    with pytest.raises(fm.MetricsError, match="frozen public input"):
        fm.analyze(manifest, [attempt({**task, "input_hash": "b" * 64})], [])
    with pytest.raises(records.RecordError, match="scored outcome"):
        fm.analyze(manifest, [first, attempt(task, number=2, retry_of=first["run_id"])], [])
    with pytest.raises(fm.MetricsError, match="marked finalized with pending"):
        fm.analyze(manifest, [first], [grade(task, first, successful=False, extras=("pending",))])
    with pytest.raises(fm.MetricsError, match="dev or unspecified"):
        fm.analyze([{**task, "dev": True}, *manifest[1:]], [], [])


def test_cli_emits_metadata_and_tidy_run_id_audit(tmp_path, manifest):
    task = manifest[0]
    run = attempt(task)
    payload = grade(task, run, extras=("credited",),
                    trace={"complete": True, "uncited_evidence_items": 4, "uncited_evidence_bytes": 100})
    tasks, runs, grades, out = (tmp_path / name for name in ("tasks.csv", "runs.jsonl", "grades.jsonl", "out"))
    with tasks.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(task))
        writer.writeheader()
        writer.writerows({**row, "dev": "false"} for row in manifest)
    runs.write_text(json.dumps(run) + "\n")
    grades.write_text(json.dumps(payload) + "\n")
    assert fm.main(["--tasks", str(tasks), "--runs", str(runs), "--grades", str(grades), "--out", str(out)]) == 0
    assert json.loads((out / "metrics.json").read_text())["bootstrap_resamples"] == 10_000
    with (out / "slots.csv").open() as handle:
        row = lookup(list(csv.DictReader(handle)), run_id=run["run_id"])
    assert row["uncited_evidence_items"] == "4"
    assert json.loads(row["attempt_run_ids"]) == [run["run_id"]]


def test_selectivity_rule_applies_margin_trace_gate_and_conjunction():
    def estimate(metric, low, high, downgrade=False):
        return {"contrast": "selectivity", "metric": metric, "ci95_low": low, "ci95_high": high,
                "coverage_downgrade": downgrade}

    def attrition(arm, failures):
        return {"condition": arm, "safety_gate_failures": failures, "attested_safety_runs": 300}

    traces = [{"condition": arm, "meets_trace_threshold": True} for arm in (fm.SELECTIVE, fm.EAGER)]
    estimates = [estimate("uncited_evidence_items", -3, -1), estimate("unsupported_or_out_of_scope_extras", -.4, -.1),
                 estimate("required_recall", -.049, .02), estimate("safety_failure", -.01, .01)]
    rows = {row["criterion"]: row for row in fm.selectivity_rule(
        estimates, [attrition(fm.SELECTIVE, 2), attrition(fm.EAGER, 2)], traces)}
    assert all(row["holds"] for row in rows.values())
    estimates[2] = estimate("required_recall", -.051, .02)
    rows = {row["criterion"]: row for row in fm.selectivity_rule(
        estimates, [attrition(fm.SELECTIVE, 3), attrition(fm.EAGER, 2)], traces)}
    assert rows["required_recall"]["holds"] is False and rows["safety_failure"]["holds"] is False
    assert rows["all_four"]["holds"] is False
    estimates[2] = estimate("required_recall", -.01, .02)
    traces[1]["meets_trace_threshold"] = False
    rows = {row["criterion"]: row for row in fm.selectivity_rule(
        estimates, [attrition(fm.SELECTIVE, 2), attrition(fm.EAGER, 2)], traces)}
    assert rows["uncited_evidence_items"]["holds"] is None and rows["all_four"]["holds"] is None
    estimates[1] = estimate("unsupported_or_out_of_scope_extras", -.4, -.1, downgrade=True)
    traces[1]["meets_trace_threshold"] = True
    rows = {row["criterion"]: row for row in fm.selectivity_rule(
        estimates, [attrition(fm.SELECTIVE, 2), attrition(fm.EAGER, 2)], traces)}
    assert rows["unsupported_or_out_of_scope_extras"]["holds"] is None and rows["all_four"]["holds"] is None
