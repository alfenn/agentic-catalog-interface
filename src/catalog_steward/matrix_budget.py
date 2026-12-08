"""Admission control for OpenRouter attempts in the final Harbor matrix."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
from pathlib import Path
import sqlite3

from catalog_steward.records import MODEL_CONDITIONS
from catalog_steward.final_steward import load_final_config


MICROS_PER_DOLLAR = 1_000_000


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


def measured_budget(
    preflights: dict[str, dict],
    planned_slots: dict[str, int],
    *,
    cap_usd: float,
    prior_key_spend_usd: float = 0,
) -> dict:
    """Project planned attempts from completed dev costs, padding each arm's observed maximum."""
    if not planned_slots or planned_slots.keys() != preflights.keys():
        raise ValueError("supply a dev preflight for each paid arm in the planned matrix")
    cap = _micros(cap_usd)
    if not cap:
        raise ValueError("matrix cap must be positive")
    prior_spend = _micros(prior_key_spend_usd)
    headroom = max(0, cap - prior_spend)
    reserves = {}
    projected = 0
    for arm, count in sorted(planned_slots.items()):
        if type(count) is not int or count <= 0:
            raise ValueError(f"{arm}: expected a positive planned slot count")
        report = preflights[arm]["preflight"]
        cost = report["cost_usd"]
        if cost["n"] < 2 or cost["n"] != report["trials"] or report["statuses"] != ["completed"]:
            raise ValueError(f"{arm}: need at least two completed dev trials with known costs and no failed trials")
        amount = _micros(Decimal(str(cost["max"])) * Decimal("1.5"))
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
    }


def main(argv: list[str] | None = None) -> int:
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
