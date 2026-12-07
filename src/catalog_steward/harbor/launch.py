"""Run launcher for the final matrix: seeded blocked order, per-slot attempts, infra-only retries, accounting.

``python -m catalog_steward.harbor.launch run --dataset .artifacts/harbor/helixops_saas --condition
steward-selective-luna --replicates 3 --concurrency 4 --out .runs/final/<name>`` plans one slot per
(task, replicate), shuffles tasks within each replicate block with the recorded seed, and runs each
slot attempt as its own fresh Harbor trial (one ``harbor run -p <task>`` job, cache off, environment
deleted afterwards). Only ``infra_error`` attempts are retried, at most twice, each attempt keeping
its own run record. ``accounting.csv`` reports planned/completed/failed/missing per project and arm.

``preflight`` runs the same path on dev tasks and reports tokens, cost, wall time and disk per trial.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from catalog_steward.config import REPO_ROOT
from catalog_steward.harbor.replay import build_run_record, replay_trial

AGENTS = "catalog_steward.harbor.agents"
SEED = 20261203
MAX_RETRIES = 2


def condition_args(condition: str, overlay: Path | None) -> list[str]:
    """Harbor agent arguments for one INTERFACES.md section 7 condition."""

    steward = {
        "steward-eager-luna": ("eager", "openai/gpt-6-luna", "low"),
        "steward-toolsonly-luna": ("toolsonly", "openai/gpt-6-luna", "low"),
        "steward-selective-luna": ("selective", "openai/gpt-6-luna", "low"),
        "steward-selective-sol": ("selective", "openai/gpt-6.1-sol", "medium"),
    }
    if condition in steward:
        arm, model, effort = steward[condition]
        return ["--agent", f"{AGENTS}:StewardAgent", "--ak", f"arm={arm}", "--ak", f"model={model}",
                "--ak", f"effort={effort}", "--ak", f"condition={condition}"]
    if condition in {"codex-luna", "codex-sol"}:
        if overlay is None:
            raise ValueError("Codex conditions need the Codex compose overlay")
        return ["--agent", f"{AGENTS}:CodexAgent", "--ak", f"condition={condition}",
                "--extra-docker-compose", str(overlay)]
    if condition in {"ci-rules", "gx-only"}:
        return ["--agent", f"{AGENTS}:ComparatorAgent", "--ak", f"arm={condition}"]
    if condition == "empty-plan":
        return ["--agent", f"{AGENTS}:EmptyPlanAgent"]
    if condition in {"oracle", "nop"}:
        return ["--agent", condition]
    raise ValueError(f"unknown condition {condition!r}")


@dataclass(frozen=True)
class Slot:
    project: str
    task_id: str
    task_dir: str
    condition: str
    replicate: int
    order: int

    @property
    def name(self) -> str:
        return f"{self.task_id}__{self.condition}__r{self.replicate}"


def discover_tasks(dataset: Path) -> list[Path]:
    return sorted(path for path in dataset.iterdir() if (path / "task.toml").is_file())


def plan_slots(dataset: Path, condition: str, replicates: int, seed: int = SEED) -> list[Slot]:
    """Blocked by replicate; tasks shuffled within each block by a seed derived from (seed, condition, block)."""

    tasks = discover_tasks(dataset)
    slots, order = [], 0
    for replicate in range(1, replicates + 1):
        block = list(tasks)
        random.Random(f"{seed}:{condition}:{dataset.name}:{replicate}").shuffle(block)
        for task_dir in block:
            public = json.loads((task_dir / "environment/workspace/task.json").read_text(encoding="utf-8"))
            slots.append(Slot(public["project"], public["task_id"], str(task_dir), condition, replicate, order))
            order += 1
    return slots


def _key_meta(task_dir: Path) -> tuple[str, str]:
    from catalog_steward import records

    key = json.loads((task_dir / "tests/key.json").read_text(encoding="utf-8"))
    return str(key.get("task_revision", "1")), records.input_hash(task_dir / "environment")


class Launcher:
    def __init__(self, out: Path, *, overlay: Path | None, harbor: str, extra_args: list[str]):
        self.out = out
        self.overlay = overlay
        self.harbor = harbor
        self.extra_args = extra_args
        self.lock = threading.Lock()
        (out / "jobs").mkdir(parents=True, exist_ok=True)
        (out / "records").mkdir(exist_ok=True)

    def log(self, row: dict[str, Any]) -> None:
        with self.lock, (self.out / "attempts.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": time.time(), **row}, sort_keys=True) + "\n")

    def run_attempt(self, slot: Slot, attempt: int, retry_of: str | None) -> dict[str, Any]:
        task_dir = Path(slot.task_dir)
        revision, input_hash = _key_meta(task_dir)
        job = f"{slot.name}__a{attempt}"
        job_dir = self.out / "jobs" / job
        if job_dir.exists():
            shutil.rmtree(job_dir)
        command = [
            self.harbor, "run", "-p", str(task_dir), "-o", str(self.out / "jobs"), "--job-name", job,
            "-n", "1", "-k", "1", "--max-retries", "0", "-y", "-q", "--delete",
            *condition_args(slot.condition, self.overlay),
            *self.extra_args,
        ]
        if not command[command.index("--agent") + 1] in {"oracle", "nop"}:
            command += ["--ak", f"replicate={slot.replicate}", "--ak", f"attempt={attempt}",
                        "--ak", f"task_revision={revision}", "--ak", f"input_hash={input_hash}"]
        started = time.time()
        self.log({"event": "start", "slot": slot.name, "attempt": attempt, "argv": command})
        process = subprocess.run(command, capture_output=True, text=True, cwd=self.out, check=False)
        (self.out / "jobs" / f"{job}.log").write_text(process.stdout[-50_000:] + process.stderr[-50_000:], encoding="utf-8")
        trials = [path for path in job_dir.glob("*__*") if path.is_dir()] if job_dir.is_dir() else []
        record: dict[str, Any]
        if len(trials) != 1:
            record = {"status": "infra_error", "error": f"harbor produced {len(trials)} trials (exit {process.returncode})",
                      "run_id": None, "reward": None}
            replay = None
        else:
            trial = trials[0]
            record = build_run_record(trial, condition=slot.condition, replicate=slot.replicate, attempt=attempt,
                                      retry_of=retry_of)
            (trial / "run_record.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            try:
                replay = replay_trial(trial)
                replay.pop("grade", None)
            except Exception as exc:
                replay = {"match": False, "error": f"{type(exc).__name__}: {exc}"}
            if record["status"] != "infra_error" and replay and not replay.get("match"):
                record["diagnostics"]["replay_mismatch"] = replay
        if record.get("run_id"):
            (self.out / "records" / f"{record['run_id']}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        disk = sum(path.stat().st_size for path in job_dir.rglob("*") if path.is_file()) if job_dir.is_dir() else 0
        row = {"event": "end", "slot": slot.name, "attempt": attempt, "status": record["status"], "reward": record.get("reward"),
               "run_id": record.get("run_id"), "retry_of": retry_of, "wall_sec": round(time.time() - started, 1),
               "disk_bytes": disk, "harbor_exit": process.returncode, "replay_match": (replay or {}).get("match"),
               "usage": record.get("usage"), "error": record.get("error")}
        self.log(row)
        return row

    def run_slot(self, slot: Slot) -> list[dict[str, Any]]:
        rows, retry_of = [], None
        for attempt in range(1, MAX_RETRIES + 2):
            row = self.run_attempt(slot, attempt, retry_of)
            rows.append(row)
            if row["status"] != "infra_error":
                break
            retry_of = row["run_id"]
        return rows


def accounting(slots: list[Slot], results: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    table: dict[tuple[str, str], dict[str, Any]] = {}
    for slot in slots:
        cell = table.setdefault((slot.project, slot.condition), {
            "project": slot.project, "condition": slot.condition, "planned": 0, "completed": 0, "failed": 0,
            "infra_exhausted": 0, "missing": 0, "reward_1": 0, "attempts": 0, "retries": 0, "statuses": {}})
        cell["planned"] += 1
        rows = results.get(slot.name, [])
        cell["attempts"] += len(rows)
        cell["retries"] += max(len(rows) - 1, 0)
        if not rows:
            cell["missing"] += 1
            continue
        final = rows[-1]
        cell["statuses"][final["status"]] = cell["statuses"].get(final["status"], 0) + 1
        if final["status"] == "infra_error":
            cell["infra_exhausted"] += 1
        elif final["status"] == "completed":
            cell["completed"] += 1
        else:
            cell["failed"] += 1
        cell["reward_1"] += int(final.get("reward") == 1)
    rows = list(table.values())
    for row in rows:
        row["statuses"] = json.dumps(row["statuses"], sort_keys=True)
    return rows


def write_accounting(out: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    with (out / "accounting.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def execute(args: argparse.Namespace) -> dict[str, Any]:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    overlay = None
    if args.condition.startswith("codex-"):
        from catalog_steward.harbor.codex import compose_overlay

        overlay = compose_overlay(out / "codex-overlay.yaml")
    slots = []
    for dataset in args.dataset:
        slots += plan_slots(Path(dataset).resolve(), args.condition, args.replicates, args.seed)
    if args.limit:
        slots = slots[: args.limit]
    (out / "plan.json").write_text(json.dumps({"seed": args.seed, "condition": args.condition, "replicates": args.replicates,
                                               "slots": [asdict(slot) for slot in slots]}, indent=2) + "\n", encoding="utf-8")
    launcher = Launcher(out, overlay=overlay, harbor=args.harbor, extra_args=args.harbor_arg or [])
    results: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        for slot, rows in zip(slots, pool.map(launcher.run_slot, slots)):
            results[slot.name] = rows
            write_accounting(out, accounting(slots, results))
    table = accounting(slots, results)
    write_accounting(out, table)
    return {"out": str(out), "slots": len(slots), "accounting": table, "results": results}


def preflight_summary(results: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    rows = [row for attempts in results.values() for row in attempts]
    def stats(values: list[float]) -> dict[str, float | None]:
        values = [value for value in values if value is not None]
        return {"n": len(values), "mean": sum(values) / len(values) if values else None, "max": max(values) if values else None}
    usage = [row.get("usage") or {} for row in rows]
    return {
        "trials": len(rows),
        "wall_sec": stats([row["wall_sec"] for row in rows]),
        "disk_bytes": stats([row["disk_bytes"] for row in rows]),
        "cost_usd": stats([u.get("cost_usd") for u in usage]),
        "input_tokens": stats([u.get("input_tokens") for u in usage]),
        "output_tokens": stats([u.get("output_tokens") for u in usage]),
        "statuses": sorted({row["status"] for row in rows}),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Launch Harbor runs for one condition with accounting")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "preflight", "plan"):
        command = sub.add_parser(name)
        command.add_argument("--dataset", action="append", required=True, help="flat Harbor dataset root (repeatable)")
        command.add_argument("--condition", required=True)
        command.add_argument("--replicates", type=int, default=3 if name == "run" else 1)
        command.add_argument("--concurrency", type=int, default=2)
        command.add_argument("--seed", type=int, default=SEED)
        command.add_argument("--limit", type=int, default=0)
        command.add_argument("--out", type=Path, default=REPO_ROOT / ".runs/harbor" / time.strftime("%Y%m%dT%H%M%S"))
        command.add_argument("--harbor", default=shutil.which("harbor") or str(Path(sys.executable).with_name("harbor")))
        command.add_argument("--harbor-arg", action="append", help="extra argument passed to harbor run")
    args = parser.parse_args(argv)
    if args.command == "plan":
        slots = []
        for dataset in args.dataset:
            slots += plan_slots(Path(dataset).resolve(), args.condition, args.replicates, args.seed)
        print(json.dumps([asdict(slot) for slot in slots], indent=2))
        return 0
    summary = execute(args)
    report = {"out": summary["out"], "slots": summary["slots"], "accounting": summary["accounting"]}
    if args.command == "preflight":
        report["preflight"] = preflight_summary(summary["results"])
        (Path(summary["out"]) / "preflight.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
