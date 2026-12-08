"""Plan and merge helpers for .github/workflows/heldout-matrix.yml (see README.md).

plan:  expand arms x tasks with launch.plan_slots, deal the combined slot list round-robin into shards,
       and emit the GitHub matrix plus a deterministic plan digest (no paths, so any machine reproduces it).
merge: combine per-shard launcher outputs, replay every graded trial offline, redo accounting, check the
       combined ledger against the ceiling, and write one summary.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from catalog_steward import records
from catalog_steward.harbor import launch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health  # noqa: E402

MICROS = 1_000_000


def slot_key(slot: launch.Slot) -> list[Any]:
    return [slot.condition, slot.replicate, slot.order, slot.project, slot.task_id, slot.mode]


def plan_digest(slots: list[launch.Slot]) -> str:
    rows = json.dumps([slot_key(slot) for slot in slots], separators=(",", ":"))
    return hashlib.sha256(rows.encode()).hexdigest()


def arm_slots(datasets: list[Path], arm: str, task_list: Path, exclude: Path | None, replicates: int, seed: int) -> list[launch.Slot]:
    return launch.plan_slots(datasets, arm, replicates, seed, launch.selected_tasks(task_list, exclude))


def build_plan(datasets: list[Path], arms: list[str], task_list: Path, shards: int, replicates: int, seed: int,
               canary_list: Path | None = None, canary_shards: int = 5, cap_divisor: int | None = None) -> dict[str, Any]:
    unknown = [arm for arm in arms if arm not in records.CONDITIONS]
    if unknown or len(set(arms)) != len(arms) or not arms:
        raise ValueError(f"bad arms {arms}: unknown {unknown}")
    if shards < 1 or canary_shards < 1:
        raise ValueError("shards must be positive")
    canary_arms = [arm for arm in arms if arm.startswith("codex-")] if canary_list else []
    if canary_arms and not launch.load_task_list(canary_list) <= launch.load_task_list(task_list):
        raise ValueError("the canary task list must be nested in the task list")
    divisor = cap_divisor or shards + (canary_shards if canary_arms else 0)
    exclude = {arm: canary_list for arm in canary_arms}
    per_arm = {arm: arm_slots(datasets, arm, task_list, exclude.get(arm), replicates, seed) for arm in arms}
    slots = [slot for arm in arms for slot in per_arm[arm]]
    again = [slot for arm in arms for slot in arm_slots(list(reversed(datasets)), arm, task_list, exclude.get(arm), replicates, seed)]
    if plan_digest(again) != plan_digest(slots):
        raise ValueError("slot plan is not reproducible from the same inputs")
    offsets, running = {}, 0
    for arm in arms:
        offsets[arm] = running
        running += len(per_arm[arm])
    include = []
    for index in range(shards):
        work = []
        for arm in arms:
            count = len(launch.shard_slots(per_arm[arm], f"{index}/{shards}", offsets[arm]))
            if count:
                work.append({"arm": arm, "offset": offsets[arm], "slots": count, "exclude": arm in exclude})
        if work:
            include.append({"shard": index, "shards": shards, "cap_divisor": divisor, "work": work,
                            "slots": sum(w["slots"] for w in work)})
    canary = None
    if canary_arms:
        canary = build_plan(datasets, canary_arms, canary_list, canary_shards, replicates, seed, cap_divisor=divisor)
    return {
        "digest": plan_digest(slots),
        "total_slots": len(slots),
        "arms": arms,
        "shards": shards,
        "cap_divisor": divisor,
        "replicates": replicates,
        "seed": seed,
        "include": include,
        "slots": [dict(zip(("condition", "replicate", "order", "project", "task_id", "mode"), slot_key(slot))) for slot in slots],
        "canary": canary,
    }


def matrix_json(include: list[dict[str, Any]]) -> str:
    return json.dumps({"include": [{**{k: v for k, v in item.items() if k != "work"}, "work": json.dumps(item["work"])}
                                   for item in include]}, separators=(",", ":"))


def plan_main(args: argparse.Namespace) -> int:
    plan = build_plan([Path(d) for d in args.dataset], args.arms.split(","), Path(args.task_list), args.shards,
                      args.replicates, args.seed, Path(args.canary_task_list) if args.canary_task_list else None,
                      args.canary_shards)
    Path(args.out).write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    canary = plan["canary"]
    print(f"digest={plan['digest']}\nslots={plan['total_slots']}\ncap_divisor={plan['cap_divisor']}\n"
          f"matrix={matrix_json(plan['include'])}\ncanary={'true' if canary else 'false'}\n"
          f"canary_slots={canary['total_slots'] if canary else 0}\ncanary_matrix={matrix_json(canary['include']) if canary else '{}'}")
    return 0


def ledger_usd(path: Path) -> tuple[float, float, int]:
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        (cap,) = db.execute("SELECT cap FROM settings WHERE id = 1").fetchone()
        (used,) = db.execute("SELECT COALESCE(SUM(COALESCE(actual, reserved)), 0) FROM attempts WHERE status != 'refused'").fetchone()
        (unknown,) = db.execute("SELECT COUNT(*) FROM attempts WHERE status = 'unknown'").fetchone()
    finally:
        db.close()
    return cap / MICROS, used / MICROS, unknown


def check_part(root: Path, prefix: str, plan: dict[str, Any], label: str) -> dict[str, Any]:
    """Collect one set of shard outputs (shard-* or canary-shard-*) and check it against its plan."""

    from catalog_steward.harbor.replay import replay_trial

    expected = {tuple(row[k] for k in ("condition", "replicate", "order", "project", "task_id", "mode")) for row in plan["slots"]}
    slots: list[launch.Slot] = []
    results: dict[str, list[dict[str, Any]]] = {}
    outs = sorted(path.parent for path in root.glob(f"{prefix}-*/*/plan.json"))
    mismatches, problems, trials = [], [], 0
    for out in outs:
        slots += [launch.Slot(**row) for row in json.loads((out / "plan.json").read_text(encoding="utf-8"))["slots"]]
        results.update(json.loads((out / "results.json").read_text(encoding="utf-8")))
        for trial in sorted(out.glob("jobs/*/*__*")):
            if not (trial / "result.json").is_file():
                continue
            trials += 1
            try:
                replay = replay_trial(trial)
            except Exception as exc:
                replay = {"match": False, "error": f"{type(exc).__name__}: {exc}"}
            if replay.get("match") is False or replay.get("grade_identical") is False:
                mismatches.append({"trial": str(trial.relative_to(root)), **{k: v for k, v in replay.items() if k != "grade"}})
    seen = {tuple(slot_key(slot)) for slot in slots}
    if len(seen) != len(slots):
        problems.append(f"{label}: duplicate slots across shards")
    digest = plan_digest(sorted(slots, key=lambda s: (plan["arms"].index(s.condition), s.replicate, s.order)))
    if digest != plan["digest"]:
        problems.append(f"{label}: executed plan digest {digest} != planned {plan['digest']}")
    if seen != expected:
        problems.append(f"{label}: {len(expected - seen)} planned slots never launched, {len(seen - expected)} unplanned")
    ledgers = [(ledger.parent.name, *ledger_usd(ledger)) for ledger in sorted(root.glob(f"{prefix}-*/ledger.sqlite"))]
    return {"slots": slots, "results": results, "mismatches": mismatches, "problems": problems, "trials": trials,
            "ledgers": ledgers, "outs": outs}


def merge_main(args: argparse.Namespace) -> int:
    root = Path(args.shards_dir)
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    parts = [check_part(root, "shard", plan, "main")]
    if plan.get("canary"):
        parts.append(check_part(root, "canary-shard", plan["canary"], "canary"))
    slots = [slot for part in parts for slot in part["slots"]]
    results = {name: rows for part in parts for name, rows in part["results"].items()}
    problems = [problem for part in parts for problem in part["problems"]]
    mismatches = [row for part in parts for row in part["mismatches"]]
    ledgers = [row for part in parts for row in part["ledgers"]]
    trials = sum(part["trials"] for part in parts)
    stale = None
    if getattr(args, "dataset", None):
        from catalog_steward import fingerprints

        stale = fingerprints.check([root], [Path(path) for path in args.dataset])
        problems += [f"fingerprints: {problem}" for problem in stale["problems"]]
        problems += [f"fingerprints: {row['condition']}/{row['project']}/{row['task_id']} r{row['replicate']} needs {row['action']} "
                     f"({'; '.join(row['reasons'])})" for row in stale["slots"] if row["action"] != "reuse"]
    table = launch.accounting(slots, results)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    launch.write_accounting(out_dir, table)
    total_used = sum(used for _, _, used, _ in ledgers)
    ceiling = args.cap_usd - args.key_spend_usd
    if total_used > ceiling + 1e-9:
        problems.append(f"ledger total ${total_used:.4f} exceeds ceiling ${ceiling:.4f}")
    if any(unknown for *_, unknown in ledgers):
        problems.append("a ledger has unknown-cost turns; reconcile with matrix_budget reconcile")
    if mismatches:
        problems.append(f"{len(mismatches)} offline replay mismatches")
    baseline = Path(__file__).with_name("health_baseline.json")
    facts = health.collect([out for part in parts for out in part["outs"]])
    unhealthy = health.gate(facts, strict=False)
    if unhealthy:
        problems.append(f"{len(unhealthy)} Codex trial(s) show a broken agent (sandbox error, too few turns, no successful tool call)")
    review = health.gate(facts)
    notes = {slot: why for slot, why in review.items() if slot not in unhealthy}
    agent_health = health.summarize(facts, json.loads(baseline.read_text(encoding="utf-8")))
    summary = {"plan_digest": plan["digest"], "planned_slots": len(slots), "trials_replayed": trials,
               "replay_mismatches": mismatches, "ledger": [
                   {"shard": shard, "cap_usd": cap, "used_usd": used, "unknown_turns": unknown} for shard, cap, used, unknown in ledgers],
               "ledger_total_usd": total_used, "ceiling_usd": ceiling, "accounting": table, "agent_health": agent_health,
               "unhealthy_trials": unhealthy, "agent_notes": notes, "fingerprints": stale and stale["counts"], "problems": problems}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out_dir / "summary.md").write_text(render(summary), encoding="utf-8")
    print(render(summary))
    return 1 if problems else 0


def render(summary: dict[str, Any]) -> str:
    lines = ["## Held-out matrix", "",
             f"- plan digest `{summary['plan_digest']}`, {summary['planned_slots']} planned slots, "
             f"{summary['trials_replayed']} trials replayed offline, {len(summary['replay_mismatches'])} mismatches",
             f"- ledger total ${summary['ledger_total_usd']:.4f} of ${summary['ceiling_usd']:.2f} ceiling",
             "", "| project | condition | planned | completed | failed | infra | missing | reward=1 | attempts |",
             "|---|---|---|---|---|---|---|---|---|"]
    for row in summary["accounting"]:
        lines.append(f"| {row['project']} | {row['condition']} | {row['planned']} | {row['completed']} | {row['failed']} | "
                     f"{row['infra_exhausted']} | {row['missing']} | {row['reward_1']} | {row['attempts']} |")
    lines += ["", health.render(summary["agent_health"]).rstrip()]
    if summary.get("agent_notes"):
        lines += ["", "Codex trials that finished without findings or not `completed` (not infra; scored as run):"]
        lines += [f"- {slot}: {'; '.join(why)}" for slot, why in summary["agent_notes"].items()]
    lines += ["", "Problems: " + ("none" if not summary["problems"] else "")] + [f"- {p}" for p in summary["problems"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--dataset", action="append", required=True)
    plan.add_argument("--task-list", required=True)
    plan.add_argument("--arms", required=True)
    plan.add_argument("--shards", type=int, required=True)
    plan.add_argument("--replicates", type=int, default=1)
    plan.add_argument("--seed", type=int, default=launch.SEED)
    plan.add_argument("--canary-task-list")
    plan.add_argument("--canary-shards", type=int, default=5)
    plan.add_argument("--out", required=True)
    gate = sub.add_parser("gate")
    gate.add_argument("--shards-dir", required=True)
    gate.add_argument("--baseline")
    gate.add_argument("--summary")
    merge = sub.add_parser("merge")
    merge.add_argument("--shards-dir", required=True)
    merge.add_argument("--plan", required=True)
    merge.add_argument("--out", required=True)
    merge.add_argument("--dataset", action="append", default=[],
                       help="current Harbor dataset root; when given, every shard result must carry matching fingerprints")
    merge.add_argument("--cap-usd", type=float, required=True)
    merge.add_argument("--key-spend-usd", type=float, required=True)
    args = parser.parse_args(argv)
    return {"plan": plan_main, "merge": merge_main, "gate": health.gate_main}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
