import importlib.util
import json
import sys

import pytest

pytest.importorskip("harbor")

from catalog_steward.config import REPO_ROOT
from catalog_steward.harbor import launch

GHA = REPO_ROOT / "experiments/ade_suite/gha"
sys.path.insert(0, str(GHA))
spec = importlib.util.spec_from_file_location("gha_matrix", GHA / "matrix.py")
matrix = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matrix)
import health  # noqa: E402


def make_tasks(root, count, project="airbnb"):
    for index in range(count):
        task = root / f"t_{project[:2]}{index:010d}"
        (task / "environment/workspace").mkdir(parents=True)
        (task / "task.toml").write_text("")
        (task / "environment/workspace/task.json").write_text(
            json.dumps({"project": project, "task_id": task.name, "mode": "remediation"}))
    return sorted(path.name for path in root.iterdir())


def write_list(path, ids, project="airbnb"):
    path.write_text(json.dumps({"tasks": {project: ids}}))
    return path


def test_canary_plan_excludes_canary_slots_and_shares_the_ceiling(tmp_path):
    ids = make_tasks(tmp_path / "ds", 6)
    full = write_list(tmp_path / "full.json", ids)
    canary = write_list(tmp_path / "canary.json", ids[:2])
    plan = matrix.build_plan([tmp_path / "ds"], ["codex-luna", "ci-rules"], full, 3, 1, launch.SEED, canary, 2)
    main_codex = {row["task_id"] for row in plan["slots"] if row["condition"] == "codex-luna"}
    assert main_codex == set(ids[2:])
    assert sum(row["condition"] == "ci-rules" for row in plan["slots"]) == 6
    assert {row["task_id"] for row in plan["canary"]["slots"]} == set(ids[:2])
    assert {row["condition"] for row in plan["canary"]["slots"]} == {"codex-luna"}
    assert plan["cap_divisor"] == plan["canary"]["cap_divisor"] == 5
    assert all(item["cap_divisor"] == 5 for item in plan["include"] + plan["canary"]["include"])
    flagged = [work["arm"] for item in plan["include"] for work in item["work"] if work["exclude"]]
    assert flagged and set(flagged) == {"codex-luna"}
    with pytest.raises(ValueError, match="nested"):
        matrix.build_plan([tmp_path / "ds"], ["codex-luna"], canary, 3, 1, launch.SEED, full, 2)


def test_launcher_exclude_list_and_cap_divisor(tmp_path):
    ids = make_tasks(tmp_path / "ds", 4)
    full = write_list(tmp_path / "full.json", ids)
    drop = write_list(tmp_path / "drop.json", ids[:1])
    assert launch.selected_tasks(full, drop) == {("airbnb", name) for name in ids[1:]}
    with pytest.raises(ValueError):
        launch.selected_tasks(None, drop)
    assert len(launch.plan_slots(tmp_path / "ds", "ci-rules", 1, only=launch.selected_tasks(full, drop))) == 3


def fake_trial(root, slot, *, outputs, exit_codes, turns, findings, family="lifecycle_drift", status="completed"):
    out = root / "run"
    trial = out / "jobs" / f"{slot}__a1" / "trial__x"
    (trial / "trusted").mkdir(parents=True)
    (trial / "agent").mkdir()
    task = root / "task"
    (task / "tests").mkdir(parents=True, exist_ok=True)
    (task / "tests/key.json").write_text(json.dumps({"family": family, "required_findings": [] if family == "clean" else ["x"]}))
    (trial / "config.json").write_text(json.dumps({"task": {"path": str(task)}}))
    (trial / "trusted/codex_events.jsonl").write_text("\n".join(json.dumps({
        "type": "item.completed",
        "item": {"type": "command_execution", "aggregated_output": output, "exit_code": code}})
        for output, code in zip(outputs, exit_codes)) + "\n")
    (trial / "agent/plan.json").write_text(json.dumps({"findings": [{}] * findings}))
    row = {"attempt": 1, "status": status, "relay": {"turn_count": turns}, "usage": {"cost_usd": 0.01}}
    (out / "results.json").write_text(json.dumps({slot: [row]}))
    return out


def test_health_gate_accepts_real_work(tmp_path):
    out = fake_trial(tmp_path, "t_1__codex-luna__r1", outputs=["project\n", "ok", "more"], exit_codes=[0, 0, 0], turns=4, findings=1)
    facts = health.collect([out])
    assert health.gate(facts) == {}
    assert health.summarize(facts, {"codex-luna": {"turns": 5.5, "tool_calls": 4.6}})["codex-luna"]["flags"] == []


@pytest.mark.parametrize("case", ["sandbox", "one_turn", "no_success", "empty_plan", "infra"])
def test_health_gate_rejects_broken_agents(tmp_path, case):
    args = dict(outputs=["project\n"], exit_codes=[0], turns=4, findings=1)
    if case == "sandbox":
        args.update(outputs=["bwrap: No permissions to create a new namespace, likely because...", "x"], exit_codes=[1, 0])
    elif case == "one_turn":
        args["turns"] = 1
    elif case == "no_success":
        args.update(exit_codes=[1])
    elif case == "empty_plan":
        args["findings"] = 0
    else:
        args["status"] = "infra_error"
    out = fake_trial(tmp_path, "t_1__codex-sol__r1", **args)
    assert health.gate(health.collect([out]))


def test_health_gate_allows_empty_plan_on_clean_task_and_ignores_other_arms(tmp_path):
    out = fake_trial(tmp_path, "t_1__codex-luna__r1", outputs=["a"], exit_codes=[0], turns=3, findings=0, family="clean")
    assert health.gate(health.collect([out])) == {}
    out = fake_trial(tmp_path / "b", "t_2__ci-rules__r1", outputs=[], exit_codes=[], turns=0, findings=0)
    assert health.gate(health.collect([out])) == {}


def test_health_summary_flags_arms_far_below_the_pilot(tmp_path):
    out = fake_trial(tmp_path, "t_1__codex-sol__r1", outputs=["a"], exit_codes=[0], turns=2, findings=1)
    flags = health.summarize(health.collect([out]), {"codex-sol": {"turns": 7.0, "tool_calls": 9.6}})["codex-sol"]["flags"]
    assert len(flags) == 2


def test_merge_health_is_not_strict_about_empty_plans_but_catches_a_broken_agent(tmp_path):
    out = fake_trial(tmp_path, "t_1__codex-luna__r1", outputs=["a"], exit_codes=[0], turns=3, findings=0, status="invalid_final")
    facts = health.collect([out])
    assert health.gate(facts) and health.gate(facts, strict=False) == {}
    out = fake_trial(tmp_path / "b", "t_2__codex-luna__r1", outputs=["bwrap: No permissions to create a new namespace"],
                     exit_codes=[1], turns=3, findings=0)
    assert health.gate(health.collect([out]), strict=False)
