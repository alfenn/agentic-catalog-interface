# Exploratory Sol context ablation over the 104 evaluation tasks (post-hoc, provisional)

**Exploratory.** `steward-eager-sol` and `steward-toolsonly-sol` were added on 2026-12-12, after the preregistered eight-arm results were unblinded and reported (protocol Deviations, 2026-12-12). They are not part of the preregistered selectivity decision, the confirmatory contrasts or the Bonferroni family of `full104/stats.md`. The eight-arm files in [`full104/`](../full104/README.md) are unchanged; this folder reads them only for the reference columns.

Source: run 48907254872, artifact 16587931099 ([archived records](../sol_ablation_gha_48907254872/)), one replicate per task and arm, corrected verifier (`final-score-v3`), 208 trials replayed offline with 0 mismatches, ledger $14.0562.

Regenerate with `uv run python -m experiments.analysis.full104.sol_ablation` (committed files only; no network, Docker or model calls).

Files: `per_trial.csv` (208 rows, same columns as `full104/per_trial.csv`, `wave` = `sol-ablation`), `failure_categories.csv` (same first-match rules as `full104/stats.py`), `summary.json` (per-arm aggregates for the three Sol and three Luna steward arms, with tokens and cost), `stats.json` and `stats.md` (subgroups, paired contrasts with 95% task-level bootstrap intervals and exact McNemar p, failure modes, tokens).

Provisional as in `full104/`: pending extras and description reviews score 0 until adjudication.
