"""Per-arm tool use over the 104-task held-out bank, from the committed trial trajectories (read-only).

    PYTHONPATH=. uv run python -m experiments.analysis.full104.tool_usage

Each of the 832 accepted slots in experiments/results_final/full104/per_trial.csv is matched to its committed trial
directory (by run_id where the run record carries it, otherwise by the unique arm/task directory). Steward calls are
`tool_call` events in trajectory.jsonl; Codex calls are completed items (`command_execution` is the shell tool,
`file_change` is apply_patch). Shell programs use the F1 tokenizer, so one invocation counts once per program group.
Deterministic arms call no tools. Writes tool_usage.csv and tool_usage.md next to per_trial.csv.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from experiments.analysis.trajectories import shell_patterns

REPO = Path(__file__).resolve().parents[3]
RF = REPO / "experiments/results_final"
OUT = RF / "full104"
MODEL_ARMS = ["steward-eager-luna", "steward-selective-luna", "steward-toolsonly-luna", "steward-selective-sol",
              "codex-luna", "codex-sol"]
STEWARD_TOOLS = ["get_catalog_metadata", "get_dbt_schema", "get_model_sql", "get_compiled_sql", "get_sql_facts",
                 "get_manifest_node", "get_lineage", "get_change_diff", "read_project_file", "read_history",
                 "profile_model", "profile_column", "probe_key"]
SHELL_GROUPS = {
    "rg/grep": {"rg", "grep"},
    "cat/head/sed/tail/nl": {"cat", "head", "sed", "tail", "nl", "cut", "sort", "awk", "jq"},
    "ls/find/pwd": {"ls", "find", "pwd"},
    "python scripts": {"python -", "python -c", "python", "python3 -", "python3 -c"},
    "duckdb query": {"duckdb query"},
    "git": None,
}
CODEX_TOOLS = ["shell", *[f"shell:{g}" for g in SHELL_GROUPS], "apply_patch", "web_search", "mcp_tool_call"]


def slot_dirs() -> list[tuple[str, str, Path]]:
    by_key: dict[tuple[str, str], list[Path]] = defaultdict(list)
    by_run: dict[str, Path] = {}
    for record in RF.glob("*/trials/*/*/run_record.json"):
        trial = record.parent
        by_key[(trial.parent.name, trial.name)].append(trial)
        run_id = json.loads(record.read_text()).get("run_id")
        if run_id:
            by_run[run_id] = trial
    slots = []
    for row in csv.DictReader((OUT / "per_trial.csv").open()):
        trial = by_run.get(row["run_id"])
        if trial is None:
            candidates = by_key.get((row["arm"], row["task"]), [])
            if len(candidates) != 1:
                raise SystemExit(f"cannot resolve {row['arm']} {row['task']}: {len(candidates)} directories")
            trial = candidates[0]
        slots.append((row["arm"], row["task"], trial))
    return slots


def group(program: str) -> str | None:
    if program.startswith("git"):
        return "git"
    for name, members in SHELL_GROUPS.items():
        if members and program in members:
            return name
    return None


def trial_calls(arm: str, trial: Path) -> tuple[Counter, int]:
    calls: Counter = Counter()
    failed = 0
    for line in (trial / "trajectory.jsonl").read_text().splitlines():
        event = json.loads(line)
        if arm.startswith("steward"):
            if event.get("type") == "tool_call":
                calls[event.get("name")] += 1
            elif event.get("type") == "tool_result" and event.get("status") != "ok":
                failed += 1
            continue
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        kind = item.get("type")
        if kind == "command_execution":
            calls["shell"] += 1
            for name in {group(p) for p in shell_patterns(item.get("command", ""))} - {None}:
                calls[f"shell:{name}"] += 1
            if item.get("exit_code") not in (0, None):
                failed += 1
        elif kind == "file_change":
            calls["apply_patch"] += 1
        elif kind in {"web_search", "mcp_tool_call"}:
            calls[kind] += 1
    return calls, failed


def main() -> int:
    total: dict[str, Counter] = defaultdict(Counter)
    used: dict[str, Counter] = defaultdict(Counter)
    trials: Counter = Counter()
    failed: Counter = Counter()
    any_call: Counter = Counter()
    for arm, _task, trial in slot_dirs():
        if arm not in MODEL_ARMS:
            continue
        trials[arm] += 1
        calls, fails = trial_calls(arm, trial)
        failed[arm] += fails
        n_calls = sum(v for k, v in calls.items() if not k.startswith("shell:"))
        total[arm]["(all tools)"] += n_calls
        any_call[arm] += n_calls > 0
        for name, count in calls.items():
            total[arm][name] += count
            used[arm][name] += 1
    rows = []
    for tool in ["(all tools)", *STEWARD_TOOLS, *CODEX_TOOLS]:
        for arm in MODEL_ARMS:
            steward_tool = tool in STEWARD_TOOLS
            available = tool == "(all tools)" or steward_tool == arm.startswith("steward")
            if tool in {"web_search", "mcp_tool_call"}:
                available = False
            trials_using = any_call[arm] if tool == "(all tools)" else used[arm][tool]
            rows.append({"tool": tool, "arm": arm, "available": available, "trials": trials[arm],
                         "calls": total[arm][tool], "calls_per_trial": round(total[arm][tool] / trials[arm], 2),
                         "trials_using": trials_using})
    for arm in MODEL_ARMS:
        rows.append({"tool": "(failed calls)", "arm": arm, "available": True, "trials": trials[arm],
                     "calls": failed[arm], "calls_per_trial": round(failed[arm] / trials[arm], 2), "trials_using": ""})
    with (OUT / "tool_usage.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    lines = ["| tool | " + " | ".join(MODEL_ARMS) + " |", "|---|" + "---:|" * len(MODEL_ARMS)]
    for tool in dict.fromkeys(r["tool"] for r in rows):
        cells = []
        for arm in MODEL_ARMS:
            r = next(x for x in rows if x["tool"] == tool and x["arm"] == arm)
            if not r["available"]:
                cells.append("n/a")
            elif tool == "(failed calls)":
                cells.append(f"{r['calls']}")
            else:
                cells.append(f"{r['calls_per_trial']:.2f} ({r['trials_using']})")
        lines.append(f"| {tool} | " + " | ".join(cells) + " |")
    (OUT / "tool_usage.md").write_text(
        "Mean calls per trial (trials with at least one call, of 104); n/a = not available to the arm. "
        "Generated by experiments/analysis/full104/tool_usage.py.\n\n" + "\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
