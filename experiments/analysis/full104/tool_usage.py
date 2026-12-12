"""Per-arm tool use over the 104-task evaluation bank, from the committed trial trajectories (read-only).

    PYTHONPATH=. uv run --group report python -m experiments.analysis.full104.tool_usage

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

Token columns count the same strings with tiktoken o200k_base (the gpt-6 tokenizer is not public). tool_token_check.json
checks it against provider input_tokens in the steward LM ledgers and fits each model's realized price per million
fresh, cached and output tokens by least squares of ledger cost_usd on those token counts; the *_usd_per_trial columns
price the measured tokens once at the fresh-input price of the arm's model. billed_* columns are provider-reported input
over all model calls (steward ledger rows; Codex turn.completed usage).
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import tiktoken

from experiments.analysis.trajectories import shell_patterns

REPO = Path(__file__).resolve().parents[3]
RF = REPO / "experiments/results_final"
OUT = RF / "full104"
ENCODING = tiktoken.get_encoding("o200k_base")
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
        if record.parts[-5].startswith("codex_telemetry_"):
            continue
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


def measure(text: str | None) -> tuple[int, int]:
    text = text or ""
    return len(text.encode("utf-8")), len(ENCODING.encode(text, disallowed_special=()))


def trial_volume(arm: str, trial: Path) -> dict:
    sizes: dict[str, list[tuple[int, int]]] = defaultdict(list)
    initial = None
    billed = {"input": 0, "cached": 0}
    for line in (trial / "trajectory.jsonl").read_text().splitlines():
        event = json.loads(line)
        if arm.startswith("steward"):
            if event.get("type") == "user" and initial is None:
                initial = measure(event.get("content"))
            elif event.get("type") == "tool_result":
                size = measure(event.get("content"))
                sizes[event.get("name")].append(size)
                sizes["(all tools)"].append(size)
            continue
        if event.get("type") == "turn.completed":
            usage = event.get("usage") or {}
            billed["input"] += int(usage.get("input_tokens") or 0)
            billed["cached"] += int(usage.get("cached_input_tokens") or 0)
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        kind = item.get("type")
        if kind == "command_execution":
            size = measure(item.get("aggregated_output"))
            sizes["shell"].append(size)
            sizes["(all tools)"].append(size)
            for name in {group(p) for p in shell_patterns(item.get("command", ""))} - {None}:
                sizes[f"shell:{name}"].append(size)
        elif kind == "file_change":
            sizes["apply_patch"].append((0, 0))
            sizes["(all tools)"].append((0, 0))
    fetched = None
    log = trial / "trusted/steward/retrieval.jsonl"
    if arm.startswith("steward") and log.exists():
        fetched = 0
        for line in log.read_text().splitlines():
            event = json.loads(line)
            if event.get("phase") == "fetch":
                fetched += int(event.get("bytes") or 0)
    for row in ledger(trial):
        billed["input"] += int(row.get("input_tokens") or 0)
        billed["cached"] += int(row.get("cached_tokens") or 0)
    return {"sizes": sizes, "initial": initial, "fetched": fetched, "billed": billed}


def ledger(trial: Path) -> list[dict]:
    path = trial / "trusted/lm/ledger.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    n = len(vector)
    rows = [matrix[i][:] + [vector[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(n):
            if r != col:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    return [rows[i][n] / rows[i][i] for i in range(n)]


def token_check(slots: list[tuple[str, str, Path]]) -> dict:
    """Realized prices per model (least squares of ledger cost_usd on fresh, cached and output tokens) and a check of
    the o200k_base proxy against provider input_tokens on steward calls."""

    by_model: dict[str, list[dict]] = defaultdict(list)
    offsets: list[int] = []
    pairs: list[tuple[int, int]] = []
    for arm, _task, trial in slots:
        if not arm.startswith("steward"):
            continue
        rows = ledger(trial)
        for row in rows:
            by_model[row["model"]].append(row)
        events = [json.loads(line) for line in (trial / "trajectory.jsonl").read_text().splitlines()]
        if not rows or events[0].get("type") != "user":
            continue
        offsets.append(rows[0]["input_tokens"] - measure(events[0]["content"])[1])
        added: list[int] = []
        for event in events[1:]:
            if event["type"] == "assistant":
                added.append(measure(event["content"])[1])
            elif event["type"] == "tool_result" and added:
                added[-1] += measure(f"TOOL_RESULT {event['name']} [{event['status']}]\n{event['content']}")[1]
            elif event["type"] == "user" and added:
                added[-1] += measure(event["content"])[1]
        if len(rows) == len(added):
            pairs += [(added[k], rows[k + 1]["input_tokens"] - rows[k]["input_tokens"]) for k in range(len(rows) - 1)]
    prices = {}
    for model, rows in sorted(by_model.items()):
        features = [[r["input_tokens"] - r.get("cached_tokens", 0), r.get("cached_tokens", 0), r["output_tokens"]]
                    for r in rows]
        costs = [float(r["cost_usd"]) for r in rows]
        gram = [[sum(f[i] * f[j] for f in features) for j in range(3)] for i in range(3)]
        moment = [sum(f[i] * c for f, c in zip(features, costs)) for i in range(3)]
        coef = solve(gram, moment)
        residual = max(abs(c - sum(a * b for a, b in zip(coef, f))) for f, c in zip(features, costs))
        input_tokens = sum(f[0] + f[1] for f in features)
        prices[model.rsplit("/", 1)[-1]] = {
            "ledger_rows": len(rows), "fresh_input_usd_per_mtok": round(coef[0] * 1e6, 4),
            "cached_input_usd_per_mtok": round(coef[1] * 1e6, 4), "output_usd_per_mtok": round(coef[2] * 1e6, 4),
            "max_abs_residual_usd": residual, "cached_share_of_input": round(sum(f[1] for f in features) / input_tokens, 3)}
    return {
        "tokenizer": "tiktoken o200k_base",
        "first_call": {"trials": len(offsets), "provider_minus_tiktoken_min": min(offsets),
                       "provider_minus_tiktoken_max": max(offsets),
                       "note": "constant offset = system prompt with tool schemas plus message framing"},
        "later_calls": {"pairs": len(pairs), "provider_delta_tokens": sum(p[1] for p in pairs),
                        "tiktoken_tokens": sum(p[0] for p in pairs),
                        "median_overhead_per_pair": statistics.median(p[1] - p[0] for p in pairs),
                        "share_of_pairs_with_overhead_10": round(sum(p[1] - p[0] == 10 for p in pairs) / len(pairs), 3),
                        "note": "delta of provider input_tokens between consecutive calls vs tiktoken of the assistant "
                                "reply plus the TOOL_RESULT message added between them"},
        "prices": prices}


def arm_model(arm: str) -> str:
    return "gpt-6.1-sol" if arm.endswith("sol") else "gpt-6-luna"


def stats(values: list[tuple[int, int]], n: int, index: int) -> dict:
    items = [v[index] for v in values]
    return {"mean": round(statistics.mean(items)) if items else "", "median": round(statistics.median(items)) if items else "",
            "max": max(items) if items else "", "per_trial": round(sum(items) / n) if n else ""}


def write_volume(slots: list[tuple[str, str, Path]]) -> None:
    check = token_check(slots)
    (OUT / "tool_token_check.json").write_text(json.dumps(check, indent=2) + "\n")
    prices = check["prices"]
    sizes: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(lambda: defaultdict(list))
    per_trial: dict[str, list[dict]] = defaultdict(list)
    for arm, _task, trial in slots:
        if arm not in MODEL_ARMS:
            continue
        calls, fails = trial_calls(arm, trial)
        volume = trial_volume(arm, trial)
        for tool, values in volume["sizes"].items():
            sizes[arm][tool].extend(values)
        returned = volume["sizes"]["(all tools)"]
        per_trial[arm].append({
            "calls": sum(v for k, v in calls.items() if not k.startswith("shell:")), "failed": fails,
            "initial": volume["initial"], "returned": sum(v[0] for v in returned),
            "returned_tokens": sum(v[1] for v in returned), "fetched": volume["fetched"], "billed": volume["billed"]})

    def row(tool: str, arm: str, values: list[tuple[int, int]], n: int) -> dict:
        b, t = stats(values, n, 0), stats(values, n, 1)
        return {"tool": tool, "arm": arm, "trials": n, "calls": len(values),
                "mean_bytes_per_call": b["mean"], "median_bytes_per_call": b["median"],
                "max_bytes_per_call": b["max"], "mean_bytes_per_trial": b["per_trial"],
                "mean_tokens_per_call": t["mean"], "median_tokens_per_call": t["median"],
                "max_tokens_per_call": t["max"], "mean_tokens_per_trial": t["per_trial"]}

    rows = [row(tool, arm, sizes[arm].get(tool, []), len(per_trial[arm]))
            for tool in ["(all tools)", *STEWARD_TOOLS, *CODEX_TOOLS] for arm in MODEL_ARMS]
    steward_arms = [arm for arm in MODEL_ARMS if arm.startswith("steward")]
    for tool in ["(all tools)", *STEWARD_TOOLS]:
        rows.append(row(tool, "steward-pooled", [v for arm in steward_arms for v in sizes[arm].get(tool, [])],
                        sum(len(per_trial[arm]) for arm in steward_arms)))
    with (OUT / "tool_volume.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = []
    for arm in MODEL_ARMS:
        trials = per_trial[arm]
        n = len(trials)
        calls = [t["calls"] for t in trials]
        initial = [t["initial"][0] for t in trials if t["initial"] is not None]
        initial_tokens = [t["initial"][1] for t in trials if t["initial"] is not None]
        fetched = [t["fetched"] for t in trials if t["fetched"] is not None]
        returned = sum(t["returned"] for t in trials) / n
        returned_tokens = sum(t["returned_tokens"] for t in trials) / n
        initial_mean = statistics.mean(initial) if initial else None
        initial_tokens_mean = statistics.mean(initial_tokens) if initial_tokens else None
        price = prices[arm_model(arm)]["fresh_input_usd_per_mtok"]
        billed_input = sum(t["billed"]["input"] for t in trials)
        billed_trials = sum(t["billed"]["input"] > 0 for t in trials)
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
            "calls_returning_over_1mb": sum(v[0] >= 1_000_000 for v in sizes[arm]["(all tools)"]),
            "retrieval_fetch_bytes_per_trial": round(sum(fetched) / len(fetched)) if fetched else "",
            "retrieval_logs": len(fetched),
            "initial_tokens_mean": round(initial_tokens_mean) if initial_tokens else "",
            "initial_tokens_median": round(statistics.median(initial_tokens)) if initial_tokens else "",
            "returned_tokens_per_call": round(returned_tokens * n / sum(calls)) if sum(calls) else "",
            "returned_tokens_per_call_median": stats(sizes[arm]["(all tools)"], n, 1)["median"],
            "returned_tokens_per_trial": round(returned_tokens),
            "returned_tokens_per_trial_median": round(statistics.median(t["returned_tokens"] for t in trials)),
            "total_tokens_per_trial": round(initial_tokens_mean + returned_tokens) if initial_tokens else "",
            "model": arm_model(arm), "fresh_input_usd_per_mtok": price,
            "initial_usd_per_trial": round(initial_tokens_mean * price / 1e6, 5) if initial_tokens else "",
            "returned_usd_per_trial": round(returned_tokens * price / 1e6, 5),
            "total_usd_per_trial": round((initial_tokens_mean + returned_tokens) * price / 1e6, 5) if initial_tokens else "",
            "billed_input_tokens_per_trial": round(billed_input / billed_trials) if billed_trials else "",
            "billed_cached_share": round(sum(t["billed"]["cached"] for t in trials) / billed_input, 3) if billed_input else "",
            "billed_trials": billed_trials})
    with (OUT / "tool_volume_summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)

    def kb(value: object) -> str:
        return "--" if value == "" else f"{value / 1000:.1f}"

    columns = [*MODEL_ARMS, "steward-pooled"]
    lines = ["| tool: KB / k tokens per call (mean) | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]
    for tool in dict.fromkeys(r["tool"] for r in rows):
        cells = [next((x for x in rows if x["tool"] == tool and x["arm"] == arm), None) for arm in columns]
        if not any(c and c["calls"] for c in cells):
            continue
        lines.append(f"| {tool} | " + " | ".join(
            f"{kb(c['mean_bytes_per_call'])} / {kb(c['mean_tokens_per_call'])}" if c else "--" for c in cells) + " |")
    lines += ["", "| per arm | " + " | ".join(MODEL_ARMS) + " |", "|---|" + "---:|" * len(MODEL_ARMS)]
    for key in ["initial_bytes_mean", "returned_bytes_per_trial", "returned_bytes_per_trial_median", "total_bytes_per_trial",
                "retrieval_fetch_bytes_per_trial", "returned_bytes_per_call"]:
        lines.append(f"| {key} (KB) | " + " | ".join(kb(s[key]) for s in summary) + " |")
    for key in ["initial_tokens_mean", "initial_tokens_median", "returned_tokens_per_call",
                "returned_tokens_per_call_median", "returned_tokens_per_trial", "returned_tokens_per_trial_median",
                "total_tokens_per_trial", "billed_input_tokens_per_trial"]:
        lines.append(f"| {key} (k) | " + " | ".join(kb(s[key]) for s in summary) + " |")
    for key in ["calls_per_trial_mean", "calls_per_trial_median", "failed_calls", "failed_share",
                "calls_returning_over_1mb", "fresh_input_usd_per_mtok", "initial_usd_per_trial",
                "returned_usd_per_trial", "total_usd_per_trial", "billed_cached_share", "billed_trials"]:
        lines.append(f"| {key} | " + " | ".join(str(s[key]) for s in summary) + " |")
    (OUT / "tool_volume.md").write_text(
        "Mean KB (1 KB = 1000 UTF-8 bytes) and k tokens (tiktoken o200k_base) returned per call, by tool, over calls "
        "that happened; then per-arm volume over all 104 trials, priced at the realized fresh-input price of the arm's "
        "model (tool_token_check.json). Generated by experiments/analysis/full104/tool_usage.py (definitions in its "
        "docstring).\n\n" + "\n".join(lines) + "\n")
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
