import importlib.util
import json
from pathlib import Path

import pytest

pytest.importorskip("harbor")

from catalog_steward.config import REPO_ROOT

spec = importlib.util.spec_from_file_location("f2_dev", REPO_ROOT / "experiments/ade_suite/run_f2_dev.py")
f2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(f2)


@pytest.mark.parametrize("failure", [None, "missing", "wrong_hash", "oracle_pending", "different_grade", "blind_queue"])
def test_score_receipts_fail_closed(tmp_path, monkeypatch, failure):
    task = tmp_path / "task"
    trial = tmp_path / "trial"
    (trial / "verifier").mkdir(parents=True)
    arm = tmp_path / "oracle"
    (arm / "records").mkdir(parents=True)
    inv = {"project": "airbnb", "task_id": "t_0", "mode": "remediation",
           "family": "clean", "input_hash": "sealed", "revision": "r1", "path": str(task)}
    manifest = {"inventory": [inv], "runtime_sha": "runtime", "steward_arms": {}}
    queue = [{"req_id": "r1"}] if failure == "oracle_pending" else []
    requirements = [{"req_id": "r1", "semantic_review": "pending"}] if failure == "blind_queue" else []
    reward = int(not queue and not requirements)
    f2.write(trial / "verifier/grade.json", {
        "grader_version": f2.grading.GRADER_VERSION, "task_id": "t_0", "mode": "remediation",
        "safety": {"status": "pass", "passed": True}, "unmatched_queue": queue,
        "scores": {f2.grading.V3: {"requirements": requirements}},
    })
    run_key = {"project": "airbnb", "task_id": "t_0", "task_revision": "r1",
               "input_hash": "wrong" if failure == "wrong_hash" else "sealed", "condition": "oracle",
               "replicate": 1}
    if failure != "missing":
        f2.write(arm / "records/r.json", {
            "accepted": True, "status": "completed", "run_key": run_key, "reward": reward,
            "versions": {"git_sha": "runtime"}, "diagnostics": {"trial_dir": str(trial)},
            "agent_seconds": 1, "usage": None,
        })
    monkeypatch.setattr(f2.replay, "task_dir_of", lambda _: task)
    monkeypatch.setattr(
        f2.replay, "replay_trial",
        lambda *a, **k: {"match": True, "grade_identical": failure != "different_grade", "harbor_reward": reward},
    )
    if failure:
        with pytest.raises(ValueError):
            f2.check_arm(manifest, "oracle", arm)
    else:
        rows = f2.check_arm(manifest, "oracle", arm)
        assert len(rows) == 1 and rows[0]["reward"] == 1


def test_budget_receipt_refuses_unknown_or_overspent(tmp_path):
    path = tmp_path / "dev.sqlite"
    budget = f2.MatrixBudget(path, cap_usd=f2.DEV_CAP)
    assert budget.reserve("a", "sol", .75)
    budget.settle("a", .22)
    assert f2.check_budget(path) == {"settled_attempts": 1, "settled_usd": .22}
    assert budget.reserve("b", "sol", .75)
    with pytest.raises(ValueError, match="did not settle"):
        f2.check_budget(path)
    budget.settle("b", f2.DEV_CAP)
    with pytest.raises(ValueError, match="did not settle within"):
        f2.check_budget(path)


@pytest.mark.parametrize(("patch", "error"), [
    ({}, None),
    ({"usage": 140}, "admission blocked"),
    ({"usage": "5"}, "not a verifiably capped key"),
    ({"limit": None}, "not a verifiably capped key"),
    ({"limit_reset": "daily"}, "expected the authorized"),
    ({"limit_remaining": 0}, "admission blocked"),
])
def test_openrouter_guard_checks_the_key_and_only_returns_numeric_fields(monkeypatch, patch, error):
    import io
    from types import SimpleNamespace

    payload = {"data": {"limit": 200, "limit_remaining": 195, "usage": 5, "label": "not public", **patch}}

    def open_request(request, *, timeout):
        assert request.full_url == "https://openrouter.ai/api/v1/key"
        assert request.get_header("Authorization") == "Bearer fake"
        assert timeout == 15
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(f2, "build_opener", lambda *_: SimpleNamespace(open=open_request))
    if error:
        with pytest.raises(ValueError, match=error):
            f2.key_snapshot("fake")
    else:
        assert f2.key_snapshot("fake") == {"limit": 200, "limit_remaining": 195, "usage": 5, "admission_stop_usd": 140}
