# Held-out results

[Raw model trajectories](trajectories/README.md) are committed as JSONL, with source-run and SHA-256 provenance in the archive manifest. Complete trial bundles remain GitHub Actions artifacts.

| Directory | GitHub run | Contents |
|---|---|---|
| `stage0_gha_47973629147/` | 47973629147 | Steward and deterministic arms on `heldout_first10.json`. Its Codex rows are infra_error (Codex binary missing) and are superseded. |
| `stage0_gha_codex_47980365367/` | 47980365367 | Codex arms on `heldout_first10.json`, canary first. `t_33e43a00a706__codex-luna__r1` (stream disconnect, scored invalid_final before the classification fix) is superseded. |
| `stage0_gha_codex_47983257233/` | 47983257233 | Rerun of `t_33e43a00a706__codex-luna__r1`. |

Run 47977544242 is excluded: every Codex command failed in the sandbox (bwrap namespaces). See the protocol Deviations.

All stage-0 rewards come from the verifier before the owner-evidence fix. They must be regraded with `python -m catalog_steward.fingerprints regrade` once the fixed verifier lands, and they stay provisional until then.

## Dev pilot (F2, 8 dev tasks; not held-out)

`dev_pilot/<arm>/{accounting.csv,results.json,receipt.json}` holds the laptop F2 receipts: the steward and deterministic arms from `~/.capy/work/b5/f2-taskbank5-deterministic`, and the Codex arms from `~/.capy/work/b5/relay-live/f2-codex-dev`, plus `codex_summary.json`. Reward = 1 of 8:

| Arm | Passed |
|---|---:|
| oracle | 8 |
| steward-selective-sol | 7 |
| steward-selective-luna | 6 |
| steward-toolsonly-luna | 5 (2 invalid finals) |
| codex-sol | 5 |
| codex-luna | 4 |
| ci-rules, gx-only, empty-plan | 4 each (clean tasks only) |
| steward-eager-luna | 2 (1 invalid final) |
| nop | 0 (8 invalid finals) |

## Stage 1 (tasks 11–24, `heldout_delta_11_24.json`)

| Directory | GitHub run | Contents |
|---|---|---|
| `stage1_gha_47987954835/` | 47987954835 | All 8 arms on the 14 stage-1 tasks (Codex canary on `heldout_canary_11_24.json`, then the rest). 112 trials replayed offline with 0 mismatches. Ledger $2.1649. Pre-verifier-fix, so it must be regraded. |
