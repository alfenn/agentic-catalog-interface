# Cost, behavior and taxonomy: reproducibility appendix

**Purpose and status.** These exhibits extend the [24-task trajectory report](../ANALYSIS.md); they do not change scores. All grades are provisional, pre-adjudication and pre-owner-evidence-verifier-fix. There are 24 matched held-out tasks per arm, one replicate, four clean tasks; no statistical or causal claim is warranted.

## Deliverables

| Use | File | Reading |
|---|---|---|
| Paper, all arms | [cost_passes.pdf](cost_passes.pdf) ([PNG](cost_passes.png)) | True pass-count y-axis, realized mean USD/trial x-axis. A separate zero-dollar panel keeps CI and GX at exactly $0 rather than inventing a log-axis floor. |
| Demo, all arms | [cost_passes_slide.pdf](cost_passes_slide.pdf) ([16:9 PNG](cost_passes_slide.png)) | Same data and visual encoding, larger annotations. |
| Paper, same-model Luna | [luna_eager_selective.pdf](luna_eager_selective.pdf) ([PNG](luna_eager_selective.png)) | Paired outcomes, preloaded vs fetched evidence, citations, and native-indexed traces with a counterexample. |
| Demo, Luna | [luna_eager_selective_slide.pdf](luna_eager_selective_slide.pdf) ([16:9 PNG](luna_eager_selective_slide.png)) | Same matched outcomes and common evidence denominator; simplified trace strip. |
| Appendix | [matched_behavior.pdf](matched_behavior.pdf) ([PNG](matched_behavior.png)) | Two matched cases, cost, trial-level tokens and successful/failed calls. Second case shows selective-sol spending more than eager and passing while eager fails. |
| Machine-readable | [taxonomy.csv](taxonomy.csv) | 192 selected slots, overlapping mechanical flags and native indices; see codebook below. |

Cost/pass plot annotations are means and success counts over **all 24 trials**; the deterministic $0 refers only to model/relay charges, not compute. The two paired cases are illustrative, not selected as representative of every trial. Model cost depends on provider prices, model and cache, not just trace length; a longer trajectory or larger input token count is not itself evidence of waste.

### What the graphics actually show

- **Same model, different evidence policy:** eager-luna 16/24, selective-luna 10/24. Paired decomposition: both pass 9, eager-only 7, selective-only 1, neither 7. For the same 68 task–kind pairs required by the 20 seeded tasks, eager had 62 preloaded and 3 additional fetched, and selective had 0 preloaded and 33 fetched; 61 and 26 respectively were cited and resolved in *any* finding. A task–kind pair is counted once even when multiple items share its kind. A delivered item may be marked `missing`; a resolved citation is not an independent determination that the fact supports the claim. These are observed interfaces and behavior, not proof of why the policies differ.
- **Matched case `t_8af6dc1f77b0`:** eager-luna passed at $0.0027, 33,726 input / 1,590 output tokens, zero tool calls; codex-sol failed at $0.1006, 198,043 / 3,373 tokens, 15 successful + 1 failed shell calls. Selective-sol passed at $0.0624 with 16 successful tool calls. Codex-sol's wrong-target and unresolved-citation outcome is discussed below; it is not established that all its extra activity was waste.
- **Counterexample `t_72fd1591ed83`:** selective-sol passed at $0.0472 and 13 successful tool calls; eager-luna failed at $0.0007 and no tool calls. Codex-sol failed at $0.1010 with 8 successful and 2 failed shell calls, but the required owner finding was complete and its additional findings were pending. The owner-evidence fix and adjudication may change interpretation. This case and selective-sol's 18/24 lead prevent a blanket “more expensive is worse” claim.

## Taxonomy and explicit rules

`generate.py::taxonomy()` labels every selected trial with **independent, overlapping flags**; these are not a partition and their counts must not be summed. `primary_grade_category` is copied from `build.py::failure_category`, a separate ordered, lossy classifier. The grader is the source of outcome and citation status; a flag is a measurement or hypothesis, not a finding of blame.

| Label | Mechanical rule, evidence and level of interpretation |
|---|---|
| `unresolved_citation` | **Observed:** any `grade.json` finding citation status differs from `resolved`. `unresolved_finding_citation_indices` contains zero-based `(finding index, citation index, status)`; these are grader indices, not transcript events. Includes `exists` (source exists but excerpt does not resolve) and `unresolved`; neither proves the conclusion false. |
| `wrong_target_grain_scope` | **Grader-derived:** existing primary category is `wrong_asset`, `wrong_field` or `wrong_family_label`; `wrong_target_basis` retains the category. This is a mismatch against the provisional key, not a judgment that an alternate issue or asset is false. Value mismatches are kept separately under scoring artifacts. |
| `protocol_rejection` | **Observed:** steward transcript `error` records paired with rejected replies. `protocol_rejection_indices` are native transcript `seq`; a rejection is not a failed tool call. `final_rejected` is a separate validator event in the source and not included in this flag. |
| `failed_tool_or_shell` | **Observed:** steward tool result status not `ok`, or completed Codex shell item with nonzero exit. `failed_call_indices` are steward call `seq` or zero-based Codex JSONL line. A nonzero command can be an expected search with no matches and does not automatically imply wasted effort. |
| `exact_repeat` | **Observed:** same full unwrapped Codex command within one trial, or same steward tool and normalized arguments excluding the natural-language `reason`. `repeat_indices` contains prior/current pairs. It overlaps successful/failed counts. Identical calls can be useful after state changes; no general waste claim is made. |
| `premature_stop_candidate` | **Inference candidate, not a grader verdict:** selective/toolsonly or Codex on a seeded task ends with the primary `missed_no_finding` category and zero accepted tool/shell calls. Excludes eager (which receives a bundle) and deterministic arms. It cannot establish intent, available evidence, or whether stopping was unreasonable. |
| `pending_review` | **Grader state:** `pending_extras` or `pending_description_reviews` is nonzero. A pending item receives provisional reward 0 but is not an adjudicated false positive or agent mistake. |
| `scoring_value_mismatch` | **Grader state:** primary category `value_mismatch` (required finding detected and evidence check passed but completion failed). This is not proof of a verifier defect: proposed and keyed values may really differ. The stage-0 list-order example is an observed limitation of the provisional comparison. |

The existing primary category order is: pass → invalid final → safety/denied write → complete required finding with pending extras → clean extra → pending description review → detected but incomplete (evidence or value) → other detected → secondary family label → same target but wrong value/evidence → wrong field → wrong asset → no finding. See `build.py::failure_category` for exact conditions. A trial can have both an unresolved citation and pending extra even though only its first-match category appears in the matrix.

### Hand-audit examples: decision vs inference

Indices in brackets are native steward `transcript.jsonl.seq`, or **zero-based `codex_events.jsonl` line indices**. `grade.json` findings and citations use zero-based list indices. The displayed snippets are short excerpts from agent-visible traces; the full trial directories and private keys are not committed.

1. **Wrong target and unresolved citations:** `t_8af6dc1f77b0` / codex-sol, stage 0. **Observation:** agent message [19] says the old payments model still has a consumer; shell [21] exits 1 looking for history, and [23] successfully reads the manifest. Final [36] puts `lifecycle_drift` on `stg_payment_attempts`; grade finding 0 has citation statuses `exists`, `exists`, `resolved`, `unresolved`, and required detection is false. **Decision:** flag `wrong_asset` and `unresolved_citation`. **Inference:** a target-selection/citation-interface failure is plausible; the trace does not establish why the model chose that target.
2. **Premature-stop candidate:** `t_33e43a00a706` / selective-luna, stage 0. **Observation:** assistant [1] final says “required lineage and repository-history evidence was not available”; no tool call appears; required detection false, reward 0. Eager-luna [1] cites preloaded lifecycle evidence and passes. **Decision:** flag `premature_stop_candidate`. **Inference:** not fetching potentially useful evidence is consistent with the miss, but is not proof that a call would have changed the answer.
3. **Protocol rejection, not failed tool:** `t_d841ac719ab9` / selective-luna, stage 1. **Observation:** [4] emits prose before JSON, [5] reports `Expecting value`, [6] retries `get_sql_facts`; after further calls [26] returns an empty final and the clean trial passes. Eager-luna [1] reports a reliability concern; its extra is **pending** and trial fails provisionally. **Decision:** flag `protocol_rejection` on selective and `pending_review` on eager. **Inference:** retry incurred effort; it cannot be called wasted because this trial eventually passes.
4. **Repeated call and actual duplicate evidence:** `t_b06fa4c49c1b` / toolsonly-luna, stage 1. **Observation:** calls [4] and [46] both ask `get_catalog_metadata` for `dim_hosts` (different reasons); result [47] explicitly says “identical evidence was already delivered in this session”. Grade detects the required grain finding but `value_ok` is false and reward is 0. **Decision:** flag the `(4, 46)` normalized repeat and `scoring_value_mismatch`. **Inference:** the second call delivered no new evidence; whether the repetition caused the failure is unknown.
5. **Pending extra vs evidence failure:** `t_e00968c6c092` / eager-luna, stage 1. **Observation:** tool [1] requests history, final [4] produces a lifecycle finding and additional reliability claims, [5] rejects the missing final wrapper, and [6] resubmits. The required finding is complete, but two extras are pending; reward 0. **Decision:** `pending_review` and `protocol_rejection`, not “false positive” or “misled”. **Inference:** over-reporting can explain the provisional result, not the truth of the extra claims.

**Repeat auditing correction.** The older stage-24 `build.py` table uses a shell key truncated at 300 characters and reports a repeat for codex-sol / `t_734cb1c97419`. The full commands at JSONL [16] and [21] differ after that prefix; this appendix compares the full unwrapped command and therefore does **not** count them as exact repeats. The existing summary remains unchanged for reproducibility; use this appendix's `taxonomy.csv` and figures for repeat analysis.

## Sources, selection, and commands

All paths below are local and read-only. Stages/arms are joined by `(task_id, arm)` and the loader asserts exactly 10 stage-0 plus 14 stage-1 slots for each of eight arms (192 total). `grade.json` supplies existing verifier results; task package keys are read locally to obtain task metadata and required evidence kinds. Key contents and trial directories are not committed.

| Run | Local root | Selection |
|---|---|---|
| 47973629147 | `~/.capy/work/stage0/run-47973629147/combined/shards` | Stage 0: four steward and two deterministic arms. Its Codex trials were infrastructure errors and are excluded. |
| 47980365367 | `~/.capy/work/stage0/run-47980365367/heldout-combined/shards` | Stage 0: both Codex arms, including canary shards; exclude `t_33e43a00a706` / codex-luna. |
| 47983257233 | `~/.capy/work/stage0/run-47983257233/combined/shards` | The superseding `t_33e43a00a706` / codex-luna slot only. |
| 47987954835 | `~/.capy/work/stage1/run-47987954835/combined/shards` | Stage 1: all eight arms, including canary shards, 14 tasks each. |

Default task package root is `~/.capy/work/b1-images/taskbank-5-optional-sql-facts/harbor`; override with `STAGE0_KEYS`. `STAGE0_WORK` overrides the stage-0 root; `STAGE1_SHARDS` overrides the stage-1 shard directory. If the stage-1 combined download lacks trial directories, fetch individual artifacts with `gh run download 47987954835 -R alfenn/agentic-catalog-interface -D <dir>` and arrange shard contents at the configured root; this is a download only, not a Docker or model call. The authoritative selection rationale is also in `experiments/results_final/README.md`.

From repository root, after dependencies and artifacts have been made available:

```sh
uv run --group report python -m experiments.analysis.stage0.build
uv run --group report python -m experiments.analysis.stage0.summarize
uv run --group report python -m experiments.analysis.stage0.cost_behavior.generate
uv run --group report python -m unittest experiments.analysis.stage0.test_stage24 experiments.analysis.stage0.cost_behavior.test_cost_behavior -v
uv run --group report python -m experiments.analysis.stage0.trace t_8af6dc1f77b0 codex-sol
uv run --group report python -m experiments.analysis.stage0.trace t_33e43a00a706 selective-luna
```

The commands read local artifacts and keys only; no model/API call, Docker or secret is required by the analysis. `build` regenerates `../data/{trials,actions,funnel,citations}.csv`; `generate` writes this directory's taxonomy and graphics. A missing selected trial or incomplete model telemetry aborts the run rather than silently excluding it.

## Denominators, telemetry and missing data

- Costs are summed per trial: steward `trusted/lm/ledger.jsonl.cost_usd`; Codex selected shard `ledger.sqlite` settled `actual` amounts divided by 1,000,000. Mean is sum/24. This is recorded realized model/relay spend, not list-price recomputation or infrastructure cost. Both deterministic arms have $0 model cost and no model-token measurement; do not interpret their absent tokens as measured zeros.
- Input/output tokens in matched behavior are **trial totals**, not event-level estimates. Steward sums `input_tokens` and `output_tokens` over ledger rows; Codex uses `trusted/harness.json.usage`. These native provider accounting fields may differ in semantics. Input totals include cached tokens where reported; cache is not added again or subtracted. Output may include reasoning tokens depending on provider. Costs reflect actual cached pricing and model prices, so token totals do not imply a common unit price.
- Source telemetry coverage was validated for all **144 model trials**: steward costs, input, output and cached token values in every row of all 96 ledgers; Codex input/output/cached usage and settled non-null relay costs in all 48 trials. Deterministic token telemetry is N/A (0/48), not zero. The six plotted case trials have 6/6 cost, input, output and call data. Any missing values in these plotted sources abort generation; missing values are never imputed as zero. A completed Codex command with null exit is counted by the existing normalizer as successful; the six selected traces have no such unknown exits. Repeats are overlapping observations, not extra calls.
- A Codex CLI `turn` is not a steward model reply; neither is plotted or compared as a common turn count. Shell invocations and native tool calls are displayed separately labeled as tool/shell calls; they are not equivalent units of work. Protocol rejections, final outputs and evidence preloads are excluded from those call counts.
- Codebook observations overlap; `taxonomy.csv` stores booleans, reference indices, pending counts and the provisional primary category. Stage tags and raw action indices permit rechecking. The exception for known duplicate Codex prefixes above makes the newer exact-repeat metric intentionally differ from the stage-24 summary.
