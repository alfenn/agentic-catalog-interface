# Trajectory tables (F1)

`experiments/analysis/trajectories.py` turns every arm's native trace into the same two tables. **Runs** are keyed by `run_id` (`records.run_id(run_key)` for final runs; midway runs get a hash of source, condition and episode). **Events** follow `design/final/trace_event.schema.json`.

```
uv run python -m experiments.analysis.trajectories reconcile-midway        # exits 1 on any mismatch
uv run python -m experiments.analysis.trajectories export --midway --trials-root .artifacts/harbor_jobs/<job> --out <dir>
```

## Sources

| Source | Files read |
|---|---|
| Midway steward | `<episode>/steward.json` (transcript, evidence, plan) and `steward_artifacts/steward_ledger.jsonl` |
| Final steward (D package) | `transcript.jsonl`, `retrieval.jsonl`, `steward_ledger.jsonl`, `receipts.json`, `plan.json` |
| Codex | `events.jsonl` or `codex_events.jsonl`, plus `codex_final.json` |
| `ci-rules` / `gx-only` | the comparator's `trace.jsonl` (`comparator_trace.jsonl` in a Harbor trial) and `report.json` |
| Midway static | `<episode>/static.json` |
| Harbor trial | `result.json` (setup, agent and verifier timings; exception; reward), `run_record.json`, and `agent/trusted/*` for the arm's logs |

## Rules

- **Started/completed pairs count once.**
  - Codex: an item is one event, keyed by item ID. A started item with no completion stays `incomplete`, and a repeated completion is counted as a duplicate and dropped.
  - Steward: each `tool_call`/`tool_result` pair is one event.
- **Unknown or malformed native events are kept** with `action: "unknown"`.
- **Timings are never inferred.** Steward transcripts and Codex streams carry no clock, so their `t_start`/`t_end` are null. Wall time comes from receipts or Harbor's `agent_execution`.
- **Categories (`detail.category`):**
  - `tool_failure`: a tool result that is not ok, a non-zero shell exit, or a comparator stage error.
  - `protocol_error`: a rejected model reply or rejected final plan.
  - `harness_warning`: a Codex `error` item (such as a config fallback), a stream error, a trial exception or a receipts mismatch.

  The three are counted separately.
- **Agent turns.** The steward reports model replies and Codex reports CLI turns, each with its unit in `turn_unit`. Comparator and static runs have N/A turns and zero LLM calls; their stages are `steps`.
- **Activity categories:** `inspect` / `query_profile` / `edit_propose` / `verify` / `setup_other`. Failed calls are included and also counted separately. Preload and model events are excluded.
  - Codex shell commands are classified in order edit → verify → query → inspect → other.
  - Steward tools are classified by tool name.
  - Deterministic stages are classified by phase.
- **Popularity:**
  - Shell patterns are the distinct programs per invocation, with subcommands for `dbt`/`git`/`python -c|-m|-` and `duckdb query` when the command mentions DuckDB. Heredoc bodies and quoted code are ignored.
  - Steward tool names, CI rule IDs and GX expectation types are counted the same way.
  - Each pattern counts once per invocation, so shares need not sum to 1.
- **Coverage.** `run_summary_coverage.csv` gives `n_available / n_eligible` for every metric and condition. `calls_to_first_finding` is always unavailable today, because no source links a finding to the call that produced it.

The saved midway pilot reconciles to 14 steward replies, 1 explicit tool call, 116 preloaded items with 54 of them cited, 20 Codex CLI turns and 127 shell calls.
