"""Per-arm tool use over the 104-task held-out bank, from the committed trial trajectories (read-only).

    PYTHONPATH=. uv run python -m experiments.analysis.full104.tool_usage

Each of the 832 accepted slots in experiments/results_final/full104/per_trial.csv is matched to its committed trial
directory (by run_id where the run record carries it, otherwise by the unique arm/task directory). Steward calls are
`tool_call` events in trajectory.jsonl; Codex calls are completed items (`command_execution` is the shell tool,
`file_change` is apply_patch). Shell programs use the F1 tokenizer, so one invocation counts once per program group.
Deterministic arms call no tools. Writes tool_usage.csv and tool_usage.md next to per_trial.csv.

Returned volume (tool_volume.csv, tool_volume_summary.csv, tool_volume.md) is the UTF-8 byte length of the tool output
string as logged in the agent trajectory: the `content` of each steward `tool_result` event (the JSON evidence item, or
the error/deduplication note, exactly as sent back to the model), and the `aggregated_output` of each completed Codex
`command_execution` (combined stdout/stderr as the CLI logged it; `file_change` returns nothing and counts 0 bytes).
Initial context is the UTF-8 byte length of the first user message for steward arms (instruction plus eager bundle,
selective scope index, or nothing); the Codex prompt is not in its trajectory. The steward cross-check column
`retrieval_fetch_bytes` sums `bytes` of fetch events in trusted/steward/retrieval.jsonl (canonical JSON of the
evidence item, sort_keys, without the transport wrapper).
"""
from __future__ import annotations

import csv
import json
import statistics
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


def nbytes(text: str | None) -> int:
    return len((text or "").encode("utf-8"))


def trial_volume(arm: str, trial: Path) -> tuple[dict[str, list[int]], int | None, int | None]:
    sizes: dict[str, list[int]] = defaultdict(list)
    initial = None
    for line in (trial / "trajectory.jsonl").read_text().splitlines():
        event = json.loads(line)
        if arm.startswith("steward"):
            if event.get("type") == "user" and initial is None:
                initial = nbytes(event.get("content"))
            elif event.get("type") == "tool_result":
                size = nbytes(event.get("content"))
                sizes[event.get("name")].append(size)
                sizes["(all tools)"].append(size)
            continue
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        kind = item.get("type")
        if kind == "command_execution":
            size = nbytes(item.get("aggregated_output"))
            sizes["shell"].append(size)
            sizes["(all tools)"].append(size)
            for name in {group(p) for p in shell_patterns(item.get("command", ""))} - {None}:
                sizes[f"shell:{name}"].append(size)
        elif kind == "file_change":
            sizes["apply_patch"].append(0)
            sizes["(all tools)"].append(0)
    fetched = None
    log = trial / "trusted/steward/retrieval.jsonl"
    if arm.startswith("steward") and log.exists():
        fetched = 0
        for line in log.read_text().splitlines():
            event = json.loads(line)
            if event.get("phase") == "fetch":
                fetched += int(event.get("bytes") or 0)
    return sizes, initial, fetched


def write_volume(slots: list[tuple[str, str, Path]]) -> None:
    sizes: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    per_trial: dict[str, list[dict[str, int]]] = defaultdict(list)
    for arm, _task, trial in slots:
        if arm not in MODEL_ARMS:
            continue
        calls, fails = trial_calls(arm, trial)
        volume, initial, fetched = trial_volume(arm, trial)
        for tool, values in volume.items():
            sizes[arm][tool].extend(values)
        per_trial[arm].append({
            "calls": sum(v for k, v in calls.items() if not k.startswith("shell:")), "failed": fails,
            "initial": initial, "returned": sum(volume["(all tools)"]), "fetched": fetched})
    rows = []
    for tool in ["(all tools)", *STEWARD_TOOLS, *CODEX_TOOLS]:
        for arm in MODEL_ARMS:
            values = sizes[arm].get(tool, [])
            n = len(per_trial[arm])
            rows.append({
                "tool": tool, "arm": arm, "trials": n, "calls": len(values),
                "mean_bytes_per_call": round(statistics.mean(values)) if values else "",
                "median_bytes_per_call": round(statistics.median(values)) if values else "",
                "max_bytes_per_call": max(values) if values else "",
                "mean_bytes_per_trial": round(sum(values) / n) if n else ""})
    steward_arms = [arm for arm in MODEL_ARMS if arm.startswith("steward")]
    for tool in ["(all tools)", *STEWARD_TOOLS]:
        values = [v for arm in steward_arms for v in sizes[arm].get(tool, [])]
        n = sum(len(per_trial[arm]) for arm in steward_arms)
        rows.append({
            "tool": tool, "arm": "steward-pooled", "trials": n, "calls": len(values),
            "mean_bytes_per_call": round(statistics.mean(values)) if values else "",
            "median_bytes_per_call": round(statistics.median(values)) if values else "",
            "max_bytes_per_call": max(values) if values else "",
            "mean_bytes_per_trial": round(sum(values) / n) if n else ""})
    with (OUT / "tool_volume.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = []
    for arm in MODEL_ARMS:
        trials = per_trial[arm]
        n = len(trials)
        calls = [t["calls"] for t in trials]
        initial = [t["initial"] for t in trials if t["initial"] is not None]
        fetched = [t["fetched"] for t in trials if t["fetched"] is not None]
        returned = sum(t["returned"] for t in trials) / n
        initial_mean = statistics.mean(initial) if initial else None
        summary.append({
            "arm": arm, "trials": n,
            "initial_bytes_mean": round(initial_mean) if initial else "",
            "initial_bytes_median": round(statistics.median(initial)) if initial else "",
            "calls_per_trial_mean": round(sum(calls) / n, 2), "calls_per_trial_median": statistics.median(calls),
            "returned_bytes_per_trial": round(returned),
            "returned_bytes_per_trial_median": round(statistics.median(t["returned"] for t in trials)),
            "returned_bytes_per_call": round(sum(t["returned"] for t in trials) / sum(calls)) if sum(calls) else "",
            "total_bytes_per_trial": round(initial_mean + returned) if initial else "",
            "failed_calls": sum(t["failed"] for t in trials),
            "failed_share": round(sum(t["failed"] for t in trials) / sum(calls), 3) if sum(calls) else "",
            "calls_returning_over_1mb": sum(v >= 1_000_000 for v in sizes[arm]["(all tools)"]),
            "retrieval_fetch_bytes_per_trial": round(sum(fetched) / len(fetched)) if fetched else "",
            "retrieval_logs": len(fetched)})
    with (OUT / "tool_volume_summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    def kb(value: object) -> str:
        return "--" if value == "" else f"{value / 1000:.1f}"

    columns = [*MODEL_ARMS, "steward-pooled"]
    lines = ["| tool | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]
    for tool in dict.fromkeys(r["tool"] for r in rows):
        cells = [next((x for x in rows if x["tool"] == tool and x["arm"] == arm), None) for arm in columns]
        if not any(c and c["calls"] for c in cells):
            continue
        lines.append(f"| {tool} | " + " | ".join(kb(c["mean_bytes_per_call"]) if c else "--" for c in cells) + " |")
    lines += ["", "| per arm | " + " | ".join(MODEL_ARMS) + " |", "|---|" + "---:|" * len(MODEL_ARMS)]
    for key in ["initial_bytes_mean", "returned_bytes_per_trial", "returned_bytes_per_trial_median", "total_bytes_per_trial",
                "retrieval_fetch_bytes_per_trial", "returned_bytes_per_call"]:
        lines.append(f"| {key} (KB) | " + " | ".join(kb(s[key]) for s in summary) + " |")
    for key in ["calls_per_trial_mean", "calls_per_trial_median", "failed_calls", "failed_share",
                "calls_returning_over_1mb"]:
        lines.append(f"| {key} | " + " | ".join(str(s[key]) for s in summary) + " |")
    (OUT / "tool_volume.md").write_text(
        "Mean KB (1 KB = 1000 UTF-8 bytes) returned per call, by tool, over calls that happened; then per-arm volume "
        "over all 104 trials. Generated by experiments/analysis/full104/tool_usage.py (definitions in its docstring)."
        "\n\n" + "\n".join(lines) + "\n")
    print("\n".join(lines))


def main() -> int:
    total: dict[str, Counter] = defaultdict(Counter)
    used: dict[str, Counter] = defaultdict(Counter)
    trials: Counter = Counter()
    failed: Counter = Counter()
    any_call: Counter = Counter()
    slots = slot_dirs()
    for arm, _task, trial in slots:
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
    write_volume(slots)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
