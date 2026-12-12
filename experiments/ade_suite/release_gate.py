"""Check C4 accounting against the B1 seal, B5 attempt journal and two Harbor replay receipts."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from catalog_steward import records

ARMS = ("oracle", "empty-plan", "nop")
FAMILIES = ("missing_required_metadata", "sql_metadata_drift", "grain_or_join_drift",
            "unsupported_reliability_claim", "lifecycle_drift", "clean")
EXPECTED = Counter({(project, mode, family): 6 if family == "clean" else 4
                    for project in records.PROJECTS for mode in records.MODES for family in FAMILIES})


class GateError(ValueError):
    """The recorded evidence is incomplete or inconsistent."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise GateError(message)


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@dataclass(frozen=True)
class Job:
    plan: dict[str, Any]
    journal: list[dict[str, Any]]
    run_records: list[dict[str, Any]]


@dataclass(frozen=True)
class Trial:
    run_id: str
    result: dict[str, Any]
    reward_file: dict[str, Any]
    grade: dict[str, Any]
    bundle_inputs: dict[str, Any]
    plan: dict[str, Any] | None
    artifact_hashes: dict[str, str]


def _tasks(seal, keys):
    require(seal["schema"] == "release-seal/1" and seal["study"] == records.STUDY and bool(seal["verifier_image"]),
            "need the packaged release seal with a separate verifier image")
    entries = {}
    cells = Counter()
    seen = set()
    for entry in seal["tasks"]:
        task_id = entry["task_id"]
        require(task_id not in seen, f"duplicate sealed task: {task_id}")
        seen.add(task_id)
        require(type(entry["dev"]) is bool, f"{task_id}: missing dev flag")
        if entry["dev"]:
            continue
        key, digest = keys[task_id]
        require(digest == entry["key_sha256"], f"{task_id}: task key does not match seal")
        require(key["dev"] is False and all(key[k] == entry[k] for k in ("project", "task_id", "mode", "task_revision")),
                f"{task_id}: task key identity differs from seal")
        require((key["family"] == "clean") == (key["required_findings"] == []),
                f"{task_id}: control family and frozen required findings disagree")
        cells[entry["project"], entry["mode"], key["family"]] += 1
        entries[task_id] = {**entry, "clean": key["family"] == "clean"}
    require(cells == EXPECTED, "sealed evaluation tasks do not have the exact project × mode × family matrix")
    return entries


def _logged_attempts(jobs, tasks):
    accepted = {}
    record_ids = set()
    infra = Counter()
    for job in jobs:
        condition = job.plan["condition"]
        require(condition in ARMS and job.plan["replicates"] == 1, f"wrong acceptance job: {condition}")
        planned = {}
        for entry in job.plan["slots"]:
            task = tasks[entry["task_id"]]
            slot = f"{entry['task_id']}__{condition}__r1"
            require(slot not in planned and entry["condition"] == condition and entry["replicate"] == 1
                    and entry["project"] == task["project"], f"duplicate or mismatched planned slot: {slot}")
            planned[slot] = task
        require(bool(planned), f"{condition}: empty job plan")
        by_slot = defaultdict(list)
        by_id = {}
        for payload in job.run_records:
            record = records.RunRecord.from_dict(payload)
            key = record.run_key
            slot = f"{key.task_id}__{key.condition}__r{key.replicate}"
            require(slot in planned and record.run_id not in record_ids, f"unexpected or duplicate run record: {slot}")
            task = planned[slot]
            require(key.input_hash == task["public_bundle_sha256"] and key.task_revision == task["task_revision"]
                    and key.project == task["project"], f"run key differs from seal: {slot}")
            require(record.status != "infra_error" or bool(record.error), f"missing infrastructure error reason: {slot}")
            require(not payload.get("diagnostics", {}).get("schema_errors"), f"schema error in run record: {slot}")
            record_ids.add(record.run_id)
            by_id[record.run_id] = record
            by_slot[slot].append(record)
        starts, ends = Counter(), Counter()
        for row in job.journal:
            slot, attempt = row["slot"], row["attempt"]
            require(slot in planned and row["event"] in {"start", "end"}, f"unexpected journal row: {slot}")
            if row["event"] == "start":
                starts[slot, attempt] += 1
                continue
            record = by_id.get(row.get("run_id"))
            require(record is not None, f"record missing for journal attempt: {slot} attempt {attempt}")
            key = record.run_key
            require(slot == f"{key.task_id}__{key.condition}__r{key.replicate}" and attempt == key.attempt
                    and row["status"] == record.status and row["reward"] == record.reward
                    and row.get("retry_of") == record.retry_of, f"journal differs from run record: {slot}")
            ends[slot, attempt] += 1
        expected = Counter((slot, record.run_key.attempt) for slot, batch in by_slot.items() for record in batch)
        require(starts == ends == expected and all(count == 1 for count in expected.values()),
                f"{condition}: incomplete/duplicate attempt journal or missing run record")
        for slot, task in planned.items():
            trial_key = (condition, task["task_id"])
            require(trial_key not in accepted, f"duplicate planned slot across jobs: {slot}")
            require(bool(by_slot[slot]), f"missing attempts: {slot}")
            final = records.check_slot_attempts(by_slot[slot])
            require(final is not None, f"infrastructure attempts exhausted / slot unscored: {slot}")
            accepted[trial_key] = final
            infra[condition, task["project"]] += len(by_slot[slot]) - 1
    required = {(condition, task_id) for condition in ("oracle", "empty-plan") for task_id in tasks}
    require(required <= accepted.keys(), f"missing {len(required - accepted.keys())} oracle/empty-plan slots")
    require({tasks[task_id]["project"] for arm, task_id in accepted if arm == "nop"} == set(records.PROJECTS),
            "need a scored stock nop control on each project")
    return accepted, infra


def _replay_index(rows, trials, accepted_ids):
    indexed = {}
    for row in rows:
        trial = trials[row["trial"]]
        require(trial.run_id in accepted_ids and trial.run_id not in indexed, "unexpected or duplicate replay receipt")
        require(row.get("match") is True and row.get("grade_identical") is True and not row.get("error"),
                f"{trial.run_id}: replay does not match Harbor and the saved component grade")
        indexed[trial.run_id] = (row, trial)
    require(indexed.keys() == accepted_ids, "missing scored-trial replay receipts")
    return indexed


def _check_trial(record, task, first, second):
    row1, trial = first
    row2, _ = second
    arm, run_id = record.run_key.condition, record.run_id
    expected = int(arm == "oracle" or (arm == "empty-plan" and task["clean"]))
    wanted_status = "invalid_final" if arm == "nop" else "completed"
    require(row1["trial"] == row2["trial"], f"{run_id}: replay passes refer to different Harbor trials")
    relevant = {"verifier/grade.json", "verifier/reward.json", "verifier/bundle/inputs.json"}
    if trial.plan is not None:
        relevant.add("verifier/bundle/plan.json")
    require(all(name in trial.artifact_hashes and trial.artifact_hashes[name] == record.artifacts.get(name)
                for name in relevant), f"{run_id}: verifier artifact differs from recorded hash")
    harbor_reward = trial.result["verifier_result"]["rewards"]["reward"]
    require(type(harbor_reward) in {int, float} and set(trial.reward_file) == {"reward"}
            and type(trial.reward_file["reward"]) is int, f"{run_id}: invalid Harbor/reward.json format")
    require(record.status == trial.grade["status"] == row1["status"] == row2["status"] == wanted_status,
            f"{run_id}: expected {wanted_status} for {arm}")
    require(all(value == expected for value in (record.reward, harbor_reward, trial.reward_file["reward"],
                trial.grade["reward"], row1["harbor_reward"], row1["replay_reward"],
                row2["harbor_reward"], row2["replay_reward"])), f"{run_id}: wrong C4 reward: expected {expected} for {arm}")
    require(not trial.result.get("exception_info") and trial.bundle_inputs["key_sha256"] == task["key_sha256"],
            f"{run_id}: trial exception or wrong sealed key")
    grade = trial.grade
    require(grade["task_id"] == task["task_id"] and grade["task_revision"] == task["task_revision"]
            and grade["mode"] == task["mode"], f"{run_id}: wrong task identity in verifier grade")
    require(grade["safety"]["attested"] is True and grade["safety"]["passed"] is True,
            f"{run_id}: invalid or failing safety attestation")
    scores = grade["scores"]["final-score-v3"]
    require(scores["scoring_version"] == "final-score-v3"
            and scores["components"]["valid_final_plan"] is (arm != "nop")
            and scores["pass"] is bool(expected), f"{run_id}: wrong v3 outcome or plan validity")
    if arm == "nop":
        require(trial.plan is None, f"{run_id}: stock nop produced an unexpected plan")
    else:
        records.validate("final_plan", trial.plan)
        if arm == "empty-plan":
            require(trial.plan["findings"] == [], f"{run_id}: empty-plan control has findings")
    return expected


def validate_release(seal, keys, jobs, replay_first, replay_second, trials):
    """Validate C4 from receipt contents, without running Harbor or accessing the filesystem."""
    tasks = _tasks(seal, keys)
    attempts, infra = _logged_attempts(jobs, tasks)
    accepted_ids = {record.run_id for record in attempts.values()}
    first = _replay_index(replay_first, trials, accepted_ids)
    second = _replay_index(replay_second, trials, accepted_ids)
    totals = {(arm, project): {"trials": 0, "reward_1": 0, "reward_0": 0, "infra_retry_attempts": infra[arm, project]}
              for arm in ARMS for project in records.PROJECTS}
    for (arm, task_id), record in attempts.items():
        task = tasks[task_id]
        reward = _check_trial(record, task, first[record.run_id], second[record.run_id])
        counts = totals[arm, task["project"]]
        counts["trials"] += 1
        counts[f"reward_{reward}"] += 1
    return {"schema": "c4-accounting/1", "held_out_tasks": len(tasks), "replay_passes": 2,
            "by_arm_project": [{"condition": arm, "project": project, **counts}
                               for (arm, project), counts in totals.items()]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", type=Path, required=True)
    parser.add_argument("--dataset-root", type=Path, required=True, help="parent of the two evaluation Harbor datasets")
    parser.add_argument("--job", type=Path, required=True, action="append", help="B5 launcher --out, repeatable")
    parser.add_argument("--replay-first", type=Path, required=True)
    parser.add_argument("--replay-second", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        require(args.replay_first.resolve() != args.replay_second.resolve(), "provide two replay receipt files")
        seal = read_json(args.seal)
        keys = {}
        for entry in seal["tasks"]:
            if not entry["dev"]:
                key_path = args.dataset_root / entry["project"] / entry["task_id"] / "tests/key.json"
                keys[entry["task_id"]] = (read_json(key_path), records.file_sha256(key_path))
        jobs = [Job(read_json(path / "plan.json"), read_jsonl(path / "attempts.jsonl"),
                    [read_json(file) for file in sorted((path / "records").glob("*.json"))]) for path in args.job]
        first, second = read_jsonl(args.replay_first), read_jsonl(args.replay_second)
        trials = {}
        for name in {row["trial"] for row in first + second}:
            path = Path(name)
            verifier = path / "verifier"
            local_record = records.RunRecord.from_dict(read_json(path / "run_record.json"))
            plan = verifier / "bundle/plan.json"
            files = [verifier / "reward.json", verifier / "grade.json", verifier / "bundle/inputs.json"]
            if plan.is_file():
                files.append(plan)
            trials[name] = Trial(local_record.run_id, read_json(path / "result.json"), read_json(verifier / "reward.json"),
                                 read_json(verifier / "grade.json"), read_json(verifier / "bundle/inputs.json"),
                                 read_json(plan) if plan.is_file() else None,
                                 {file.relative_to(path).as_posix(): records.file_sha256(file) for file in files})
        print(json.dumps(validate_release(seal, keys, jobs, first, second, trials), indent=2))
        return 0
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(1, f"C4 accounting invalid: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
