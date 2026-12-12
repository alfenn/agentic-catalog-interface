"""Agent-health checks for evaluation Harbor runs (canary gate and merge summary).

A trial can finish "completed" while the agent could not work at all (a broken sandbox gives empty findings that
look like a clean review). The gate refuses to continue unless every Codex trial shows real model turns and real,
successful tool calls and no sandbox error.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import mean
from typing import Any

SANDBOX_ERROR = re.compile(r"bwrap: |No permissions to create a new namespace|Operation not permitted.*namespace", re.I)
MIN_TURNS = 2
FAR_BELOW = 0.5


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def command_items(events_text: str) -> list[dict[str, Any]]:
    items = []
    for line in events_text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item.get("type") == "command_execution":
            items.append(item)
    return items


def trial_task_key(trial: Path) -> dict[str, Any]:
    task = ((_json(trial / "config.json") or {}).get("task") or {}).get("path")
    return (_json(Path(task) / "tests/key.json") if task else None) or {}


def trial_facts(trial: Path, row: dict[str, Any]) -> dict[str, Any]:
    events = trial / "trusted/codex_events.jsonl"
    items = command_items(events.read_text(encoding="utf-8", errors="replace")) if events.is_file() else []
    plan = _json(trial / "agent/plan.json") or {}
    key = trial_task_key(trial)
    relay = row.get("relay") or {}
    return {
        "status": row.get("status"),
        "turns": relay.get("turn_count", (row.get("usage") or {}).get("turns")),
        "tool_calls": len(items),
        "ok_tool_calls": sum(1 for item in items if item.get("exit_code") == 0),
        "sandbox_errors": sum(1 for item in items if SANDBOX_ERROR.search(str(item.get("aggregated_output") or ""))),
        "findings": len(plan.get("findings") or []),
        "clean": key.get("family") == "clean" or (key and not key.get("required_findings")),
        "cost_usd": (row.get("usage") or {}).get("cost_usd"),
    }


def trial_problems(facts: dict[str, Any]) -> list[str]:
    """Signs the agent could not work at all. An empty plan or a model-side failure is a result, not a broken agent."""

    problems = []
    if facts["status"] == "infra_error":
        problems.append("status infra_error")
    if (facts["turns"] or 0) < MIN_TURNS:
        problems.append(f"{facts['turns']} model turn(s), need >= {MIN_TURNS}")
    if facts["ok_tool_calls"] < 1:
        problems.append("no command_execution with exit_code 0")
    if facts["sandbox_errors"]:
        problems.append(f"{facts['sandbox_errors']} sandbox error(s) in command output")
    return problems


def trial_notes(facts: dict[str, Any]) -> list[str]:
    notes = []
    if facts["status"] not in ("completed", "infra_error"):
        notes.append(f"status {facts['status']}")
    if not facts["findings"] and not facts["clean"]:
        notes.append("empty plan on a task that is not clean")
    return notes


def collect(out_dirs: list[Path]) -> dict[str, dict[str, Any]]:
    """slot name -> facts, from launcher output dirs (results.json plus the final attempt's trial dir)."""

    found = {}
    for out in out_dirs:
        results = _json(out / "results.json") or {}
        for slot, rows in results.items():
            row = rows[-1]
            trials = sorted((out / "jobs").glob(f"{slot}__a{row.get('attempt', 1)}/*__*")) if row.get("attempt") else []
            facts = trial_facts(trials[0], row) if trials else trial_facts(out / "_none", row)
            facts["condition"] = slot.split("__")[1]
            found[slot] = facts
    return found


def gate(facts: dict[str, dict[str, Any]], arms_prefix: str = "codex-") -> dict[str, list[str]]:
    failures = {}
    for slot, fact in sorted(facts.items()):
        if not fact["condition"].startswith(arms_prefix):
            continue
        problems = trial_problems(fact)
        if problems:
            failures[slot] = problems
    return failures


def notes(facts: dict[str, dict[str, Any]], arms_prefix: str = "codex-") -> dict[str, list[str]]:
    return {slot: found for slot, fact in sorted(facts.items())
            if fact["condition"].startswith(arms_prefix) and (found := trial_notes(fact))}


def summarize(facts: dict[str, dict[str, Any]], baseline: dict[str, Any] | None = None) -> dict[str, Any]:
    arms: dict[str, dict[str, Any]] = {}
    for fact in facts.values():
        arms.setdefault(fact["condition"], []).append(fact)
    table = {}
    for arm, rows in sorted(arms.items()):
        turns = [row["turns"] for row in rows if row["turns"] is not None]
        entry = {"trials": len(rows), "mean_turns": mean(turns) if turns else None,
                 "mean_tool_calls": mean(row["tool_calls"] for row in rows),
                 "sandbox_errors": sum(row["sandbox_errors"] for row in rows),
                 "informational": sum(1 for row in rows if trial_notes(row)) if arm.startswith("codex-") else None,
                 "unhealthy_trials": sum(1 for row in rows if trial_problems(row)) if arm.startswith("codex-") else None,
                 "flags": []}
        reference = (baseline or {}).get(arm)
        if reference:
            for metric, observed in (("turns", entry["mean_turns"]), ("tool_calls", entry["mean_tool_calls"])):
                if observed is not None and observed < FAR_BELOW * reference[metric]:
                    entry["flags"].append(f"mean {metric} {observed:.1f} is far below the dev pilot's {reference[metric]}")
        table[arm] = entry
    return table


def render(table: dict[str, Any]) -> str:
    lines = ["### Agent health", "", "| arm | trials | mean turns | mean tool calls | sandbox errors | unhealthy | empty/failed (info) | flags |",
             "|---|---|---|---|---|---|---|---|"]
    for arm, e in table.items():
        turns = "-" if e["mean_turns"] is None else f"{e['mean_turns']:.1f}"
        lines.append(f"| {arm} | {e['trials']} | {turns} | {e['mean_tool_calls']:.1f} | {e['sandbox_errors']} | "
                     f"{'-' if e['unhealthy_trials'] is None else e['unhealthy_trials']} | {'-' if e['informational'] is None else e['informational']} | {'; '.join(e['flags']) or 'none'} |")
    return "\n".join(lines) + "\n"


def gate_main(args) -> int:
    outs = sorted(path.parent for path in Path(args.shards_dir).glob("canary-shard-*/*/results.json"))
    facts = collect(outs)
    failures = gate(facts)
    table = summarize(facts, _json(Path(args.baseline)) if args.baseline else None)
    text = render(table)
    if not facts or not any(f["condition"].startswith("codex-") for f in facts.values()):
        failures["canary"] = ["no Codex canary trials found"]
    text += "\nCanary gate: " + ("PASS\n" if not failures else "FAIL\n")
    for slot, problems in failures.items():
        text += f"- {slot}: {'; '.join(problems)}\n"
    print(text)
    if args.summary:
        Path(args.summary).write_text(text, encoding="utf-8")
    return 1 if failures else 0
