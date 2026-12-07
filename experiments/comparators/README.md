# Deterministic comparator arms: attribution and parity (CHECKLIST E4)

`ci-rules` and `gx-only` (`python -m catalog_steward.comparators {ci-rules,gx-only} --workspace W --out O`)
read only the public task workspace and write `plan.json` (final-plan/2), `report.json`
(per-check `pass/fail/not_applicable/inconclusive/error`, gate/status, sample bounds,
`usage.llm_calls = 0`, protected-input hashes before/after), `evidence.json` (content-addressed
ledger the plan cites; no raw rows) and `trace.jsonl` (INTERFACES.md §9 events, actor `ci`/`gx`,
`native_turn: null`). `gx-only` also writes `expectations.json`, the resolved suite, **before**
reading any data. Rules: `design/final/ci_rules.yaml`; GX mapping:
`design/final/gx_expectations/mapping.yaml`. No combined CI+GX score is computed.

`attribution.py` builds both projects with the B1 builder, uses the B2 base catalogs, and runs a
predeclared case set (one scoped remediation task each):

| Project | Case | Defect | ci-rules | gx-only |
|---|---|---|---|---|
| helixops_saas | clean_control | none (`fct_monthly_revenue`, grain account_id+invoice_month) | pass | pass |
| helixops_saas | ci_only_missing_owner | `owner` field deleted | **block**: missing_required_metadata/owner | pass |
| helixops_saas | gx_only_compound_grain | `int_workspace_roster` grain declared (account_id, user_id) | pass | **fail**: grain_or_join_drift/grain, `detected_insufficient_evidence` (no SQL facts/lineage) |
| helixops_saas | semantic_only_prose | description contradicts SQL in prose only | pass (blind) | pass (blind) |
| airbnb | clean_control | none (`monthly_agg_reviews`, 398 rows) | pass | pass |
| airbnb | clean_truncated | none (`dim_hosts`, 14,111 rows > 10,000 cap) | pass | inconclusive (3 of 3) |
| airbnb | ci_only_missing_owner | `dim_hosts.owner` deleted | **block**: missing_required_metadata/owner | inconclusive |
| airbnb | gx_only_accepted_values | one `fct_reviews` row with `REVIEW_SENTIMENT = 'mixed'` | pass | **fail**: unsupported_reliability_claim/columns.REVIEW_SENTIMENT.accepted_values |
| airbnb | semantic_only_prose | description contradicts SQL in prose only | pass (blind) | pass (blind) |

Every plan validates against `design/final/final_plan.schema.json`, every report has zero LLM
calls and unchanged protected inputs, and the predeclared re-run sample (`RERUN_SAMPLE`) produced
byte-identical `plan.json`/`report.json`/`expectations.json`/`evidence.json`
(`attribution_results.json`, `failures: []`).

Linux: `run_linux.sh OUT` runs the same harness inside `catalog-steward-ade/<project>:1-arm64`
with the locked `gx` group (GX 1.25.0, pandas 3.1.2, DuckDB 1.5.6). `linux/<project>.json` is
that run; its 45 plan/evidence/suite hashes equal the macOS run's.

```bash
uv sync --locked --group gx
uv run --group gx python experiments/comparators/attribution.py --work ~/.capy/work/e-comparators/e4
experiments/comparators/run_linux.sh /tmp/e4-linux helixops_saas airbnb
```
