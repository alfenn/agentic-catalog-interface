"""Per-tool-result token cost for the Codex telemetry rerun (relay telemetry from 6bcc8957).

Reads every experiments/results_final/codex_telemetry_gha_*/ wave: the relay turn receipts in results.json
(provider usage, settled cost, per-turn context metrics) and each trial's trusted/model_inputs.jsonl (the exact
forwarded input items). A tool result is a function_call_output / custom_tool_call_output item; its tokens are the
tiktoken o200k_base count of its text (a proxy for the unpublished gpt-6 tokenizer). Single-send cost prices each
result once at the fresh-input rate; resend cost prices each later turn that carries it at the cached-input rate.
Writes tool_results.csv (one row per result), trials.csv (one row per trial) and summary.json next to the waves'
parent, in experiments/results_final/codex_telemetry/.

Run: uv run --group report python experiments/analysis/codex_telemetry/tool_cost.py
"""
import csv
import json
from pathlib import Path
from statistics import mean, median

import tiktoken

ROOT = Path(__file__).resolve().parents[3]
FINAL = ROOT / "experiments/results_final"
OUT = FINAL / "codex_telemetry"
PRICE = {"codex-luna": (0.125, 0.01, 0.50), "codex-sol": (2.50, 0.10, 10.0)}
OUTPUTS = {"function_call_output", "custom_tool_call_output"}
CALLS = {"function_call", "custom_tool_call"}
enc = tiktoken.get_encoding("o200k_base")


def text(output):
    return output if isinstance(output, str) else "".join(part.get("text", "") for part in output)


def main():
    OUT.mkdir(exist_ok=True)
    result_rows, trial_rows = [], []
    for wave in sorted(FINAL.glob("codex_telemetry_gha_*")):
        results = json.loads((wave / "results.json").read_text())
        for slot, attempts in sorted(results.items()):
            row = attempts[-1]
            task, arm = slot.split("__")[:2]
            fresh, cached, out_price = (p / 1e6 for p in PRICE[arm])
            turns = row["relay"]["turns"]
            entries = [json.loads(line) for line in (wave / "trials" / arm / task / "trusted/model_inputs.jsonl").open()]
            if [e["turn"] for e in entries] != [t["turn"] for t in turns]:
                raise ValueError(f"{wave.name}/{slot}: payload log turns do not match relay receipts")
            calls, first_turn, tokens = {}, {}, {}
            for entry in entries:
                if entry["turn"] == 1 and entry["prefix_items_kept"] != 0:
                    raise ValueError(f"{slot}: turn 1 must be logged in full")
                for item in entry["items"]:
                    if item.get("type") in CALLS:
                        calls[item["call_id"]] = item
                    elif item.get("type") in OUTPUTS and item["call_id"] not in first_turn:
                        first_turn[item["call_id"]] = entry["turn"]
                        tokens[item["call_id"]] = len(enc.encode(text(item["output"])))
            n_turns = len(turns)
            single = resend = 0.0
            for call_id, turn in first_turn.items():
                call = calls.get(call_id, {})
                carried_after = n_turns - turn
                s, r = tokens[call_id] * fresh, tokens[call_id] * carried_after * cached
                single += s
                resend += r
                result_rows.append({"wave": wave.name, "arm": arm, "task": task, "call_id": call_id, "name": call.get("name"),
                                    "first_turn": turn, "turns_in_trial": n_turns, "tokens": tokens[call_id],
                                    "single_send_usd": round(s, 9), "resend_usd": round(r, 9)})
            usage = [t.get("usage") or {} for t in turns]
            trial_rows.append({
                "wave": wave.name, "arm": arm, "task": task, "reward": row.get("reward"), "turns": n_turns,
                "tool_results": len(first_turn), "tool_result_tokens": sum(tokens.values()),
                "single_send_usd": round(single, 9), "resend_usd": round(resend, 9),
                "relay_cost_usd": row["relay"]["cost_usd"],
                "input_tokens": sum(u.get("input_tokens", 0) for u in usage),
                "cached_input_tokens": sum(u.get("cached_input_tokens", 0) for u in usage),
                "output_tokens": sum(u.get("output_tokens", 0) for u in usage),
            })
    with (OUT / "tool_results.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(result_rows[0]))
        writer.writeheader(); writer.writerows(result_rows)
    with (OUT / "trials.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(trial_rows[0]))
        writer.writeheader(); writer.writerows(trial_rows)
    summary = {}
    for arm in sorted(PRICE):
        trials = [t for t in trial_rows if t["arm"] == arm]
        results = [r for r in result_rows if r["arm"] == arm]
        summary[arm] = {
            "trials": len(trials), "passes": sum(t["reward"] == 1 for t in trials),
            "cost_usd_mean": mean(t["relay_cost_usd"] for t in trials),
            "turns_mean": mean(t["turns"] for t in trials),
            "tool_results_mean": mean(t["tool_results"] for t in trials),
            "tool_result_tokens_mean_per_result": mean(r["tokens"] for r in results) if results else 0,
            "tool_result_tokens_median_per_result": median(r["tokens"] for r in results) if results else 0,
            "tool_result_tokens_mean_per_trial": mean(t["tool_result_tokens"] for t in trials),
            "single_send_usd_mean_per_trial": mean(t["single_send_usd"] for t in trials),
            "resend_usd_mean_per_trial": mean(t["resend_usd"] for t in trials),
            "single_send_usd_mean_per_result": mean(r["single_send_usd"] for r in results) if results else 0,
            "input_tokens_mean": mean(t["input_tokens"] for t in trials),
            "cached_share": sum(t["cached_input_tokens"] for t in trials) / sum(t["input_tokens"] for t in trials),
        }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
