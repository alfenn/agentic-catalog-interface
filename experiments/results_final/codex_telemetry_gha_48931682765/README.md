# Evaluation run 48931682765 (Codex telemetry rerun, tasks 53-78)

[Full Harbor artifact](https://github.com/alfenn/agentic-catalog-interface/actions/runs/48931682765/artifacts/16598169725) · [Artifact manifest](artifact-manifest.json)

Rerun of `codex-luna` and `codex-sol` on tasks 53-78 (`heldout_delta_53_78.json`), one replicate, to collect the relay telemetry added in 6bcc8957: per-turn provider usage and cost, and per-turn context metrics (each new tool result's call, size and hash; resent characters) in `results.json` → `relay.turns`, plus each trial's exact forwarded input items in `trials/<arm>/<task>/trusted/model_inputs.jsonl` (turn 1 in full, then appended items; relay token redacted). Same harness, task packages, corrected verifier bundle (`heldout-bundle-taskbank5-c4fix2-8a63d19f`, `final-score-v3`) and 64-request ceiling as the original Codex waves; admission projection `experiments/ade_suite/gha/projection_codex_telemetry_w3_53_78.json`. These runs are a second Codex sample, not replacements for the original results; run ids repeat the original replicate-1 ids, so keep the folders separate.

See [summary.md](summary.md) for counts and ledger. `trajectory.jsonl` is the Codex CLI event stream (`trusted/codex_events.jsonl` in the artifact). Aggregates: [codex_telemetry](../codex_telemetry/).
