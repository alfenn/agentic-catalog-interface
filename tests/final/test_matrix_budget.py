from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from catalog_steward.final_steward import load_final_config
from catalog_steward.matrix_budget import MatrixBudget, key_headroom_usd, measured_budget


def test_attempts_share_one_cap_across_arms_and_launcher_instances(tmp_path: Path) -> None:
    ledger = tmp_path / "budget.sqlite3"
    first = MatrixBudget(ledger, cap_usd=300)
    second = MatrixBudget(ledger, cap_usd=300)
    assert first.reserve("one", "steward-eager-luna", 180)
    assert not second.reserve("two", "steward-selective-sol", 125)
    first.settle("one", 160)
    assert second.reserve("three", "steward-selective-sol", 125)
    second.settle("three", 143)
    assert not first.reserve("four", "steward-eager-luna", 1)
    with pytest.raises(ValueError, match="different cap"):
        MatrixBudget(ledger, cap_usd=500)


def test_concurrent_reservations_cannot_spend_the_same_remaining_budget(tmp_path: Path) -> None:
    ledger = tmp_path / "budget.sqlite3"
    MatrixBudget(ledger, cap_usd=10)

    def reserve(i: int) -> bool:
        return MatrixBudget(ledger, cap_usd=10).reserve(str(i), "arm", 2)

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(16))) == 5


def test_unknown_cost_pauses_admission_until_reconciled(tmp_path: Path) -> None:
    budget = MatrixBudget(tmp_path / "budget.sqlite3")
    assert budget.reserve("one", "arm", 1)
    budget.settle("one", None)
    assert not budget.reserve("two", "other-arm", 1)
    budget.settle("one", 0.5)
    assert budget.reserve("three", "other-arm", 1)


def _preflight(max_usd: float, *, statuses: list[str] | None = None, billable: int = 2) -> dict:
    return {"preflight": {
        "trials": 2, "statuses": statuses or ["completed"], "cost_usd": {"n": billable, "max": max_usd},
    }}


def test_projection_uses_dev_costs_and_declines_a_matrix_over_cap() -> None:
    cap = load_final_config()["budget"]["matrix_cap_usd"]
    assert cap == 150
    measured = {"arm-a": _preflight(0.1), "arm-b": _preflight(0.2)}
    under = measured_budget(measured, {"arm-a": 312, "arm-b": 312}, cap_usd=cap)
    assert under["reserve_usd_by_arm"] == {"arm-a": 0.15, "arm-b": 0.3}
    assert under["projected_usd"] == 140.4
    assert under["allowed"]
    over = measured_budget(measured, {"arm-a": 1, "arm-b": 1000}, cap_usd=cap)
    assert not over["allowed"]


def test_projection_subtracts_prior_key_spend_before_admitting_slots() -> None:
    measured = {"arm": _preflight(0.3)}
    projection = measured_budget(measured, {"arm": 312}, cap_usd=150, prior_key_spend_usd=10)
    assert projection["headroom_usd"] == key_headroom_usd(150, 10) == 140
    assert projection["projected_usd"] == 140.4
    assert not projection["allowed"]
    assert key_headroom_usd(150, 150.5) == 0


@pytest.mark.parametrize("receipt", [_preflight(0.1, billable=1), _preflight(0.1, statuses=["completed", "timeout"])])
def test_projection_refuses_incomplete_or_failed_cost_preflights(receipt: dict) -> None:
    with pytest.raises(ValueError, match="completed dev trials"):
        measured_budget({"arm": receipt}, {"arm": 312}, cap_usd=300)


def test_projection_refuses_a_missing_arm() -> None:
    with pytest.raises(ValueError, match="each paid arm"):
        measured_budget({"arm": _preflight(0.1)}, {"arm": 312, "other": 312}, cap_usd=300)


def _turn_preflight(turn_max: float, turns_max: int = 10) -> dict:
    return {"preflight": {
        "trials": 2, "statuses": ["completed"], "cost_usd": {"n": 2, "max": turn_max * turns_max},
        "turns_per_trial": {"n": 2, "max": turns_max}, "turn_cost_usd": {"n": 14, "max": turn_max},
        "turn_total": 14, "unknown_turn_costs": 0,
    }}


def test_projection_understands_per_turn_rows() -> None:
    projection = measured_budget({"codex-luna": _turn_preflight(0.01)}, {"codex-luna": 312}, cap_usd=150)
    assert projection["turn_reserve_usd_by_arm"] == {"codex-luna": 0.015}
    assert projection["max_turns_by_arm"] == {"codex-luna": 15}
    assert projection["reserve_usd_by_arm"] == {"codex-luna": 0.225}
    bad = _turn_preflight(0.01)
    bad["preflight"]["unknown_turn_costs"] = 1
    with pytest.raises(ValueError, match="every relayed turn"):
        measured_budget({"codex-luna": bad}, {"codex-luna": 1}, cap_usd=150)


def test_reconcile_settles_unknown_turns_from_a_key_usage_delta(tmp_path: Path) -> None:
    from catalog_steward import matrix_budget

    ledger = tmp_path / "ledger.sqlite3"
    budget = MatrixBudget(ledger, cap_usd=1)
    ids = [matrix_budget.turn_id("run1", n) for n in (1, 2, 3)]
    assert all(budget.reserve(row, "codex-luna", 0.2) for row in ids)
    budget.settle(ids[0], 0.1)
    budget.settle(ids[1], None)
    budget.settle(ids[2], None)
    assert not budget.reserve("run2/turn-01", "codex-luna", 0.1)
    with pytest.raises(ValueError, match="below the known"):
        budget.reconcile("run1", 0.05)
    result = budget.reconcile("run1", 0.5)
    assert result["reconciled_turns"] == ["run1/turn-02", "run1/turn-03"] and result["known_usd"] == 0.1
    assert budget.reserve("run3/turn-01", "codex-luna", 0.1)
    with pytest.raises(ValueError, match="no unknown turns"):
        budget.reconcile("run1", 0.5)
    assert budget.reserve("run1x/turn-01", "codex-luna", 0.01) and budget.reserve("run10", "arm", 0.01)
    budget.settle("run1x/turn-01", None)
    with pytest.raises(ValueError, match="no unknown"):
        budget.reconcile("run1", 0.5)


def test_reconcile_cli(tmp_path: Path, capsys) -> None:
    from catalog_steward import matrix_budget

    ledger = tmp_path / "l.sqlite3"
    budget = MatrixBudget(ledger, cap_usd=1)
    budget.reserve("r/turn-01", "codex-sol", 0.3)
    budget.settle("r/turn-01", None)
    assert matrix_budget.main(["reconcile", "--ledger", str(ledger), "--cap-usd", "1", "--attempt", "r",
                               "--usd", "0.25"]) == 0
    assert '"reconciled_turns": [\n    "r/turn-01"' in capsys.readouterr().out
    assert budget.reserve("next", "codex-sol", 0.5)
