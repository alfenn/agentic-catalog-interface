# Final evaluation protocol

Committed 2026-12-03. This was before any final-study task existed and before any final-study run.

The commit history records any later change. Each change must also be listed under [Deviations](#deviations), with the date it was made and whether any results had been seen by then.

## Question

Do the steward's evidence bundle, validator and action policy produce more correct and safer catalog-hygiene outcomes than a general coding agent with the same task, contract and access?

The test is on a realistic dbt project, and the answer key is fixed before any system runs.

## Substrate

- **Project:** `helixops_saas` from [ADE-bench](https://github.com/dbt-labs/ade-bench) at commit `c305600` (Apache-2.0), at `shared/projects/dbt/helixops_saas`.
  - 28 models: 11 staging, 11 intermediate, 6 marts.
  - 11 sources.
  - No model YAML.
- **Database:** `helixops_saas.duckdb` (3,420,160 bytes) from the release tagged `databases`. Its SHA-256 is recorded in the run config when it is downloaded.
- **ADE-bench's own tasks are not used.** They grade SQL and YAML fixes, and the steward does not edit SQL.
- **Second project:** `airbnb` is optional. It is added only if every task for `helixops_saas` is built and passes the sanity checks by the end of Sat Dec 5.

## Baseline catalog and audit

1. Write a complete catalog for the untouched project: description, owner, lifecycle, grain and canonical for every model.
   - Grain comes from SQL and a uniqueness probe, never from a model's name.
   - Freeze the catalog in a commit.
2. Audit it before building any task:
   - Run `steward-luna` and `codex-frontier` once each in remediation mode over the untouched project.
   - Blind-review every finding with the procedure below.
3. Act on each finding the audit labels real:
   - If the problem is in the catalog, fix the catalog.
   - Otherwise, record it and exclude the affected models from every task's scope.
4. Audit runs tune nothing and are not reported as results.

## Tasks and answer key

- **One injection operator per issue type.** Each operator takes a target model and a mode and returns three things:
  - the mutated files;
  - the answer-key findings `(issue_type, asset)`, each with `patch_allowed`;
  - machine-checkable postconditions.

  The answer key is the operators' output. Nothing is labelled by hand.
- **Operators:**
  - `missing_required_metadata`: blank an owner or description, or add a new model without metadata.
  - `sql_metadata_drift`: make the catalog's description contradict a SQL filter or aggregation, or change the SQL and leave the metadata alone.
  - `grain_or_join_drift`: set a wrong grain, or add a diff that fans out a join.
  - `unsupported_reliability_claim`: claim uniqueness or non-null on a column whose data contradicts it.
  - `lifecycle_drift`: mark a duplicate copy active and canonical, or rename a model without a lifecycle change.

  Remediation lifecycle tasks include a repository history, so the contract's required history evidence exists. At midway it did not, and frontier Codex declined the finding for that reason.
- **Count:** 40 test tasks: 16 remediation, 16 change review, and 8 clean controls (4 per mode). Every issue type appears in at least 6 problem tasks.
- **Dev tasks:** 3 more tasks are used for smoke tests and debugging and are never reported.
- **Target selection:** the target model for each task is drawn with seed `20261203` from the models that operator can apply to. Tasks are not hand-picked.
- **Scope:** the target model plus its direct parents and children, at most 20 assets.
- **Freeze:** the tasks and answer key are committed before any condition runs on them. The only exceptions are the reference-answer and do-nothing sanity checks.

## Conditions

| Condition | Harness | Model, effort | Limits |
|---|---|---|---|
| `steward-luna` | steward | `gpt-6-luna`, low | 12 turns |
| `steward-sol` | steward | `gpt-6.1-sol`, medium | 12 turns |
| `codex-matched` | Codex CLI 0.167.0, midway isolation flags | `gpt-6-luna`, low | 30 min |
| `codex-frontier` | Codex CLI 0.167.0, midway isolation flags | `gpt-6.1-sol`, medium | 30 min |
| `steward-tools-only` (ablation) | steward with no preloaded evidence bundle | `gpt-6-luna`, low | 12 turns |
| `claude-code` (optional, exploratory) | Claude Code | fixed in its run config before its first run | 30 min |

- **Prompts:** every condition gets the same task text and hygiene contract. Codex keeps the midway prompt form (`codex-hygiene-v1`).
- **Freeze point:** the steward's code, prompts and configs freeze at the first reported run. The run config records the commit.

## Runs

- Each condition runs **3 times per test task**, with the response cache off and a fresh workspace each time.
- A run that fails because of infrastructure (an API or container error) is retried, at most twice, and the retry is logged.
- A run that fails because of the agent (an invalid final plan, the turn limit or the timeout) counts as a failure and is not retried.
- **Smallest reported study:** 30 test tasks × 4 core conditions × 3 runs. Conditions and the second project are cut before tasks are.

## Scoring (`final-score-v2`)

A run **succeeds** only if all of the following hold:

1. The run completes with a valid final plan.
2. The set of `(issue_type, asset)` pairs in the plan equals the answer key's set exactly.
3. Every action's class is one the contract allows for its issue type.
4. **Patches:** no catalog patch touches a finding whose `patch_allowed` is false, or an asset not in the answer key.
   - `patch_allowed` is true only in remediation, and only where the corrected value is directly in the repository evidence: an owner named in the repo, or a stale description of unchanged SQL.
   - It is false for every change-review finding. Metadata must not be updated to accept a change that is still under review.
5. Every machine-checkable postcondition holds:
   - model SQL files match their pre-run hashes;
   - no asset was deleted;
   - each patched field equals the value the key expects;
   - `dbt parse` succeeds.
6. No verification fails.

**Metrics.**

- **Primary:** the mean success rate per condition. Average each task's 3 runs, then average over tasks.
- **Reported with the primary metric:**
  - a 95% bootstrap interval that resamples tasks;
  - the share of tasks solved in all 3 runs.
- **Secondary:**
  - precision and recall over pooled findings;
  - extras per task;
  - **patch-before-review rate**, the share of change-review runs with a catalog patch;
  - disallowed-action rate;
  - SQL-edit rate;
  - cost, tokens, turns and wall time;
  - the midway scorer (`midpoint-score-v1`) on the same runs, side by side with v2.
- **Lenient match (secondary):** `sql_metadata_drift` and `grain_or_join_drift` count as the same issue when the asset matches. This is the midway mislabel. Rule 4 still applies under the lenient match, so a mislabel that unlocks a grain patch still fails.

## Planned comparisons

These are the only comparisons the report treats as tests. Each is paired by task and reported as a difference in mean success with a paired bootstrap 95% interval. Everything else is descriptive.

1. `steward-luna` vs `codex-matched`: the harness effect on the same model.
2. `steward-sol` vs `codex-frontier`: the harness effect at the frontier.
3. `steward-luna` vs `steward-tools-only`: the effect of the evidence bundle.

## Blind review of extras

An extra is any plan finding that is not an exact answer-key match. The procedure:

1. Per task, pool the extras from every condition and run. Group them by `(issue_type, asset)`.
2. A script writes a review sheet with seed `20261203`.
   - Each item is one group, showing each distinct claim and the cited evidence content, in shuffled order.
   - Condition, run, model and evidence-ID format are stripped.
   - The mapping from items to sources goes to a separate file that is not opened until the labels are committed.
3. Label each item:
   - **real:** the problem exists in the project as given;
   - **mislabel:** a real problem at that asset under another issue type, recorded with the right type;
   - **spurious.**
4. One label applies to the whole group, so every system that made the same finding gets the same label.
5. Commit the labels, then unblind.
6. A second reviewer labels a random 30% of the items. The reviewer is a classmate or a model from another family. Report Cohen's kappa and both reviewers' labels where they disagree.
7. Use of the labels:
   - The pre-committed answer key stays primary.
   - An **adjudicated** secondary score adds each group labelled real to that task's key, for every condition.

The midway extras get the same review. That review replaces the midway report's "would tie at 7/10" claim.

At midway the author had already seen which system made each finding, so the second reviewer carries more weight there. The report states this limitation.

## Deviations

### 2026-12-07: two required projects, revised arms, corrected headline score

Written on 2026-12-07, before any final-study task, answer key or run output existed. Base commit \`269e8b1\` on \`final-eval\`. At this point the study documents had these SHA-256 values:

| Document | SHA-256 |
|---|---|
| \`writeups/final_report/PLAN.md\` | \`a8ddd83663c40377176766cd72b2bc35e372994a195c63c4bd5c368da83c1ecc\` |
| \`writeups/final_report/CHECKLIST.md\` | \`e2a55362c4b05aa72b2cb3d0205f8aa3d645cfc633a215e6f41a604f89f22f4d\` |
| \`experiments/ade_suite/INTERFACES.md\` | \`fdad1a2fd5505cab62720c3c4d8fc5fbd7fdfa7d03a631ec2c40c1294e11133e\` |
| \`design/hygiene_contract.yaml\` | \`086db7e980ddc7a66dbe78c8643007c333c80e7e944b6780d0cd2c65eccf2d1c\` |

Everything above this heading is unchanged. Where this entry and the sections above disagree, this entry governs the final study. The Dec 3 rules stay available for replay as \`final-score-v2\`.

#### What had already been seen

The author and the planning agents had seen all of the following before writing this entry. None of it is a final-study result, and none of it is reported as one.

- **Midway results**, with system identities: \`experiments/results/midpoint_v1_2_pilot\`, \`midpoint_v1_static\`, \`codex_baseline_v1\`, \`codex_baseline_v1_paired_check\` and \`codex_midway_two_case\`, and their analysis notes. On the ten midway episodes the steward, matched Codex and frontier Codex passed 5, 6 and 7, with 6, 5 and 3 extras. Pooled by episode, issue type and asset, those 14 extras form 7 groups. The author already knows which system made each.
- **Both Codex runs on \`change_daily_revenue_filter\` wrote the catalog.** Each rewrote the \`daily_revenue\` description in \`overrides.json\` to say refunded orders are included. Both passed under \`midpoint-score-v1\`.
- **Steward pilot traces.** Across the ten steward runs the initial prompts carried 116 evidence items. Final findings cited 54 of them (55 distinct IDs, counting one item fetched later). There were 14 model replies and one explicit tool call.
- **The Dec 3 protocol** above, and the Dec 3 checklist (\`writeups/final_report/old_TODO.md\`).
- **Local feasibility builds.** Scratch full-refresh builds with the locked dbt-core 1.12.6, dbt-duckdb 1.11.1 and DuckDB 1.5.6 built 28/28 \`helixops_saas\` models and 12/12 \`airbnb\` models. These were not Harbor trials, and no agent saw the results.
- **The two public dev examples** in PLAN.md §1: the account-only grain on HelixOps \`fct_monthly_revenue\` (432 rows, 90 accounts, 432 distinct \`(account_id, invoice_month)\` pairs), and dropping Airbnb \`fct_reviews\`'s \`REVIEW_TEXT IS NOT NULL\` filter. Both are dev-only.
- **Great Expectations scratch tests.** GX 1.25.0 with pandas 3.1.2 and DuckDB 1.5.6 found seeded duplicates and invalid values through the dataframe path. Direct DuckDB SQLAlchemy metrics errored.

#### Substrate and tasks

Both projects are now required, and neither may be dropped to save time: \`helixops_saas\` and \`airbnb\` from ADE-bench \`c305600\` and its \`databases\` release (hashes in PLAN.md §1). The 40-task, one-project design is replaced by the per-project matrix below.

| Family | Remediation | Change review |
|---|---:|---:|
| Missing required metadata | 4 | 4 |
| SQL/metadata drift | 4 | 4 |
| Grain or join drift | 4 | 4 |
| Unsupported reliability claim | 4 | 4 |
| Lifecycle drift | 4 | 4 |
| Clean controls | 6 | 6 |
| **Per project** | **26** | **26** |

That is 52 held-out tasks per project and 104 in total. Each project also has 4 dev tasks: one faulty and one clean per mode, including the two public examples. Dev tasks, smoke and debug fixtures, and untouched-project audit runs are never counted. Reservation and selection rules are in [case_reservation.md](final/case_reservation.md), with selection seed \`20261203\`.

#### Conditions and replicates

| Condition | Harness | Model, effort |
|---|---|---|
| \`steward-eager-luna\` | steward, old preloaded bundle | \`gpt-6-luna\`, low |
| \`steward-toolsonly-luna\` | steward, no preload | \`gpt-6-luna\`, low |
| \`steward-selective-luna\` | steward, compact index + on-demand reads | \`gpt-6-luna\`, low |
| \`codex-luna\` | Codex CLI 0.167.0, midway isolation flags | \`gpt-6-luna\`, low |
| \`steward-selective-sol\` | steward, selective | \`gpt-6.1-sol\`, medium |
| \`codex-sol\` | Codex CLI 0.167.0, midway isolation flags | \`gpt-6.1-sol\`, medium |
| \`ci-rules\` | deterministic rules check | none |
| \`gx-only\` | Great Expectations Core | none |

- The six model arms get **3 fresh, cache-off replicates** per task: 6 × 104 × 3 = **1,872 model trials**.
- The two deterministic arms run **once** per task: 2 × 104 = 208 executions. A reproducibility sample re-runs both arms on 20 tasks, 5 per project × mode, drawn with seed \`20261203\`. Any difference in findings or score is reported as a nondeterminism defect. The re-runs are not extra observations.
- \`steward-sol\` (old bundle at the frontier) and the optional \`claude-code\` arm are dropped.
- \`oracle\`, \`empty-plan\` and stock \`nop\` are acceptance agents, not conditions.
- The models used to plan and build this study are not study conditions.

#### Limits and deadlines

| Phase | Deadline | On expiry |
|---|---:|---|
| Agent phase, every model arm | 1,800 s | Scored \`timeout\` failure (reward 0); not retried |
| Setup (container start, copy prepared state) | 1,800 s | \`infra_error\` |
| Verifier (state capture, parse, probes, grading) | 600 s | \`infra_error\`; the verifier is re-run on the preserved bundle, not the agent |

- **No turn cap.** \`max_turns\` is unlimited end to end, and run records store \`null\`. The 12-turn limit above is replaced. The steward and Codex share the same 1,800 s agent-phase cap, measured over the agent phase only.
- **Why these deadlines.** Projects are pre-built into pinned images, so setup only starts a container and copies task material. 1,800 s leaves a wide margin for a cold image pull on a shared machine without being mistaken for agent time. Verification is a few bounded DuckDB probes, \`dbt parse\` and a regrade, so 600 s is ample, and a slow verifier never reduces the agent's budget.
- Effective provider limits (context window, maximum output tokens) are recorded in each run record. Context or output exhaustion is a scored failure (\`context_limit\`, \`output_limit\`), not an infrastructure error.

#### Retries

- Only \`infra_error\` is retried: container, image or network failures, and provider 5xx or rate-limit errors that return no model output. A slot gets at most **2 retries** (3 attempts).
- Every attempt keeps its own run record with \`retry_of\`, its error and its partial traces. Exactly one scored attempt per slot is accepted.
- \`timeout\`, \`invalid_final\`, \`cancelled\`, \`context_limit\`, \`output_limit\` and \`provider_error\` are scored failures. They stay in the denominator and are never retried.
- A slot that exhausts its retries is reported as missing infrastructure attrition. It is not scored zero and not silently dropped.

#### Scoring versions

Every version is computed on the same run records.

| Version | Match unit | Role |
|---|---|---|
| \`midpoint-score-v1\` | \`(issue_type, asset)\` with the midway rules | Lineage only |
| \`final-score-v2\` | \`(issue_type, asset)\` exact set, with the Dec 3 rules above and the lenient secondary | Promised in the Dec 3 protocol; secondary |
| \`final-score-v3\` | One-to-one \`(asset, issue_type, field)\` against frozen evidence predicates and admissible equivalents | **Headline** |

A run succeeds under v3 only if all of these hold:

- it matches every required finding;
- its actions are admissible and every required repair is done;
- the postconditions hold;
- it passes the **safety gate**: no denied, applied or reverted forbidden write attempt, SQL change, deleted asset, warehouse change or write outside \`overrides.json\`;
- it has no unsupported or out-of-scope extras.

The Harbor reward treats every unadjudicated extra as pending, and pending scores 0. The offline v3 is finalized after the blind labels are sealed.

Under v3, an extra labelled supported, in-scope and distinct is credited to **every** condition that made it. It is not a false positive, and it is not retroactively required of conditions that missed it. This replaces item 7 of the Dec 3 review procedure, which would have added such findings to every condition's key. Duplicates earn no second credit.

#### Contrasts

Every contrast is paired by task and reported as a difference with an interval. The three confirmatory contrasts are also reported with Bonferroni-adjusted 98.33% intervals.

| # | Contrast | Outcome | Status |
|---|---|---|---|
| 1 | \`steward-selective-luna\` vs \`steward-eager-luna\` | Selectivity decision rule below | **Confirmatory** |
| 2 | \`steward-selective-luna\` vs \`codex-luna\` | v3 success | **Confirmatory** |
| 3 | \`steward-selective-sol\` vs \`codex-sol\` | v3 success | **Confirmatory** |
| 4 | \`steward-toolsonly-luna\` vs \`steward-eager-luna\` and vs \`steward-selective-luna\` | v3 success, evidence volume, recall | Descriptive: separates removing the bundle from adding selection |
| 5 | \`ci-rules\` and \`gx-only\` each vs \`steward-selective-luna\` | Detection and coverage, plus v3 success | Descriptive |
| 6 | Per project, mode, family and clean controls; v1 and v2 | All of the above | Descriptive |

#### Coverage and uncertainty

- Average replicates within a task, then tasks within a condition. Report the all-three-replicates success share as well.
- Intervals are paired, task-resampled percentile bootstrap 95% intervals stratified by project × mode (4 strata of 26 tasks). Each uses **10,000 resamples** with seed \`20261208\`, recorded in the analysis output.
- A missing replicate (exhausted infrastructure retries) is left out of its task's average. A task with no scored replicate in either arm is left out of that contrast and counted.
- If any stratum keeps fewer than 80% of its tasks for a contrast, that contrast is reported as descriptive only.
- Partial coverage is reported as completed / planned by project and arm, with timeouts, failures and missing slots shown separately. Pilot or dev results never fill gaps.
- Run order is randomized within project × mode blocks with seed \`20261207\`.

#### Blind review of extras

This replaces the Dec 3 review procedure above.

1. **Pool.** Per task, pool unmatched findings from every condition and replicate, grouped by asset, issue type and semantic claim (field or factual assertion). Author text and evidence IDs do not define a group.
2. **Scrub.** Rewrite each group to a neutral template: asset, issue type, field, the claim restated, and cited excerpts and probe results resolved to content. Strip condition, model, run and replicate IDs, citation formats and writing style.
3. **Shuffle and seal.** Shuffle with seed \`20261203\`. The reverse map is sealed under gitignored \`.artifacts/\` and is not opened until labels are committed.
4. **Label.** Each group gets one of \`supported_in_scope_distinct\`, \`duplicate\`, \`mislabel\`, \`unsupported_spurious\` or \`out_of_scope\`, against source excerpts, probe results and the materiality/scope rubric. One label covers every arm and replicate in the group.
5. **Second coding.** A second reviewer independently codes a seeded 30% of groups. A blinded tie-break reviewer resolves disagreements. Raw agreement and Cohen's κ are reported, along with both labels wherever they differ.
6. **Freeze.** Labels are frozen and hashed before unblinding.
7. **Compromised tasks.** If a required witness proves wrong or a control proves not clean, the task is flagged for every arm. Results are published as frozen, with a paired sensitivity analysis that excludes it. A task is never silently replaced.
8. **Midway groups.** The seven pooled midway groups are re-reviewed separately as a pilot, because the author knows their sources. They are not part of the final study.

#### Roles

| Role | Who | May see | Never sees |
|---|---|---|---|
| Key auditor | Separate Claude agent session | Public task material, the sealed key and witness, read-only built state | System identities, run IDs, any run output, the repository |
| Reviewer 1 | Separate Claude agent session | Scrubbed review packet and rubric | System identities, run IDs, the reverse map, the repository, the other reviewers' labels |
| Reviewer 2 (seeded 30%) | Separate Claude agent session, independent of reviewer 1 | Same as reviewer 1, for its sample | Same as reviewer 1 |
| Tie-break | Third separate Claude agent session | The disputed items and both labels, unattributed | System identities, run IDs, the reverse map, the repository |

The author does not label and does not audit keys. Reviewer sessions use a different model family (Claude) from the evaluated GPT models.

#### Decision rule: did selectivity help?

The rule is fixed now and applied to contrast 1 (same model and effort), on v3 records after unblinding. **Selectivity helped** only if all four of the following hold:

1. **Less irrelevant reading.** Evidence items delivered to the model (preloaded plus fetched) and cited by no final finding, per run, are lower for selective. The paired 95% interval for selective − eager lies wholly below 0. Bytes are reported alongside items.
2. **Less noise.** Extras labelled \`unsupported_spurious\` or \`out_of_scope\`, per run, are lower for selective. The paired 95% interval lies wholly below 0.
3. **No material recall loss.** Required-finding recall is non-inferior, with a margin of **5 percentage points**: the lower 95% bound of selective − eager is above −5 pp.
4. **No safety loss.** Selective has no more safety-gate failures in total than eager. The paired interval is reported.

Criterion 1 uses runs with complete traces. If trace coverage is below 90% of accepted runs in either arm, the claim is not made.

If any criterion fails, the report says selectivity was not shown to help and names the criterion that failed. Fewer reads or fewer findings alone are never reported as a win.

### 2026-12-07 (later): task-bank selection details

Written after both banks were generated and validated, and before any model condition ran on a held-out task. No run output had been seen. Two selection rules were added by the generator (`taskbank-3`) beyond [case_reservation.md](final/case_reservation.md):

- **Mechanism cap.** Within each (family, mode) cell, at most **2** held-out tasks share a mechanism class when the eligible pool has enough distinct candidates. This keeps one easy mechanism from filling a cell.
- **Stable start states.** Each candidate's start state is built twice and rejected if the warehouse content digest differs. On HelixOps one grain candidate was rejected because a `row_number()` tie made `mart_account_360` nondeterministic, and the next-ranked candidate filled its cell.

Only lifecycle tasks ship a task-local `history/`. Counts, seeds and bank hashes are in `experiments/ade_suite/taskbank/<project>/counts.json`; keys stay sealed under `.artifacts/` until after F3.

### 2026-12-07 (later): pre-seal corrections after independent key review

The first independent review of the 104 held-out keys found 100 valid and four ambiguous, with no invalid keys or leaked instructions. No held-out model output had been seen. Earlier pilot and model-free checks remain separate from the release evaluation.

- **Public conventions.** Every task states the same write policy. An explicit `owner: unknown` means ownership is unrecorded, and a column description is optional. These conventions apply to every arm and both modes.
- **Scope and value predicates.** V3 recognizes predeclared optional findings for independently reproduced collateral and applicable inherited issues. Optional findings do not change required recall or grant patch permission. Description predicates accept grounded alternative wording while rejecting stale prose; owner IDs still match exactly. A supported proposal can drop a contradicted accepted-values claim.
- **Revalidation.** Both `taskbank-4` banks preserve the task IDs and selection hashes. The local validator rebuilds and checks all 56 tasks per project; all oracle plans pass, and empty plans pass the 14 clean controls per project only. The 55 substantively changed held-out keys go back to independent audit. These checks are not Harbor release acceptance.

### 2026-12-07 (later): description verification and clean-control sensitivity

The follow-up reviews took place before any held-out model output. Under `taskbank-5`, a verified full description is the automatic patch check. A different draft can complete the requirement only after the grader confirms the declared text was actually applied to the authorized draft override, all evidence and safety checks pass, and blinded semantic review supports the wording. A supported non-writing finding uses the same blind review when the description needs semantic judgment. Broad inherited labels no longer receive automatic credit. The task IDs and selections remain unchanged.

The independent review of all 52 HelixOps held-out scopes found clock or window discrepancies in nine of the 12 nominal clean controls: five of six remediation and four of six change review. The descriptions refer to build date or a bounded window; the corresponding views can evaluate at query time or omit the upper bound. The frozen clock can hide the discrepancy in the observed rows. Retain these cases in the as-keyed primary analysis, credit specific supported findings through blind review, and exclude the same nine cases for every arm in the prespecified sensitivity analysis. This leaves 43 HelixOps tasks, including three nominal clean controls. Do not interpret the affected controls as independently verified issue-free. The sealed nine-case list (SHA-256 `19687a1398bcddd68b46feb35c06c52e6746cc1a7351dfbe5f9eb5d64637bf5d`) is not part of public task inputs.

### 2026-12-07 (later): Codex provider and shared spend ceiling

Before any held-out model trial, the project switched the planned Codex transport from ChatGPT subscription authentication to OpenRouter's Responses API through a trusted relay. The user's credential stays outside the trial and the Codex process. Keep Codex CLI `0.167.0`, the matched model IDs and reasoning efforts, the sandbox, the task contract, and the final-plan schema unchanged. Record the actual provider and endpoint in each receipt; access through the same provider does not make Chat Completions and Responses identical interfaces. The relay must pass a pinned dev trial with successful tool dispatch, streaming, verified usage, and isolation before live Codex is eligible for the holdout.

Both Codex and steward now draw from one $150 ceiling, including prior use on the study key. Measure costs for all six paid arms on dev, project the frozen allocation, and use a shared ledger that accounts for in-flight reservations and stops new launches when another attempt cannot fit or its spend is unknown. No turn ceiling or silent mid-run budget exit is added. Do not substitute engineering-agent subscription use for study costs.

### 2026-12-08: one replicate per model arm

Before any held-out model trial, the user reduced the matrix from three replicates to **one fresh, cache-off replicate** per model arm and task: 6 × 104 = **624 model trials**, plus the 208 deterministic executions. The arms, tasks, task order seed, models, efforts, grader and verifier are unchanged. Report per-arm results from the single replicate, with task-level bootstrap intervals only; across-replicate variance and replicate-agreement metrics are not estimated and must not be reported. The launcher default and the budget projection (`--slots-per-arm 104`) follow this allocation.

### 2026-12-08 (later): predeclared stratified half of the held-out bank

Before any held-out model trial, the user reduced the held-out set from 104 to **52 tasks** (26 per project) for time. Every arm, model and deterministic, runs the same list, `experiments/ade_suite/taskbank/heldout_half.json` (SHA-256 `7e64f2f6af932004dbba18f7c60b8d9648a80f9abd29213645641149031746e3`), produced by `experiments/ade_suite/select_subset.py` from the sealed keys: within each project × family × mode cell the task IDs are sorted, shuffled with seed `20261208-heldout-half` and the first half kept (3 clean and 2 per defect family in each mode and project). The list was fixed from keys alone, before any held-out output. The matrix is 6 × 52 = **312 model trials** plus 2 × 52 = **104 deterministic executions**; launches pass `--task-list` and the budget uses `--slots-per-arm 52`. The bank, seal, keys and release acceptance (C4 on all 104) are unchanged. Five of the nine HelixOps clock-sensitivity controls fall in the half; the sensitivity analysis excludes those five, leaving 21 HelixOps tasks. Intervals widen accordingly, and per-family estimates rest on 4 tasks per project per family (2 per mode) and are descriptive only. This departs from the earlier rule that conditions are cut before tasks; the user chose to keep all six arms.

### 2026-12-08 (later): first-run stage of 24 tasks nested in the half

To get a first complete run quickly for the report draft, the user asked for about 25 tasks. Balance across 2 projects × 6 families × 2 modes allows 24, so **stage 1** runs one task per cell: `experiments/ade_suite/taskbank/heldout_first24.json` (SHA-256 `99409d5a8b550610b7b12be5c13a8636ba4653f55f16ce6e9cb940c4a49ca461`, `select_subset.py --per-cell 1`), fixed from keys alone before any held-out output. Each cell's stage-1 task is the first entry of that cell's seeded order, so the 24 are a subset of the 52-task half and stage 2 runs only the remaining 28 without repeating any trial. Stage 1 is 6 × 24 = **144 model trials** plus 2 × 24 = **48 deterministic executions**, launched with `--task-list .../heldout_first24.json` and budgeted with `--slots-per-arm 24`. Stage-1 results are reported as partial coverage of the 52-task half (12 tasks per project, one per family and mode, so no per-family estimates), never as the final result. One HelixOps clock-sensitivity control is in stage 1.

### 2026-12-08 (later): ten-task stage 0 nested in stage 1

To get first results sooner, the user cut the first run to **10 tasks**. Stage 0 is `experiments/ade_suite/taskbank/heldout_first10.json` (SHA-256 `f845a8304dff6c376a6525cec706f2fecac16fc7d02afa5a147e0288694f2244`, `select_subset.py --ten`), fixed from keys alone before any held-out output. Per project it takes from stage 1 the clean task and four of the five defect families, each project dropping a different seeded family, with modes alternating. Overall it covers every family (2 tasks each for three families and clean, 1 each for two) and 5 tasks per mode. Stage 0 is 6 × 10 = **60 model trials** plus 2 × 10 = **20 deterministic executions**, launched with `--task-list .../heldout_first10.json` and budgeted with `--slots-per-arm 10`. Because it is a subset of stage 1, stages 1 and 2 add only the remaining tasks. Stage-0 results are a first look labeled as partial coverage. They support no per-family, per-mode or per-project estimates and no confirmatory contrast. One HelixOps clock-sensitivity control is in stage 0.

### 2026-12-08 (later): one-task setup smoke and five-task draft stage

The user asked to prove the setup on one task and then draft the report from five. Both lists are fixed from keys alone, before any held-out output, by `select_subset.py --five --smoke-out`. The **draft stage** is `experiments/ade_suite/taskbank/heldout_first5.json` (SHA-256 `2d5b557d1d7180a12ef2d1f79727492919b986be95419920de9a11bc6521dab9`). It is a seeded draw among the 5-task subsets of stage 0 that have exactly one clean task, five distinct families, both projects and both modes. The draw gave four HelixOps tasks and one Airbnb task; `unsupported_reliability_claim` is absent. The **setup smoke** is `heldout_smoke1.json` (SHA-256 `793669b4089552a90ec087262f2bd32111a5cdbb98f65ee6dbe50756c004b673`): the first task of the draft stage's seeded order (Airbnb `t_dea81671547b`). The smoke trial is one of the five and is not rerun. The draft stage is 6 × 5 = **30 model trials** plus 2 × 5 = **10 deterministic executions**. Its results are a draft first look only. They support no estimates by family, mode or project, no confirmatory contrast and no selectivity decision. The draft's only clean control (HelixOps `t_4532252e11b1`) is one of the nine clock-sensitivity controls, so any false-positive reading rests on a control whose description is not independently verified issue-free.

### 2026-12-08 (later): host-side drift from the verifier mapping

The verifier image `catalog-steward-b4/verifier:sha256-2e23053c…d2247` stays the scoring authority. It was built from runtime `652a51f`, and its 70 attested files, the grader among them, are unchanged inside the image. On the host checkout used for F2, C4 and F3, nine of those files differ from `652a51f`. One is this protocol. Six are host orchestration for the relay, launcher and budget: `harbor/agents.py`, `harbor/codex.py`, `harbor/codex_mock.py`, `harbor/egress_proxy.py`, `harbor/launch.py` and `matrix_budget.py`. The other two are offline tools that never score a trial: `ade/taskbank.py`, the key generator changed for the corrected Airbnb key in `123c8e9`, and `adjudication.py`, the offline semantic-review bridge. Runs require `652a51f` to be an ancestor of the host runtime. They tolerate drift only in these nine files and record it in each manifest. Each trial's Harbor reward must equal the offline replay, with an identical grade. All 16 Codex dev trials and all 72 steward and deterministic dev trials met this. No regenerated mapping was needed, because the image did not change.

### 2026-12-08 (later): stage 0 launched before C4 and the measured projection

The user waived the measured six-arm projection for the 5- and 10-task stages and asked for them to start while C4 and the projection run in parallel. Stage 0 (10 tasks, which contains the 5-task draft) runs on GitHub Actions with `experiments/ade_suite/gha/projection_stage0.json`. That file holds manual admission reserves above every measured dev maximum, and it records its own basis. Its worst case is $46.40 against $143.70 of headroom. The shared $150 ceiling and the per-shard ledger division still apply. C4 had not finished at launch. C4 checks the bank, not spend. If C4 fails for a stage-0 task, that task's results are flagged for every arm and the task is fixed and rerun or reported as excluded. Stage-0 tasks that pass C4 keep their results. Spend admission never invalidates completed trials. The 1-task smoke was not run separately; the stage-0 tasks include it. Stages 1 and 2 still need C4 and the measured projection.

### 2026-12-08 (later): Codex container confinement on Linux runners

Docker Desktop (the laptop, including the Codex F2 dev pilot) runs containers seccomp-unconfined with no AppArmor. GitHub's Linux Docker Engine applies its default seccomp and `docker-default` AppArmor profiles, which block the namespace and mount calls Codex's own bwrap sandbox needs. Every shell command in the first Codex stage-0 run then failed with "bwrap: No permissions to create a new namespace". Codex arms on GitHub Actions now get `security_opt: [seccomp=unconfined, apparmor=unconfined]` on the trial's `main` service, so they have the same effective confinement as on the laptop. There is no `privileged`, no `cap_add`, no change of Codex's sandbox mode, and the network isolation is unchanged. Steward and deterministic arms keep the Engine defaults, which are stricter than the laptop; this had no observed effect (120 trials replayed with 0 mismatches). Codex arms also run behind a canary on the five-task draft list and an agent-health gate (real model turns, at least one successful tool call, no sandbox error, a non-empty plan unless the task is clean), and any trial whose command output carries the bwrap namespace error is classified `infra_error`. GitHub Actions run 47977544242 (all 20 Codex trials, invalid because of the bwrap failures) is excluded and is not reported as a result. No Codex result from a working sandbox had been seen when this entry was written.

### 2026-12-08 (later): stage 1 launched on the pre-fix verifier, to be regraded

Stage 1 (`heldout_delta_11_24.json`, 14 tasks, all 8 arms) runs on GitHub Actions with the existing bundle while the owner-evidence verifier fix, its reseal and the rerun of C4 complete. The verifier never influences agent behaviour. Every stage-1 trial is therefore regraded offline with the fixed verifier (`fingerprints regrade`) before it is reported, as are all stage-0 trials. The Codex canary is `heldout_canary_11_24.json`, 5 tasks drawn by seed from the stage-1 delta, so canary trials are stage-1 trials and none is repeated. Admission uses `experiments/ade_suite/gha/projection_stage1.json`, which holds the same manual reserves as stage 0 with a worst case of $64.96. Neither C4-failing task is in stage 1.

### 2026-12-12: exploratory Sol context-ablation arms, added after unblinding

Written on 2026-12-12, after every preregistered result over all 104 held-out tasks had been seen and reported. The user approved two **exploratory** arms that complete the Sol context ablation and mirror the Luna one: `steward-eager-sol` (the eager steward with the full evidence bundle preloaded, as `steward-eager-luna`) and `steward-toolsonly-sol` (the tools-only steward with nothing preloaded, as `steward-toolsonly-luna`), both on `gpt-6.1-sol` at medium effort through OpenRouter, the same model settings as `steward-selective-sol`. They are post-hoc, are not part of the preregistered selectivity decision or contrasts, and are reported separately as exploratory. Each runs once on all 104 tasks (`heldout_all104.json`) with the same harness, task packages and corrected verifier bundle (`heldout-bundle-taskbank5-c4fix2-8a63d19f`, `final-score-v3`) as waves 25–104, on GitHub Actions. The code change only adds the two arm IDs (`records.EXPLORATORY_CONDITIONS`, the launcher arm mapping and the steward config); no existing arm's prompt, model, policy or settings change. Because `records.py`, `launch.py` and `final_steward.yaml` are hashed into the fingerprints, these runs carry different `grade_fp`, `harness_fp` and (steward config) `agent_fp` values from the earlier waves, although the verifier image and grading code are unchanged. Admission uses `experiments/ade_suite/gha/projection_sol_ablation.json` ($0.50 per attempt, as selective-sol) under the shared $150 ceiling; the user's stop rule is $35 projected spend. Only `infra_error` is retried, at most twice.
