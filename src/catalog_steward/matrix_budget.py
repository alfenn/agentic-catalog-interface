"""Admission control for OpenRouter attempts in the final Harbor matrix."""

from __future__ import annotations

import argparse
import math
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
from pathlib import Path
import sqlite3

from catalog_steward.records import MODEL_CONDITIONS
from catalog_steward.final_steward import load_final_config


MICROS_PER_DOLLAR = 1_000_000
PADDING = Decimal("1.5")
MAX_TURNS = 64


def turn_id(attempt_id: str, n: int) -> str:
    """Ledger row for one relayed model request of a per-turn (Codex) attempt."""
    return f"{attempt_id}/turn-{n:02d}"


def _micros(value: int | float | str | Decimal) -> int:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise ValueError
        return int((amount * MICROS_PER_DOLLAR).to_integral_value(rounding=ROUND_CEILING))
    except (InvalidOperation, ValueError, OverflowError) as exc:
        raise ValueError("USD amount must be finite and nonnegative") from exc


def key_headroom_usd(cap_usd: float, prior_key_spend_usd: float) -> float:
    return max(0, _micros(cap_usd) - _micros(prior_key_spend_usd)) / MICROS_PER_DOLLAR


class MatrixBudget:
    """A persistent ledger shared by concurrent launchers for one matrix."""

    def __init__(self, path: Path | str, *, cap_usd: float = 150) -> None:
        self.path = Path(path)
        self.cap = _micros(cap_usd)
        if not self.cap:
            raise ValueError("matrix cap must be positive")
        with self._transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY, cap INTEGER NOT NULL)")
            db.execute("INSERT OR IGNORE INTO settings VALUES (1, ?)", (self.cap,))
            if db.execute("SELECT cap FROM settings WHERE id = 1").fetchone()[0] != self.cap:
                raise ValueError("matrix ledger already exists with a different cap")
            db.execute("""
                CREATE TABLE IF NOT EXISTS attempts (
                    id TEXT PRIMARY KEY, condition TEXT NOT NULL, reserved INTEGER NOT NULL,
                    status TEXT NOT NULL, actual INTEGER
                )
            """)

    @contextmanager
    def _transaction(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def reserve(self, attempt_id: str, condition: str, amount_usd: float) -> bool:
        amount = _micros(amount_usd)
        if not attempt_id or not condition or not amount:
            raise ValueError("each paid attempt needs an ID, condition and positive reservation")
        with self._transaction() as db:
            used, unknown = db.execute("""
                SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0),
                       COALESCE(SUM(status = 'unknown'), 0)
                FROM attempts WHERE status != 'refused'
            """).fetchone()
            allowed = not unknown and used + amount <= self.cap
            db.execute(
                "INSERT INTO attempts VALUES (?, ?, ?, ?, NULL)",
                (attempt_id, condition, amount, "reserved" if allowed else "refused"),
            )
            return bool(allowed)

    def settle(self, attempt_id: str, actual_usd: float | None) -> None:
        actual = None if actual_usd is None else _micros(actual_usd)
        with self._transaction() as db:
            result = db.execute(
                "UPDATE attempts SET status = ?, actual = ? WHERE id = ? AND status IN ('reserved', 'unknown')",
                ("unknown" if actual is None else "settled", actual, attempt_id),
            )
            if result.rowcount != 1:
                raise ValueError(f"no active reservation for {attempt_id}")

    def reconcile(self, attempt_id: str, total_usd: float) -> dict:
        """Settle an attempt's unknown turns from the provider-reported spend for the whole attempt.

        ``total_usd`` is the OpenRouter key-usage delta over that attempt's window. Known turns keep
        their receipts; the remainder is split across the unknown turns. Active reservations or a
        total below the known receipts are refused.
        """
        total = _micros(total_usd)
        pattern = attempt_id.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/turn-%"
        with self._transaction() as db:
            rows = db.execute(
                "SELECT id, status, actual FROM attempts WHERE (id = ? OR id LIKE ? ESCAPE '\\') AND status != 'refused'"
                " ORDER BY id", (attempt_id, pattern),
            ).fetchall()
            unknown = [row[0] for row in rows if row[1] == "unknown"]
            if not unknown:
                raise ValueError(f"{attempt_id} has no unknown turns to reconcile")
            if any(row[1] == "reserved" for row in rows):
                raise ValueError(f"{attempt_id} still has an active reservation")
            known = sum(row[2] for row in rows if row[1] == "settled")
            if total < known:
                raise ValueError(f"{attempt_id}: provider total is below the known turn receipts")
            share, extra = divmod(total - known, len(unknown))
            for index, row_id in enumerate(unknown):
                db.execute("UPDATE attempts SET status = 'settled', actual = ? WHERE id = ? AND status = 'unknown'",
                           (share + (extra if index == len(unknown) - 1 else 0), row_id))
        return {"attempt_id": attempt_id, "reconciled_turns": unknown, "known_usd": known / MICROS_PER_DOLLAR,
                "total_usd": total / MICROS_PER_DOLLAR}


def measured_budget(
    preflights: dict[str, dict],
    planned_slots: dict[str, int],
    *,
    cap_usd: float,
    prior_key_spend_usd: float = 0,
) -> dict:
    """Project planned attempts from completed dev costs, padding each arm's observed maximum.

    A per-turn arm (its preflight reports ``turn_cost_usd``) reserves the padded maximum turn
    cost per relayed request, and its attempt is bounded at the padded maximum turn count.
    """
    if not planned_slots or planned_slots.keys() != preflights.keys():
        raise ValueError("supply a dev preflight for each paid arm in the planned matrix")
    cap = _micros(cap_usd)
    if not cap:
        raise ValueError("matrix cap must be positive")
    prior_spend = _micros(prior_key_spend_usd)
    headroom = max(0, cap - prior_spend)
    reserves, turn_reserves, max_turns = {}, {}, {}
    projected = 0
    for arm, count in sorted(planned_slots.items()):
        if type(count) is not int or count <= 0:
            raise ValueError(f"{arm}: expected a positive planned slot count")
        report = preflights[arm]["preflight"]
        cost = report["cost_usd"]
        if cost["n"] < 2 or cost["n"] != report["trials"] or report["statuses"] != ["completed"]:
            raise ValueError(f"{arm}: need at least two completed dev trials with known costs and no failed trials")
        if "turn_cost_usd" in report:
            turns, turn_cost = report["turns_per_trial"], report["turn_cost_usd"]
            if (report.get("unknown_turn_costs") != 0 or turns["n"] != report["trials"]
                    or turn_cost["n"] < 1 or turn_cost["n"] != report.get("turn_total")):
                raise ValueError(f"{arm}: per-turn preflight needs a known cost for every relayed turn")
            per_turn = _micros(Decimal(str(turn_cost["max"])) * PADDING)
            bound = min(MAX_TURNS, math.ceil(Decimal(str(turns["max"])) * PADDING))
            if not per_turn or bound < 1:
                raise ValueError(f"{arm}: measured per-turn reserve must be positive")
            amount = per_turn * bound
            turn_reserves[arm] = per_turn / MICROS_PER_DOLLAR
            max_turns[arm] = bound
        else:
            amount = _micros(Decimal(str(cost["max"])) * PADDING)
        if not amount:
            raise ValueError(f"{arm}: measured reserve must be positive")
        projected += amount * count
        reserves[arm] = amount / MICROS_PER_DOLLAR
    return {
        "cap_usd": cap / MICROS_PER_DOLLAR,
        "prior_key_spend_usd": prior_spend / MICROS_PER_DOLLAR,
        "headroom_usd": headroom / MICROS_PER_DOLLAR,
        "projected_usd": projected / MICROS_PER_DOLLAR,
        "allowed": projected <= headroom,
        "reserve_usd_by_arm": reserves,
        "planned_slots_by_arm": planned_slots,
        "turn_reserve_usd_by_arm": turn_reserves,
        "max_turns_by_arm": max_turns,
    }


def reconcile_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.matrix_budget reconcile",
                                     description="Settle an attempt's unknown turns from an OpenRouter key-usage delta")
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--cap-usd", type=float, required=True, help="the cap the ledger was created with")
    parser.add_argument("--attempt", required=True, help="attempt ID (the run_id whose turns are unknown)")
    parser.add_argument("--usd", type=float, required=True, help="key-usage delta over the attempt window")
    args = parser.parse_args(argv)
    if not args.ledger.is_file():
        parser.error(f"{args.ledger} does not exist")
    try:
        result = MatrixBudget(args.ledger, cap_usd=args.cap_usd).reconcile(args.attempt, args.usd)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    import sys

    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["reconcile"]:
        return reconcile_main(argv[1:])
    parser = argparse.ArgumentParser(description="Project the paid Harbor matrix from dev preflight receipts")
    parser.add_argument("--preflight", action="append", required=True, metavar="ARM=PATH")
    parser.add_argument("--slots-per-arm", type=int, default=312)
    parser.add_argument("--key-spend-usd", type=float, required=True, help="current provider-reported cumulative key use")
    args = parser.parse_args(argv)
    config = load_final_config()
    try:
        paths = dict(entry.split("=", 1) for entry in args.preflight)
        if len(paths) != len(args.preflight) or paths.keys() != set(MODEL_CONDITIONS):
            raise ValueError("supply one --preflight ARM=PATH for each of the six paid arms")
        result = measured_budget(
            {arm: json.loads(Path(path).read_text(encoding="utf-8")) for arm, path in paths.items()},
            dict.fromkeys(paths, args.slots_per_arm),
            cap_usd=config["budget"]["matrix_cap_usd"],
            prior_key_spend_usd=args.key_spend_usd,
        )
    except (KeyError, OSError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["allowed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
