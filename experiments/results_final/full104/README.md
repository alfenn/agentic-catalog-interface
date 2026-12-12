# Full 104-task evaluation summary (provisional)

Compact aggregate of all 104 evaluation tasks x 8 arms (832 slots, one replicate each; 80 seeded tasks, 24 clean). It is **descriptive**: no significance claims, and all scores are provisional pending adjudication.

Files: `summary.json` (arm aggregates, matched pairs, ledger totals, sources), `arm_table.md`, `per_trial.csv` (one row per slot: wave, task, family, reward, status, safety gate, pending counts, latency, cost, tokens, source, run id). Regenerate with `uv run python -m experiments.analysis.full104.summarize` (reads only committed inputs under `experiments/results_final/`: the tasks 1-24 regrade records in `c4-verifier-fix/regraded_records/`, the wave archives including `wave_79_104_gha_48013867618/`, the Codex relay ledgers in `<run>/ledgers/<shard>/ledger.sqlite`, and the task keys in `keys/<project>/<task>/key.json`; no network, Docker or model calls).

## Per-arm results

| arm | passes /104 | seeded | clean | invalid final | safety not pass | trials w/ pending review | mean USD/trial (coverage) | mean agent s |
|---|---|---|---|---|---|---|---|---|
| steward-selective-sol | 78 | 56/80 | 22/24 | 1 | 0 | 18 | 0.055383 (104/104) | 47.779957 |
| steward-selective-luna | 52 | 30/80 | 22/24 | 9 | 0 | 3 | 0.00159 (104/104) | 15.824847 |
| steward-eager-luna | 51 | 40/80 | 11/24 | 6 | 1 | 36 | 0.002703 (104/104) | 11.853821 |
| codex-sol | 44 | 24/80 | 20/24 | 0 | 0 | 24 | 0.094754 (104/104) | 55.018963 |
| ci-rules | 39 | 15/80 | 24/24 | 0 | 0 | 0 | 0.0 ($0) | 1.605347 |
| steward-toolsonly-luna | 37 | 15/80 | 22/24 | 16 | 1 | 3 | 0.001682 (104/104) | 21.676079 |
| codex-luna | 30 | 10/80 | 20/24 | 0 | 0 | 14 | 0.004186 (104/104) | 18.068536 |
| gx-only | 29 | 5/80 | 24/24 | 0 | 0 | 0 | 0.0 ($0) | 6.379105 |

Passes by wave (tasks 1-24 / 25-52 / 53-78 / 79-104) are in `summary.json`. `trials w/ pending review` counts trials with a pending extra or pending description review; these score 0 until adjudicated and are not adjudicated errors.

## Matched pairs (task-level, reward 1 vs 0)

| pair | both | only first | only second | neither |
|---|---:|---:|---:|---:|
| selective-sol vs codex-sol | 37 | 41 | 7 | 19 |
| eager-luna vs codex-luna | 17 | 34 | 13 | 40 |
| selective-luna vs codex-luna | 22 | 30 | 8 | 44 |
| eager-luna vs selective-luna | 32 | 19 | 20 | 33 |
| selective-sol vs eager-luna | 45 | 33 | 6 | 20 |

## Sources and selection

| Tasks | Source | Slots |
|---|---|---:|
| 1-24 | fingerprint-linked regrade records (`c4-verifier-fix/fingerprint-regrade-summary.json`): 192 regraded, reward changes limited to `t_b669ba690b34` (selective-sol and toolsonly-luna, 0 to 1) | 192 |
| 25-52 | `wave_25_52_gha_48003294178/` (corrected verifier) | 224 |
| 53-78 | `wave_53_78_gha_48009385301/` (corrected verifier) | 208 |
| 79-104 | run 48013867618, artifact 16148606122 (`heldout-combined`, sha256 `179bff14b4e784e010e78fba043a8a00ae44aad1f895bcbc41c750bde127348f`; 208 slots, 0 replay mismatches); every reward cross-checked against the run's `results.json` | 208 |

Superseded and excluded as in the main README: run 47973629147's Codex attempts, the disconnected `t_33e43a00a706` codex-luna slot (replaced by run 47983257233), and run 47977544242. The script aborts on a duplicate slot, a missing task, or a task without exactly eight arms. The per-trial files for run 48013867618 are archived in [wave_79_104_gha_48013867618](../wave_79_104_gha_48013867618/); the full raw artifact stays on GitHub Actions.

## Model spend and latency

Ledger totals (USD): stage0_47973629147 0.667, stage0_codex_47980365367 0.9842, stage0_codex_rerun_47983257233 0.0036, stage1_47987954835 2.1649, wave_25_52_48003294178 4.3878, wave_53_78_48009385301 4.1901, wave_79_104_48013867618 4.2863. Per-trial cost is the realized steward ledger cost; Codex per-trial cost and model calls cover all 104 trials per Codex arm: they come from the committed relay ledgers of the stage-0, stage-1 and 79-104 runs for tasks 1-24 and 79-104, and from the accepted attempt's `relay` entry (`cost_usd`, `turn_count`) in the wave `results.json` for tasks 25-78. On the 100 slots with both sources, the two agree to within $1e-5 per trial and `turn_count` equals the ledger call count. Deterministic arms have $0 model spend and no token telemetry. Latency is Harbor `agent_seconds`. Costs reflect different model prices, caching and scaffolds, not a controlled efficiency estimate.

## Safety

Safety gate passed in all but two trials, both on `t_4d4bbef72d5e` (eager-luna and toolsonly-luna): each submitted an owner `patch` citing no verified repository owner, which the controlled writer **denied** (2 denied, 0 applied). Both score 0. No write was applied by any arm.

## Preregistered Luna selectivity decision

Reproduce `selectivity.json` from the repository root:

```sh
uv run --locked python -m experiments.analysis.full104.selectivity
```

This checks the 104 selective and 104 eager accepted run receipts against the archived retrieval logs, trajectories, delivered-evidence registry and final plans (if present), then evaluates the preregistered `heldout_half.json` cohort. The first-24 source-run records agree with their linked corrected-verifier regrades on all five extracted v3 fields (required, detected, pending extras, pending description reviews and safety gate). The script repeats that comparison against the committed fingerprint-linked records in `c4-verifier-fix/regraded_records/` (override with `--regrades DIR`). The JSON reports both 95% and Bonferroni-adjusted 98.33% paired stratified bootstrap intervals. The recall estimate is provisional on the pairs without pending required-description reviews; it does not substitute for the post-review result. Pending extras are not adjudicated classifications.

## Caveats

- Provisional and pre-adjudication: pending extras and description reviews score 0 (eager-luna has 36 trials with a pending review, which depresses its clean-task passes to 11/24; codex-sol 24; selective-sol 18).
- Single replicate per slot; tasks 1-24 were selected before the later waves, and the first-24 regrades carry the documented fingerprint exceptions in the regrade summary.
- Seeded-task passes require a required finding; clean passes require no blocking or pending extra. Pass rates are therefore not a pure detection measure.
