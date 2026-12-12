# Evaluation run 48907254872 (exploratory Sol context ablation)

[Full Harbor artifact](https://github.com/alfenn/agentic-catalog-interface/actions/runs/48907254872/artifacts/16587931099) · [Artifact manifest](artifact-manifest.json)

**Exploratory, post-hoc.** Added on 2026-12-12 after the preregistered results were unblinded and reported; not part of the preregistered decision or contrasts (protocol Deviations, 2026-12-12). Two arms on all 104 evaluation tasks (`heldout_all104.json`), one replicate: `steward-eager-sol` (full evidence bundle preloaded, as `steward-eager-luna`) and `steward-toolsonly-sol` (nothing preloaded, as `steward-toolsonly-luna`), both `gpt-6.1-sol` at medium effort, the same model settings as `steward-selective-sol`. Same harness, task packages and corrected verifier bundle (`heldout-bundle-taskbank5-c4fix2-8a63d19f`, `final-score-v3`) as waves 25–104; admission projection `experiments/ade_suite/gha/projection_sol_ablation.json`.

208 trials replayed offline with 0 mismatches; no `infra_error`, so no retries. Ledger $14.0562 (provider-reported key usage rose from $23.2071 to $37.2632, the same $14.0561).

This folder groups the run summaries, matrix plan, and accepted trial artifacts under `trials/<arm>/<task>/`. Each trial includes its original `trajectory.jsonl` (the steward transcript, `trusted/steward/transcript.jsonl` in the artifact). `verifier/grade.json` is the run-time grade. The one `invalid_final` trial (`steward-eager-sol`, Airbnb) has no `agent/plan.json`. The full artifact retains snapshots, replay bundles and logs. Aggregates are in [full104_sol_ablation](../full104_sol_ablation/README.md).
