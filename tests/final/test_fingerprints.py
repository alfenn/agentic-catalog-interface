"""Result fingerprints: reuse, regrade, rerun, and the launcher/CLI that enforce them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from catalog_steward import fingerprints, records
from catalog_steward.harbor import launch

CONDITION = "steward-selective-luna"
DIGEST = "a" * 64


def make_task(root: Path, task_id="t_000000000001", project="airbnb") -> Path:
    task = root / task_id
    (task / "environment/workspace").mkdir(parents=True)
    (task / "tests").mkdir()
    (task / "task.toml").write_text("[agent]\ntimeout_sec = 5\n[verifier]\ntimeout_sec = 9\n")
    (task / "instruction.md").write_text("fix it")
    (task / "environment/workspace/task.json").write_text(json.dumps({"project": project, "task_id": task_id}))
    (task / "tests/key.json").write_text("{}")
    (task / "tests/test.sh").write_text("#!/bin/sh\n")
    (task / "tests/Dockerfile").write_text(f"FROM registry/verifier@sha256:{DIGEST}\n")
    return task


def current(task: Path, condition=CONDITION) -> dict[str, str]:
    return fingerprints.compute(task, condition)


def record(task: Path, fps: dict | None, *, condition=CONDITION, run_id="r1", accepted=True) -> dict:
    return {"schema": "run-record/1", "accepted": accepted, "run_id": run_id, "status": "completed", "reward": 1,
            "run_key": {"condition": condition, "replicate": 1, "project": "airbnb", "task_id": task.name},
            "versions": {"git_sha": "abc1234", **(fps or {})}}


def write(out: Path, *recs: dict) -> Path:
    (out / "records").mkdir(parents=True, exist_ok=True)
    for rec in recs:
        (out / "records" / f"{rec['run_id']}.json").write_text(json.dumps(rec))
    return out


def test_fingerprints_are_stable_and_scoped(tmp_path):
    task = make_task(tmp_path / "ds")
    base = current(task)
    assert base == current(task) and set(base) == set(fingerprints.FIELDS)
    (task / "tests/key.json").write_text('{"x": 1}')
    changed = current(task)
    assert changed["grade_fp"] != base["grade_fp"]
    assert changed["task_fp"] == base["task_fp"] and changed["agent_fp"] == base["agent_fp"]
    (task / "instruction.md").write_text("fix it differently")
    assert current(task)["task_fp"] != changed["task_fp"]
    assert current(task, "codex-luna")["agent_fp"] != base["agent_fp"]


def test_verifier_timeout_is_a_grade_input_not_a_task_input(tmp_path):
    task = make_task(tmp_path / "ds")
    base = current(task)
    (task / "task.toml").write_text("[agent]\ntimeout_sec = 5\n[verifier]\ntimeout_sec = 10\n")
    after = current(task)
    assert after["task_fp"] == base["task_fp"] and after["grade_fp"] != base["grade_fp"]


def test_decide_reuse_regrade_rerun(tmp_path):
    now = current(make_task(tmp_path / "ds"))
    assert fingerprints.decide(now, now) == ("reuse", [])
    assert fingerprints.decide({**now, "grade_fp": "0" * 64}, now)[0] == "regrade"
    assert fingerprints.decide({**now, "task_fp": "0" * 64}, now)[0] == "rerun"
    assert fingerprints.decide({**now, "agent_fp": "0" * 64}, now)[0] == "rerun"
    assert fingerprints.decide({**now, "task_fp": "0" * 64, "grade_fp": "1" * 64}, now)[0] == "rerun"
    assert fingerprints.decide(None, now)[0] == "rerun"


def test_harness_fp_is_recorded_but_never_decides(tmp_path):
    now = current(make_task(tmp_path / "ds"))
    assert fingerprints.decide({**now, "harness_fp": "9" * 64}, now) == ("reuse", [])


def test_old_records_without_fingerprints_still_read(tmp_path):
    task = make_task(tmp_path / "ds")
    assert fingerprints.of_record(record(task, None)) is None
    bad = {"versions": {"git_sha": "abc1234", "task_fp": "nothex", "grade_fp": DIGEST, "agent_fp": DIGEST}}
    assert fingerprints.of_record(bad) is None
    assert fingerprints.of_record(record(task, current(task))) == current(task)
    schema = json.loads((records.REPO_ROOT / "design/final/run_record.schema.json").read_text())
    assert schema["properties"]["versions"]["additionalProperties"] == {"type": ["string", "null"]}


def run_check(tmp_path, capsys, *recs):
    out = write(tmp_path / "out", *recs)
    code = fingerprints.main(["check", "--results", str(out), "--dataset", str(tmp_path / "ds")])
    return code, capsys.readouterr()


def test_cli_exits_zero_when_everything_is_reusable(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    code, io = run_check(tmp_path, capsys, record(task, current(task)))
    assert code == 0 and "reuse=1 regrade=0 rerun=0" in io.out


@pytest.mark.parametrize("edit,expect", [
    (lambda t: (t / "tests/key.json").write_text('{"k": 2}'), "regrade"),
    (lambda t: (t / "instruction.md").write_text("changed"), "rerun"),
])
def test_cli_exits_nonzero_for_stale_results(tmp_path, capsys, edit, expect):
    task = make_task(tmp_path / "ds")
    rec = record(task, current(task))
    edit(task)
    code, io = run_check(tmp_path, capsys, rec)
    assert code == 1 and io.out.startswith(expect)


def test_cli_flags_unfingerprinted_records_and_missing_tasks(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    gone = record(task, current(task), run_id="r2")
    gone["run_key"]["task_id"] = "t_999999999999"
    code, io = run_check(tmp_path, capsys, record(task, None), gone)
    assert code == 1 and io.out.count("rerun ") == 2 and "no fingerprints recorded" in io.out


def test_cli_exits_two_when_arms_mix_agent_fingerprints(tmp_path, capsys):
    first, second = make_task(tmp_path / "ds"), make_task(tmp_path / "ds", "t_000000000002")
    older = {**current(first), "agent_fp": "0" * 64}
    code, io = run_check(tmp_path, capsys, record(first, older, run_id="a"), record(second, current(second), run_id="b"))
    assert code == 2 and "different agent fingerprints are mixed" in io.err


def test_cli_exits_two_when_one_task_is_graded_under_two_verifiers(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    other = record(task, {**current(task, "codex-luna"), "grade_fp": "0" * 64}, condition="codex-luna", run_id="b")
    code, io = run_check(tmp_path, capsys, record(task, current(task), run_id="a"), other)
    assert code == 2 and "different verifier fingerprints" in io.err


def test_cli_exits_two_on_duplicate_accepted_results(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    now = current(task)
    code, io = run_check(tmp_path, capsys, record(task, now, run_id="a"), record(task, now, run_id="b"))
    assert code == 2 and "2 accepted results" in io.err


def test_cli_ignores_rejected_attempts(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    code, _ = run_check(tmp_path, capsys, record(task, current(task), run_id="a"),
                        record(task, None, run_id="b", accepted=False))
    assert code == 0


def slot_for(task: Path, condition=CONDITION) -> launch.Slot:
    return launch.Slot("airbnb", task.name, str(task), condition, 1, 0)


def launcher(tmp_path, monkeypatch, reuse):
    monkeypatch.setattr(launch, "_key_meta", lambda _: ("r1", DIGEST))
    instance = launch.Launcher(tmp_path / "new", overlay=None, harbor="harbor", extra_args=[], reuse_from=[reuse])
    monkeypatch.setattr(instance, "check_disk", lambda: None)
    calls = []
    monkeypatch.setattr(instance, "run_attempt",
                        lambda *a, **k: calls.append(a) or {"status": "completed", "reward": 1, "run_id": "n"})
    return instance, calls


def test_launcher_skips_a_slot_only_when_fingerprints_match(tmp_path, monkeypatch):
    task = make_task(tmp_path / "ds")
    instance, calls = launcher(tmp_path, monkeypatch, write(tmp_path / "old", record(task, current(task))))
    (row,) = instance.run_slot(slot_for(task))
    assert row["reused"] and row["run_id"] == "r1" and not calls
    assert launch.accounting([slot_for(task)], {slot_for(task).name: [row]})[0]["attempts"] == 0


def test_launcher_reruns_instead_of_skipping_when_task_or_agent_changed(tmp_path, monkeypatch):
    task = make_task(tmp_path / "ds")
    out = write(tmp_path / "old", record(task, current(task)))
    (task / "instruction.md").write_text("changed")
    instance, calls = launcher(tmp_path, monkeypatch, out)
    rows = instance.run_slot(slot_for(task))
    assert calls and not rows[-1].get("reused")


def test_launcher_refuses_a_result_only_the_verifier_outdates(tmp_path, monkeypatch):
    task = make_task(tmp_path / "ds")
    out = write(tmp_path / "old", record(task, current(task)))
    (task / "tests/key.json").write_text('{"k": 3}')
    instance, calls = launcher(tmp_path, monkeypatch, out)
    with pytest.raises(fingerprints.StaleResultError, match="regrade"):
        instance.run_slot(slot_for(task))
    assert not calls


def test_launcher_runs_unfingerprinted_slots(tmp_path, monkeypatch):
    task = make_task(tmp_path / "ds")
    instance, calls = launcher(tmp_path, monkeypatch, write(tmp_path / "old", record(task, None)))
    instance.run_slot(slot_for(task))
    assert len(calls) == 1
