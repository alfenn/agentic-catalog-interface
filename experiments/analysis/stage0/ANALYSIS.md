# Trajectories across 24 evaluation tasks

**Cost and behavior extension:** [publication and slide figures, trace taxonomy, and reproducibility appendix](cost_behavior/APPENDIX.md).

**Selective-sol now leads, 18/24 versus eager-luna 16/24 and codex-sol 9/24.** The 14 new stage-1 tasks reversed the stage-0 eager lead: selective-sol went 12/14 versus eager 9/14. This is a descriptive result from one run per arm and task, **not a significance or causal claim**. All scores remain provisional: stages 0 and 1 were run before the owner-evidence verifier fix, and v3 extras and some description repairs await adjudication.

![Mechanism comparison](figures/fig0_mechanism.png)

## What explains the outcomes?

**The “similar detection, different verification” finding holds for Sol, but not all arms.** On the 20 tasks with a seeded required finding, selective-sol detected 18 and codex-sol 17; their required evidence-kinds checks passed in 20 and 7, respectively. Evidence-kinds OK is a verifier component, not success: it can be true for a provisionally matched finding that is not counted as detected because its description value awaits semantic review. Completed required findings are 17 and 6. In stage 1 alone, both Sol arms detected 11/12, while evidence kinds passed 12/12 for selective and 6/12 for Codex (see [stage comparison](figures/fig7_stage_replication.png)).

For Luna, the more precise comparison is eager-luna versus codex-luna: detection 16/20 versus 15/20, evidence kinds 17/20 versus 4/20, and passes 16/24 versus 6/24. **Selective-luna is different:** it detected only 8/20, below codex-luna's 15/20, although it passed more tasks (10 versus 6). The blanket statement that all steward arms detect equally is therefore false.

**The traces support an evidence-interface explanation.** Eager preloads typed catalog, dbt, lineage, profile and history items; selective retrieves them through native tools; both cite harness-issued evidence IDs. The steward validator rejects undelivered or irrelevant IDs and findings missing the issue-type evidence kinds; rejected final plans can be repaired. Codex has the issue contract and same public policy, but must discover evidence through shell and cite exact command text or verbatim file excerpts without the same validation loop. Across all 24 trials per arm, 110/110 eager and 104/104 selective-sol citations resolved, compared with 78/121 codex-sol and 33/64 codex-luna. The failed Codex citations comprise 16 and 14 file excerpts not resolved, and 27 and 17 command citations not matched to successful commands, respectively. These citation counts include all findings, not only required ones.

Across the 20 seeded tasks, the key requires 68 task–evidence-kind pairs. Codex command/file patterns suggest it may have encountered 65/68 (sol) and 63/68 (luna), but only 42 and 27 appear in verified citations in any finding; 33 and 21 appear in the grader-matched finding. **“Encountered” is only a pattern-based upper bound:** a path or program in a command does not establish what the model read, whether the command output contained the required fact, or whether the citation is valid. Steward's corresponding obtained counts use typed evidence IDs, a different measurement surface. Grader and steward validator share the issue-type evidence contract; this is a mechanism consistent with the traces, not a randomized isolation of harness effects.

**Why selective-sol now leads eager.** Their 24-task paired comparison has four selective-only passes and two eager-only passes: stage 0 favored eager by two to one; stage 1 added three selective-only passes and no eager-only passes. On `t_72fd1591ed83`, selective explicitly fetched full metadata for `src_hosts` and reported its null owner, while eager's preloaded bundle led it to an empty plan. On `t_e00968c6c092`, both found the required lifecycle issue, but eager added two claims now pending adjudication; selective reported just the required finding. On `t_b06fa4c49c1b`, both detected grain drift with verified evidence, but eager's proposed grain value did not satisfy the key while selective's did. These are three different failure mechanisms, not proof that selective retrieval alone caused the lead. The stage-0 reverse cases include a pending extra and an order-sensitive value mismatch; adjudication and regrading can change the ranking.

## Outcomes and stage tags

| Arm | Stage 0 (10) | Stage 1 (14) | Total (24) | Seeded (20) | Clean (4) |
|---|---:|---:|---:|---:|---:|
| selective-sol | 6 | 12 | **18** | 15 | 3 |
| eager-luna | 7 | 9 | 16 | 13 | 3 |
| ci-rules | 5 | 5 | 10 | 6 | 4 |
| selective-luna | 4 | 6 | 10 | 7 | 3 |
| codex-sol | 3 | 6 | 9 | 5 | 4 |
| toolsonly-luna | 1 | 8 | 9 | 6 | 3 |
| codex-luna | 3 | 3 | 6 | 2 | 4 |
| gx-only | 2 | 3 | 5 | 1 | 4 |

The clean task `t_d841ac719ab9` generated one **pending** extra in each of selective-sol and eager; neither was adjudicated a false positive. On the other clean stage-1 task, selective-luna failed with an invalid final. Stage 0 is retained in [STAGE0.md](STAGE0.md), but its first-10 conclusions should not be mistaken for the 24-task ranking.

## Figures, measures and interpretation

All calculations are in the reproducible CSVs and [summary](data/summary.md); each row has `stage` 0 or 1. The outcome matrix and stage comparison explicitly show stages; the other figures pool them. The charts count one replicate per task and arm and do not show uncertainty intervals.

1. **[Effort distribution](figures/fig1_effort.png).** Count native steward tool calls, completed Codex shell invocations, submitted final plans and rejected replies; classify each by first match. Codex order is edit → verify → warehouse query → SQL/lineage → catalog/metadata → other; a mixed command counts once, so shares are not time spent. Selective-sol's actions are 34% catalog inspection, 33% SQL/lineage and 26% profiling; codex-sol is 17%, 36% and 26%. Eager's preloaded evidence is excluded from action counts, so its 65% final/propose share is not a comparison of total work.
2. **[Tool usage heatmap](figures/fig2_tool_usage.png).** Counts per trial by native steward tool, F1 shell-program pattern or deterministic stage; a shell command can contribute to several program counts. Selective-sol uses `probe_key`, `get_dbt_schema` and `get_sql_facts` often; Codex uses `rg`, Python and warehouse queries. Deterministic stage counts are not model actions and cannot be directly compared with tool calls.
3. **[Evidence funnel](figures/fig3_funnel.png).** Sum task–kind pairs, not individual evidence items, and contrast required, preloaded, obtained/seen, cited-and-resolved, and cited in the matched finding. Findings on seeded tasks are separately partitioned into matched complete, matched incomplete, optional-supported, pending and other. A completed requirement can still belong to a failed trial because a separate extra is pending. Comparator “obtained” is unavailable under this method, not evidence that no comparator read occurred.
4. **[Errors and repeated effort](figures/fig4_errors.png).** Count nonzero shell exits and failed tool results, transcript protocol errors, validator-rejected finals and repeated exact normalized calls within a trial; failed and repeated calls stay in the effort denominator. Selective-luna has 48 rejected replies and four invalid finals, toolsonly-luna 63 and four; codex-sol has 30 failed shell calls and codex-luna 13. The repeated-call measure misses semantically similar commands and rejected malformed replies, so zero exact repeats does not mean no loop.
5. **[Task × arm outcomes](figures/fig5_outcome_matrix.png).** Each cell uses one ordered first-match category: pass; invalid final; safety failure; pending-only; clean extra; evidence/value mismatch; wrong target/family; or no finding. Categories compress potentially multiple failure causes; pending findings are not declared false positives, and evidence failure does not prove the underlying claim wrong. Stage tags are S0/S1.
6. **[Cost, calls and time](figures/fig6_cost_time.png).** Plot arm means versus passes, using steward LM ledger and Codex relay ledger actuals in micro-USD; deterministic cost is plotted at a visual floor. Eager averages $0.0026, 1.8 model calls and 11.1 agent seconds per trial; selective-sol $0.0528, 15.9 and 42.1; codex-sol $0.0956, 6.9 and 55.7. These means reflect different scaffolds and model prices, not a controlled estimate of model efficiency.
7. **[Stage replication](figures/fig7_stage_replication.png).** For each arm plot detected, evidence-kinds-OK and complete required findings as a share of 8 stage-0 or 12 stage-1 seeded tasks. Sol detection parity and the evidence gap persist in the second batch; selective-luna's lower detection makes the all-steward generalization inappropriate.

## Matched trace walkthroughs

Step indices are native steward transcript `seq` values or zero-based Codex JSONL line indices; calls and results remain separate in the source. Paths are discoverable with `python -m experiments.analysis.stage0.trace TASK ARM`. These excerpts are short, and private key contents are not reproduced.

### 1. Stage 0: same issue, different evidence — `t_8af6dc1f77b0`

Eager-luna submitted a lifecycle finding on `stg_payments` at [1]; [2] rejected the missing protocol wrapper and [3] resubmitted the final. Four harness IDs for catalog, manifest, lineage and diff all resolved and the trial passed. Codex-luna inspected the diff and SQL and queried the manifest at [4], [6], [9] and [11], and identified the same lifecycle issue in its final [12], but its catalog quote did not resolve and the manifest command citation was not matched; it did not cite the diff. The grader detected the finding but marked evidence incomplete, giving reward 0. This is a concrete citation-interface gap, not an inability to see the issue.

### 2. Stage 1: selective-sol alone succeeds — `t_72fd1591ed83`

Selective-sol's [1] requested full `src_hosts` catalog metadata; [4] and [7] fetched schema and manifest; [31] checked project ownership conventions. At [40] it proposed review of a null owner without inventing one, and its four citations resolved. Eager-luna's first response was an empty final stating no supported issue; its trial missed the required finding. Codex-sol completed the required owner finding, but its two additional findings are pending and the provisional reward is 0. The owner-evidence verifier fix is especially relevant here; **do not treat this provisional row as final adjudication**.

### 3. Stage 1: right core issue, different scope — `t_e00968c6c092`

Selective-sol fetched targeted catalog, lineage, history and other items and returned one lifecycle/canonical finding at [78]; the required finding was complete and the trial passed. Eager-luna read history [1], then at [4] submitted the lifecycle finding plus two reliability claims; after a protocol wrapper correction [5]–[6], the required finding was complete but both extras remained pending, so reward was 0. Codex-sol found the same lifecycle issue (message [25], final [39]), but its required finding's manifest/history citations did not resolve; it also returned three additional claims. This illustrates both adjudication sensitivity and the verification bottleneck.

### 4. All-fail case — `t_f928946524fb` (stage 0)

Selective-sol's [10] `probe_key(usage_id)` found 29,250 rows and 5,490 distinct IDs; it inspected the join and roster at [4], [22] and [25], and its grain finding was complete, but a second description finding is pending. Eager identified duplicate keys but labeled the finding as a reliability claim rather than the keyed grain family. Codex-sol detected the grain issue but its required finding lacked verified lineage and bounded-uniqueness kinds; no arm passed. Pending extras and exact family labels are verifier outcomes, not a complete judgment of the underlying analysis.

## Limitations and reproducibility

- These are 24 selected evaluation tasks, one replicate each, with four clean controls; comparisons are descriptive, not causal or statistically significant. They use **pre-verifier-fix** grades and are **pre-adjudication**; pending items currently give reward 0. The historical verifier's evidence-matching behavior, not a later fixed verifier, is what is measured.
- On stage-0 `t_b669ba690b34`, selective-sol proposed the correct three-value set in a different order from the keyed list; the provisional `one_of` value check is order-sensitive. Conversely, on stage-1 `t_b06fa4c49c1b`, eager proposed a different grain representation from the keyed value; this analysis reports the mismatch without adjudicating semantic equivalence.
- Sources are selected as documented in `experiments/results_final/README.md`: stage-0 steward/deterministic run 47973629147; Codex run 47980365367, except the disconnected `t_33e43a00a706` codex-luna slot from rerun 47983257233. Stage 1 uses the 112 full trials in run 47987954835. Superseded Codex infrastructure failures are excluded.
- The harness can give eager more evidence than selective initially sees; action counts exclude preloads. Protocol `error` records, final-plan rejections and shell exits are different events and should not be conflated. Complete evidence and detected findings are not nested because semantic review can leave `detected` false while `evidence_ok` is true.
- Inputs are the committed run folders under `experiments/results_final/` (accepted trial files and Codex relay ledgers) and the committed task keys in `experiments/results_final/keys/<project>/<task>/key.json`, read for task metadata and evidence requirements. `STAGE0_WORK` (stage-0 download root), `STAGE1_SHARDS` (stage-1 shard directory) and `STAGE0_KEYS` (Harbor task package root) override them with the raw GHA downloads. The loader checks for exactly 10 + 14 slots per arm and fails rather than silently publishing incomplete data.

```sh
uv run --group report python -m experiments.analysis.stage0.build
uv run --group report python -m experiments.analysis.stage0.figures
uv run --group report python -m experiments.analysis.stage0.summarize
uv run --group report python -m experiments.analysis.stage0.trace t_72fd1591ed83 selective-sol
```

No Docker, model call or network access is needed to run the analysis once dependencies and artifacts are present.
