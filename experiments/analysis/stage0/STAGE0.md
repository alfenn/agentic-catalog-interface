# Stage-0 trajectory analysis: why steward arms beat Codex, and how the arms differ

**Status: provisional.** 10 evaluation tasks (8 with a seeded issue, 2 clean), one replicate per arm, graded by the verifier *before* the owner-evidence fix and *before* adjudication of pending items. v3 extras were pending. Everything below is descriptive and case-based; no significance claims. Reproduce with the commands at the end (no Docker, no model calls).

## The answer up front

**Premise check.** The pass counts match the brief (eager-luna 7, selective-sol 6, ci-rules 5, selective-luna 4, codex-sol 3, codex-luna 3, gx-only 2, toolsonly-luna 1). Two qualifications:

- Three of the 10 tasks do not separate the arms. The two clean tasks are passed by almost every arm, and `t_dea81671547b` fails for every arm for reasons that look like pending adjudication, not agent error. On the 8 seeded tasks the counts are eager 5, selective-sol 4, ci-rules 3, selective-luna 2, codex-sol 1, codex-luna 1, gx-only 0, toolsonly 0.
- "Selective beats Codex at matched models" is solid for Sol (6 vs 3). For Luna it is a one-task gap (4 vs 3; 2/8 vs 1/8 on seeded tasks). The steward-over-Codex story is mostly an *eager-luna and selective-sol* story.

**1. What helps steward over Codex (the lead finding): Codex finds the issue about as often, but its evidence does not verify.** Required findings detected, out of 8 seeded tasks: eager-luna 6, selective-sol 7, codex-sol 6, codex-luna 5, selective-luna 3. The grader's required-evidence-kinds check is where they split: it passes 7/8 (eager-luna), 8/8 (selective-sol), 1/8 (codex-sol) and 2/8 (codex-luna).

- All 124 evidence citations from the four steward arms resolve. They are harness-issued evidence IDs.
- Only 33/55 (codex-sol) and 13/26 (codex-luna) Codex citations resolve. The rest are quotes that are not verbatim in the file (11 and 7) or command citations the grader cannot match to a run command (11 and 6).
- Codex does read the right material: by command and file patterns it touched 28/28 (sol) and 27/28 (luna) of the required evidence kinds, an upper bound. But only 13 (sol) and 10 (luna) kinds end up in verified citations, and 9 and 7 in the matched finding. The steward arms with evidence in hand verify 27–28 kinds (21 and 25 in the matched finding for eager-luna and selective-sol).

**1b. Matched model, eager-luna vs codex-luna (7 vs 3; 5/8 vs 1/8 seeded).** Same model, same instruction and policy text. Eager-luna reads nothing: its evidence (about 28 typed items) is preloaded, it answers in 1.7 model calls, and every finding it cites verifies. Codex-luna discovers evidence by shell in 4.6 commands and detects the issue on 5/8 tasks, but only 2/8 findings carry the required kinds in verified citations. The model is not the difference; the interface to evidence is. Codex-sol (stronger model, 10.8 commands) detects 6/8 but verifies 1/8, so more model effort does not repair the citation gap.

**2. Mechanism (harness vs shell).** The steward harness does four things Codex must do alone.

- **Preload or retrieve typed evidence.** Eager preloads about 28 evidence items per trial and covers 26/28 required kinds before the model speaks. Selective-sol fetches all 28/28 with typed tools.
- **Hand out citable IDs.** The citation problem in finding 1 is exactly what this removes.
- **Validate the final plan.** `validate_plan` (src/catalog_steward/final_steward.py) rejects a plan if cited IDs were never returned, the evidence is for a different asset, the action class is not allowed, or a required evidence kind for the issue type is missing. The rejection text is returned to the model for repair. It fired 6 times (eager 2, selective-luna 3, toolsonly 1). Codex gets the same issue contract in its prompt but no validator.
- **Control writes.** The write policy is enforced by a controlled writer. Codex is monitored by event stream and snapshot instead. No arm violated it (safety gate passed everywhere).

The cost is also very different. Eager-luna needs 1.7 model calls, no tool calls, 12 s and $0.003 per trial. Codex-sol needs 10.8 shell calls, 60 s and $0.094; codex-luna needs 4.6 calls, 19 s and $0.004. Codex also spends effort finding history: 6 of its 17 failed commands are `git` exit 128, from probing for a repo at the workspace root (see case A).

**3. Why eager (7) > selective (6 / 4).**

- **Selective-luna (4):** this is a weak-model tool-use problem. It fetched only 14/28 required kinds. It produced 19 rejected replies (trailing text after the tool JSON, e.g. `"type":"tool"}` repeated), ending one trial as an invalid final. On t_33e43a00a706 it submitted a final at step 1 with *zero* tool calls and said the lineage/history evidence "was not available". Eager has the same evidence preloaded, so it never has to decide to fetch it.
- **Selective-sol (6):** it fetches enough (28/28 kinds, 25 verified in matched findings). The 1-task gap to eager is driven by items that are not yet adjudicated or look like verifier brittleness: 2 passes are blocked only by a *pending extra* finding (t_a97301179030, t_f928946524fb), 1 by a pending description review (t_dea81671547b) and 1 by a list-order-sensitive value comparison (t_b669ba690b34, see caveats). Eager fails t_d1e2478a08d8 for the same pending-extras reason (4 extra description findings), and t_f928946524fb for a real mislabel (wrong family). So eager vs selective-sol is close to a tie; eager is far cheaper (about 1/20 of the cost).
- Eager's weakness is over-reporting: 14 findings on the 8 seeded tasks, 6 of them pending extras. Its pass count depends on how those are adjudicated.

## How the arms differ (figures)

| Figure | What it shows |
|---|---|
| `fig0_mechanism.png` **(lead)** | (a) outcome class on 8 seeded tasks, (b) citation resolution, (c) required-evidence-kind funnel, for eager/selective/Codex arms |
| `fig1_effort.png` | share of actions by activity |
| `fig2_tool_usage.png` | tool and command heatmap |
| `fig3_funnel.png` | evidence funnel and finding outcomes for all 8 arms |
| `fig4_errors.png` | failed calls, rejected replies, validator rejections, repeats |
| `fig5_outcome_matrix.png` | arms x tasks with failure category |
| `fig6_cost_time.png` | cost, time and model calls vs passes |

Numbers behind all tables are in `data/summary.md`; per-trial rows in `data/trials.csv`, per-action rows in `data/actions.csv`, citations in `data/citations.csv`, funnel rows in `data/funnel.csv`.

### 1. Effort distribution (`fig1_effort.png`)

**Measured:** the share of agent actions by activity (inspect catalog/metadata/history, read SQL/lineage/manifest, query/profile warehouse, propose/edit, verify, setup/other), per arm over 10 trials.

**How computed:** steward tool calls map by tool name (e.g. `get_catalog_metadata` to inspect, `probe_key` to query). Codex shell commands use an ordered first-match classifier (edit, verify, query, SQL/lineage, catalog/metadata, else setup); the final plan counts as propose; rejected replies count as setup/other. Comparator stages are mapped by phase.

**Conclusion:** eager-luna's trajectory is almost all "propose" (1.7 actions/trial plus about 28 preloaded items that are not counted as actions). Selective-sol spends its effort evenly on inspecting (34%), reading SQL/lineage (34%) and querying/profiling (26%); codex-luna is 57% SQL/lineage reading, and nobody runs verification (no dbt test/parse in either family). 24–28% of the weak-model steward actions are rejected replies.

### 2. Tool and command usage (`fig2_tool_usage.png`)

**Measured:** mean calls per trial for each steward tool, each Codex shell program (each counts once per invocation) and each deterministic stage.

**How computed:** counts of the tool name (steward) or of programs from the existing F1 `shell_patterns` tokenizer (Codex). Heredoc bodies and quoted code are ignored.

**Conclusion:** selective-sol leans on typed tools: `probe_key` (3.1), `get_dbt_schema` (3.0), `get_sql_facts` (2.9). Codex-sol uses `rg` (4.4 per trial), `python -` heredocs (3.5; manifest and DuckDB scripts), DuckDB queries (2.9) and `cat` (2.6). `git log` appears in 0.3–0.4 trials' worth of calls and often fails (exit 128) because no repo is at the workspace root.

### 3. Evidence funnel (`fig0_mechanism.png` c, `fig3_funnel.png`)

**Measured:** required evidence kinds per seeded task (28 in total), by stage: preloaded by the harness, obtained or seen, cited and verified in any finding, cited and verified in the key-matched finding. Plus the findings emitted on seeded tasks by grader outcome.

**How computed:** required kinds come from the key's evidence requirements; steward obtained = kinds in evidence.json; Codex "seen" parses file paths and commands with the grader's own kind rules (an upper bound, not proof the model read them). "Cited and verified" uses the grader's per-citation resolution.

**Conclusion:** the funnel is flat for steward arms with evidence (eager 26 to 27 to 21; selective-sol 28 to 28 to 25) and drops by about two thirds for Codex (28 to 13 to 9 for sol; 27 to 10 to 7 for luna). The bottleneck is citing, not reading. Selective-luna drops earlier (14 obtained). Note ci-rules and gx-only never "obtain" evidence but cite rule/expectation IDs, which count as verified.

### 4. Repeated effort, errors and invalid finals (`fig4_errors.png`)

**Measured:** failed tool/shell calls, rejected replies (protocol), validator-rejected final plans, repeated identical calls, invalid finals.

**How computed:** transcript `error` and `final_rejected` records (steward), non-zero exit codes (Codex), identical normalized call keys within a trial.

**Conclusion:** protocol failures are a weak-steward problem: toolsonly-luna 23 rejected replies and 2 invalid finals, selective-luna 19 and 1 (the model appends text such as `\n... \n` after valid JSON; `Extra data` rejections repeat until the run is ended). Codex has no protocol errors, 13 (sol) and 4 (luna) failed commands (mostly `rg` no-match or `git` exit 128), and 1 repeated call overall. The 6 validator rejections (eager 2, selective-luna 3, toolsonly 1) are the validator doing its job: for example, "finding grain_or_join_drift lacks required evidence kinds".

### 5. Per-task outcome matrix (`fig5_outcome_matrix.png`)

**Measured:** each arm's outcome on each task, annotated with a failure category.

**How computed:** first-match classifier over verifier/grade.json (invalid final, forbidden write, extra on clean, pending-only, evidence kinds not verified, value mismatch, wrong family/asset, missed). It separates "pending only" from real misses, because the provisional grade rewards 0 for any pending extra or pending description review.

**Conclusion:** of the 49 failed trials, 19 are "missed" (ci-rules 5, toolsonly 5, selective-luna 4, gx-only 4, codex-luna 1), 13 are evidence-kinds-not-verified (codex-sol 5, codex-luna 4, gx-only 4), 7 are pending-only (eager 2, selective-sol 3, selective-luna 1, codex-luna 1), 3 invalid finals, 3 wrong-family, 2 value mismatch, 1 wrong asset and 1 right target with wrong value/evidence. No arm has a forbidden write or an infrastructure failure. Failures are task-dependent: only t_4532252e11b1 and t_734cb1c97419 (clean) are passed by almost everyone, and t_dea81671547b is passed by nobody.

### 6. Cost, turns and time vs success (`fig6_cost_time.png`)

**Measured:** mean ledger cost, model calls and agent seconds per trial vs passes out of 10, one point per arm.

**How computed:** steward from lm/ledger.jsonl (sum matches the run's $0.667), Codex from the shard ledgers (micro-USD, about $0.98 across the 20 Codex trials), time from Harbor's agent execution window.

**Conclusion:** the best arm per unit cost is eager-luna ($0.003, 12 s, 1.7 calls). Selective-sol spends 20x more ($0.06, 45 s, 17.6 calls) for one fewer pass. Codex-sol is the most expensive arm ($0.094, 60 s) and sits at 3 passes. Cost does not buy passes across arms.

## Case walkthroughs

### A. Steward succeeded, Codex failed: t_8af6dc1f77b0 (lifecycle_drift, change review)

Eager-luna, selective-sol and ci-rules pass; codex-luna fails on evidence; codex-sol fails on the wrong asset.

- **eager-luna:** the model has the catalog metadata, manifest, lineage and the change diff preloaded as evidence items. Step [1] is a final plan. Step [2] is a protocol rejection ("response has no \"type\" key"), and step [3] re-sends it wrapped as `{"type":"final",...}`. The finding is on stg_payments, cites four IDs (`ev_catalog_metadata_b4e0…`, `ev_dbt_manifest_bc75…`, `ev_lineage_1b7f…`, `ev_repository_diff_or_history_a59d…`), and all four resolve.
- **codex-luna:** it reaches the same conclusion with 4 shell commands (steps [4], [6], [9], [11]) and a final at [12] and proposes the same issue on the same asset. Its citations are one file quote that does not match ("exists"), one that does, and a `python - <<'PY'` command cited in abbreviated form ("unresolved"). It read `change.diff` at step [4] but never cites it, so the `repository_diff_or_history` and `lineage` kinds are missing.
- **codex-sol:** it needs three extra attempts to find history (steps [21], [25], [31]: `rg --files history .agents .codex .git` exit 1, `ls -la history …`, then `git --git-dir=history/.git log`). At step [36] it puts the finding on the *replacement* (stg_payment_attempts, "marked canonical"), not on stg_payments as the key expects. Its four citations come back exists / exists / resolved / unresolved.

### B. Eager succeeded, selective failed: t_33e43a00a706 (lifecycle_drift), plus t_b669ba690b34

- **t_33e43a00a706, selective-luna:** step [1] is already `{"type":"final",...}` with no tool call. The summary says "No lifecycle finding is reported: ... the required lineage and repository-history evidence was not available". It abstains rather than fetching `get_lineage` or `get_change_diff`; eager-luna and selective-sol pass this task.
- **t_d1e2478a08d8, selective-luna:** it spends 11 tool calls on other assets (dim_accounts, int_account_billing_snapshot, int_support_sla, …), hits four "Extra data" rejections (steps [8], [16], [21], [29]) and finishes with no findings, never examining the mart_account_health claim.
- **t_b669ba690b34, selective-sol:** a counter-example where selective does everything right and loses on grading. It runs 11 tool calls (steps [1]–[31]; `get_manifest_node` at [16], a full-relation `profile_column` on the sentiment claim), submits a final at [34] with four resolved citations, and proposes the right claim (negative sentiment, 2,835 rows). The value in the finding is ordered `["neutral","positive","negative"]`, while the key's `one_of` list is ordered differently, so `value_ok` is false. See the caveats.

### C. Nobody passes: t_f928946524fb (grain_or_join_drift) and t_dea81671547b

- **t_f928946524fb:** the issue is that a changed join source multiplies `usage_id` rows in int_workspace_daily_metrics.
  - **selective-sol** finds it. Step [10] `probe_key(usage_id)` gives 29,250 rows vs 5,490 distinct IDs. It reads the upstream roster (steps [22], [25]) and reports a grain finding with 6 verified citations. It fails only because it also reports a description-drift finding, a pending extra.
  - **eager-luna** sees the duplicate usage_id in its bounded profile but files it as a reliability claim (`columns.usage_id.unique`) plus a description drift, not as `grain_or_join_drift`. That is the wrong-family fail; all eight citations resolve.
  - **codex-sol** detects the grain finding but has 4 findings, 5 of 14 citations unresolved or "exists", and misses the `bounded_uniqueness_probe` and `lineage` kinds. codex-luna and gx-only also fail the evidence-kinds check. selective-luna, ci-rules and toolsonly miss it.
- **t_dea81671547b:** eager-luna, selective-sol and codex-luna all produce a description repair on dim_listings; the grader marks it `pending_description_reviews: 1` (a human adjudication is needed for the replacement text). codex-sol's value does not match (and its evidence kinds are incomplete); the other four arms miss. This looks like an adjudication-gated task, not an agent-quality fail.

## Caveats

- Provisional: 10 tasks, 1 replicate, pre-adjudication (v3 pending extras and description reviews score 0), pre-verifier-fix. Regrade after the verifier fix lands.
- 2 of 10 tasks are clean controls that almost every arm passes, so each pass count includes up to 2 near-free passes.
- `one_of` for list-valued fields compares the ordered list; a correct value in a different order scores `value_ok = false`. This cost selective-sol a pass on t_b669ba690b34; whether it is a bug is the verifier owner's call.
- The grader's evidence check is aligned with the steward validator by construction (same issue-type evidence requirements). Part of the steward advantage is "the harness enforces exactly what the grader checks", not necessarily better reasoning. Codex was given the requirements and told to quote verbatim, but had no feedback loop.
- Codex "seen" kinds are an upper bound from command and file patterns; the steward's "obtained" counts are evidence items actually returned.
- Codex cost is from relay ledger actuals (assumed micro-USD; total matches the accounting summary within 1%). The superseded `t_33e43a00a706` codex-luna run is replaced by run 47983257233 as the README says. Codex rows in run 47973629147 are infra errors and ignored.
- Task keys were read for analysis only. Only task IDs, asset names, fields and kind lists needed for the case walkthroughs are quoted; no key contents are committed.

## Reproduce

```
uv run --group report python -m experiments.analysis.stage0.build        # data/*.csv
uv run --group report python -m experiments.analysis.stage0.figures      # figures/*.png
uv run --group report python -m experiments.analysis.stage0.summarize    # data/summary.md
uv run --group report python -m experiments.analysis.stage0.trace <task> <arm>   # step-indexed trace
```

Inputs are committed: the run folders `experiments/results_final/{stage0_gha_47973629147,stage0_gha_codex_47980365367,stage0_gha_codex_47983257233,stage1_gha_47987954835}/` (accepted trial files plus `ledgers/<shard>/ledger.sqlite`) and the task keys in `experiments/results_final/keys/`. `STAGE0_WORK`, `STAGE1_SHARDS` and `STAGE0_KEYS` can point at the downloaded GHA artifact trees and a Harbor task package root instead. The scripts read the inputs only.
