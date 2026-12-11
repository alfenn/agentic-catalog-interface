"""Resend-aware cost of steward tool calls, per call for one example task and averaged over the 104 held-out tasks.

    PYTHONPATH=. uv run --group report python -m experiments.analysis.full104.resend_cost

A tool result enters the context on the model call after the one that requested it and is re-sent on every later call
of the run. Effective cost of a call = sum over the calls that carry its result of tokens x price, where the share of
those tokens served from the prompt cache on each call is read from the ledger (cached_tokens beyond the result's
start position) and priced at the cached-input price, the rest at the fresh-input price. Result tokens are tiktoken
o200k_base counts of the result text (message framing, about 10 tokens per result, is ignored); positions come from
the ledger's input_tokens on the first call that carries the result. Prices are the realized per-model prices fitted in
tool_token_check.json. Run cost is the realized ledger spend. Codex tool outputs cannot be placed in its relay calls,
so Codex gets run-level numbers only (cost and relay calls from per_trial.csv, which covers 50 of 104 Codex trials).
"""
from __future__ import annotations

import csv
import json
import statistics

from experiments.analysis.full104.tool_usage import OUT, ENCODING, ledger, slot_dirs, trial_calls

EXAMPLE = "t_ca2e60fe2ee8"
STEWARD = ["steward-eager-luna", "steward-selective-luna", "steward-toolsonly-luna", "steward-selective-sol"]
CODEX = ["codex-luna", "codex-sol"]


def tokens(text: str | None) -> int:
    return len(ENCODING.encode(text or "", disallowed_special=()))


def steward_run(trial, prices: dict) -> dict:
    rows = ledger(trial)
    model = rows[0]["model"].rsplit("/", 1)[-1]
    fresh, cached = prices[model]["fresh_input_usd_per_mtok"] / 1e6, prices[model]["cached_input_usd_per_mtok"] / 1e6
    steps: list[list[tuple[str, int]]] = [[]]
    initial = None
    for line in (trial / "trajectory.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event.get("type") == "user" and initial is None:
            initial = tokens(event.get("content"))
        elif event.get("type") == "assistant":
            steps.append([])
        elif event.get("type") == "tool_result":
            steps[-1].append((event.get("name"), tokens(event.get("content"))))
    calls = len(rows)
    if len(steps) - 1 != calls:
        raise SystemExit(f"{trial}: {len(steps) - 1} assistant turns vs {calls} ledger rows")

    def cost(first: int, start: int, tok: int) -> tuple[float, float, float]:
        total = first_cost = resend = 0.0
        for m in range(first, calls):
            share = min(max((int(rows[m].get("cached_tokens") or 0) - start) / tok, 0.0), 1.0) if tok else 0.0
            usd = tok * (share * cached + (1 - share) * fresh)
            total += usd
            if m == first:
                first_cost = usd
            else:
                resend += usd
        return total, first_cost, resend

    results = []
    for k in range(1, calls):
        end = int(rows[k]["input_tokens"])
        for name, tok in reversed(steps[k]):
            start = end - tok
            total, first_cost, resend = cost(k, start, tok)
            results.append({"tool": name, "tokens": tok, "first_call": k + 1, "resends": calls - k - 1,
                            "first_usd": first_cost, "resend_usd": resend, "effective_usd": total})
            end = start
    for k in range(1, calls):
        if not steps[k]:
            continue
    initial_total, _, _ = cost(0, int(rows[0]["input_tokens"]) - initial, initial)
    return {"model": model, "calls": calls, "results": results, "initial_tokens": initial,
            "initial_effective_usd": initial_total, "run_usd": sum(float(r.get("cost_usd") or 0) for r in rows)}


def main() -> int:
    prices = json.loads((OUT / "tool_token_check.json").read_text())["prices"]
    per_trial = {(r["arm"], r["task"]): r for r in csv.DictReader((OUT / "per_trial.csv").open())}
    by_arm: dict[str, list] = {a: [] for a in STEWARD + CODEX}
    example_rows = []
    for arm, task, trial in slot_dirs():
        if arm in STEWARD:
            run = steward_run(trial, prices)
            by_arm[arm].append(run)
            if task == EXAMPLE:
                for r in sorted(run["results"], key=lambda r: r["first_call"]):
                    example_rows.append({"arm": arm, "task": task, **{k: (round(v, 8) if isinstance(v, float) else v)
                                                                       for k, v in r.items()}})
                example_rows.append({"arm": arm, "task": task, "tool": "(initial message)",
                                     "tokens": run["initial_tokens"], "first_call": 1, "resends": run["calls"] - 1,
                                     "first_usd": "", "resend_usd": "",
                                     "effective_usd": round(run["initial_effective_usd"], 8)})
                example_rows.append({"arm": arm, "task": task, "tool": "(run total)", "tokens": "",
                                     "first_call": "", "resends": run["calls"], "first_usd": "", "resend_usd": "",
                                     "effective_usd": round(run["run_usd"], 8)})
        elif arm in CODEX:
            calls, _ = trial_calls(arm, trial)
            row = per_trial[(arm, task)]
            by_arm[arm].append({"tool_calls": calls.get("shell", 0) + calls.get("apply_patch", 0),
                                "cost": float(row["cost_usd"]) if row["cost_usd"] else None,
                                "model_calls": int(row["model_calls"]) if row["model_calls"] else None})
            if task == EXAMPLE:
                example_rows.append({"arm": arm, "task": task, "tool": "(run total)", "tokens": "", "first_call": "",
                                     "resends": row["model_calls"], "first_usd": "", "resend_usd": "",
                                     "effective_usd": row["cost_usd"]})
    summary = []
    for arm in STEWARD:
        runs = by_arm[arm]
        results = [r for run in runs for r in run["results"]]
        summary.append({
            "arm": arm, "trials": len(runs), "cost_trials": len(runs),
            "mean_model_calls": round(statistics.mean(r["calls"] for r in runs), 2),
            "mean_tool_calls": round(statistics.mean(len(r["results"]) for r in runs), 2),
            "mean_tokens_per_tool_call": round(statistics.mean(r["tokens"] for r in results), 0) if results else "",
            "mean_resends_per_tool_call": round(statistics.mean(r["resends"] for r in results), 2) if results else "",
            "mean_effective_usd_per_tool_call": round(statistics.mean(r["effective_usd"] for r in results), 8)
            if results else "",
            "mean_initial_tokens": round(statistics.mean(r["initial_tokens"] for r in runs), 0),
            "mean_initial_effective_usd": round(statistics.mean(r["initial_effective_usd"] for r in runs), 8),
            "mean_run_usd": round(statistics.mean(r["run_usd"] for r in runs), 8)})
    for arm in CODEX:
        runs = by_arm[arm]
        costed = [r for r in runs if r["cost"] is not None]
        summary.append({
            "arm": arm, "trials": len(runs), "cost_trials": len(costed),
            "mean_model_calls": round(statistics.mean(r["model_calls"] for r in costed), 2),
            "mean_tool_calls": round(statistics.mean(r["tool_calls"] for r in runs), 2),
            "mean_tokens_per_tool_call": "", "mean_resends_per_tool_call": "",
            "mean_effective_usd_per_tool_call": "", "mean_initial_tokens": "", "mean_initial_effective_usd": "",
            "mean_run_usd": round(statistics.mean(r["cost"] for r in costed), 8)})
    for name, rows in (("resend_cost.csv", summary), ("resend_cost_example.csv", example_rows)):
        with (OUT / name).open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
