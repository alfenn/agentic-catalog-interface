# Evaluation results

Each completed run below has its own folder with the run summaries, matrix plan, and accepted trial files, including raw model trajectories. Open `trials/<arm>/<task>/trajectory.jsonl` for the original transcript. Each run folder links to its full GitHub Actions artifact, which also contains snapshots, replay inputs, infrastructure logs, and superseded attempts.

| Directory | GitHub run | Contents |
|---|---|---|
| [Stage 0, steward and rules](stage0_gha_47973629147/) | 47973629147 | First 10 tasks. Its Codex attempts failed on infrastructure and are superseded. |
| [Stage 0, Codex](stage0_gha_codex_47980365367/) | 47980365367 | First 10 tasks, canary first. The disconnected Luna trial on `t_33e43a00a706` is superseded. |
| [Stage 0, Codex replacement](stage0_gha_codex_47983257233/) | 47983257233 | Rerun of `t_33e43a00a706__codex-luna__r1`. |
| [Stage 1](stage1_gha_47987954835/) | 47987954835 | Tasks 11–24, all eight arms. |
| [Wave 25–52](wave_25_52_gha_48003294178/) | 48003294178 | 28 new tasks, all eight arms, corrected verifier. |
| [Wave 53–78](wave_53_78_gha_48009385301/) | 48009385301 | 26 new tasks, all eight arms, corrected verifier. |
| [Wave 79–104](wave_79_104_gha_48013867618/) | 48013867618 | Final 26 tasks, all eight arms, corrected verifier. 208 trials replayed offline with 0 mismatches. Ledger $4.2863. |
| [Sol context ablation (exploratory)](sol_ablation_gha_48907254872/) | 48907254872 | Post-hoc: `steward-eager-sol` and `steward-toolsonly-sol` on all 104 tasks, corrected verifier. 208 trials replayed offline with 0 mismatches. Ledger $14.0562. |

The aggregate over all 104 tasks and 8 arms (provisional, pending adjudication) is in the [104-task summary](full104/README.md).
The two exploratory Sol arms, added after unblinding, are summarized separately in [full104_sol_ablation](full104_sol_ablation/README.md); the eight-arm files are unchanged.

Run 47977544242 is excluded: every Codex command failed in the sandbox (bwrap namespaces). See the protocol Deviations.

The original grades for the first 24 tasks are preserved in their run folders. See the [fingerprint-linked regrade summary](c4-verifier-fix/fingerprint-regrade-summary.json) for the corrected scores; the 192 linked regrade records themselves are in `c4-verifier-fix/regraded_records/<run_id>.json`.

Analysis inputs that used to be read from local downloads are committed here: `keys/<project>/<task>/key.json` holds the 104 evaluation task keys (task packages, keys and results are public by decision), and the Codex runs (both stage-0 Codex folders, stage 1 and wave 79–104) carry their relay budget ledgers in `ledgers/<shard>/ledger.sqlite`.

## Dev pilot (F2, 8 development tasks; not evaluation tasks)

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
