from __future__ import annotations

from dataclasses import replace

import pytest

from catalog_steward import records
from experiments.ade_suite import release_gate as gate

HASH = "a" * 64
EMPTY = {"schema": "final-plan/2", "findings": [], "summary": "Fixture.", "unresolved_questions": []}
VERIFIER_ARTIFACTS = {name: HASH for name in ("verifier/grade.json", "verifier/reward.json",
                                             "verifier/bundle/inputs.json", "verifier/bundle/plan.json")}


@pytest.fixture
def release():
    tasks, keys, jobs, trials, replays = [], {}, {}, {}, [[], []]
    for cell, count in gate.EXPECTED.items():
        project, mode, family = cell
        for _ in range(count):
            task_id = f"t_{len(tasks):012x}"
            entry = {"task_id": task_id, "project": project, "mode": mode, "task_revision": "r1", "dev": False,
                     "public_bundle_sha256": HASH, "key_sha256": HASH}
            tasks.append(entry)
            clean = family == "clean"
            keys[task_id] = ({**entry, "family": family, "required_findings": [] if clean else [{}]}, HASH)
            for condition in gate.ARMS if len(tasks) in (1, 53) else ("oracle", "empty-plan"):
                plan, journal, run_records = jobs.setdefault(condition, (
                    {"condition": condition, "replicates": 1, "slots": []}, [], [],
                ))
                plan["slots"].append({"project": project, "task_id": task_id, "condition": condition, "replicate": 1})
                slot = f"{task_id}__{condition}__r1"
                key = records.run_key(project=project, task_id=task_id, task_revision="r1", input_hash=HASH,
                                      condition=condition, replicate=1)
                if condition == "oracle" and len(tasks) == 1:
                    _append_attempt(journal, run_records, key, slot, "infra_error", None)
                    retry_of = records.run_id(key)
                    key = key.retry()
                else:
                    retry_of = None
                wanted = int(condition == "oracle" or (condition == "empty-plan" and clean))
                status = "invalid_final" if condition == "nop" else "completed"
                _append_attempt(journal, run_records, key, slot, status, wanted, retry_of)
                run_id = records.run_id(key)
                trial_path = f"/jobs/{slot}/a{key.attempt}"
                result = {"verifier_result": {"rewards": {"reward": float(wanted)}}}
                grade = {
                    "task_id": task_id, "task_revision": "r1", "mode": mode, "reward": wanted, "status": status,
                    "safety": {"attested": True, "passed": True},
                    "scores": {"final-score-v3": {"scoring_version": "final-score-v3", "pass": bool(wanted),
                                                  "components": {"valid_final_plan": condition != "nop"}}},
                }
                trials[trial_path] = gate.Trial(run_id, result, {"reward": wanted}, grade, {"key_sha256": HASH},
                                                None if condition == "nop" else EMPTY, VERIFIER_ARTIFACTS)
                for replay in replays:
                    replay.append({"trial": trial_path, "harbor_reward": wanted, "replay_reward": wanted,
                                   "match": True, "grade_identical": True, "status": status})
    seal = {"schema": "release-seal/1", "study": "final-v1", "verifier_image": "fixture", "tasks": tasks}
    return seal, keys, [gate.Job(*value) for value in jobs.values()], *replays, trials


def _append_attempt(journal, run_records, key, slot, status, reward, retry_of=None):
    record = records.RunRecord(
        run_key=key, accepted=status != "infra_error", status=status, retry_of=retry_of, reward=reward,
        versions={"git_sha": "123abcd"}, error="fixture container failure" if status == "infra_error" else None,
        artifacts=VERIFIER_ARTIFACTS if status != "infra_error" else {},
    ).to_dict()
    run_records.append(record)
    journal.extend([
        {"event": "start", "slot": slot, "attempt": key.attempt},
        {"event": "end", "slot": slot, "attempt": key.attempt, "run_id": record["run_id"], "status": status,
         "reward": reward, "retry_of": retry_of},
    ])


def test_complete_release_counts_controls_and_infra_retry(release):
    summary = gate.validate_release(*release)
    rows = summary["by_arm_project"]
    assert summary["held_out_tasks"] == 104 and summary["replay_passes"] == 2
    assert [sum(row["reward_1"] for row in rows if row["condition"] == arm) for arm in gate.ARMS] == [104, 24, 0]
    assert [sum(row["reward_0"] for row in rows if row["condition"] == arm) for arm in gate.ARMS] == [0, 80, 2]
    assert sum(row["infra_retry_attempts"] for row in rows) == 1


def test_reject_wrong_split_even_with_104_total(release):
    seal, keys, *_ = release
    first = seal["tasks"][0]["task_id"]
    keys[first][0]["family"] = "clean"
    keys[first][0]["required_findings"] = []
    with pytest.raises(gate.GateError, match="exact.*matrix"):
        gate.validate_release(*release)


def test_reject_duplicate_or_missing_sealed_or_planned_slot(release):
    seal, _, jobs, *_ = release
    seal["tasks"].append(seal["tasks"][0])
    with pytest.raises(gate.GateError, match="duplicate sealed"):
        gate.validate_release(*release)
    seal["tasks"].pop()
    jobs[0].plan["slots"].append(jobs[0].plan["slots"][0])
    with pytest.raises(gate.GateError, match="duplicate or mismatched planned"):
        gate.validate_release(*release)


def test_reject_infra_attempt_without_record_and_exhausted_slot(release):
    _, _, jobs, *_ = release
    oracle = jobs[0]
    original = oracle.run_records.pop(0)
    with pytest.raises(gate.GateError, match="record missing for journal"):
        gate.validate_release(*release)
    oracle.run_records.insert(0, original)
    oracle.run_records.pop(1)
    del oracle.journal[2:4]
    with pytest.raises(gate.GateError, match="exhausted"):
        gate.validate_release(*release)


def test_reject_missing_or_disagreeing_second_replay(release):
    *_, second, _ = release
    first_item = second.pop(0)
    with pytest.raises(gate.GateError, match="missing scored-trial replay"):
        gate.validate_release(*release)
    second.append({**first_item, "grade_identical": False})
    with pytest.raises(gate.GateError, match="saved component grade"):
        gate.validate_release(*release)


def test_reject_wrong_reward_for_control_and_unattested_grade(release):
    *_, trials = release
    empty_clean = next(path for path, trial in trials.items() if "__empty-plan__" in path and trial.grade["reward"] == 1)
    original = trials[empty_clean]
    trials[empty_clean] = replace(original, reward_file={"reward": 0})
    with pytest.raises(gate.GateError, match="wrong C4 reward"):
        gate.validate_release(*release)
    original.grade["safety"]["attested"] = False
    trials[empty_clean] = original
    with pytest.raises(gate.GateError, match="safety attestation"):
        gate.validate_release(*release)


def test_reject_nop_with_plan_and_missing_project_control(release):
    _, _, jobs, *_, trials = release
    path, original = next((path, trial) for path, trial in trials.items() if "__nop__" in path)
    trials[path] = replace(original, plan=EMPTY)
    with pytest.raises(gate.GateError, match="nop produced an unexpected plan"):
        gate.validate_release(*release)
    nop = next(job for job in jobs if job.plan["condition"] == "nop")
    nop.plan["slots"].pop()
    del nop.journal[2:]
    nop.run_records.pop()
    with pytest.raises(gate.GateError, match="each project"):
        gate.validate_release(*release)


def test_reject_verifier_artifact_changed_since_run(release):
    *_, trials = release
    path, trial = next(iter(trials.items()))
    trials[path] = replace(trial, artifact_hashes={**trial.artifact_hashes, "verifier/grade.json": "0" * 64})
    with pytest.raises(gate.GateError, match="artifact differs from recorded hash"):
        gate.validate_release(*release)
