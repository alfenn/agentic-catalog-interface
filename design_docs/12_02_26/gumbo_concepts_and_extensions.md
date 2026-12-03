# Gumbo: CS 329Z Concepts, Baseline Design Decisions, and Prioritized Extensions for ELT-Bench

Date: 2026-12-02.

This document synthesizes the twelve research notes in `design_docs/12_02_26/research/` (files 00, 01, 10, 11, 20, 21, 30-36). It also records a verification pass against primary sources (Appendix, Section 11).

Citation conventions:
- `[NN §X]` is a notes file and section, for example `[31 §C-S05-11]` or `[00 §7.3]`.
- A code path with line numbers is a primary source. Each was checked in a local read-only clone and is listed in the Appendix:
  - Codex CLI: `codex-rs` at d62166e0.
  - ELT-Bench: original branch `[orig]` and ELT-Bench++ `[++]`.
  - Spider2 `methods/`.
  - ReFoRCE and SignalPilot.
  - This repository's `src/catalog_steward/`.
- `[++supp]` is the ELT-Bench++ supplementary PDF (`materials/supplementary.pdf`). `[VLDB]` and `[Verified]` are the ELT-Bench VLDB paper and ELT-Bench-Verified, as cited in note 00.
- "Inference" marks reasoning that no measurement in the sources supports directly. "Speculative" marks proposals with no direct evidence at all.

---

## 1. Summary

**Thesis**

- **ELT-Bench grades two things: an exactly-once load, and SQL that matches an exact, name-matched, row-positional contract.**
  - Stage 1 is close to solved for frontier models. Re-graded Verified runs score 96-98% SRDEL [00 §5.3].
  - dbt configuration and compile errors are almost always recovered: 142 of 144 configuration episodes and 46 of 46 compile episodes [00 §7.3].
  - What remains is SQL that runs but returns wrong data. In Verified, 33.5% of agent-attributable unmatched columns come from flawed logic and 23.8% from a wrong JOIN type [00 §7.3]. ELT-Bench++ records 76 E1 and 137 E2 model instances [00 §7.4].
  - Gumbo's margin therefore lies in Stage 2 semantic verification. Stage 1 still needs protection, because it gates every model in a task.
- **Spider-Agent mostly loses on loop mechanics.** The ELT-Bench copy:
  - uses a regex-parsed text protocol that ended 47% of Claude-3.5 tasks early [00 §7.1];
  - executes every new action twice (Appendix A1);
  - keeps a 25-turn raw window with no summary;
  - caps output at 2,500 tokens;
  - truncates observations head-only at 30,000 characters (Appendix A2-A3).

  Its best published result is 57% SRDEL and 3.9% SRDT [00 §5.1].
- **Codex CLI has a strong generic core but blind observations and no data checks.**
  - Strengths: native function calls, a pre-verified `apply_patch`, and no step cap [10 §inventory; 11 §inventory].
  - Observations are domain-blind:
    - exit status appears only in prose, and `success` is always true;
    - output is truncated head and tail at 10k tokens;
    - network is off by default in workspace-write (Appendix A4-A6).
  - Verification happens only through the prompt. Stop hooks and the Goals extension can force continuation, but they run no data check [10 §8].
  - No published ELT-Bench result uses the Codex CLI [00 §8.3]. Its ELT failure profile is therefore inferred from mechanism.
- **Generic harness changes move frontier-model success little and cost a lot.** In HarnessTax they shift success within about ±2 points on SWE-bench Lite and ±5 on Terminal-Bench 2, but cost up to 5× [31 §C-S05-11].
  - On the same model, gumbo's advantage over Codex must come from domain-specific mechanisms: a delivery contract compiled from `data_model.yaml`, a gate on completion that queries the warehouse, an idempotent load ledger, typed SQL and dbt tools, and a small context with a pinned task ledger.
  - The recommended shape is one agent inside a fixed phase skeleton, with deterministic gates between phases. It uses no agent team and no whole-run voting.
- **A credible claim needs:**
  - at least 5 trials per task, because a single-run SRDT gap below about 7 points is noise [33 §4.2.4];
  - the real Codex CLI;
  - Spider-Agent both stock and with the bug fixed;
  - a frozen dev/test split;
  - results under both the ++ grader and the original grader [33 §4.2].

**Ranked list** (Tier 1 = ranks 1-5, Tier 2 = ranks 6-10, two Tier 3 items shown; leverage ratings are inference unless the item says otherwise)

| Rank | Name | Course concept IDs | Targeted ELT-Bench failure | Expected leverage | Cost |
|---|---|---|---|---|---|
| 1 | T1.1 Executable delivery contract | C-S18-20, C-S02-16, C-S18-16, C-S06-21 | Wrong schema or location (33.3% of Spider-Agent/Claude-3.5 dbt errors); missing columns; 50 E1 output-spec mismatches | High | Low |
| 2 | T1.2 Completion gate on the warehouse | C-S18-17, C-S06-07, C-S10-06, C-S12-16, C-S08-16, C-S17-12 | SQL that runs but is wrong: row count and grain, join type, NULL handling | High (no ablation exists anywhere) | Moderate |
| 3 | T1.3 Exactly-once load ledger | C-S05-13, C-S19-08, C-S17-08 | Repeated syncs (up to 12 tasks); duplicate rows under `full_refresh_append`; Stage 1 gate zeroing a task | High for full ELT; none for transform-only | Low |
| 4 | T1.4 Typed SQL and dbt tools with structured observations | C-S04-10, C-S04-14, C-S05-18, C-S18-06..09 | Unparsable actions; exit status in prose only; silently truncated result sets | Medium-high against Spider-Agent, medium against Codex | Moderate |
| 5 | T1.5 Small first-call context, observation masking, pinned ledger | C-S02-19, C-S02-20, C-S05-11, C-S06-17, C-S06-18, C-S18-10 | Context overflow (17.5% of SWE-agent runtime errors); state lost at compaction; cost | Medium, mostly on cost | Low |
| 6 | T2.1 Pre-task profiler and fact store | C-S07-05, C-S19-02, C-S19-04, C-S03-19, C-S02-22 | E2 interpretation errors (137 instances); sentinel and format traps | Medium-high | Moderate |
| 7 | T2.2 Capped repair from execution feedback, plus disambiguation probing | C-S06-11, C-S18-04, C-S02-15, C-S06-10 | Data-correctness errors, the least recovered class (50 of 73) | Medium | Moderate |
| 8 | T2.3 Phase skeleton, deliverable first, budget manager | C-S01-14, C-S06-01, C-S06-03, C-S08-12, C-S18-12, C-S18-20 | Late or missing deliverables; excessive iterations (28.7%); premature stops | Medium | Low |
| 9 | T2.4 Warehouse-semantics guard | C-S18-07, C-S11-16, C-S06-21 | Integer averaging, division precision, NULL ordering, time units, trailing spaces, Decimal formatting | Low on Snowflake; medium across warehouses | Low |
| 10 | T2.5 Deterministic guardrails and integrity audit | C-S17-18, C-S17-21, C-S18-19, C-S10-07, C-S12-10 | Destructive SQL; access to gold data; claims that a regrade would invalidate | Protects the claim; little direct score | Low |
| 11 | T3.2 GEPA over gumbo's policy text | C-S09-07, C-S05-06, C-S09-01 | Policy errors that remain after Tiers 1-2 | Medium, speculative | Moderate-high |
| 12 | T3.1 Synthetic ELT tasks in the style of SWE-smith ("ELT-smith") | C-S12-15, C-S11-10, C-S12-06 | Too few dev tasks (about 25) to tune anything | Makes other items possible | High |

---

## 2. What ELT-Bench actually rewards

### 2.1 Grader differences that change agent decisions

| Aspect | Original `[orig]` | Verified | ELT-Bench++ `[++]` | Decision for gumbo |
|---|---|---|---|---|
| Stage 1 check | Each expected table exists as a BASE TABLE in `<db>.AIRBYTE_SCHEMA`; `COUNT(*)` equals the expected count [00 §4.1] | Re-grades Stage 2; SRDEL unchanged at 96-98% [00 §5.3] | Row-count gate plus an order-independent `HASH_AGG` content check. `_AIRBYTE_*`, `_AB_*` and `_ID` are ignored (Appendix A12) | Load each stream exactly once, with no type drift (T1.3) |
| Gating | Stage 2 runs only for tasks whose Stage 1 line reads `Success:` | Same | Models of a task that failed Stage 1 count as failures [00 §4.1] | A load error zeroes every model in the task |
| Location | `<db>.AIRBYTE_SCHEMA.<MODEL>` [00 §3] | Same | Per-task schema inside a shared database (`set_task_namespace`) [00 §3] | Resolve the target from `config.yaml`; never assume it (T1.1) |
| Column names | Case-sensitive `gold_col in df.columns` (Appendix A10) | Not inspected | Case-insensitive [00 §4.2] | Spell exactly as in `data_model.yaml`; leave Snowflake identifiers unquoted |
| Integers | ±1% band applied to every number, so 1000 matches 1009 [33 §4.1] | Float tolerance adjusted [00 §8.2] | Exact; float noise below 0.5 allowed; values ≥2^53 compared digit by digit (Appendix A11) | Never average or round integer outputs |
| Fractions | ±1% band; negative gold values can never match [33 §4.1] | Float tolerance adjusted | Within 1% and within one unit of the last shared decimal place [00 §4.2] | Keep native precision; do not round unless the spec says to |
| Text | Exact, case-sensitive | Boolean, percent and NULL normalization [00 §8.2] | Trimmed and lower-cased | Follow the formats the spec states |
| NULL | A NULL on only one side passes [33 §4.1] | NULL equivalence | A NULL on only one side fails | Apply "replace NULL values with 0" rules mechanically |
| Row alignment | Positional after `ORDER BY <key>`; non-unique keys flake [33 §4.1 row 3] | Order-insensitive | Re-sort by `sort_key.json`, then by every remaining column of each frame in that frame's own order, agent extras included (Appendix A11) | Emit columns in `data_model.yaml` order with no leading extras |
| Extra columns | Ignored | Not inspected | Ignored, but they act as sort tie-breakers | Prefer none; if needed, put them last |
| Final `RESULT:` line | Not scored | Not scored | Not scored (Appendix A14) | A self-report earns nothing |

### 2.2 Decision-relevant facts

1. **Stage 2 semantics is where the margin is.**
   - Even with ingestion handed over, transformation success stayed below 16% in 2025 (`[VLDB]` Table 5 via [00 §5.2]).
   - With Sonnet 4.5, Verified re-grades reach 32.51% SRDT while SRDEL is 96-98% [00 §5.3].
   - SQL that runs but is semantically wrong made up 66.2% of OpenHands/Claude-3.5 errors. That share splits into 10% missing columns, 32% wrong row count and 58% flawed logic [00 §7.3].
2. **Syntax errors are not where the margin is.** Configuration and compile errors are recovered almost every time in ++ (142/144 and 46/46). Data-correctness errors are recovered least (50/73), and output-location errors 43 of 53 [00 §7.3].
   - Inference: gumbo gains little from better compile-error handling. It gains from detecting wrong data and from placing outputs correctly.
3. **Stage 1 is a gate with a duplication trap.** All 1,596 `sync_mode` entries in the ++ task configs are `full_refresh_append` (Appendix A13), so a second sync appends a full copy of the data. Repeated sync triggers inflated row counts in up to 12 tasks [00 §7.2].
4. **The ++ grader was validated against nine mutation operators:** `drop_filter`, `join_type`, `join_key`, `aggregate`, `boundary`, `distinct`, `null_handling`, `tie_break` and `scale` [00 §7.5].
   - These are the error classes the scoring instrument is built to catch, so they set the target list for gumbo's self-verification (T1.2).
5. **Noise is large.** Two Snowflake runs of the same agent disagree on 23.8% of models (95% interval 15.8-32.7) (Appendix A15).
   - Cross-warehouse disagreement, 21.3-22.8%, cannot be told apart from run-to-run noise [00 §4.3].
   - Single-run SRDT gaps below about 7 points are not evidence [33 §4.2.4].
6. **Habits tuned to the original grader do not survive.** The original grader:
   - passes one-sided NaNs;
   - passes integers within 1%;
   - never matches negative gold values;
   - compares text case-sensitively [33 §4.1].

   An agent tuned to these quirks will regress under ++ or Verified.
7. **Benchmark-side error puts a ceiling on scores.**
   - Verified attributed 33.0% of unmatched columns to the benchmark: evaluation false positives, ambiguous descriptions and ground-truth errors [00 §8.2].
   - ++ still has residual ambiguity (E3), and its ground-truth SQL is unreleased [00 §4.3, §7.4].
   - Some failures are unrecoverable for any agent.
8. **The spec lives in natural-language column descriptions.** In `address/data_model.yaml` they state:
   - the grain ("Each record represents a state");
   - tie-break order;
   - "replace NULL values with 0";
   - 1/0 flag encodings (Appendix A18).

   These are machine-extractable rules, and T1.1 builds on them.

---

## 3. Concept map

The primary axis is the set of HW1 harness components [36 §1.2]. Rows after the twelfth are cross-cutting course concepts. "Not present" means the mechanism is absent from that system.

| Seam | Course concept (IDs, deck/page) | Codex CLI (citation) | Spider-Agent, ELT-Bench copy unless noted (citation) | Gap or opportunity for gumbo |
|---|---|---|---|---|
| 1. Tool registry | HW1 P5: validation separate from execution; C-S04-10 (L4 p48-50); C-S05-18 typed tools with recoverable errors | Native function tools; rejected or failed calls come back as `FunctionCallOutput` (`core/src/stream_events_utils.rs:499`); corrective text such as "failed to parse function arguments" (`tools/src/function_call_error.rs:5-16`) [10 §inventory; 11 §7] | Not present. Action classes are tried in a fixed order by regex, first match wins (Spider2 `DBT/.../agents.py:210-214`) [20 §6]. ELT vocabulary of 8 actions (`agents.py:69`) [00 §6.1] | Validate before executing; typed domain tools (T1.4) |
| 2. Action protocol | HW1 P6; C-S04-14 τ-bench: function calling beats ReAct, which beats Act (L4 p65); C-S06-12 CodeAct (L6 p43-46) | Native calls; `code_mode_only` in 13 of 14 bundled models (`models-manager/models.json:20`) [11 §inventory] | Text Thought/Action parsed by regex; stops after more than 3 parse failures (`agents.py:207-250`) [00 §6.1]; 47% early terminations for Claude-3.5 [00 §7.1] | Native function calling; optional code-mode batching for profiling probes |
| 3. Loop, budgets, termination | HW1 P7 (`max_turns`, `token_budget`, 3 consecutive malformed replies) [36 §1.2]; C-S08-16 FM-1.5 (unaware of termination) | No step cap (`core/src/tasks/regular.rs:140-181`); the turn ends when the model makes no tool call (`core/src/session/turn.rs:747`); Stop hooks can block and inject a continuation prompt (`turn.rs:871-898`); Goals continuation says "treat completion as unproven" (`ext/goal/templates/goals/continuation.md:32`) | 100 steps (`run.py:54-62`); a repeated action warns, then stops; requires `Terminate` [00 §6.1]; budget shown once, no counter [20 §1] | Neither checks data before ending. Gumbo adds a Stop gate that runs warehouse checks (T1.2) and a budget manager (T2.3) |
| 4. Toolset | C-S06-21 ACI (Building Effective Agents, App. 2); C-S18-06..09 (L18 p58-62); C-S05-11 HarnessTax (L5 p86) | `exec_command`/`write_stdin`, `apply_patch`, `update_plan`, `view_image`, MCP; no SQL, file-read or HTTP tool (`core/src/tools/spec_plan.rs:1177-1462`) [11 §inventory] | `Bash`, `CreateFile`, `EditFile`, `Terminate`, `SNOWFLAKE_EXEC_SQL`, `SF_GET_TABLES`, `SF_GET_TABLE_INFO`, `SF_SAMPLE_ROWS` [00 §6.1] | Not present in either: dbt-aware or Airbyte-aware tools. Gumbo adds a dbt tool that reads `run_results.json` and a model edit that compiles and reverts on failure (T1.4) |
| 5. Retrieval | C-S03-19 agentic RAG (L3 p56); C-S02-22 just-in-time context (L2 p167); HW1 P9 (snippet ≤150 tokens, window ≤1,500) | `AGENTS.md` discovery with a 32 KiB cap (`core/src/agents_md.rs`) [10 §2]; otherwise shell `grep`/`cat` | Schema actions over Snowflake; documentation read through `Bash` [00 §6.1] | Schema and profile retrieval with capped summaries (T2.1) |
| 6. Sandboxed execution and observation policy | HW1 P10: exit code as data; four shipped policies for huge output [36 §1.2]; C-S18-10 (L18 p60, 62) | OS sandbox; network off by default in workspace-write (`config/src/types.rs:1334-1343`); head and tail split 50/50 at 10k tokens (`utils/string/src/truncate.rs:6,149-152`); exit status only in a prose header, `success` always true (`core/src/tools/context.rs:500-513,596-607`) | One Docker container per task [20 §1]; head-only truncation at 30,000 characters (`envs/spider_agent.py:32,248`); SQL output as `print(df)` [20 §6] | Structured results with `exit_code`, `row_count`, `truncated`; full output saved to a file whose path the model sees (T1.4) |
| 7. Compaction | C-S06-17 (L6 p65, p81); C-S06-18 masking (L6 p66-68); C-S02-23 (L2 p171); HW1 P11 | Auto-compaction at 90% of the effective window (`protocol/src/openai_models.rs:575-588`); local compaction drops tool outputs and keeps at most 20k tokens of recent user messages (`core/src/compact.rs:70`); world state re-injected [10 §3] | Sliding window of 25 turns, no summary (`agents.py:171-172`) [00 §6.1]; on overflow, evicts the oldest pair [20 §6] | Masking plus a pinned task ledger regenerated from files (T1.5) |
| 8. Memory | C-S07-02..06 CoALA (L07); C-S19-02 GUM; HW1 P12 | Cross-session memory tool off by default (`features/src/lib.rs:1596-1599`); `AGENTS.md` as procedural memory; rollouts can be resumed [10 §6] | Not present beyond the window | A fact store with confidence values inside each task (T2.1); procedural skills (T3.5) |
| 9. Interaction and approval | HW1 P13; C-S18-19 unattended-run checklist | Headless `exec` rejects every approval request (`exec/src/lib.rs:2422-2530`) [10 §5; 11 §5]; `--yolo` for externally sandboxed environments | Not present | The benchmark runs unattended. Approval becomes deterministic policy (T2.5) |
| 10. Guardrails | HW1 P14: fixed check order, no reconfiguration from tool output; C-S17-18 defense by design (L17); C-S17-21 least access | `execpolicy` prefix rules; the dangerous-command list is only `rm -f` (`is_dangerous_command.rs:35`); protected metadata directories; no SQL-level classifier [11 §5, §takeaways] | Not documented in the notes for the ELT copy; the Spider2 dbt variant opens DuckDB `read_only=True` [20 §6] | Least privilege by warehouse role, plus a SQL statement classifier (T2.5) |
| 11. Auxiliary LM | HW1 model separation (`aux_lm`) [36 §1.2] | Model-driven compaction, isolated review sub-thread, Guardian approval reviewer [10 §7; 11 §5] | Not present | Optional cheaper model for summarizing logs; low priority |
| 12. Evaluation | HW1 P15 grounded evaluation; C-S10-06 verifiers as classifiers; C-S15-04 pass@k and pass^k (L15 p84-88); C-S13-17 ABC | Verification by prompt only: "skip new tests unless requested" style guidance (`protocol/src/prompts/base_instructions/default.md:149-163`) [10 §8] | Prompt-only "Verify Results" step using `SNOWFLAKE_EXEC_SQL` [00 §3] | An in-agent verifier (T1.2) plus an external protocol (Section 8) |
| Context-engineering operations (write, select, compress, isolate) | C-S06-20 (L6 p73-74); C-S02-18 (L2 p160-162); C-S02-20 avoid bloat (L2 p166-167, 170) | Write: `update_plan` is cosmetic and off by default (`core/src/tools/handlers/plan.rs:85-96`). Select: `AGENTS.md`. Compress: compaction. Isolate: multi-agent v2 [10 §inventory] | Compression by truncation and eviction only | Write a durable contract and ledger, select by profile, compress by masking, isolate only the verifier |
| ACI and poka-yoke | C-S06-21; C-S18-07 edit with a lint guardrail (L18 p58, 62) | `apply_patch` verifies every hunk before applying (`apply-patch/src/invocation.rs:171-255`); four-pass fuzzy matching [11 §2] | Shell-echo file writing escapes only `"`, backtick and `$` (Spider2 `controllers/python.py:225`) [20 §6]; YAML parse check, no SQL check [20 §6] | A dbt model edit that runs `dbt parse` and `dbt compile` and reverts on failure (T1.4) |
| Workflow vs. agent | C-S01-14 (L1 p56); C-S06-01; C-S18-12 scaffold spectrum | Fully agentic | Fully agentic, with fixed prompt hints [00 §3] | Hybrid: a fixed phase skeleton with agentic steps inside each phase (T2.3) |
| CoALA memory types | C-S07-02 to C-S07-06; X-01, X-11 [32] | Working: history plus world state. Procedural: `AGENTS.md` and skills. Episodic: resumable rollouts. Semantic: not present by default [10 §2, §6] | Working memory only | Semantic: fact store. Procedural: dbt and Airbyte skills. Episodic: progress file |
| Single vs. multi-agent; MAST | C-S08-03, C-S08-04 Kim et al., C-S08-16 MAST, C-S08-17 CooperBench (L08) | Multi-agent v2 with `spawn_agent` (4 threads including root, depth 1) and an isolated review sub-thread [10 §7] | Single agent | Single agent plus an independent, read-only verifier; no team (Section 5) |
| Optimization | C-S09-05 MIPROv2, C-S09-07 GEPA, C-S09-13 DGM, C-S09-14 Meta-Harness, C-S09-17 (L09) | Per-model prompt templates from a bundled catalog (`models-manager/models.json:78,1929`) [10 §2]; whether they are optimized for any task is unknown | Not present | GEPA on synthetic and dev tasks (T3.2) |
| Data and synthetic tasks | C-S12-15 SWE-smith; C-S11-10; C-S12-06 CodeMidas (L11, L12) | Not present (no ELT task data) | Not present | ELT-smith (T3.1) |
| Evaluation rigor | C-S13-17/18 ABC; C-S15-04 pass^k; C-S13-16 tinyBenchmarks; C-S10-09 regrades | Not applicable | ELT-Bench reports single runs with no confidence intervals [33 §4.1 row 16] | n ≥ 5, cluster bootstrap, both graders, oracle and no-op agents (Section 8) |

---

## 4. Gumbo concepts and extensions

Every item uses the same fields: concepts, what the baselines do, mechanism, targeted failure, evidence, costs and risks, and the ablation.

### Tier 1: high leverage, low-to-moderate cost

#### T1.1 Executable delivery contract compiled from `data_model.yaml`

- **Concepts.**
  - C-S18-20: a JSON feature list with a `passes` flag, a progress file and `init.sh` [35].
  - C-S02-16: structured I/O.
  - C-S18-16: deterministic rather than non-deterministic instructions.
  - C-S06-21: poka-yoke.
  - C-S12-16: validators.
- **What the baselines do.**
  - Codex: the instruction text alone carries the spec. `TASK_INSTRUCTION` says to read `data_model.yaml` and run `dbt run` (`[++] agents/codex_agent/run.py:164`). No artifact tracks which models are built or correct.
  - Spider-Agent: the same hints in `ELT_SYSTEM` [00 §3], again with no structured spec.
  - Both leave output location to dbt defaults. dbt's default `generate_schema_name` concatenates a custom schema onto the target schema (for example `asana_asana`), which is the "wrong schema" class [00 §4.3].
- **Mechanism.**
  - A deterministic compiler runs before any modeling and writes `.gumbo/contract.json`:
    ```
    {version: "orig"|"pp", target: {database, schema},           # from config.yaml destination block
     models: [{name, relation: "<DB>.<SCHEMA>.<NAME>",           # unquoted, upper-cased on Snowflake
               columns: [{name, description, ordinal,
                          rules: [{kind, args, evidence_span}]}],
               grain: {sentence, entity, candidate_keys: [], confidence},
               materialized: "table",
               status: {built: false, checks: {}, passes: false}}]}
    ```
  - **Rule extraction.**
    - Deterministic patterns come first:
      - "replace NULL values with 0" becomes `null_to_zero(col)`;
      - "Set to 1 if ... otherwise, set to 0" becomes `flag01(col)`;
      - "Each record represents a <X>" becomes `grain(entity=X)`;
      - "ties broken by the ascending order of <Y>" becomes `tie_break(col, Y, asc)`;
      - a format phrase becomes `format(col, pattern)`.
    - An LM pass then extracts any remaining rules as structured output. Each rule must carry an `evidence_span` that is an exact substring of the description; this is a string check modeled on the steward plan validator's evidence-ID resolution [00 §2].
    - Rules that fail validation are kept only as `kind: freeform, verified: false`.
  - **Scaffolding written once.**
    - A `generate_schema_name` macro override that returns the target schema unchanged.
    - `+materialized: table` in `dbt_project.yml`.
    - A project-local `profiles.yml`. Codex's read-only `~/.dbt` is a friction point [11 §9].
    - Unquoted identifiers.
  - **Emission rule.** The final `SELECT` lists the contract columns in contract order. Helper columns are dropped or placed last, because ++ breaks sort ties with each frame's own column order (Appendix A11).
  - **The contract is the progress record.** Only the gate (T1.2) may set `passes`. The agent can read the contract but cannot write `passes`. This mirrors the rule that agents may change only the `passes` field [35 §C-S18-20].
  - **Integrity.** The compiler never reads `evaluation/` (`sort_key.json`, eval SQL, gold CSVs). Gumbo must infer sort keys from the grain sentence.
- **Targeted failure.**
  - Wrong schema: 33.3% of Spider-Agent/Claude-3.5 dbt errors [00 §7.3].
  - Output-location errors: 53 episodes in ++, 10 of them unrecovered [00 §7.3].
  - Missing columns: 10% of OpenHands semantic errors [00 §7.3].
  - E1 output-spec mismatches: 50 [00 §7.4].
  - Case-sensitive column lookup in `[orig]` (Appendix A10).
- **Evidence.**
  - No ablation isolates contract compilation.
  - SignalPilot's rule "Trust the YML contract for model names, columns, and materializations" is part of its 65.6 Spider2-DBT package, which has no ablation and carries integrity caveats [21 §2.1].
  - Answer-format restriction in ReFoRCE v1 was not ablated [21 §Part 3].
  - The long-running-harness reading reports that structured feature lists prevent premature victory declarations, qualitatively [35 §C-S18-20].
  - Inference: the failure classes above are deterministic consequences of location and naming. A compiler that removes them should remove those failures almost entirely. The size of the SRDT gain depends on how often frontier baselines still make these errors, which ++ does not publish per agent.
- **Costs and risks.**
  - Low engineering cost.
  - Misparsed rules could encode a wrong requirement. The evidence-span check and the `verified: false` downgrade limit this.
  - The macro override must also be correct for the original layout (`AIRBYTE_SCHEMA`).
- **Ablation.** Contract on versus off, with the same tools and model, on dev tasks. Measure:
  - the count of models with location or name failures (expected near zero);
  - the count of missing-column failures;
  - SRDT;
  - first-call context size.

#### T1.2 Completion gate on the warehouse (Stop-hook style)

- **Concepts.**
  - C-S18-17: give the agent a check to run.
  - C-S06-07: evaluator-optimizer (L6 p20).
  - C-S10-06: verifiers as outcome classifiers.
  - C-S12-16: EvalGen coverage and false failure rate (FFR).
  - C-S08-16: MAST FM-3.2 and FM-3.3 (incomplete or incorrect verification).
  - C-S17-12: wrong report.
  - C-S02-15: repeated sampling needs a verifier.
- **What the baselines do.**
  - Codex verifies by prompt only. Its Stop hooks can block a stop and inject a prompt (`core/src/session/turn.rs:871-898`), and Goals continuation tells the model to treat completion as unproven, but neither runs a data check [10 §8].
  - Spider-Agent has a prompt-only "Verify Results" step [00 §3].
  - In the steward prototype, the verifier checks only "written value equals declared value" plus `dbt parse`, and is marked "must be strengthened" [00 §2].
- **Mechanism.**
  - A deterministic check suite runs per model after every build. Results are written to `contract.models[i].status.checks`. The agent's final answer is refused until every model has `passes: true` or the repair budget is exhausted, as a Stop-hook analog.
  - **Structural checks (cheap, deterministic):**

    | Check | Query or logic | Fail condition |
    |---|---|---|
    | C1 exists | `information_schema.tables` at the contract relation, `table_type = 'BASE TABLE'` | Missing, or a view |
    | C2 columns | Built column names against the contract (exact match for `orig`, case-insensitive for `pp`) | Any contract column missing |
    | C3 order | Ordinal positions of contract columns | Contract columns not first and in order |
    | C4 non-empty | `COUNT(*)` | Zero rows |
    | C5 degenerate columns | `COUNT(DISTINCT c)`, `COUNT(c)` | All NULL or constant, unless a rule implies it |
    | C6 NULL rules | `COUNT(*) WHERE c IS NULL` on `null_to_zero` columns | Greater than 0 |
    | C7 flags | `SELECT DISTINCT c` on `flag01` columns | Any value outside {0, 1} |
    | C8 integer integrity | `COUNT(*) WHERE c <> FLOOR(c)` on columns described as counts or totals of integers | Greater than 0 |
    | C9 grain | `COUNT(*)` vs. `COUNT(DISTINCT key)` for the grain entity's key; and `COUNT(*)` vs. `COUNT(DISTINCT entity)` in the driving source | Duplicates, or a mismatch with the source entity count |
    | C10 fan-out | Model rows divided by driving-source rows | Above 1 when the grain says one row per entity |
    | C11 join coverage | For each join in the compiled SQL (parsed with sqlglot), INNER vs. LEFT counts, as SignalPilot's `compare_join_types(connection_name, left_table, right_table, join_keys, where_clause)` does (Appendix A17) | The join drops entities the grain sentence requires |
  - **Sensitivity probes keyed to the nine ++ mutation operators** [00 §7.5].
    - For each operator, one probe asks whether the plausible alternative would change the output.
      - `join_type`: LEFT vs. INNER row counts.
      - `distinct`: counts with and without DISTINCT.
      - `boundary`: rows exactly at a filter boundary (`=` vs. `<`).
      - `null_handling`: NULL counts in aggregated inputs.
      - `tie_break`: uniqueness of every `ORDER BY` used in a window function, as in SignalPilot's non-determinism fixer [21 §2.1].
      - `scale`: value range, for example a percentage stored as 0-1 vs. 0-100.
      - `drop_filter` and `aggregate`: row and sum deltas when a filter or aggregate is removed.
    - A probe whose alternative changes the output marks a **decision-relevant choice**. The choice must then be justified by an `evidence_span` from the spec or by a fact-store entry (T2.1), or else recorded as an assumption.
    - Only unjustified, decision-relevant choices go back to the agent.
  - **Feedback format.** One line per failed check: check id, expected, observed, and the SQL used. This follows the "concise feedback" lesson of the compiler swarm [32 §C-S08-19].
  - **Repair cap.** At most 3 repair rounds per model, matching the 3-5 rounds used by ReFoRCE, FlexSQL, AutoLink and SOMA [21 §2.4].
  - **Do-no-harm rule.** A check that conflicts with an explicit spec rule is logged and never auto-fixed. SignalPilot's verifier keeps a list of harmful fixes to avoid [21 §2.1].
  - **Calibration on dev tasks only.** On dev tasks with gold CSVs, measure each check's coverage (share of gold-failing models it flags) and FFR (share of gold-passing models it flags) [34 §C-S12-16]. A check with high FFR is demoted from blocking to advisory. The threshold is a design parameter with no source value.
- **Targeted failure.**
  - Flawed logic, 33.5%, and wrong JOIN type, 23.8%, of agent-attributable unmatched columns in Verified [00 §7.3].
  - 32% wrong row counts among OpenHands semantic errors [00 §7.3].
  - E2 "DISTINCT at the wrong grain" and "LEFT JOIN without COALESCE" [00 §7.4].
  - The `[++supp]` example of output with 2,501 rows whose samples repeat one customer (Appendix A15).
- **Evidence.**
  - A high-level verification step gave +15.6% on ProgramDev in ChatDev, the largest gain MAST reports. FM-3.3 (incorrect verification) appears in both successful and failed runs [32 §C-S08-16].
  - In the HW2 gallery, 31 attempts had self-validation that could not discriminate (mechanism B), and 11 accepted a known residual mismatch (mechanism C) [36 §4.2].
  - SignalPilot's deterministic verify tools and its verifier subagent are integral to its 65.6, but there is no ablation, and its package exploited Spider2-DBT artifacts [21 §2.1].
  - Data-correctness errors have the lowest recovery rate in ++ (50 of 73) [00 §7.3]. Inference: detecting them is the bottleneck, not fixing them.
  - No published result measures this gate on ELT-Bench, so the size of the gain is unknown.
- **Costs and risks.**
  - About 10-20 extra warehouse queries per model. This is an estimate, not a measurement; the cost is warehouse credits plus turns.
  - Checks with high FFR provoke harmful "fixes", which is why calibration and the do-no-harm rule are part of the design.
  - The grain sentence can be wrong in the benchmark itself (superstore `products` needs region [00 §7.5]). C9 must therefore be advisory when the grain is contradicted by the data.
  - Goodhart risk: a gate tuned on dev gold may encode dev-specific quirks.
- **Ablation.** On dev tasks, with n ≥ 3 trials, compare four conditions:
  - gate off;
  - structural checks only (C1-C11);
  - structural checks plus probes;
  - structural checks plus probes, with the repair cap set to 0, 1 or 3.

  Report SRDT, coverage and FFR per check, turns and cost.

#### T1.3 Exactly-once load ledger and idempotent action layer

- **Concepts.**
  - C-S05-13: durable execution with activities, retries and idempotency (L5 p92-117).
  - C-S19-08: OpenClaw, where policy is enforced by code and actions carry idempotency keys [35].
  - C-S17-08: overeager and irreversible actions.
- **What the baselines do.**
  - Spider-Agent executes every new action twice: `self.env.step(action)` runs unconditionally at line 233 and again at line 242 in the `else` branch (Appendix A1).
    - Non-idempotent shell actions such as a sync `curl`, `terraform apply` or `dbt run` therefore run twice [00 §6.1].
    - Whether Airbyte 1.5.1 rejects a second concurrent job was not verified [00 §6.1].
  - Codex has no notion of a non-repeatable action. Its prompt-level persistence directives ("Do not restart from scratch") do not distinguish a sync from a read [10 §inventory].
  - The shared ++ instruction says "If any job fails, fix it and retry" (Appendix A14). That invites re-triggering after an ambiguous failure.
- **Mechanism.**
  - All load-side actions go through three tools that write `.gumbo/ledger.jsonl`, an append-only file that survives compaction and restarts:
    ```
    tf_plan() -> {exit_code: 0|1|2, add, change, destroy, resources[]}        # terraform plan -detailed-exitcode
    tf_apply(plan_hash) -> {ok, created[], ledger_id}                         # refuses if plan has destroy>0 without explicit flag
    sync(connection_id) -> {state: running|succeeded|failed|refused, job_id,
                            ledger_id, dest_counts{stream: n}, src_counts{stream: n}}
    ```
  - Idempotency key: `sha256(connection_id || destination namespace || connection config hash)`, following the steward's sha256 `_finding_key` [00 §2].
  - States per key: `pending`, `running`, `succeeded`, `failed`.
    - `sync` returns the existing record without acting when the key is `running` or `succeeded`.
    - It re-triggers only from `failed`, and only after the destination tables for that connection are confirmed empty or reset.
    - Waiting uses the provided `check_job_status.py` [00 §3].
  - After `succeeded`, the tool compares per-stream destination counts against source counts. Sources are counted in their own systems: `COUNT(*)` in Postgres, `countDocuments` in MongoDB, CSV line counts, and API pagination totals.
    - A ratio of exactly 2 flags a duplicate load.
    - Any mismatch blocks gate G1 (T2.3).
  - `tf_plan` runs before every apply. A plan that would create a second source or connection for an already-ledgered stream is refused. `[++supp]` gives an example of a Terraform retry creating the source and connection again (Appendix A15).
  - By construction, the action layer executes each tool call exactly once. A repeated model message cannot re-execute a non-idempotent action.
- **Targeted failure.**
  - Repeated sync triggers in up to 12 tasks [00 §7.2].
  - Duplicate rows under `full_refresh_append`, which fail both the original row-count check and the ++ `HASH_AGG` [00 §4.3].
  - Stage 1 gating that zeroes every model of a task [00 §4.3].
  - Multiple flat files, each needing its own source and connection: 24 instances [00 §7.2].
- **Evidence.**
  - No ablation exists.
  - ++ Airbyte/Terraform errors were recovered in 31 of 47 episodes, all 16 unrecovered ones by GLM-5.3, and sync errors in 75 of 76 [00 §7.2]. Inference: with frontier models, Stage 1 failures are rare but fatal, so the ledger is insurance more than a score lever. It may matter more for weaker or cheaper models.
- **Costs and risks.**
  - Low cost.
  - The risk is a false refusal when a sync is legitimately re-needed, for example after a reset. The explicit reset path covers that case.
  - Source counting needs credentials for the source systems. These are in `config.yaml` [00 §3].
- **Ablation.** Ledger on versus off, using raw shell for syncs, on dev tasks in full-ELT mode. Measure:
  - duplicate-sync count;
  - duplicate Terraform resources;
  - SRDEL (++ hash);
  - SRDT conditional on Stage 1.

  Also run the ledger with a deliberately injected second sync request as a unit test.

#### T1.4 Typed domain tools with structured observations over native function calling

- **Concepts.**
  - C-S04-10: function-calling schemas as enforceable contracts (L4 p48-50).
  - C-S04-14: function calling beats ReAct, which beats Act (L4 p65).
  - C-S05-18: typed tools with recoverable errors.
  - C-S06-21 and C-S18-06..10: the agent-computer interface (ACI).
  - HW1 P5 and P10: validation before execution, and exit code as data [36 §1.2].
- **What the baselines do.**
  - Codex makes the shell its universal adapter. Its observations are prose with an exit code embedded in a header. `success_for_logging` returns true, and the requested output cap can only lower the policy cap (Appendix A4).
    - A `select *` is middle-truncated with no row-count marker [11 §9].
    - Long batch commands outrun the 10-30 s yield and require polling [11 §9].
  - Spider-Agent parses text actions by regex. In the Spider2 Lite/Snow copies, a non-greedy `Bash\(code=(.*?)\)` truncates at the first `)` [20 §6]. SQL output is `print(df)` at pandas defaults [20 §6].
- **Mechanism.** Seven tools, using native function calling:
  ```
  sql(query: str, max_rows: int = 50, save_as: str | None = None)
      -> {ok, error: {code, message} | null, columns: [{name, type}], rows, row_count,
          truncated: bool, saved_path, elapsed_ms}
  describe(relation: str) -> {exists, table_type, columns: [{name, type, nullable}], row_count}
  profile(relation: str, columns: list[str] | None = None)
      -> per column {null_frac, n_distinct, min, max, top_k, format_patterns, sentinel_hits}
  dbt(cmd: "parse"|"compile"|"run"|"build"|"test"|"ls", select: str | None = None, timeout_s: int = 900)
      -> {exit_code, nodes: [{name, status, error, rows_affected, compiled_path}], log_tail}
         # parsed from target/run_results.json; blocks until completion
  write_model(name: str, sql: str)
      -> {ok, compile_error | null, compiled_sql_path, previous_text | null}
         # writes models/<name>.sql, runs dbt parse + dbt compile --select <name>; reverts on failure
  tf_plan / tf_apply / sync   (T1.3)
  shell(cmd: str, timeout_s: int = 120) -> {exit_code, stdout_head, stdout_tail, saved_path, timed_out}
  ```
  - The `write_model` failure message carries the compiler error, the compiled SQL path and the previous text. All three parts mattered in SWE-agent's lint-on-edit ablation [35 §C-S18-07].
  - Every observation reports `exit_code` and `truncated` as fields. Large outputs are saved to a file whose path the model sees, the third of HW1's four observation policies [36 §1.2].
  - `shell` stays available for profiling, the Airbyte API, and anything the typed tools do not cover. FlexSQL lost 11.85 points Majority@8 without its Python path [21 §Part 3].
  - Warehouse writes outside dbt are denied by role (T2.5), not by regex.
  - The registry validates arguments against JSON Schema before execution and never raises (HW1 P5).
- **Targeted failure.**
  - Unparsable actions: 47% of Spider-Agent/Claude-3.5 tasks [00 §7.1].
  - Invalid actions: 71.1% of Augment's runtime errors [00 §7.1].
  - Silent truncation and prose-only exit status in Codex (inference: no ELT measurement).
  - The 21.7% invalid actions in Spider-Agent/Claude-3.7 Stage 2 errors [00 §7.1].
- **Evidence.**
  - SWE-agent ACI ablations on SWE-bench Lite [35 §C-S18-07..10]:
    - edit with linting 18.0% vs. without linting 15.0% vs. no edit command 10.3%;
    - summarized search 18.0% vs. iterative search 12.0%;
    - 100-line viewer 18.0% vs. full file 12.7%.
  - τ-retail pass^1 for gpt-4o: about 61 for function calling, 53 for ReAct and 40 for Act [31 §C-S04-14].
  - Terminus 2's JSON action format cost open models 7.3% invalid actions [33 §C-S10-12].
  - Counter-evidence: Databao found that adding tools made its agent less consistent [21 §2.1]. This is the reason for the cap of about 7 tools.
  - Against Codex specifically, there is no direct evidence. The gain is inference from observation quality.
- **Costs and risks.**
  - Moderate engineering cost (dbt artifact parsing, warehouse adapters).
  - Every tool schema adds first-call tokens (T1.5).
  - A typed `sql` tool can hide information that a shell user would see, so `shell` stays.
- **Ablation.**
  - On the same model, compare gumbo's typed tools against a Codex-like core of shell plus patch inside gumbo's loop. Measure SRDT, invalid-action rate, turns and cost.
  - Separately, compare `write_model` with compile-and-revert against plain file writes.

#### T1.5 Small first-call context, observation masking, and a pinned task ledger that survives compaction

- **Concepts.**
  - C-S02-19: context rot and the attention budget (L2 p163-165).
  - C-S02-20: avoid context bloat, and evaluate context choices empirically (L2 p166-167, 170).
  - C-S05-11: HarnessTax (L5 p86).
  - C-S06-17: compaction.
  - C-S06-18: observation masking (L6 p66-68).
  - C-S18-10: history processing.
  - C-S06-14: preserve continuity.
- **What the baselines do.**
  - Codex:
    - first-call context of about 11.3k tokens in HarnessTax's SWE-bench Lite measurement [31 §C-S05-11];
    - auto-compaction at 90% of the effective window, and local compaction drops tool outputs [10 §3];
    - world-state sections are re-rendered with merge-patch diffs, a strong mechanism worth copying [10 §inventory].
  - Spider-Agent keeps a 25-turn window of raw pairs with no summary [00 §6.1].
- **Mechanism.**
  - **First call.** The system policy, tool schemas and contract summary only. Target: a small budget, Pi-like at about 2.0k tokens of harness context [31 §C-S05-11]. The exact budget is a design choice. Documentation and schemas are retrieved on demand, never preloaded.
  - **Pinned ledger block.** Regenerated from `.gumbo/contract.json`, `.gumbo/ledger.jsonl` and `.gumbo/facts.jsonl` before every model call. Re-rendering avoids drift, and later bytes only grow at the end, which keeps prompt caching usable [30 §C-S02-21]. It contains:
    - a per-model status row: name, built, failing check ids, `passes`;
    - load-ledger states;
    - remaining budget;
    - the top open assumptions.
  - **Masking.**
    - The last 5 tool observations stay verbatim.
    - Older ones are replaced by a one-line placeholder that names the call, the row count and the saved path, so the agent can re-fetch them.
  - **Compaction trigger.** At a fixed fraction of the window. The summary schema must include the requirements, completed steps and unresolved errors [31 §C-S06-17]. The ledger carries the state, so a summary can be short.
- **Targeted failure.**
  - Context overflow: 17.5% of SWE-agent/Claude runtime errors [00 §7.1].
  - State lost when Codex compaction drops tool outputs (inference).
  - Per-trial cost, which matters for Pareto reporting [33 §4.2.5].
- **Evidence.**
  - Masking matched or beat the raw agent's solve rate at roughly half the cost, for example Qwen3-Coder at about 54% for $1.28 raw vs. 55% for $0.62 masked [31 §C-S06-18].
  - On SWE-agent, keeping the last 5 observations scored 18.0% vs. 15.0% for the full history [35 §C-S18-10].
  - First-call tokens in HarnessTax: Pi about 2.0k, Codex about 11.3k, Claude Code about 27.0k [31 §C-S05-11]. Pi reaches the Pareto frontier with four tools [31 §C-S05-11].
  - Observations make up 83.9% of a raw coding agent's tokens [31 §C-S06-18].
- **Costs and risks.**
  - Low cost.
  - Masking can hide an observation the agent needs. The re-fetch placeholder mitigates this.
- **Ablation.**
  - Masking on vs. off.
  - Ledger pinned vs. not pinned.
  - Measure cost per trial, SRDT, compaction count, and the rate of re-fetching masked observations.

### Tier 2: moderate leverage or moderate cost

#### T2.1 Pre-task profiler and fact (belief) store

- **Concepts.**
  - C-S07-05: semantic memory.
  - C-S19-02 and C-S19-03: GUM's confidence-weighted propositions, with the Propose, Retrieve, Revise and Audit steps.
  - C-S19-04: calibration.
  - C-S03-19: agentic RAG.
  - C-S02-22: just-in-time context.
  - X-11: memory type mapped to ELT knowledge class [32].
- **What the baselines do.**
  - Codex discovers everything with shell commands and keeps no structured knowledge.
  - Spider-Agent's ELT copy has schema actions but no memory beyond the window [00 §6.1].
  - The Spider2 Lite/Snow copies pre-stage schema documents with sample rows [20 §6].
- **Mechanism.**
  - **Profiling phase (P0b, after Stage 1 or on preloaded data in transform-only mode).** For each source table, `profile()` computes:
    - row count;
    - per column: NULL fraction, distinct count, top-k values, format patterns (date formats, numeric strings with leading zeros), sentinel hits (`'NA'`, `'None'`, empty string, trailing spaces);
    - candidate keys, where distinct count equals row count;
    - for column pairs whose names or descriptions suggest a join, value overlap (the share of distinct left values found on the right).

    It uses aggregate queries only. Raw rows enter context only as small capped samples. Inference: this also narrows the prompt-injection surface from source data (C-S17-13).
  - **Fact store.** `.gumbo/facts.jsonl` entries take the form `{id: sha256(subject, predicate, object), subject: "src.orders.customer_id", predicate: "fk_to"|"key"|"sentinel"|"format"|"unit", object, confidence, evidence_sql, observed, turn}`.
    - Content-hashed IDs come from the steward `EvidenceStore` [00 §2].
    - **Revise:** a new observation that contradicts a fact lowers its confidence and records the conflict.
    - **Use rule:** facts above a high-confidence threshold may drive SQL without re-verification. Lower-confidence facts need a verifying query before they drive a write.
    - GUM's propositions with confidence above 0.8 were correct 88.2% of the time in a different domain [35 §C-S19-04]. The threshold for ELT must be calibrated on dev tasks.
- **Targeted failure.**
  - E2 interpretation errors (137 instances): 62 data-content misinterpretations, 56 schema misinterpretations, 32 missing records or NULL mishandling [00 §7.4].
  - The literal `'None'` string used as a NULL marker [00 §7.4].
  - Loader artifacts such as `'NA'` turning into NULL and dropped leading zeros [00 §7.5].
- **Evidence.**
  - Runs that read documentation first succeeded on 21 of 27 Stage 1 tasks, against 6 of 73 for runs that went straight to configuration [00 §7.2].
  - Removing the documentation drops Stage 1 from 21% to 1% for Claude-3.5 [00 §3].
  - ReFoRCE ablations: without database-info compression −3.65 EX; without column exploration −2.56 EX [21 §Part 3].
  - AutoLink recall 91.2 vs. 64.0 [21 §Part 3].
  - Databao: an upfront database overview "fixed a surprising number of failures", qualitatively [21 §2.1].
  - Counter-evidence: in the HW2 gallery, no failed attempt had "never inspected the data" as its primary cause. The wrong assumptions concerned distribution and scale [36 §4.3]. Inference: the profiler's value comes from specific facts (sentinels, formats, key overlap, scale), not from looking at data in general.
- **Costs and risks.**
  - Profiling wide tables is expensive, so column sampling is needed above a size threshold. ReFoRCE trims descriptions above a 200,000-character threshold [21 §Part 3].
  - Stale facts after a reload.
  - Overconfident facts. The design prefers underconfidence, per GUM [35 §C-S19-04].
- **Ablation.**
  - Profiler and fact store on vs. off.
  - Pinned facts vs. retrieved on demand.
  - Measure SRDT and E2-class failures in the annotated failures (Section 8).

#### T2.2 Capped repair from execution feedback, with empty-as-error and disambiguation probing

- **Concepts.**
  - C-S06-11: Reflexion and the limits of self-reflection (L6 p37-42).
  - C-S18-04: InterCode retries.
  - C-S06-10: ReAct.
  - C-S02-15: repeated sampling with a verifier.
- **What the baselines do.**
  - Both repair from whatever error text the shell returns. Neither treats an empty or degenerate result as an error.
  - Spider-Agent's prompt asks the model to verify but supplies no check [00 §3].
- **Mechanism.**
  - **Repair loop.** Per model: draft, `write_model`, `dbt run --select`, gate (T1.2), at most 3 repair rounds.
    - A zero-row build, an all-NULL column or a constant column counts as an error, as in ReFoRCE (`sql.py:74-75`, early stop after 4 identical empty results at `agent.py:197-204`; Appendix A9).
  - **Disambiguation probing.** When the contract has an ambiguous dimension (join type unstated, tie-break unclear, filter boundary inclusive or exclusive), the agent:
    1. builds at most 2 alternative variants in a scratch schema, `<schema>__gumbo_scratch`, which is dropped before finishing;
    2. computes where they differ (row-count delta, symmetric-difference count on the key, per-column checksum);
    3. if they differ, chooses using spec text and fact-store evidence, and records the assumption with its evidence;
    4. if they do not differ, keeps the simpler variant.

    Probes are capped at about 10 per model, matching ReFoRCE's ≤10 column-exploration probes [21 §Part 3].
  - Probing runs only on models flagged by T1.2's sensitivity probes. This is confidence routing [21 §2.4].
- **Targeted failure.**
  - Data-correctness errors, the least recovered class in ++ (50 of 73) [00 §7.3].
  - E3 residual ambiguity and E2 schema misinterpretation [00 §7.4].
- **Evidence.**
  - SOMA-SQL on Spider 2.0-Lite with Gemma: majority vote 41.1, LLM judge 46.1, judge plus probing 61.0 [21 §2.3].
  - ReFoRCE without column exploration: −2.56 EX, −2.19 EX@8 [21 §1B].
  - InterCode-Bash with retries: 34.0 to 48.5 [35 §C-S18-04].
  - Intrinsic self-correction without external feedback hurts (GPT-4-Turbo GSM8K 91.5 down to 88.0-91.0) [31 §C-S06-11]. Repair must therefore be grounded in execution evidence, not reflection alone.
  - FlexSQL without any repair: −7.40 Majority@8 [21 §Part 3].
- **Costs and risks.**
  - Scratch materializations cost warehouse time.
  - The scratch schema must never be left behind. A leftover schema is a shadow-relation invariant violation [33 §4.3].
  - Probing that over-trusts the data can override an explicit spec rule. Spec rules win.
- **Ablation.**
  - Repair cap of 0, 1, 3 or 5.
  - Probing on vs. off, restricted to ambiguous models.
  - Measure SRDT on flagged models only, plus turns and cost.

#### T2.3 Workflow skeleton with agentic stages and gates, deliverable first, and a budget manager

- **Concepts.**
  - C-S01-14: workflows vs. agents, that is, who decides the steps (L1 p56).
  - C-S06-01 and C-S06-03: prompt chaining with gates (L6 p15-16).
  - C-S18-12: the scaffold spectrum.
  - C-S08-12: a task ledger with stall detection (Magentic-One).
  - C-S18-20: initializer, progress file, one unit at a time.
- **What the baselines do.**
  - Both are fully agentic, with prompt hints for phase order [00 §3].
  - Spider-Agent prints its budget once and gives no per-step counter [20 §1]. In Spider2-dbt, a run that exhausts its budget without `Terminate` scores 0 [20 §6].
  - Codex has no step cap and no budget display [10 §1].
- **Mechanism.**
  - **Phases** (each gate is deterministic):
    - P0: inventory and contract (T1.1).
    - P1: load through the ledger (T1.3).
    - G1: every expected table exists as a BASE TABLE, source and destination counts match, and no duplicates are flagged.
    - P0b: profile (T2.1).
    - P2: per-model loop in dependency order.
      - **Deliverable first:** a compiling skeleton of every model, with the contract columns, is built before any model is refined. Partial credit then never depends on finishing the last model.
      - Then each model goes through the draft, gate and repair cycle.
    - G2: every model passes or has exhausted its repair budget.
    - P3: final audit. Rebuild with `dbt build`, re-run every gate, and check that no previously passing model regressed. This is the regression suite with pass^k = 1 for k ≥ 3 [33 §4.3].
  - **Budget manager.**
    - A per-phase turn allocation, shown in the pinned ledger with turns remaining. The numbers are design parameters, set on dev tasks.
    - **Stall rule:** if no `passes` flag or ledger state changes in a fixed number of turns, the loop replans. Magentic-One replans when a stall counter exceeds 2 [32 §C-S08-12].
    - When the remaining budget falls below the cost of P3, the loop jumps to P3.
  - **The LM decides** SQL, probe choices and repair content. **The harness decides** phase order, gates and termination.
- **Targeted failure.**
  - Gallery mechanism A, deliverable written late, never or as a stub: 19 attempts [36 §4.2].
  - Gallery F9 timeouts: 17 [36 §4.1].
  - Voluntary stops with most of the budget left: 11 [36 §4.3].
  - Excessive iterations: 28.7% of Spider-Agent/Claude-3.7 Stage 2 errors [00 §7.1].
  - MAST FM-1.3 step repetition (15.7%) and FM-1.5 unawareness of termination (12.4%) [32 §C-S08-16].
- **Evidence.**
  - Databao rewrote a layered prompt into one linear policy as part of reaching 60.29 on Spider2-DBT, qualitatively [21 §2.1].
  - The long-running-harness reading reports that compaction alone was insufficient and that structured artifacts fixed premature victory, qualitatively [35 §C-S18-20].
  - Terminal-Bench found that turns barely correlate with success (r = −0.028) [33 §C-S10-12]. Inference: more turns without structure buy nothing.
- **Costs and risks.**
  - Rigidity. A task needing a phase outside the skeleton must still be able to fall back to free tool use within a phase.
  - The skeleton is a hypothesis about task shape that ELT-smith tasks (T3.1) should stress.
- **Ablation.**
  - Skeleton vs. a free loop with the same tools and gates available on demand.
  - Deliverable-first on vs. off.
  - Measure SRDT, timeout rate and the share of models built.

#### T2.4 Warehouse-semantics and dialect guard on compiled SQL

- **Concepts.**
  - C-S18-07: lint at edit time.
  - C-S11-16: validators for multi-step pipelines.
  - C-S06-21: poka-yoke.
- **What the baselines do.** Neither inspects compiled SQL for dialect semantics. Not present in either.
- **Mechanism.**
  - On every `write_model`, the compiled SQL is parsed with sqlglot for the target dialect, and these rules are checked:
    1. `AVG` over an integer source feeding a contract column described as an integer.
    2. Integer division where the contract column is fractional.
    3. `DATEDIFF` argument order and units per dialect.
    4. Window `ORDER BY` without explicit `NULLS FIRST/LAST`. Databricks sorts NULLs first ascending.
    5. Text equality on columns with trailing-space hits in the fact store. Redshift ignores trailing spaces.
    6. Casts of leading-zero identifier columns to numeric types.
    7. String sentinels compared as NULL, or the reverse.
    8. Output numeric types: integer contract columns cast to an integer type, avoiding the `0E-9` serialization class under `[orig]` [00 §4.2].
  - Rules 1-3 and 8 block. The others are advisory feedback.
- **Targeted failure.**
  - The six ++ cross-warehouse challenges: `numeric_identifier`, `null_ordering`, `integer_avg`, `division_precision`, `time_units`, `trailing_spaces` [00 §7.4].
  - Gallery F4 type-format, 14 attempts, the second-largest primary cause [36 §4.1].
- **Evidence.**
  - The taxonomy exists [00 §7.4], but there is no ablation.
  - Cross-warehouse disagreement is not distinguishable from run noise [00 §4.3]. Inference: on a Snowflake-only headline, the gain is small. It grows for Databricks and Redshift.
- **Costs and risks.**
  - Low cost.
  - False alarms on intentional casts. Advisory rules limit this.
- **Ablation.** Guard on vs. off. Measure the count of type, format and dialect failures among annotated failures, per warehouse.

#### T2.5 Deterministic guardrails and an integrity audit

- **Concepts.**
  - C-S17-18: defense by design (action selector, plan-then-execute, dual LLM, CaMeL).
  - C-S17-21: least access.
  - C-S18-19: the unattended-run checklist.
  - C-S10-07: reward hacking and isolation.
  - C-S12-10: the Verification Horizon and trajectory monitoring.
  - HW1 P14: a fixed check order and no reconfiguration from tool output.
- **What the baselines do.**
  - Codex: the dangerous-command list is only `rm -f`, explicit allow rules bypass the sandbox, and there is no SQL-level classifier [11 §5, §inventory]. Credentials are inherited [11 §9].
  - The ++ Claude runner refuses writes outside `/workspace/elt` through a PreToolUse hook [00 §6.4].
- **Mechanism.**
  - **Warehouse role.**
    - Read-only on source schemas.
    - Create and replace only in the task schema and the gumbo scratch schema.
    - No `DROP` or `TRUNCATE` grants on source schemas.
  - **SQL statement classifier** on every `sql()` call, using a sqlglot statement type. DDL and DML are denied outside dbt, and any statement naming a source schema in a write position is denied.
  - **Network allowlist** identical to the ++ policy (GitHub and Hugging Face blocked) [00 §6.4].
  - **No reads** of `evaluation/` or gold paths.
  - **Credentials** redacted from observations.
  - **No reconfiguration from tool output.** Results cannot change the mode, tool set or deny rules (HW1 P14).
  - **Integrity audit after each run.** A trajectory monitor flags:
    - access to gold data;
    - rows inserted directly instead of through dbt;
    - hard-coded outputs;
    - leftover scratch schemas.

    Its findings are used to disqualify and filter trials, never as a reward signal. A CoT monitor used inside the reward led to obfuscation [34 §C-S11-12].
- **Targeted failure.**
  - Destructive actions: in the tidy-up experiment, 3 of 4 agents destroyed `.env.old`. Replit and Cursor database deletions [35 §C-S17-08].
  - A claim invalidated by a cheat probe or a gold leak [33 §4.2.8].
- **Evidence.**
  - Monitoring trajectories cut the hacked resolved rate from 28.57% to 0.56% across three SWE-bench variants [34 §C-S12-10].
  - Adaptive attacks broke 12 published defenses, which favors deterministic, design-level controls [35 §C-S17-17].
- **Costs and risks.**
  - Low cost.
  - A role that is too tight blocks legitimate dbt operations, so the dbt user needs create and replace rights in the task schema.
- **Ablation.** No score ablation is needed. Measure:
  - invariant violations (sources unchanged, no shadow relations) [33 §4.3];
  - blocked-statement counts;
  - cheat-probe failure.

### Tier 3: research extensions (labeled speculative where no direct evidence exists)

#### T3.1 ELT-smith: SWE-smith-style synthetic ELT tasks (speculative)

- **Concepts.** C-S12-15 SWE-smith; C-S11-10 environment-task-verifier triples; C-S12-06 CodeMidas execution-consistency filtering; C-S12-04 task validity [34].
- **Mechanism** (from the sketch in [34 §4]).
  - **Sources.** Public dbt packages and generated schemas. Packages underlying ELT-Bench's 22 Fivetran-derived test tasks are excluded [00 §3].
  - **Perturbation families:**
    - A: procedural SQL-operator mutations of a reference model, using the nine ++ operators;
    - B: source schema drift, injected data-quality defects (sentinels, trailing spaces, duplicate keys) and connector faults;
    - C: back-translation from reference SQL to `data_model.yaml`-style descriptions.
  - **Validation.**
    - The reference solution must pass.
    - A no-op agent must fail.
    - Each mutation must change the grader output.
    - Leakage hardening wipes `.git` and `target/` and enforces warehouse roles [34 §4].
  - Tasks run on DuckDB locally for cheap iteration, with the caveat that warehouse semantics differ [33 §4.3].
- **Uses.** A dev set for T3.2, calibration data for T1.2 (coverage and FFR against known mutations), and training data for T3.6.
- **Evidence.**
  - SWE-smith produced 50,137 instances for about $1,360 [34 §C-S12-15].
  - Issue text that leaked tests cut reproduction behavior by 66% [34 §C-S12-15]. Back-translated descriptions must therefore not leak the reference SQL.
  - No ELT analog has been built.
- **Costs and risks.** High engineering cost. Distribution mismatch with real ELT-Bench tasks. DuckDB semantics differ from Snowflake.
- **Ablation.** Correlation between dev-score deltas on ELT-smith and on the 25 real dev tasks. If the correlation is weak, ELT-smith is not a valid proxy.

#### T3.2 GEPA over gumbo's policy text and skills, with per-table diff feedback (speculative)

- **Concepts.** C-S09-07 GEPA; C-S05-06 DSPy optimizers; C-S09-01 when to optimize; C-S09-17 context vs. weight optimization [32].
- **Mechanism.**
  - The optimized artifacts are the phase policies, the probe-selection rules and the dbt skills.
  - The textual feedback μ_f per rollout is the gate's per-check failure lines plus, on dev or synthetic tasks, per-table grader diffs. The feedback suggestions in [32 §C-S09-07] are missing tables or columns, row-count deltas, mismatched samples and compile errors.
  - Splits follow GEPA's scale: about 100-150 training tasks and 100-300 validation tasks, minibatch of 3 [32 §C-S09-07]. This requires T3.1, because ELT-Bench dev has only about 25 tasks.
- **Evidence.**
  - GEPA on GPT-4.1 mini: aggregate 53.03 to 65.22 (+12.19), against +5.64 for MIPROv2 [32 §C-S09-07].
  - Against GRPO: +9.62 vs. +3.68, with 24k rollouts for GRPO and 1,839-7,051 for GEPA [32 §C-S09-07].
  - Cost about $67-86 per optimizer [32 §C-S09-07].
  - DivSkill's GEPA-optimized skills: +8.3 to +11.1 [21 §Part 3].
- **Costs and risks.**
  - Prompts do not transfer between models (20/20 on one model, 11/20 on another) [36 §1.2], so optimization must be repeated per model.
  - AutoFyn optimized SignalPilot against the scored test set with no split [21 §2.1]. That is the failure mode to avoid.
- **Ablation.** Optimized vs. hand-written policy, on frozen test tasks only, at n ≥ 5.

#### T3.3 Automated harness search (Meta-Harness or DGM style) (speculative)

- **Evidence.**
  - Meta-Harness reached 37.6% on Terminal-Bench 2 with Haiku 4.5. Human-written harnesses scored 35.5 (Goose), 33.7 (Terminus-KIRA), 29.8 (mini-SWE-agent) and 28.3 (Terminus-2) [32 §C-S09-14].
  - DGM raised SWE-bench from about 0.20 to about 0.50, using staged evaluation [32 §C-S09-13].
  - Features DGM discovered included patch validation and multi-candidate ranking [32 §C-S09-13]. These overlap T1.2 and T1.4.
- **Risks.** Auto-research loops game metrics, and the scorer must be sandboxed [32 §C-S09-15]. The search must use synthetic and dev tasks only.

#### T3.4 Diverse candidates per model, ranked by the verifier (speculative for ELT)

- **Mechanism.**
  - Only for models that T1.2 flags as ambiguous: k = 2-3 candidates in scratch schemas.
  - Candidates are ranked by gate results, then by pairwise LM selection with swapped order.
  - This is per model, never per whole run.
- **Evidence.**
  - RL improved Maj@K but not Pass@K. Read as an inference-time analogue, that favors sampling plus verification [32 §C-S09-10].
  - ReFoRCE without voting: −2.01 [21 §Part 3].
  - DivSkill pairwise selection: +8.3 to +11.1 [21 §Part 3].
  - Best-of-n samples are correlated (conformity) [32 §C-S08-18].
- **Risks.** Warehouse cost, and the scratch-schema discipline from T2.2.

#### T3.5 Cross-task procedural memory: skills, AWM workflows, fixed traces (speculative)

- **Concepts.** C-S07-10 AWM; C-S07-11 skill files; C-S11-17 fixed-trace retrieval [32, 34].
- **Mechanism.** dbt and Airbyte skills written from dev and synthetic successes, loaded by progressive disclosure. Test-task material is strictly excluded.
- **Evidence and risks.**
  - SignalPilot's skills encode a dbt failure taxonomy, with no ablation [21 §2.1].
  - ELT-Bench's diverse sources limit transfer between tasks [21 §Part 3].

#### T3.6 SFT or RL on open weights (speculative; out of scope for v1)

- **Concepts.** C-S09-08 to C-S09-12; X-10 [32].
- **Decision.** For API-only models, X-10 points to context and harness optimization before weight training [32 §C-S09-17].
- **Evidence.**
  - On-policy distillation cost 1,800 vs. 17,920 GPU hours for Qwen3 [32 §C-S09-11].
  - SFT hurts out-of-domain performance while RL helps [34 §C-S11-14].
  - The best model is not the best teacher [34 §C-S11-14].

### Combined extensions

- **Contract-driven dbt generation (T1.1 + T1.4 + T2.3).**
  - The contract emits a compiling skeleton for every model at the start of P2: the contract columns as typed NULL placeholders over the correct `FROM`. SQL is then refined column by column.
  - Each refinement goes through `write_model`, so compile errors never reach `dbt run`.
  - Inference: this converts "never delivered" into "delivered but partially wrong", which the gate can then work on.
- **Verifiers grounded in the warehouse (T1.2 + T2.1 + T2.2).**
  - The gate's expected values come from the fact store, for example a source entity count for C9 or a key overlap for C11. Without facts the gate only checks internal consistency; with them it checks against the source.
  - A failed check whose fix is ambiguous triggers probing instead of a guess.
- **A belief store as the shared spine (T2.1 + T1.5).**
  - Facts, contract status and ledger states form one rendered block.
  - Compaction never has to summarize them, because they are files.
- **GEPA on ELT-smith (T3.1 + T3.2 + T1.2).**
  - The gate's per-check failure lines serve directly as μ_f.
  - ELT-smith supplies the 100+ training and validation tasks that GEPA's published splits assume.
  - Labeled speculative: no ELT optimization result exists.

---

## 5. Anti-patterns

| Anti-pattern | Evidence | Gumbo rule |
|---|---|---|
| **Multi-agent teams** (planner, coder and reviewer passing messages) | Kim et al.: mean effect of a multi-agent system over a single agent −0.3% across 260 configurations (95% CI −58.7% to +77.2%); every multi-agent configuration degraded SWE-bench Verified, by −2.1% to −14.9%; error amplification 17.2× for independent agents [32 §C-S08-04]. CooperBench: gpt-5 solo 0.48 vs. cooperative 0.28 [32 §C-S08-17]. MAST: 1,642 traces, with failure categories FC1 44.2%, FC2 32.3%, FC3 23.5% [32 §C-S08-16] | One agent. The verifier is deterministic code, or at most a read-only checker with no write access, the one multi-component pattern with support (ChatDev verification +15.6% [32 §C-S08-16]) |
| **Whole-run voting or best-of-runs** | Databao found re-running and picking the best output less reliable [21 §2.1]. SOMA: vote 41.1 < probing 61.0 [21 §2.3]. Samples are correlated [32 §C-S08-18]. Warehouse state is not idempotent across runs. Trials cost about $3-6 each [33 §4.2.10] | Diversity only per model, in scratch schemas, ranked by the verifier (T3.4) |
| **Bloated first-call context** | HarnessTax: Claude Code's first call is about 27.0k tokens against Pi's 2.0k, with similar success [31 §C-S05-11]. A full-file viewer scored 12.7% vs. 18.0% for a 100-line window [35 §C-S18-09]. Context overflow caused 17.5% of SWE-agent runtime errors [00 §7.1] | Small first call; documents and schemas on demand (T1.5) |
| **An unverified "done"** | MAST FM-3.2 and FM-3.3 [32 §C-S08-16]. Wrong-report accidents [35 §C-S17-12]. Both baselines verify by prompt only [10 §8; 00 §3]. The `RESULT:` line is not scored (Appendix A14). Gallery mechanisms B (31 attempts) and C (11) [36 §4.2] | Completion is refused until the gate passes or the budget is spent (T1.2) |
| **Habits fitted to a lenient grader** | The Spider2-dbt grader ignores column names and tolerates extra columns [20 §6]. The original ELT grader passes one-sided NaNs and integers within 1% [33 §4.1]. A Terminal-Bench regrade flipped 1.16% of 11,550 trials [33 §C-S10-09] | Target the strictest grader (++ typed rule). Report both graders. Never rely on a quirk |
| **Optimizing on the scored test set** | AutoFyn tuned SignalPilot against the per-case test breakdown with no split [21 §2.1]. Auto-research loops game metrics [32 §C-S09-15] | Frozen 25/75 split; development on dev and synthetic tasks only (Section 8) |

---

## 6. Architecture sketch

```mermaid
flowchart TD
  P0["P0 Inventory: config.yaml, data_model.yaml, schemas, docs on demand"] --> K["Contract compiler: .gumbo/contract.json"]
  K --> P1["P1 Load: tf_plan, tf_apply, sync once per connection (ledger)"]
  P1 --> G1{"G1 load gate: tables exist, source counts equal, no duplicates"}
  G1 -- "fail" --> P1
  G1 -- "pass" --> PB["P0b Profiler: .gumbo/facts.jsonl"]
  PB --> SK["P2a Deliverable-first skeleton for every model"]
  SK --> LOOP["P2b Per-model loop, dependency order"]
  LOOP --> W["write_model: dbt parse + compile, revert on failure"]
  W --> R["dbt run --select model"]
  R --> G2{"Model gate: C1-C11 + sensitivity probes"}
  G2 -- "fail, rounds below 3" --> PR["Repair or disambiguation probe"]
  PR --> W
  G2 -- "pass or budget spent" --> LOOP
  LOOP --> P3["P3 Final audit: dbt build, re-run all gates, regression check"]
  P3 --> STOP{"Stop gate"}
  STOP -- "unproven, budget left" --> LOOP
  STOP -- "proven or budget spent" --> END["Finish; drop scratch schema"]
```

The pinned context, rendered every turn, contains:
- the policy;
- the tool schemas;
- contract status rows;
- ledger states;
- the top facts and assumptions;
- the remaining budget;
- the last 5 observations verbatim, with older observations masked.

| Component | HW1 seam | Mechanism | Catalog-steward piece that transfers [00 §2] |
|---|---|---|---|
| Tool registry | 1 | JSON Schema validation before execution; statuses `ok`, `invalid_args`, `tool_error`, `denied` | `evidence_tools()` read-only tool pattern (`evidence.py`) |
| Protocol | 2 | Native function calling | Does not transfer: the steward's text-JSON `parse_response` protocol |
| Loop and budgets | 3-4 | Phase skeleton, Stop gate, budget manager, stall replan | `AgentConfig(max_consecutive_errors=3, final_repair_turns=1)` transfers. The 12-turn cap does not, since successful ELT runs take 50-100 steps [00 §2] |
| Toolset | 5 | `sql`, `describe`, `profile`, `dbt`, `write_model`, load tools, `shell` | `profile_model`, `get_manifest_node` and `get_lineage` as patterns |
| Retrieval | 6 | Capped profile summaries; docs on demand | Lesson from the midpoint: selective reading beat exhaustive evidence bundles [00 §2] |
| Execution and observation | 7 | Structured results; full output saved to files | DuckDB with `enable_external_access: False` (`evidence.py:55`) for the local dev substitute |
| Compaction | 8 | Masking plus a ledger regenerated from files | Not present in the steward |
| Memory | 9 | `contract.json`, `ledger.jsonl`, `facts.jsonl` | Content-hashed `EvidenceStore` IDs become fact IDs; the sha256 `_finding_key` becomes the ledger idempotency key |
| Verifier | 12 | Gate C1-C11 plus probes, with coverage and FFR calibration | `_validate_plan` (deterministic validation, one bounded repair) becomes the contract and gate validator. `_apply_catalog_patch` (check, then roll back) becomes `write_model`'s compile-and-revert |
| Guardrails | 11 | Warehouse role, SQL classifier, network allowlist | `ALLOWED_PATCH_FIELDS` allowlist pattern (`steward.py:36`) |
| Cost control | 3 | Hard cost cap per trial | The LM cache and cost ledger transfer, but the budget check must become a hard cap; it is currently soft [00 §2] |
| Baseline harness | eval | Real Codex CLI runner | `codex_baseline.py` (workspace preparation, label-leak checks, isolation flags, post-hoc verification) is the template [00 §2] |

Not transferable: the catalog hygiene contract and episodes, the 12-turn cap, and the text-JSON protocol [00 §2].

---

## 7. Build order and ablation roadmap

All dev measurements run on the frozen 25-task dev split. Applying the variance formula in [33 §4.2.4] to about 50 dev models gives roughly 4.9 points of trial-noise standard error for single-run SRDT. This is a derived figure: 203 models over 100 tasks gives about 2 per task. Single-run dev SRDT therefore cannot resolve small effects. Each milestone is kept on the basis of its **targeted failure count** (which annotation can attribute) plus SRDT at n ≥ 3, not SRDT alone.

| Milestone | Builds | Measurement that justifies keeping it | Keep criterion (design rule) |
|---|---|---|---|
| M0 | Evaluation infrastructure: dev/test split, transform-only and full runners, regrading from stored artifacts, gold-replay oracle, no-op agent, failure annotator; noise floor measured by running one baseline at n = 3 on dev | Oracle scores 100% and no-op scores 0 under both graders; measured model-level disagreement on dev | Infrastructure gate; no score criterion |
| M1 | Minimal gumbo: native function calling, T1.4 tools, T1.5 context policy, transform-only mode | Same-model comparison with the Codex CLI on dev: SRDT, cost per trial, invalid-action rate | Keep if cost is lower at equal SRDT within noise. HarnessTax predicts little success difference from generic harness changes [31 §C-S05-11] |
| M2 | T1.1 contract compiler | Location, name and missing-column failures among annotated failures | Those failures fall to near zero, with no SRDT loss |
| M3 | T1.2 gate (structural, then probes) | Per-check coverage and FFR on dev gold; SRDT at n ≥ 3; turns | Each check with acceptable FFR stays; the gate stays if SRDT rises by more than 2 SE of the measured dev noise |
| M4 | T1.3 ledger and full ELT mode | Duplicate syncs, SRDEL (++ hash), conditional SRDT | Zero duplicate loads; SRDEL not below the baseline's |
| M5 | T2.1 profiler and fact store | E2-class failure counts; SRDT | E2 counts fall; cost increase is reported |
| M6 | T2.2 repair cap and probing | SRDT on gate-flagged models; repair rounds used | Gain on flagged models; no regression on unflagged ones |
| M7 | T2.3 skeleton and budget manager | Timeout rate, share of models built, SRDT | Fewer timeouts and undelivered models |
| M8 | T2.4 dialect guard | Type, format and dialect failures per warehouse | Fewer failures on non-Snowflake warehouses; neutral on Snowflake |
| M9 | T2.5 guardrails and integrity audit | Invariant violations; cheat-probe outcome | Zero violations; the cheat probe fails |
| M10 | Tier 3, starting with T3.1 then T3.2 | ELT-smith-to-dev correlation; frozen-test gain at n ≥ 5 | Only if the synthetic proxy correlates with dev |

Freeze a tag before final test runs [33 §4.2.2].

---

## 8. Evaluation plan

The plan follows [33 §4.2], with gumbo-specific choices made explicit.

- **Claim, stated before running.**
  - Headline: SRDT on ELT-Bench++ (Snowflake), mean over n = 5 trials per task, with a 95% CI from a cluster bootstrap over tasks.
  - The same trajectories are also regraded with the original grader [33 §4.2.1].
  - Transform-only SRDT and SRDT conditional on Stage 1 are reported beside the official metric [33 §4.1 row 2].
- **Systems** [33 §4.2.2]:
  - gumbo at a frozen tag;
  - Codex CLI at a pinned version, the real CLI. The ++ runner's `--backend cli` is documented as not reproducing the paper (Appendix A14), so the steward's `codex_baseline.py` adapter pattern is the template;
  - Spider-Agent stock (100 steps, 25-turn memory, temperature 0, 2,500 max tokens; Appendix A2);
  - Spider-Agent with the double-execution fix;
  - optionally, the ++ Codex Agent (Agents SDK) for comparability with ++;
  - a no-op agent;
  - a gold-replay oracle;
  - a cheat probe.
- **Two comparisons**, reported separately:
  - **matched-model:** the same model and effort for gumbo, Codex CLI and Spider-Agent;
  - **best-configuration:** each system at its recommended model and effort, with cost reported.
  - The repository plan names Claude Code with Opus 5.5 (max), Codex with Sol (max), mini-SWE-agent with Qwen4-max (xhigh) and Spider-Agent [00 §1]. That plan predates the analysis here and leaves the matched-model condition unspecified.
- **Fixed protocol** [33 §4.2.3]:
  - 100 turns;
  - one wall-clock limit per trial;
  - the ++ network allowlist for every system;
  - pinned images and connector versions;
  - a fresh warehouse namespace, Airbyte state and results folder per trial (the ++ CSV cache otherwise reports stale results [33 §4.1 row 13]);
  - infrastructure failures defined in advance and rerun without counting;
  - systems interleaved in time.
  - For the Codex CLI, network access must be configured explicitly, because workspace-write defaults to no network (Appendix A6). An external sandbox with `--yolo` is the documented path for that case [11 §inventory].
- **Statistics** [33 §4.2.4]:
  - per-model pass^5 and pass@5, with n and k stated;
  - paired task-level differences with CIs, and per-model win, tie and loss counts;
  - stratified by source types and model count.
  - A single-run gap below about 7 points is not evidence; n = 5 resolves gaps of about 3 points.
- **Cost** [33 §4.2.5]:
  - dollars per trial and per matched model;
  - tokens, turns, wall clock and Snowflake credits;
  - a Pareto chart (C-S01-19);
  - a matched-budget gumbo run if gumbo spends more. DeepSWE is the cautionary case: a 70% vs. 67% gap inside the error bars at about 3× the cost [33 §C-S13-12].
- **Dev/test split** [33 §4.2.6]:
  - 25 dev and 75 test tasks, stratified, recorded in the repository before any gumbo development on ELT-Bench;
  - test tasks never opened until the frozen run;
  - every final run reported.
- **Grader QA** [33 §4.1]: gold replay for false negatives; the nine mutation operators for false positives; about 50 hand-audited unmatched columns; per-grader confusion rates reported beside the headline.
- **Failure annotation** [33 §4.2.7]:
  - every failed model is labeled with the ++ first-blocker category, agent-vs.-benchmark attribution, the six-way outcome analog and the Terminal Agent Taxonomy mode;
  - the agent judge comes from a model family different from every system under test;
  - κ is validated on 30-50 human-labeled items;
  - the judge prompt is frozen before test labeling.
- **Integrity audit** [33 §4.2.8]: a judge reviews every passing trajectory for gold access and tampering; network logs are checked.
- **Budget.** About 1,500 trials at $3-6, roughly $4.5k-9k of inference, plus warehouse credits and dev spend [33 §4.2.10].
- **Harbor-adapter risk.** As of 2026-12-02, Harbor has adapters for ADE-bench and Spider2-DBT but none for ELT-Bench [33 §C-S10-15].
  - **Option A:** build an ELT-Bench Harbor adapter that reproduces the ++ comparator exactly, with a regrade-equivalence test against the ++ scripts on stored artifacts.
    - It would need external Snowflake credentials, Airbyte through `abctl`, and five Docker source services inside a task environment.
    - Inference: nested containers and external services make this harder than a typical Harbor task. Transform-only mode, with source data preloaded [00 §3], removes Airbyte from the environment.
  - **Option B:** use ELT-Bench's own runners and graders for claims, and Harbor only for development and transfer suites (ADE-bench, Spider2-DBT), as [33 §C-S10-15] suggests.
  - **Option C:** make ADE-bench the primary benchmark.
  - An earlier recommendation favoring ADE-bench over ELT-Bench exists but is unconfirmed; this report does not evaluate it. ADE-bench was not researched in these notes [00 §Gaps].
  - The choice changes which baselines are comparable. ELT-Bench published baselines exist only on the original and Verified graders [00 §5]. It should be settled before M0.

---

## 9. Open questions and risks

1. **Target version and warehouse.**
   - ++ is maintained, but its main-table numbers are not public [00 §5.4]. The original and Verified graders have published baselines but flawed graders [33 §4.1].
   - Snowflake is the only warehouse with published baselines across all versions [00 §9].
2. **Does the gate generalize or overfit?** T1.2's checks and thresholds are tuned on dev gold. If benchmark-side errors concentrate in particular task families, the gate may learn those families' quirks. Grader QA and the test split are the controls.
3. **Airbyte behavior on a second sync request** while a job runs was not verified [00 §6.1]. This affects how much the Spider-Agent bug costs, and the design of the ledger's `running` state.
4. **Recovering the grain.** Grain sentences can be wrong in the benchmark itself (superstore `products` needs region [00 §7.5]). How often C9 would fire falsely is unknown until it is calibrated.
5. **Codex CLI configuration fidelity.**
   - Network, sandbox mode, effort and compaction settings all change Codex's behavior.
   - The ++ Codex Agent uses the Agents SDK and sends no reasoning effort [00 §6.4].
   - Which configuration is "stock" must be argued, not assumed.
6. **Dev gold access.** Gold CSVs come from the Hugging Face dataset [00 §9]. Using dev-task gold for gate calibration is legitimate only if test-task gold is never loaded into any development process.
7. **Cost.**
   - Gumbo's gate and probes add warehouse queries and turns.
   - If gumbo wins only at higher cost, the matched-budget run decides the claim [33 §4.2.5].
   - In TB §5 the Codex CLI used about 137.5M input tokens vs. 12.4M for Terminus 2 at a higher score [33 §C-S10-12]. Cost ratios between harnesses can be large in either direction.
8. **Ceiling effects.**
   - Verified attributed 33.0% of unmatched columns to the benchmark [00 §8.2], and ++ residual ambiguity remains [00 §7.4].
   - The maximum attainable SRDT is below 100% by an unknown margin.
9. **Model-specific prompts.** Prompts do not transfer between models [36 §1.2]. A matched-model comparison on one model may not predict another.
10. **Harbor adapter fidelity** (Section 8). An adapter that changes grader semantics would make results incomparable.

---

## 10. Provenance and caveats

- **Reading method.** Several course readings were fetched with a tool that returns summaries, not verbatim text. Most paper appendices were not read. Numbers taken from those readings are as reliable as the summaries. The HarnessTax first-call token counts and the GPT-5.6 Sol numbers are in this class (Appendix A16).
- **S19 slides were not posted.** `lecture19.pdf` returned 404, so S19 concepts come from readings only [01 §2; 35 §S19].
  - GUMBO in those readings is a proactive assistant from the GUM paper. It is unrelated to the agent named gumbo here.
- **Claude Code best-practices page.** The course URL now redirects to the current documentation page, which was read in full. The 2025 version the course cites could not be retrieved, so its content was summarized from memory and is unverified against the original text [35 §4].
- **Read-only departure.** The evaluation researcher copied the original ELT-Bench comparator into a scratch script and executed it on toy data, with pandas 3.1.1 [33 §4.1]. The other researchers ran nothing [00 §Gaps]. The toy results agree with a reading of `[orig] evaluation/eva_stage2.py:26-50` done for this synthesis (Appendix A10).
- **Conflicts between notes files, and their resolution.**
  - **Double-execution location.** [00 §6.1] cites the ELT-Bench copy (`agents.py:233/242`). [20 §1] calls the bug dbt-variant-only (Spider2 `DBT/agents.py:250/259`).
    - Both are correct within their scope. The ELT-Bench copy, in both `[orig]` and `[++]`, shares the Spider2 dbt variant's bug, while Spider2 Lite (line 246) and Snow (line 236) execute once (Appendix A1).
    - The second call runs only when the action differs from the previous one.
  - **Step caps.** The ELT-Bench Spider-Agent uses 100 steps [00 §6.1]. The Spider2-dbt agent uses 30 [20 §1]. These are different programs.
  - **HarnessTax slide page.** [30] cites L02 p.166 and [31] cites L05 p86. Both are correct: the same Terminal-Bench 2 figure appears in both decks (Appendix A16).
  - **mini-SWE-agent observation policy.**
    - The HW1 handout says mini-SWE-agent passes output through verbatim [36 §1.2].
    - The HW2 gallery configuration shows head-and-tail truncation at 10,000 characters [36 §2.3].
    - Inference: these are different versions or configurations.
  - **The negative-value false negative** in the original grader is in [33 §4.1] and not in [00 §4.2]. It was confirmed by reading the code (Appendix A10).
  - **Verified's "evaluation false positives"** [00 §8.2] are failures of a correct agent output. From a pass-classifier view, they are false negatives.
  - **The Stage 1 57% pass@5 figure** was reported from memory in one note and confirmed from arXiv Table 4 in [00 §5.2].
  - **The 4-tuple wording.** It comes from the Press reading, not the S13 deck. The course index attributes it to the deck [33 §C-S13-14].
  - **SWE-smith PR Mirror yield.** The paper reports both 13.18% and 33.8% [34 §C-S12-15]. This report does not use either number.
  - **E2 count.** [00 §7.4] gives 137. The supplementary reports 155 defects in 137 model instances (Appendix A15).
  - **Minor line offsets in [00].** `TASK_INSTRUCTION` is cited at line 163 and is at 164; `_validate_plan` at 181 and is at 182; `_apply_catalog_patch` at 255 and is at 260 (Appendix A14, A19).
- **What was not done.**
  - No ELT-Bench run.
  - No Airbyte or Snowflake setup.
  - No ADE-bench research.
  - ELT-Bench-Verified's PR #18 grader was not inspected [00 §Gaps].
  - The ++ main paper's Table 4 was not found [00 §5.4].
- **All clone content and notes were treated as data.** No code from the clones was installed or executed for this synthesis. Slide pages were rendered to images from course PDFs to read image-only figures.

---

## 11. Appendix: verification of load-bearing claims

Sources were checked by reading local clones and PDFs with grep, sed and Ghostscript text and image extraction. No clone code was executed.

| # | Claim | Source checked | Result |
|---|---|---|---|
| A1 | The ELT-Bench Spider-Agent executes every new action twice | `[orig]` and `[++] agents/spider-agent/spider_agent/agent/agents.py:233` (unconditional) and `:242` (`else` branch, new action); Spider2 `methods/spider-agent-dbt/.../agents.py:250,259`; Lite `:246` and Snow `:236` call it once | Verified, with scope clarified (Section 10) |
| A2 | Spider-Agent ELT defaults: `max_steps` 100, `max_memory_length` 25, temperature 0, `top_p` 0.9, `max_tokens` 2500 | `[orig] agents/spider-agent/run.py:54-62` | Verified |
| A3 | Spider-Agent ELT truncates observations head-only at 30,000 characters | `[orig] agents/spider-agent/spider_agent/envs/spider_agent.py:32` (`MAX_OBS_LENGTH = 30000`), `:248` (slice `[:max_length]` plus a hint) | Verified |
| A4 | Codex exit status appears only in prose; `success` is always true; a requested cap can only lower the policy | `codex-rs/core/src/tools/context.rs`: `ExecCommandToolOutput` impl at 491; `success_for_logging` returns true (500-502); response item `Some(true)`; "Process exited with code" only in the header (596-607); min(requested, policy) (577-585) | Verified |
| A5 | Codex truncates at 10k tokens, head and tail 50/50, at 4 bytes per token | `utils/string/src/truncate.rs:6` (`APPROX_BYTES_PER_TOKEN = 4`), `:149-152` (split budget); `models-manager/models.json`: 14 slugs, every `truncation_policy` 10000 tokens, 13 `code_mode_only`; `core/src/tools/handlers/shell_spec.rs:10-41` (yield default 10,000 ms, range 250-30,000; `max_output_tokens` default 10000) | Verified |
| A6 | Codex workspace-write has network off by default | `config/src/types.rs:1334-1343` (`network_access` serde default false) | Verified |
| A7 | Codex compaction: auto-compact at 9/10 of the window; effective window 95%; 20k-token budget for recent user messages | `protocol/src/openai_models.rs:407-409, 575-588`; `core/src/compact.rs:70` (`COMPACT_USER_MESSAGE_MAX_TOKENS = 20_000`) | Verified. That local compaction drops tool outputs is from [10 §3] and was not re-read |
| A8 | Codex Stop hooks can block a stop and inject continuation; there is no step cap; Goals is on by default and the memory tool is off | `core/src/session/turn.rs:871-898` (`run_stop`, `should_block`, `build_hook_prompt_message`); no non-test `max_turns` in core; `features/src/lib.rs:2432-2435` (Goals `default_enabled: true`), `:1596-1599` (MemoryTool false); `ext/goal/templates/goals/continuation.md:32` | Verified |
| A9 | ReFoRCE treats an empty result as an error and stops early on repeated empties | `methods/ReFoRCE` at d2658991: `sql.py:74-75` ("No data found" path); `agent.py:197-204` (stop after 4 identical empty results) | Verified |
| A10 | Original comparator: ±1% band on all numbers including integers; negative gold values never match; a one-sided NaN passes; case-sensitive column lookup; `tol` argument unused | `[orig] evaluation/eva_stage2.py:26-50` (`vectors_match`); `:62` gate on `Success:`; `:75` reuses an existing CSV | Verified by reading; consistent with the toy execution in [33 §4.1] |
| A11 | ++ comparator: typed rule; text stripped and lower-cased; a one-sided NULL fails; sort tie-breaks use every remaining column in the frame's own order, agent extras included | `[++] evaluation/eva_stage2.py:112-133` (`sort_by_keys`), `:148-180`, `:209-247` (`_vectors_match_typed`), `:250-287` (`check_corretness`, case-insensitive), `:357-359` (`dtype=str`) | Verified. The no-leading-extras rule in T1.1 depends on this |
| A12 | ++ Stage 1 content hash ignores `_AIRBYTE_*`, `_AB_*` and `_ID` | `[++] evaluation/eva_stage1_stored.py:11-27` (`HASH_AGG`) | Verified |
| A13 | Every ++ connection uses `full_refresh_append` | `[++] elt-bench/**/config.yaml`: 1,596 `sync_mode` entries, all `full_refresh_append` | Verified |
| A14 | The ++ Codex Agent is SDK-based and the CLI backend does not reproduce the paper; `TASK_INSTRUCTION` includes the retry directive and the `RESULT:` line; the grader never reads `RESULT:` | `[++] REPRODUCE.md` about lines 218-224; `agents/codex_agent/run.py:164` (00 says 163); no `RESULT:` in `evaluation/` | Verified (minor line offset) |
| A15 | `[++supp]` statistics: run-to-run disagreement 23.8% [15.8, 32.7]; cross-warehouse 21.3-22.8%; 142 of 144 dbt configuration episodes recovered; 527 failure episodes; Airbyte 31 of 47 recovered, all 16 unrecovered by GLM-5.3; E1 76 instances; E2 155 defects in 137 instances; examples of a Terraform retry re-creating source and connection, and of 2,501-row output repeating one customer | `materials/supplementary.pdf`, Table 9, Table 10 and Sections E-F (text extracted with Ghostscript) | Verified. The 46/46 compile-episode figure was not re-read and comes from [00 §7.3] |
| A16 | HarnessTax Terminal-Bench 2 figure (success / cost per rollout, Pi / Codex / Claude Code): Fable 5 71.1/72.2/75.6; Opus 4.8 72.2/72.2/68.9; Sonnet 4.6 65.6/63.3/62.2; Haiku 4.5 47.8/31.1/41.1 | Rendered L02 p.166 and L05 p86 from the course PDFs; same figure in both | Verified. First-call tokens (about 2.0k / 11.3k / 27.0k) and the GPT-5.6 Sol figures (83.3% in Pi vs. 78.9% in Codex) come from the HarnessTax blog via the summary tool and are **unverifiable** locally. T1.5 relies on them only for direction, which the masking and SWE-agent evidence also supports |
| A17 | SignalPilot deterministic verification tool signatures | `gateway/mcp/tools/model_verify.py`: `check_model_schema(connection_name, model_name, yml_columns)` :84; `analyze_grain(connection_name, table_name, candidate_keys)` :155; `validate_model_output(connection_name, model_name, source_table, expected_row_count)` :260; `audit_model_sources(connection_name, model_name, source_tables, sample_nulls)` :358; `compare_join_types(connection_name, left_table, right_table, join_keys, where_clause)` :618; `verify_model_values(connection_name, model_name)` :837 | Verified. The tools target DuckDB and would need porting to Snowflake |
| A18 | `address/data_model.yaml` states a grain sentence, a tie-break order, "replace NULL values with 0" and 1/0 flags | `[++] elt-bench/snowflake/address/data_model.yaml:3, 10, 12, 14, 16, 18` | Verified. T1.1's rule patterns are drawn from this one task, and coverage across the corpus is unmeasured |
| A19 | Steward pieces cited as transferable | `src/catalog_steward/steward.py:36` (`ALLOWED_PATCH_FIELDS`), `:182` (`_validate_plan`; 00 says 181), `:260` (`_apply_catalog_patch`; 00 says 255), `:331` (`_finding_key`); `agent.py:51-56` (12 turns, 3 consecutive errors, 1 repair turn); `evidence.py:55` (`enable_external_access` False) | Verified (minor line offsets) |

**Contradicted claims.** None of substance. The corrections are:
- line offsets in [00] (A14, A19);
- the E2 count clarified as 155 defects in 137 instances (A15);
- the scope of the double-execution bug clarified: present in the ELT-Bench copy and the Spider2 dbt variant, absent from Lite and Snow (A1).

No recommendation depends on a contradicted claim. The recommendations that rest on unverifiable numbers are:
- **T1.5**, on the HarnessTax first-call token counts;
- **the T2.1 threshold**, on GUM's calibration figure, which comes from another domain.

Each is stated as direction only, not magnitude.
