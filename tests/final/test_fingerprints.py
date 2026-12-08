"""Result fingerprints: reuse, regrade, rerun, and the launcher/CLI that enforce them."""

from __future__ import annotations

import json
import shutil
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


def make_trial(root: Path, task: Path, reward=1) -> Path:
    trial = root / "jobs/j/trial__x"
    (trial / "verifier/bundle").mkdir(parents=True)
    (trial / "agent").mkdir()
    (trial / "verifier/bundle/plan.json").write_text("{}")
    (trial / "verifier/bundle/inputs.json").write_text(json.dumps({"files": {"plan.json": records.file_sha256(trial / "verifier/bundle/plan.json")}}))
    (trial / "verifier/grade.json").write_text(json.dumps({"status": "completed", "reward": reward, "scores": {}, "grader": "old"}))
    (trial / "config.json").write_text(json.dumps({"task": {"path": str(task)}}))
    (trial / "result.json").write_text(json.dumps({"verifier_result": {"rewards": {"reward": reward}}}))
    return trial


def stored(tmp_path, task, trial, **kw):
    rec = record(task, current(task), **kw)
    rec["diagnostics"] = {"trial_dir": str(trial)}
    rec["run_key"].update(study="s", task_revision="1")
    return rec


@pytest.fixture
def regrader(monkeypatch):
    from catalog_steward.harbor import grade

    seen = []

    def fake(bundle, key):
        seen.append(key)
        return {"status": "completed", "reward": key.get("reward", 1), "scores": {}, "grader": "new", "components": None}

    monkeypatch.setattr(grade, "grade_bundle", fake)
    return seen


def run_regrade(tmp_path, capsys):
    code = fingerprints.main(["regrade", "--results", str(tmp_path / "old"), "--dataset", str(tmp_path / "ds"),
                              "--out", str(tmp_path / "new")])
    return code, capsys.readouterr().out


def test_regrade_writes_linked_record_with_current_grade_fp_and_diff(tmp_path, capsys, regrader):
    task = make_task(tmp_path / "ds")
    trial = make_trial(tmp_path / "old", task, reward=1)
    old = stored(tmp_path, task, trial)
    write(tmp_path / "old", old)
    (task / "tests/key.json").write_text('{"reward": 0}')
    code, out = run_regrade(tmp_path, capsys)
    assert code == 0 and "CHANGED" in out and "regraded=1 changed=1 failed=0" in out
    assert regrader == [{"reward": 0}]
    (path,) = (tmp_path / "new/records").glob("*.json")
    new = json.loads(path.read_text())
    assert new["reward"] == 0 and new["run_id"] != old["run_id"] and new["accepted"]
    assert new["diagnostics"]["regraded_from"] == old["run_id"]
    assert records.validation_errors("run_record", new) == []
    now = current(task)
    assert new["versions"]["grade_fp"] == now["grade_fp"] != old["versions"]["grade_fp"]
    assert new["versions"]["task_fp"] == old["versions"]["task_fp"] and new["versions"]["agent_fp"] == old["versions"]["agent_fp"]
    report = json.loads((tmp_path / "new/regrade_report.json").read_text())
    assert report["changed"] == 1 and report["changes"][0]["reward"] == [1, 0]
    assert fingerprints.decide(fingerprints.of_record(new), now)[0] == "reuse"


def test_regrade_leaves_reusable_and_rerun_slots_alone(tmp_path, capsys, regrader):
    task = make_task(tmp_path / "ds")
    trial = make_trial(tmp_path / "old", task)
    write(tmp_path / "old", stored(tmp_path, task, trial))
    code, out = run_regrade(tmp_path, capsys)
    assert code == 0 and "regraded=0" in out and not list((tmp_path / "new/records").glob("*.json"))


def test_regrade_reports_failure_when_the_bundle_is_gone_or_tampered(tmp_path, capsys, regrader):
    task = make_task(tmp_path / "ds")
    trial = make_trial(tmp_path / "old", task)
    write(tmp_path / "old", stored(tmp_path, task, trial))
    (trial / "verifier/bundle/plan.json").write_text("tampered")
    (task / "tests/key.json").write_text('{"reward": 0}')
    code, out = run_regrade(tmp_path, capsys)
    assert code == 1 and "FAILED" in out and "changed since grading" in out


def ci_record(task, trial, ci_path, **kw):
    rec = stored(None, task, trial, **kw)
    rec["diagnostics"]["trial_dir"] = ci_path
    return rec


def test_regrade_remaps_ci_trial_paths_by_jobs_suffix(tmp_path, capsys, regrader):
    task = make_task(tmp_path / "ds")
    trial = make_trial(tmp_path / "download/shard-3/arm", task)
    write(tmp_path / "old", ci_record(task, trial, "/home/runner/work/_temp/shard/arm/jobs/j/trial__x"))
    (task / "tests/key.json").write_text('{"reward": 0}')
    code = fingerprints.main(["regrade", "--results", str(tmp_path / "old"), "--dataset", str(tmp_path / "ds"),
                              "--out", str(tmp_path / "new"), "--trial-root", str(tmp_path / "download")])
    assert code == 0 and "regraded=1" in capsys.readouterr().out
    (path,) = (tmp_path / "new/records").glob("*.json")
    assert json.loads(path.read_text())["diagnostics"]["trial_dir"] == str(trial.resolve())


def test_trial_remap_fails_on_ambiguity_and_on_no_match(tmp_path):
    task = make_task(tmp_path / "ds")
    rec = ci_record(task, make_trial(tmp_path / "a", task), "/home/runner/x/jobs/j/trial__x")
    make_trial(tmp_path / "b", task)
    with pytest.raises(fingerprints.AmbiguousTrialError, match="2 directories"):
        fingerprints.resolve_trial(rec, [tmp_path / "a", tmp_path / "b"], prefer_roots=True)
    assert fingerprints.resolve_trial(rec, [tmp_path / "a"], prefer_roots=True).is_relative_to(tmp_path / "a")
    with pytest.raises(fingerprints.FingerprintError, match="no trial matching"):
        fingerprints.resolve_trial(rec, [tmp_path / "ds"], prefer_roots=True)


def git_repo_commit() -> str:
    import subprocess

    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=records.REPO_ROOT, text=True).strip()


def old_record(task, trial, sha, **kw):
    rec = stored(None, task, trial, **kw)
    rec["versions"] = {"git_sha": sha}
    rec["run_key"]["input_hash"] = records.input_hash(task / "environment")
    (trial / "verifier/bundle/inputs.json").write_text(json.dumps(
        {"key_sha256": records.file_sha256(task / "tests/key.json"), "files": {}, "grader": "grader-v1"}))
    return rec


def run_stamp(tmp_path, capsys, *extra):
    code = fingerprints.main(["stamp", "--results", str(tmp_path / "old"), "--dataset", str(tmp_path / "ds"),
                              "--out", str(tmp_path / "stamped"), *extra])
    return code, capsys.readouterr().out


def test_stamp_attests_unchanged_records_so_check_says_reuse(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    sha = git_repo_commit()
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), sha))
    assert fingerprints.main(["check", "--results", str(tmp_path / "old"), "--dataset", str(tmp_path / "ds")]) == 1
    capsys.readouterr()
    code, out = run_stamp(tmp_path, capsys)
    assert code == 0 and "stamped=1 refused=0" in out
    (path,) = (tmp_path / "stamped/records").glob("*.json")
    new = json.loads(path.read_text())
    assert new["diagnostics"]["stamped_from_commit"] == sha
    stamped = fingerprints.of_record(new)
    assert {k: stamped[k] for k in fingerprints.VALIDITY_FIELDS} == {k: current(task)[k] for k in fingerprints.VALIDITY_FIELDS}
    assert fingerprints.main(["check", "--results", str(tmp_path / "stamped"), "--dataset", str(tmp_path / "ds")]) == 0


def test_stamp_refuses_when_the_task_environment_changed(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), git_repo_commit()))
    (task / "environment/workspace/extra.txt").write_text("new")
    code, out = run_stamp(tmp_path, capsys)
    assert code == 1 and "REFUSED" in out and "run_key.input_hash" in out
    assert not list((tmp_path / "stamped/records").glob("*.json"))


def test_stamp_refuses_unknown_commit_and_changed_agent(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), "1" * 40))
    code, out = run_stamp(tmp_path, capsys)
    assert code == 1 and "is not in this repository" in out
    shutil.rmtree(tmp_path / "old")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), subprocess_first_commit()))
    code, out = run_stamp(tmp_path, capsys)
    assert code == 1 and "REFUSED" in out


def subprocess_first_commit() -> str:
    import subprocess

    return subprocess.check_output(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=records.REPO_ROOT, text=True).split()[0]


def test_stamp_gives_a_legacy_grade_fp_when_the_key_changed_so_check_says_regrade(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), git_repo_commit()))
    (task / "tests/key.json").write_text('{"fixed": true}')
    code, out = run_stamp(tmp_path, capsys)
    assert code == 0
    capsys.readouterr()
    assert fingerprints.main(["check", "--results", str(tmp_path / "stamped"), "--dataset", str(tmp_path / "ds")]) == 1
    assert capsys.readouterr().out.startswith("regrade")


def test_stamp_leaves_fingerprinted_records_alone(tmp_path, capsys):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", record(task, current(task)))
    code, out = run_stamp(tmp_path, capsys)
    assert code == 0 and "already=1" in out


@pytest.fixture
def older_agents(tmp_path, monkeypatch):
    """Make 'the run's commit' an older tree whose agents.py differs from the current one."""
    fake = tmp_path / "older"
    for name in fingerprints.ALL_FILES:
        source = records.REPO_ROOT / name
        if source.is_file():
            (fake / name).parent.mkdir(parents=True, exist_ok=True)
            (fake / name).write_bytes(source.read_bytes())
    agents = fake / "src/catalog_steward/harbor/agents.py"
    agents.write_text(agents.read_text() + "\n# older\n")

    def materialize(commit, names, dest, repo=None):
        for name in names:
            if (fake / name).is_file():
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                (dest / name).write_bytes((fake / name).read_bytes())

    monkeypatch.setattr(fingerprints, "materialize", materialize)


def override_args(sha, *extra):
    return ["--accept-agent-diff", sha[:10], "--reason", "classification only", *extra]


def test_stamp_refuses_a_changed_agent_without_the_override(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), git_repo_commit()))
    code, out = run_stamp(tmp_path, capsys)
    assert code == 1 and "differs from the current one" in out


def test_override_stamps_and_records_the_exact_diff(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    sha = git_repo_commit()
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), sha))
    code, out = run_stamp(tmp_path, capsys, *override_args(sha))
    assert code == 0 and "stamped=1" in out
    (path,) = (tmp_path / "stamped/records").glob("*.json")
    evidence = json.loads(path.read_text())["diagnostics"]["stamp_evidence"]["agent_fp"]
    assert evidence["changed_files"] == ["src/catalog_steward/harbor/agents.py"]
    assert evidence["reason"] == "classification only" and len(evidence["diff_sha256"]) == 64
    assert evidence["old_agent_fp"] != evidence["current_agent_fp"] == fingerprints.agent_fp(CONDITION)
    assert fingerprints.main(["check", "--results", str(tmp_path / "stamped"), "--dataset", str(tmp_path / "ds")]) == 0


def test_override_only_covers_the_named_commit_and_needs_a_reason(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), git_repo_commit()))
    code, out = run_stamp(tmp_path, capsys, *override_args("f" * 10))
    assert code == 1 and "REFUSED" in out
    with pytest.raises(SystemExit):
        run_stamp(tmp_path, capsys, "--accept-agent-diff", git_repo_commit())


def codex_trial(tmp_path, task, events):
    trial = make_trial(tmp_path / "old", task)
    (trial / "trusted").mkdir()
    (trial / "trusted/codex_events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    return trial


def test_transport_guard_refuses_records_that_hit_the_changed_path(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    sha = git_repo_commit()
    trial = codex_trial(tmp_path, task, [{"type": "turn.failed", "error": {"message": "stream disconnected before completion"}}])
    write(tmp_path / "old", old_record(task, trial, sha, condition="codex-luna"))
    code, out = run_stamp(tmp_path, capsys, *override_args(sha, "--guard", "codex-transport"))
    assert code == 1 and "transport failure" in out and not list((tmp_path / "stamped/records").glob("*.json"))


def test_transport_guard_passes_clean_codex_records_and_ignores_other_arms(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    sha = git_repo_commit()
    trial = codex_trial(tmp_path, task, [{"type": "turn.completed"}, {"type": "turn.failed", "error": {"message": "bad plan"}}])
    write(tmp_path / "old", old_record(task, trial, sha, condition="codex-luna"))
    code, out = run_stamp(tmp_path, capsys, *override_args(sha, "--guard", "codex-transport"))
    assert code == 0 and "stamped=1" in out
    shutil.rmtree(tmp_path / "old")
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), sha))
    code, out = run_stamp(tmp_path, capsys, *override_args(sha, "--guard", "codex-transport"))
    assert code == 0 and "stamped=1" in out


def test_transport_guard_refuses_when_events_are_missing(tmp_path, capsys, older_agents):
    task = make_task(tmp_path / "ds")
    sha = git_repo_commit()
    write(tmp_path / "old", old_record(task, make_trial(tmp_path / "old", task), sha, condition="codex-luna"))
    code, out = run_stamp(tmp_path, capsys, *override_args(sha, "--guard", "codex-transport"))
    assert code == 1 and "no trusted/codex_events.jsonl" in out
