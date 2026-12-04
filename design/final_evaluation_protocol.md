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

None yet.
