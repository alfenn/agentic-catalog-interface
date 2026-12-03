# 21 — Spider 2.0 non-Spider-Agent methods and leaderboard techniques

Research notes for the gumbo design (a data-engineering agent targeting ELT-Bench). Written 2026-12-02. These notes stand alone; a sibling file (`20_spider_agent.md`) covers the Spider-Agent variants (lite, snow, dbt, tool-call), which are excluded here.

## 0. Provenance and scope

| Source | Pinned revision | Notes |
|---|---|---|
| `xlang-ai/Spider2` (sparse clone of `methods/`) | `cafb867313aab4e674652054198f383cf4018943` (2026-08-12) | Benchmark repo. |
| `Snowflake-Labs/ReFoRCE` | `d2658991882f06fa0658bb7782ee9ea515fbb10b` (2025-08-01) | ReFoRCE code. It lives in its own repo, not under Spider2 `methods/`. |
| `SignalPilot-Labs/SignalPilot` (`benchmark/` plus gateway tools) | `f5eee229fe01bac5586093e03a191bf723270bba` (2026-09-28) | Holds the top Spider 2.0-DBT entry. |
| `paytm/prism` | `f7963ad1a186725a9ad6c464bd0049e446440cd6` (2026-01-05) | Holds only a README; the code is proprietary. |
| `Kaelio/ktx` | `94ac9acd80788814cffb5c8f9de31d6ca2b63d3a` (2026-12-01) | Holds the #3 Lite entry. |
| `uiuc-kang-lab/ELT-Bench` (evaluation scripts) | `f11d73620800a3baccde5a62731e648526b2998b` | Read only to judge transferability. |
| Leaderboard `https://spider2-sql.github.io/` | fetched 2026-12-02 | Raw HTML was parsed locally; each row carries a `data-date`. |

No code from any of these repos was installed or executed. Python that read the data files ran with `python3 -I` from a separate scripts directory.

**Scope finding: Spider2 `methods/` contains only one non-Spider-Agent item.** At the pinned SHA, `methods/` holds `spider-agent-lite`, `spider-agent-snow`, `spider-agent-dbt`, `spider-agent-tc`, and `gold-tables`. The GitHub history of `methods/` runs from 2024-11-07 to 2025-07-16 across 35 commits, and directory listings at 8 historical commits show that only Spider-Agent folders and `gold-tables` were ever present. ReFoRCE was never part of this repo. Its code is in `Snowflake-Labs/ReFoRCE` under the same layout (`methods/ReFoRCE`), and it is covered below as the canonical non-Spider-Agent method. The older prompt-based baselines (DAIL-SQL, DIN-SQL, CodeS) live in `spider2-lite/baselines/` rather than `methods/`. They score 0–5.68 on Lite, so they get no deep treatment here.

**Evaluation caveats that affect every number below.**
- Spider2 `README.md:18` (2025-10-29): the evaluation suite was fixed and the affected leaderboard methods were refreshed. After the fix, ReFoRCE + o3 is listed at 62.89 (Snow) and 55.21 (Lite). Its paper reports 35.83 and 36.56. Paper ablation deltas therefore use the old evaluator.
- Spider2 `README.md:11` (2026-08-12): the Snowflake evaluation account is suspended, so Snow entries are hard to re-verify right now.
- Most top-5 entries are commercial systems that submit only a score. Entries with a paper or code are a minority.

**ELT-Bench grading facts used for transferability** (ELT-Bench `evaluation/eva_stage1.py:16-90`, `evaluation/eva_stage2.py:20-88`, sample query `evaluation/address/states.sql`):
- Stage 1 (extract and load) passes a database only if `AIRBYTE_SCHEMA` exists, every expected table is present, and each table's `COUNT(*)` exactly equals the expected row count (`eva_stage1.py:64-83`).
- Stage 2 (dbt transformation) runs a per-model query such as `select * from address.airbyte_schema.states order by abbreviation`, then compares every gold column *by name* against the produced column. The comparison is row-positional with ±1% relative numeric tolerance; a missing column or a different row count fails that column (`eva_stage2.py:26-50`). Extra produced columns are ignored.
- So ELT-Bench rewards exact column names, exact row cardinality, and exact values under a fixed sort. That makes output-shape enforcement and cardinality audits more valuable than SQL-level elegance.
- From the ELT-Bench paper (arXiv 2504.04808v2): 100 pipelines, 835 source tables, 203 data models. The best agent was Spider-Agent with Claude-3.7-Sonnet (extended thinking), which correctly generated 3.9% of data models at $4.30 and 89.3 steps per pipeline. Its stage-1 success of about 57% comes from memory of the paper body and was not re-verified here.

---

## Part 1 — Methods in the repo (and ReFoRCE)

### 1A. `methods/gold-tables` (oracle schema-linking labels)

**What it is.** It is a dataset, not an agent: two JSONL files, `spider2-lite-gold-tables.jsonl` and `spider2-snow-gold-tables.jsonl`, with 547 lines each. Each line maps an `instance_id` to the list of fully qualified tables the gold SQL touches. An example line is `{"instance_id": "bq019", "gold_tables": ["bigquery-public-data.cms_medicare.inpatient_charges_2014"]}`. Spider2 `README.md:30` says any result that uses this setting must be labeled "oracle tables".

**Statistics** (computed locally):

| File | Mean tables | Median | Max | Share with exactly 1 table |
|---|---|---|---|---|
| lite | 7.72 | 2 | 366 | 29.8% |
| snow | 7.71 | 2 | 366 | 30.0% |

The distribution has a long tail. The 366-table cases are date-sharded table families (for example daily `ga_sessions_YYYYMMDD` shards). Such families are why name-pattern table grouping (ReFoRCE stage 1) compresses so much.

**How methods use it.**
- *Upper-bound ablation.* ReFoRCE strips the schema to gold tables in `reconstruct_data.py:42-67` (`process_ddl_gold`) and `:147-154`. With o3 on Snow, gold tables move majority-vote EX by only +0.37 but EX@8 by +6.95 (paper Table 3, below).
- *Schema-linking recall measurement.* ReFoRCE's `schema_linking.py:236-268` (`compute_metrics_sl`) and `methods/SL/gen_sl/parse_json.py:64-87` score predicted tables against gold tables (precision, recall, and P(recall=1)).

**Rationale.** README line 30 says the tables help "quick benchmarking and analysis". Inference: they separate errors in schema linking from errors in reasoning.

**Transferability to ELT-Bench.**
- *dbt stage: high, for evaluation methodology.* ELT-Bench gives each data model a set of upstream source tables. A gumbo development harness can record which loaded tables each gold model needs, then report table-level recall of the agent's source selection and run an oracle-source variant to bound the gain available from better discovery. ReFoRCE's evidence suggests that with a strong model, linking is rarely the binding constraint on the single answer but raises the ceiling (pass@k). Linking investments should therefore be judged by pass@k and recall, not single-shot accuracy alone.
- *EL stage: low.* Source enumeration in ELT-Bench is explicit (all tables must be loaded with exact row counts), so there is nothing to prune.

---

### 1B. ReFoRCE (Snowflake AI Research and UCSD Hao AI Lab)

ReFoRCE stands for Self-**Re**finement, Consensus En**For**cement, and **C**olumn **E**xploration (`ReFoRCE/README.md:1`). The arXiv v1 title (2502.00675v1, Jan 2025) used "Format Restriction" for the "Fo". Format restriction survives in the code as an off-by-default flag, and the released scripts never enable it.

Paper: arXiv 2502.00675v5 (2025-06-03), ICLR 2025 VerifAI workshop. All paths below are relative to `methods/ReFoRCE/` at `d265899` unless stated otherwise.

#### Pipeline at a glance (as run by `scripts/run_main.sh`)

```
setup -> (1) DB-info compression -> (2) table-level schema linking (only for prompts >= 200,000 chars)
      -> (3) [format restriction: implemented, disabled in released scripts]
      -> (4) Step 1: 8 parallel candidates x self-refinement (<= 5 iters each, temp 1.0)
      -> (5) result-based majority vote -> confident set gets result.sql
      -> (6) Step 2: unresolved set (ties / no agreement) -> wipe, rerun 8 candidates WITH column exploration -> vote
      -> (7) Step 3: random pick among tied clusters;  Step 4: if still nothing, take the first candidate
      -> (8) export CSV + SQL for submission
```

The `run_main.sh` step definitions are at lines 67-79 (Step 1), 81-97 (Step 2), 112-120 (Step 3), and 124-133 (Step 4), with `NUM_VOTES=8` at line 60. Concurrency comes from a `ThreadPoolExecutor` over examples with 16 workers (`run.py:79-82`, `:240`) and one thread per candidate (`run.py:158-181`).

#### Stage 0 — Per-example workspace setup

- **(a) What it does.** Builds one folder per task with the task's database metadata (per-table JSON plus `DDL.csv`) and its external-knowledge Markdown document.
- **(b) Mechanism.** `spider_agent_setup_snow.py:66-90` copies the JSONL and the referenced document from `spider2-snow/resource/documents`. `:42-63` copies `resource/databases/<db_id>` into the folder. `reconstruct_data.py:104-135` (`make_folder`) normalizes the layout into `project/db/schema` folders.
- **(c) Rationale (inference).** Spider 2.0 ships precomputed metadata (column names, types, descriptions, sample rows) for every table. Reading it offline avoids live `INFORMATION_SCHEMA` crawling.
- **(d) Transferability.** *dbt stage: high.* After loading, gumbo can snapshot the warehouse catalog once (columns, types, row counts, and a few sample rows per loaded table) into a local cache, and reuse it for every model and every candidate. *EL stage: medium.* The analogous step is profiling the source connectors (Postgres/Mongo/API/files) before writing Airbyte configs.

#### Stage 1 — Database information compression

- **(a) What it does.** Converts each database's metadata into one prompt text (`prompts.txt`) and shrinks it through pattern-based table grouping, description dropping, and sample-value trimming.
- **(b) Mechanism.**
  - *Pattern grouping.* `reconstruct_data.py:12-40` (`process_ddl`) keys tables by name with digits removed (`utils.py:176-177`, `remove_digits`). If a family has **more than 10** members, only the first stays in the DDL (`:22-34`). That representative's block gets the line `Some other tables have the similar structure: [...]` (`:264-269`). `:36-39` checks schema equality across family members but only prints mismatches.
  - *Per-table text.* `:228-263` emits `Table full name`, then one `Column name: X Type: T Description: D` line per column, then `Sample rows` from the shipped JSON (`:270-286`).
  - *Trimming.* `utils.py:238-260` (`clear_sample_rows`) cuts every sample-row string value to 1,000 bytes. If a prompt exceeds `THRESHOLD = 200000` characters (`reconstruct_data.py:10`), all `Description:` text is stripped (`:311-313`, `utils.py:147-148`). `run.py:135-136` only warns above 300,000 characters.
  - *Global context.* Each prompt appends the external-knowledge document and a compact `{database: {schema: [table names]}}` dictionary (`reconstruct_data.py:316-320`), so the model sees every table name even when only representatives carry DDL.
  - *SQLite path.* `:323-383` reads `sqlite_master` and `PRAGMA table_info` and takes `SELECT * ... LIMIT 3` samples.
- **(c) Rationale.** From the paper: long context hurts, and the GA360 example shrinks from "over 50 MB" to "less than 2 MB". The paper's long-context threshold is 50K tokens, which the code implements as 200,000 characters. This is the **single largest ablation effect** in ReFoRCE: −3.65 EX on Snow and −3.48 on Lite when removed.
- **(d) Transferability.**
  - *dbt stage: medium.* ELT-Bench sources are mostly modest schemas (a few to a few dozen tables per pipeline), so compression matters less than on Spider 2.0. Two parts transfer cleanly. The compact name map (every table name, with details only where needed) is the context-engineering pattern for an agent that must see the whole catalog while reading a few tables in depth. Family collapsing helps whenever extraction creates sharded or near-duplicate streams (per-period API tables, Airbyte `_airbyte_raw_*` companions).
  - *EL stage: medium.* Large NoSQL or API sources benefit from a schema summary of one representative document or record per collection.

#### Stage 2 — Table-level LLM schema linking (long prompts only)

- **(a) What it does.** For examples whose compressed prompt is still ≥ 200,000 characters, asks an LLM table by table whether each table is relevant and which columns to keep, then rebuilds the prompt from the kept tables and columns.
- **(b) Mechanism.**
  - The prompt `ask_prompt` (`schema_linking.py:162-178`) returns JSON `{"think", "answer": "Y|N", "columns": [...]}`. The loop is one LLM call per table (`:207-234`), using `gpt-4o` at temperature 0 (`:191`) with 32 examples in parallel (`:197`) and 3 retries on malformed JSON (`:213-227`).
  - `reduce_ddl` (`:63-160`) skips small prompts (`:70-71`). It keeps exact-match linked tables, or their digit-stripped families, under a heuristic: keep exact matches if `0 < matched < 10`, or the family count is > 1,000, or column reduction is on; otherwise keep the whole family (`:151-155`). `reduce_columns` (`:33-61`) regex-rewrites each `CREATE TABLE` down to the linked columns. The prompt is then recompressed (`:160`).
  - The released run uses a precomputed linking file (`run_main.sh:50-54`, `data/linked_snow_tmp0.json`), so no linking LLM calls happen at run time. Local statistics on that file: 547 Snow examples, mean 22.9 tables judged (median 15, max 785), mean 3.5 kept (median 2). The Lite file has 412 examples, mean 67.3 judged, median 4 kept.
  - **Alternative (2025-07): generation-based linking** (`methods/SL/gen_sl/README.md:1-25`). The full schema is split into overlapping chunks of ≤ 250,000 characters / 80,000 tokens (`mk_prompt_spider2.py:7-8`, `:82-108`). Each chunk prompts for SQL, and tables and columns are parsed from the generated SQL with `sqlglot` (`naive_parser.py:18-60`). Tables referenced by parsed columns are added back (`:174-181`).
- **(c) Rationale.**
  - From the gen_sl README: "LLMs excel at generating SQL queries related to a given question but are less effective at determining whether specific columns are relevant". The chunked-generation method reached P(table recall = 1) = 525/547 = 95.98% with GPT-4o. A union over logs of three models reached 543/547 = 99.27%. However, "there is limited improvement in accuracy, as LLMs like o3 already possess table-level schema linking capabilities"; the main benefits are cost and focus.
  - Paper Table 5 (Y/N linking): on long-context examples, recall is 86.24 (Lite) and 85.32 (Snow); across all examples, recall is 98.42 and 98.47.
- **(d) Transferability.**
  - *dbt stage: medium.* The "ask for SQL, then parse what it touched" trick is a cheap, high-recall linker and an audit tool. Parse the agent's draft model SQL with sqlglot, then confirm every referenced source exists, is loaded, and has the expected columns. That check catches hallucinated sources before `dbt run`.
  - *EL stage: low.* Every listed source table must be loaded anyway.

#### Stage 3 — Format restriction (implemented, disabled)

- **(a) What it does.** Before generating SQL, asks the LLM for the expected answer header as a one-line CSV, then injects it into the generation and self-check prompts.
- **(b) Mechanism.** `run.py:138-151` (flag `--do_format_restriction`; `--use_gold_format` reads the gold CSV header, an oracle). `agent.py:123-127` (`format_answer`) keeps only the first line of the returned CSV block. The format prompt (`prompt.py:76-81`) asks for the "simplest possible answer format" and to "provide both" name and id when the question names neither. It is injected at `prompt.py:129` and `:152`. A separate standing rule asks for 4 decimal places unless specified (`prompt.py:42-43`). **No released script passes `--do_format_restriction`** (grep across `scripts/*.sh` and `scripts/ablation/*.sh`).
- **(c) Rationale.** The v1 paper says the response "must strictly adhere to the specified format in CSV style". Inference: it was dropped for the formal version because majority voting over execution results, plus Spider 2.0's column-subset evaluation (`utils.py:100-145` checks that each gold column matches *some* predicted column), makes header guessing unnecessary or harmful.
- **(d) Transferability.**
  - *dbt stage: high, in a stronger form.* ELT-Bench does not ask the agent to guess the shape; the data-model specification gives the required table and column names. The ReFoRCE idea becomes *contract restriction*: derive the exact column list from the spec, inject it into every generation and repair prompt, and enforce it mechanically after `dbt run` (compare `information_schema.columns` against the contract; check `COUNT(*)` and duplicate keys). ELT-Bench matches columns by name (`eva_stage2.py:43-48`), so a misnamed column fails outright.
  - *EL stage: medium.* The equivalent is the expected destination tables and row counts (`AIRBYTE_SCHEMA`, exact counts).

#### Stage 4 — Candidate generation and self-refinement

- **(a) What it does.** Each of 8 independent threads generates one SQL, executes it, and feeds back errors (including empty results) for up to 5 iterations.
- **(b) Mechanism.**
  - *Generation prompt.* `prompt.py:112-147` combines compressed DB info, few-shot exploration results when present (`:125`), the task, "answer only one complete SQL in {dialect}", a dialect usage example (`:57-65`), an optional format line, a UNION/wildcard rule (`:33-39`), and the 4-decimal rule.
  - *Loop.* `agent.py:169-265`. Each iteration first forces exactly one SQL block, re-asking "Please output one SQL only." up to 3 times (`:181-188`). It then executes the SQL and saves the CSV (`:196`). On error, it sends `"The error information is: ... Please correct it and output only 1 complete SQL query."` (`:255-256`). **An empty result counts as an error**: the executor returns the string `"No data found for the specified query.\n"` (`sql.py:74-75`), which is not `'0'` and therefore takes the error branch.
  - *Early stop.* If the last 4 results are identical and empty, the CSV is deleted and the candidate abstains (`agent.py:198-204`). Reaching `max_iter` also deletes the CSV (`:261-264`). Only candidates that execute successfully and produce rows survive to the vote.
  - *Stop on first success.* With `--do_self_consistency` off (the default in all released scripts except `scripts/ablation/run_debug.sh`), the first successful non-empty execution is accepted (`agent.py:206-210`). The optional self-consistency branch (`:211-253`) re-asks the model to re-check, with the current answer truncated to 500 characters. It accepts an answer once the same rounded result values repeat (`:229-247`). It also adds targeted complaints for nested values with embedded newlines (`:225`, `:234-235`), all-empty or all-zero columns (`:236-241`), and placeholder comments such as `-- Omit` or `-- Include all` that signal elided UNION branches (`:249-250`, `prompt.py:31-35`).
  - *Sampling and history.* Temperature is 1.0 (`run.py:227`) to diversify candidates. Each `GPTChat` keeps the full message history and resends it every call (`chat.py:89-107`), so iterations accumulate context. Code blocks are extracted by fence; after 3 failures the thread exits (`chat.py:15-29`).
  - *Execution environment.* SQLite opens read-only via `file:...?mode=ro` (`sql.py:36-40`) with a 300 s timeout (`sql.py:151-160`). Errors are returned as `{"status": "error", ...}` (`sql.py:146-147`). Result previews are truncated by cumulative row-string length (`sql.py:16-25`).
- **(c) Rationale.** From the paper: self-refinement corrects "syntax and semantic errors across dialects". Table 6 shows 407 of 547 examples need no refinement, 90 need a little (about 3 calls), and 50 hit the 5-iteration cap ("Empty Results"). The cap is 5. Ablation: removing self-refinement entirely is not reported separately.
- **(d) Transferability.**
  - *dbt stage: high.* The loop maps directly onto `dbt run --select <model>` followed by error feedback. The **empty-result-as-error** rule is the most portable idea. For ELT-Bench, the analogous failure signals are a model that builds but has 0 rows, an all-NULL or constant column, a row count above the largest plausible upstream (fan-out), or a row count far below the driving source (over-filtering). Each signal should trigger a targeted repair prompt, the way ReFoRCE's `:236-241` flags empty columns.
  - *EL stage: high.* The same loop applies to Airbyte or connector configuration: run a sync, compare destination row counts against source counts (which ELT-Bench checks exactly), and feed back the mismatch.
  - Two caveats. Stopping at the first success is cheap but, without a semantic check, it rewards SQL that *runs*, not SQL that is *right*. And full-history chats grow quickly, so gumbo should compact the context between iterations.

#### Stage 5 — Consensus enforcement (result-based majority vote)

- **(a) What it does.** Clusters the surviving candidates by execution result and accepts a cluster only when it is the unique largest. Ties and all-distinct results are deferred.
- **(b) Mechanism** (`agent.py:334-396`).
  - Two candidates agree when the other's result is valid, has the same shape, and `compare_pandas_table(..., ignore_order=True)` holds (`:352`). The comparison uses row-order-insensitive column vectors with absolute tolerance 0.001 (`utils.py:100-145`). Validity means no nested values with newlines and, outside column-exploration reruns, no all-zero or all-empty column (`utils.py:308-319`).
  - Agreement is made symmetric by `filter_bijection_like_dict` (`utils.py:321-330`, applied at `agent.py:357`). Votes equal the number of agreeing peers.
  - Tie detection: `has_tie = num_with_max_vote > max_vote + 1` (`:384`). A cluster of size s gives each member s−1 votes, so a tie means two or more clusters share the maximum size. Ties return without an answer unless `--random_vote_for_tie` or `--model_vote` is set (`:385-392`).
  - If nothing agrees (`:360-376`), the options are `--model_vote` (LLM picks), `--final_choose` (first candidate), or abstaining.
- **(c) Rationale.** From the paper: "majority-vote consensus to select high-confidence candidates while deferring ambiguous cases". Ablation: removing majority voting costs −2.01 EX on Snow and −1.83 on Lite. The vote doubles as a **confidence detector** that routes hard cases to the more expensive stage 6.
- **(d) Transferability.**
  - *dbt stage: medium-high.* Voting over materialized-table fingerprints is feasible: build k candidate versions of a model into scratch schemas, then compare row count, column set, and per-column hashes or sorted vectors. The confidence-routing pattern is the high-value part, because extra compute goes only where candidates disagree.
  - Two costs are specific to dbt. Candidates must be materialized in isolation (per-candidate schema or `--target`). And a model's correctness depends on upstream models, so voting per model in DAG order is needed.
  - Counter-evidence from the DBT track: Databao reported that "re-running the agent several times and choosing the 'best' output" made results *less* reliable (section 2.1). Repository-level dbt work may favor one disciplined run with strong verification over voting across full agent runs. Voting per model (cheap SQL candidates) differs from voting per run (whole-agent trajectories).
  - *EL stage: low.* Configs are mostly determined by the source, and row-count checks are exact.

#### Stage 6 — Column exploration for the low-confidence set, then rerun

- **(a) What it does.** For tasks left without a winner, wipes the candidates and reruns all 8 threads. This time each thread first runs up to 10 exploratory SELECTs against the real data, then generates with those results as few-shot context.
- **(b) Mechanism.**
  - *Routing.* `run_main.sh:81-97` passes `--rerun --overwrite_unfinished --do_column_exploration`. `run.py:101-112` skips tasks that already have `result.sql` and deletes all files for unfinished ones.
  - *Exploration prompt.* `prompt.py:83-104` asks for "at most 10 {dialect} simple SQL queries" in the dialect's basic form, each different, SELECT only, with `--Description:` annotations. It says not to query schema or data types, to try `DISTINCT`, and not to answer the task. Dialect-specific nested-JSON patterns (`LATERAL FLATTEN` for Snowflake, `UNNEST(JSON_EXTRACT_ARRAY)` for BigQuery, `json_each` for SQLite) come from `prompt.py:48-56`.
  - *Driver.* `agent.py:129-167`. It requires at least 3 queries, else retries up to 3 times (`:143-148`). If no query succeeds, the candidate is skipped (`:156-159`). Collected results must stay under 1e5 characters, else the exploration restarts (`:161-165`).
  - *Execution and repair.* `agent.py:41-108`. At most 10 results or 20 chat messages (`:45`). Results are truncated to 500 characters (`csv_max_len`, `:34`). A failing or empty query goes through `self_correct` up to 3 times, with "simplify some conditions" added when the result is empty (`:64-79`, `:110-121`). After a successful fix, the LLM is asked to **propagate the fix to the remaining queued queries** (`:82-95`, `prompt.py:106-107`); the rewrite is adopted if at least half the queries come back. After 3 consecutive failures exploration aborts (`:98-100`).
  - *Feedback.* Each result is appended to the chat ("Successfully executed. Results: ...") and compiled into `Query: ... Answer: ...` text. That text is inserted into the generation prompt as "Some few-shot examples after column exploration may be helpful" (`prompt.py:125`).
  - *Discrepancy.* The paper says "LIMIT 20" rows per query, but the code truncates by 500 characters of row text. The exploration queries in the paper's appendix transcript do use `LIMIT 20`, so the limit lives in the model's habits, not the code.
- **(c) Rationale.** From the paper: it resolves "deferred cases" through "iterative column exploration guided by execution feedback". Ablations: w/o CE costs −2.56 EX and −2.19 EX@8 on Snow, and −2.37 EX and −4.76 EX@8 on Lite. **CE applied to all tasks** ("Column Exploration Only") lowers EX by −1.46 but *raises* EX@8 by +5.75 (Snow) and +4.93 (Lite). Exploration therefore adds diversity and recall at the cost of consensus, which is why it is applied only to the low-confidence set. Per Appendix B, the 100 hard examples needing CE incur about 12 DB calls and about 30K tokens each.
- **(d) Transferability.**
  - *dbt stage: high.* This is the core "look at the data before writing the model" behavior. For ELT-Bench transformations it covers distinct values of categorical columns (status codes, enum spellings), date formats, JSON or VARIANT structure of loaded Mongo or API columns, and join-key overlap between tables.
  - Two specific ideas transfer: the **fix-propagation step**, where one corrected identifier-quoting or casing error is applied to all pending probes; and **routing exploration to low-confidence cases only**.
  - On Snowflake after an Airbyte load, quoted versus unquoted identifiers and VARIANT columns are exactly the dialect issues the ReFoRCE prompts encode.
  - *EL stage: medium.* Probing source systems (sample documents, API pagination fields) before configuring a connector is the same pattern.

#### Stage 7 — Tie resolution and fallbacks

- **(a) What it does.** Guarantees an answer: random choice among tied clusters (Step 3), then the first candidate when nothing agrees (Step 4). An LLM-judge option exists but is unused in the released scripts.
- **(b) Mechanism.** `run_main.sh:112-135`. With `--random_vote_for_tie`, the code takes the first key after sorting by votes (`agent.py:378-379`, `:394-396`). This is effectively arbitrary, not seeded random. `--final_choose` copies `all_values[0]` (`:369-373`). The unused `model_vote` (`:289-332`) prompts with DB info, the task, each tied SQL, and up to 5,000 characters of its CSV, asking the model to "Exclude unreasonable results ... For results with null or zero values, they tend to be wrong answer" and return a filename.
- **(c) Rationale.** Ablation: w/o random selection costs −0.73 EX (Snow) and −1.28 (Lite), with no change to EX@8.
- **(d) Transferability.** *dbt stage: medium.* A gumbo tie-break should prefer candidates that pass structural checks (no all-NULL columns, plausible cardinality, contract columns present) over arbitrary choice. The `model_vote` heuristic of distrusting null or zero-heavy results is a cheap prior. Pairwise LLM judging (DivSkill-SQL, AutoLink, APEX-SQL) is the better-evidenced selector (section 2.2).

#### Stage 8 — Export

`get_metadata.py` collects `result.csv` and `result.sql` per task (`run_main.sh:138-141`); `eval.py:151-185` computes pass@k over all candidate CSVs. No transfer beyond keeping per-candidate artifacts for offline analysis.

#### ReFoRCE ablations, scores, and cost (paper v5, o3 unless noted, old evaluator)

Table 1 (main results):

| Method | Model | Snow EX | Snow EX@8 | Lite EX | Lite EX@8 |
|---|---|---|---|---|---|
| Spider-Agent | GPT-4o | 10.05 | – | 12.80 | – |
| Spider-Agent | o3 | 24.31 | – | 24.86 | – |
| ReFoRCE | GPT-4o | 20.84 | 30.53 | 21.76 | 32.18 |
| ReFoRCE | o4-mini | 29.80 | 34.19 | 31.99 | 37.48 |
| ReFoRCE | o3 | **35.83** | 39.85 | **36.56** | 42.05 |

Table 3 (ablations; Δ versus full):

| Variant | Snow EX | Snow EX@8 | Lite EX | Lite EX@8 |
|---|---|---|---|---|
| w/o Column Exploration | −2.56 | −2.19 | −2.37 | −4.76 |
| w/o Random Selection | −0.73 | 0.00 | −1.28 | 0.00 |
| w/o Majority Voting | −2.01 | 0.00 | −1.83 | 0.00 |
| w/o DB Info Compression | **−3.65** | −3.65 | **−3.48** | −3.48 |
| Column Exploration Only (CE on all tasks) | −1.46 | **+5.75** | −1.46 | +4.93 |
| w/ Gold Table | +0.37 | **+6.95** | +0.37 | +4.93 |

Table 4 (gold schema, i.e. gold tables plus gold columns, on gold-SQL subsets of 121 Snow and 256 Lite tasks): Snow +8.26 EX and +3.31 EX@8; Lite +3.13 EX and +2.73 EX@8.

Other results:
- Spider 2.0-SQLite (Table 2): ReFoRCE + o3 reaches 38.52 EX (maj.) and 42.22 EX@8. ReFoRCE with Arctic-Text2SQL-R1-7B as generator reaches 28.89 versus 14.81 for the 7B model alone, so the scaffold roughly doubles a small model.
- Cost (Tables 6-7): without CE, 1.69 LLM calls and 1.69 DB calls per example per candidate at about 15.44K tokens per call. With CE as the second step, the weighted average is **3.52·v LLM calls and 3.89·v DB calls**, with a token column of 18.73K·v. At v = 8 that is about 28 LLM calls and about 31 DB calls per task. Spider-Agent is listed at about 11·v LLM calls and 3·v DB calls at about 8K tokens per call. Latency is not reported.
- AutoLink's paper measures ReFoRCE SQL generation on Lite at 81.1K tokens per task versus 38.0K for AutoLink.

Paper versus code discrepancies:
- "LIMIT 20" exploration rows versus a 500-character truncation.
- The 50K-token threshold is implemented as 200,000 characters.
- "Format restriction" was dropped from the name, and its flag is unused.
- `model_vote` and self-consistency exist but are unused in the main script.
- The paper gives no k for the vote; the scripts use 8 while the CLI default is 3 (`run.py:232`).

---

## Part 2 — Leaderboard techniques (snapshot 2026-12-02)

Ranks follow page order. Dates are the row `data-date` values. "Paper/code" means a link on the leaderboard row or a locatable artifact.

### 2.1 Spider 2.0-DBT (68 tasks, DuckDB) — closest analog to ELT-Bench transformation

| Rank | Entry | Score | Date | Paper / code |
|---|---|---|---|---|
| 1 | SignalPilot Agent | **65.6** | 2026-05-29 | Code: github.com/SignalPilot-Labs/SignalPilot; report: AutoFyn, arXiv 2609.05446 |
| 2 | Databao Agent (JetBrains) | 60.29 | 2026-05-11 | Blog: blog.jetbrains.com/databao/2026/02/how-databao-agent-ranked-1-spider-2-0-dbt/ |
| 3 | Shadowfax-DBT-Agent + GPT-5 | 41.18 | 2025-07-26 | none found |
| 4 | Spider-Agent-Extended + GPT-5 (Woods, A. '25) | 39.71 | 2025-08-09 | No paper located by search |
| 5 | USTC-KCIL DBT Agent + GPT-5.4 | 39.71 | 2026-06-17 | none found |
| 6 | DIA (C3 AI) | 37.50 | 2026-05-27 | Vendor site only |
| 7–9 | Symbiote + GPT-5; Spider-Agent-DBT + GPT-5.4; Chicory AI + Sonnet 4.5 | 35.29 each | — | Vendor sites only |
| 10–16 | DAQUV 17.65; Spider-Agent + Claude-3.7 14.70 … Spider-Agent + o3 2.94 | — | — | Spider-Agent baselines (see `20_spider_agent.md`) |

The top two are a step above everything else (65.6 and 60.29 versus at most 41.18), and both credit **workflow and tool engineering**, not model choice.

**SignalPilot Agent — 65.6** (code at `f5eee22`, `benchmark/`):
- **Single main agent on a general coding harness, with dbt-specific skills and governed DB tools.** The Claude Agent SDK runs with `permission_mode: bypassPermissions`, a 20K-token thinking budget, and up to 200 turns with a 1,800 s timeout (`agent/sdk_runner.py:52-59`; `runners/direct.py:577-585`). The user prompt is just `DBT TASK: {instruction}` (`agent/prompts.py:8-20`). A system prompt (`prompts/dbt_local_system.md:1-23`) sets hard rules:
  - "Derive SQL from data, not from descriptions" (`:9-15`).
  - "Trust the YML contract for model names, columns, and materializations" (`:17-18`).
  - "Prefer minimal edits" to complete models (`:20-21`).
  - Always load the `dbt-workflow` skill first (`:23`).
- **Skills encode the hard-won dbt failure taxonomy.** `skills/dbt-workflow/SKILL.md`:
  - *Output-shape inference from YML descriptions* (`:37-65`): entity → one row per entity, "top N" → `ROW_NUMBER() <= N` with a deterministic tiebreaker, rolling/MoM → latest date only. Each model starts with an `-- EXPECTED SHAPE` comment.
  - *Grain derivation priority* (`:98-137`): unique-key structure, then column list, upstream grain, source cardinality, sibling row counts. Explicitly "Do NOT trust YML for grain/row count".
  - *First-run incremental semantics* (`:81-96`): period-over-period columns are `CAST(NULL AS DOUBLE)` on a first build.

  `skills/dbt-write/SKILL.md`:
  - Exact YML aliases and types (`:9-19`).
  - Copy complete *sibling models'* expressions and join types (`:21-46`).
  - Lookup-join rules (`:48-63`).
  - Default LEFT JOIN plus `COALESCE(metric, 0)` (`:65-73`).
  - No filters not explicitly required (`:75-85`).
  - Always `materialized='table'` for new models (`:92-95`).
- **Deterministic verification tools exposed via MCP** (gateway `mcp/tools/model_verify.py`):
  - `check_model_schema`, which checks built columns against YML (`:83-84`).
  - `analyze_grain` (`:154-155`).
  - `validate_model_output` (`:259-260`).
  - `audit_model_sources`, which reports model/source row ratios, NULL fractions, and distinct-value profiles to flag fan-out, over-filter, constant, or all-NULL columns (`:357-368`).
  - `compare_join_types`, which reports INNER/LEFT/RIGHT/FULL row counts and unmatched rows for a candidate join (`:617-648`).
  - `verify_model_values` (`:836-837`).

  Supporting code:
  - A filesystem dbt scanner works when `dbt parse` fails and classifies models as complete, stub, or missing (`dbt/scanner.py:1-15`, `:315-357`).
  - A Kahn topological "work order" over missing and stub models (`dbt/work_order.py:1-18`).
  - Auto-fixers append an `_id` tiebreaker to non-unique `ROW_NUMBER/RANK` orderings (`dbt/nondeterminism_fixer.py:1-20`) and replace `current_date` hazards (`dbt/date_spine_fixer.py:1-11`).
- **Verifier subagent with a "do no harm" policy** (`prompts/dbt_verify_subagent.md`):
  - It rediscovers required models from YML independently of the main agent (`:23-37`).
  - It checks schema and *column types* (`:39-59`), row counts (`:61-79`), fan-out (`:81-84`), cardinality (`:86-91`), and spot-checks values against reference rows (`:93-103`).
  - It fixes only what it is certain of; the explicit list of harmful "fixes" to avoid is at `:11-19`.
  - It rebuilds only touched models and never runs a bare `dbt run` that would reshuffle surrogate keys (`:127-129`).
  - The README (`:49-56`) describes the verifier as part of the pipeline.
- **Evaluation-integrity caveats.**
  - The skill says "The starting database contains pre-computed reference tables with correct output" and instructs snapshotting them before the first `dbt run` (`dbt-workflow/SKILL.md:67-79`). This exploits a Spider2-DBT artifact that ELT-Bench lacks.
  - `derive_gold_dates.py` reverse-engineers each task's build date *from the gold DB* to set `FAKETIME` (`README.md:29-38`).
  - The runner reads `condition_tabs` from the evaluation config (`runners/direct.py:527-533`, `:700-705`). At this SHA, the repair stages that inject those names into prompts (`_post_agent_dbt_run`, `_run_name_fix_stage`, and their async versions at `:217`, `:275`, `:379`, `:436`) have no callers, and `build_agent_prompt` ignores the set.
  - The AutoFyn report says the dbt agent was "constructed and optimized ... autonomously across its rounds" with "the benchmark's per case breakdown" as the round signal (section 4.2, Table 3; Opus 4.5/4.8, unlimited budget). No train/test split is described, which amounts to optimizing the harness against the scored test set.
  - The 65.6 is best read as an upper bound on what dbt-specific harness engineering can reach on this test set.

**Databao Agent — 60.29** (JetBrains blog, 2026-02):
- *Baseline.* An off-the-shelf agent built on "a popular LLM" solved "about a quarter" of tasks. Adding more tools made it *less* consistent, and inconsistency was "the real enemy".
- *Context up front.* Important project files are shown immediately, with "a quick database overview at the beginning, so the agent knew which tables already existed". This "fixed a surprising number of failures, especially on tasks where the correct action was to do nothing at all". Build logs are summarized instead of dumped raw.
- *Tool restriction.* General-purpose tools were removed in favor of a narrow set of commands such as `dbt run` and `dbt build`. Edits are mostly limited to `.sql` files in specific directories. Hard rules include never touching existing tables that are not part of the project and never submitting unless the final validation succeeds.
- *Negative results.* "Re-running the agent several times and choosing the 'best' output, simulating human reviewers, or layering on extra tools often gave us even less reliable results." A layered "prompt onion" was rewritten into one linear, human-readable policy.
- No model, ablation numbers, or cost are disclosed.

The other DBT entries have no locatable technical writeup. "Spider-Agent-Extended + GPT-5" (39.71) suggests that a Spider-Agent scaffold with a frontier model reaches about 40; the gap from 40 to 60–66 is harness and workflow engineering.

### 2.2 Spider 2.0-Snow (547 tasks)

Top of table (no papers): Genloop Sentinel v2 Pro 96.70 (2026-03-01), Native mini 96.53, QUVI-3 + Gemini-3-pro 94.15, TCDataAgent-SQL 93.97, Prism Swarm Deepthink + Sonnet 4.5 90.49. Genloop's blog describes only a governed "context graph" (business logic, metric definitions, join paths) and does not say whether benchmark questions or gold data informed it. The Spider2 README states that "all examples and gold answers" were released for self-evaluation on 2024-12-24 (`README.md:38`), while its submission section says only "partial examples" have released gold answers (`README.md:151`). Either way, released gold answers can be used for self-evaluation, so scores in the 90s from undocumented systems should be read with care.

Top five entries with a paper or code:

| Rank | Entry | Score | Artifact |
|---|---|---|---|
| 5 / 15 | Prism Swarm (Paytm), Sonnet 4.5 | 90.49 / 82.63 | github.com/paytm/prism (README only) |
| 19 | APEX-SQL | 73.13 | arXiv 2602.16720 (KDD 2026) |
| 26 | FlexSQL + gpt-oss-120b | 65.45 | arXiv 2605.02815 (COLM 2026); github.com/StringNLPLAB/FlexSQL |
| 27 | ReFoRCE + o3 | 62.89 | arXiv 2502.00675; Part 1B |
| 30 | AutoLink + DeepSeek-R1 | 54.84 | arXiv 2511.17190 |

**Prism Swarm (90.49).**
- Claimed: a multi-agent "swarm" where specialized agents "debate ... reach consensus" and iterate until they agree. Consensus is explicitly "not voting" (`README.md:25-36`, `:85-91`).
- Claude Sonnet 4.5 at temperature 0.0 with a 200K context (`README.md:77-82`). "The code stays proprietary" (`:73`). There is no paper or ablation.
- It is the only top Snow entry with a public artifact, and that artifact is a description.

**APEX-SQL (73.13; paper reports 51.01 EX on Snow with DeepSeek-R1 generation).**
- *Schema linking as hypothesis verification.* Logical planning samples N=2 plans at temperature 0.8 and merges them at 0.2. Dual-pathway pruning runs a deletion pass and a selection pass over 8–12K-token column batches and fuses them. Per-table *parallel data-profiling* agents run queries to verify each table's hypothesized role. Global synthesis ensures a connected subgraph. About 383 columns (~7K tokens) remain after pruning and 57 after verification.
- *SQL generation.* Deterministic, keyword-retrieved "exploration directives" (>95% recall in a pilot) steer the agent to examine data distributions before writing SQL. Budget is 40 actions and 56K tokens, with forced synthesis at 38 actions or 52K tokens.
- *Selection.* 8 candidates. On Snow: result-based majority vote with model selection as the tie-break. On BIRD: a reward model.
- *Ablations* (Snow subset, N=120, strict recall). Pruning: deletion-only −16.7, selection-only −4.2. Verification: w/o semantic linking −14.2, w/o data profiling −9.2, w/o global synthesis −4.2, w/o all −21.7. Exploration guidance gains +3.75 EX@8 (GPT-4o), +4.27 (GPT-5), +1.25 (DeepSeek-R1), and +0.74 (GPT-4.1).

**FlexSQL (65.45).**
- *Exploration on demand.* Context tools (`GetSchema`, `GetTableCol`, `GetColValues`, `FindRows`) can be called at any point instead of linking once up front.
- *Diverse plans.* K=8 plans via verbalized sampling; K=16 for the Majority@16 result.
- *Hybrid execution.* Each plan is implemented in SQL *or Python*, and Python consensus answers are transpiled to SQL.
- *Two-tier repair.* Code-level regeneration runs up to R=3 rounds; plan-level errors backtrack to planning.
- *Selection.* The largest execution-equivalence class across languages wins.
- *Ablation* (Spider2-SQLite, 120b, Majority@8): full 64.44. w/o Python **52.59 (−11.85)**; w/o diverse planning 55.56 (−8.88, while Pass@8 rises to 83.70); w/o plan backtracking 61.48; w/o all repair 57.04.
- *Packaged as Claude Code skills* (Sonnet 4.6, one answer per question): Snow Pass@1 rises from 57.7 to **66.0 (+8.3)**, with average time going from 216.5 s to 288.5 s. A plain coding agent is already a strong baseline, and skill packaging adds about 8 points.

**AutoLink (54.84 Snow; 52.28 Lite).**
- *Schema linking as an agent loop* with four actions:
  - `@explore_schema`: SQL against metadata and samples.
  - `@retrieve_schema`: semantic search over a column vector store (bge-large-en-v1.5), top m=3, excluding already-retrieved columns.
  - `@verify_schema`: run a full candidate SQL to test sufficiency; errors such as missing columns drive more retrieval.
  - `@add_schema`.
- At most 10 turns (mean 5.79). The full schema is never placed in the prompt.
- *SQL stage.* 5 candidates at temperature 1.0, syntactic correction up to 5 turns, execution-based majority vote, and LLM pairwise comparison for ties.
- *Results.* Lite strict recall 91.2 versus 64.0 for the next best (Snowflake 85.7). Ablation at n=100: w/o retrieve −6.7, w/o explore −2.4, w/o verify −1.6.
- *Tokens.* Linking costs 21.2K per task on Lite, versus 66.7K (LinkAlign) and 171.9K (SQL-to-Schema). SQL generation costs 38.0K versus ReFoRCE's 81.1K.

### 2.3 Spider 2.0-Lite (547 tasks; BigQuery, Snowflake, SQLite)

Top of table: Tianqiong Data Agent + GLM 5.2 76.23 and DecisionX 74.95 (no papers).

Top five entries with a paper or code:

| Rank | Entry | Score | Artifact |
|---|---|---|---|
| 3 | ktx (Kaelio) | 73.67 | github.com/Kaelio/ktx (Apache-2.0) |
| 4 | DivSkill-SQL (Snowflake AI Research × UCSD) | 73.13 | arXiv 2605.21792 |
| 5 | SOMA-SQL (Oracle OCI AI Science) | 72.02 | arXiv 2606.11424 |
| 13 | ReFoRCE + o3 | 55.21 | Part 1B |
| 16 | AutoLink + DeepSeek-R1 | 52.28 | section 2.2 |

Others with papers: AgenticData + Qwen3 44.5 (arXiv 2508.05002), RSL-SQL + o3 33.09 (arXiv 2411.00073), LinkAlign + DeepSeek-R1 33.09 (arXiv 2503.18596). A plain "Claude Code Agent + Sonnet" (Nodal Data) scores 61.2 (rank 11), above ReFoRCE.

**ktx (73.67).**
- A "self-improving context layer" built *offline* and served to a coding agent (Claude Code, Codex) over MCP or a CLI (`README.md` "Why ktx").
- The offline build samples tables, captures metadata and usage patterns, *detects joinable columns* (the repo carries a relationship-detection benchmark under `packages/cli/src/context/scan/relationship-benchmarks.ts`), and builds a semantic layer whose join graph "automatically resolves chasm and fan traps".
- It writes reviewable YAML (semantic sources) and Markdown wiki pages to git (`docs-site/content/docs/concepts/the-context-layer.mdx`). At query time the agent runs full-text plus semantic search over the wiki and semantic entities and fetches metrics declaratively.
- No Spider-specific writeup, ablation, or model disclosure was found.

**DivSkill-SQL (73.13).**
- *Skills as optimizable text.* Natural-language skill files (system prompts) set the decomposition, schema-exploration, drafting, and repair strategy. The tools stay fixed.
- *Residual skill optimization.* Skills are built sequentially. Each new skill is optimized with **GEPA** on the *residual* set of training examples that every earlier skill fails, and a refinement is accepted only if it improves residual success.
- Optimization used about 200 proprietary Snowflake-dialect examples, not Spider test tasks, and the skills transfer to BigQuery and SQLite without retraining.
- *Selection.* Candidates are deduplicated by execution result; an **LLM pairwise selector** (temperature 0.2) judges each pair twice with swapped order, and the most wins prevail (as in CHASE-SQL).
- *Models and budget.* Opus 4.6 (default) or GPT-5.4. Agent runs are capped at 12 turns and 20 SQL executions.
- *Results.* Selected accuracy with Opus 4.6: Snowflake 64.25 versus 53.14 for CHASE-SQL (**+11.11**), BigQuery 64.88 versus 56.59 (+8.29), SQLite 64.44 versus 63.70. With GPT-5.4: 61.84 / 63.41 / 71.85. Baselines need "3 to 8 additional passes" to match its pass@8.

**SOMA-SQL (72.02).**
- *Multi-SQL workflow.* Planner → dialect-aware generator → critic (schema validation, AST parse, plan diagnostics, execution checks), run K=10 times with up to 5 critique rounds.
- *Ambiguity probing.* Ambiguity dimensions come from structural differences between candidates plus an LLM pass over a taxonomy (AmbiSchema, AmbiValue, AmbiIntent). 8–9 probe SQLs run against the DB to produce a grounding report. An LLM judge picks a seed SQL, a resolver infers the intent from the report, and the seed is repaired. Probing runs on codex-cli.
- *Synthetic query log.* Logged SQL anchors fully specified and underspecified question variants, which become retrievable MCQ-style ambiguity records.
- *Selection ablation* (Spider 2.0-Lite, Gemma-4-31B): majority vote 41.1, LLM-as-judge 46.1, judge seed plus probing **61.0**.
- *Hard tasks.* Probing lifts "sparsely correct" tasks from 61.1 to 81.5 and "never correct" (0/10) tasks from 0.0 to 30.6.
- *Synthetic log.* Lite 69.3 → 72.0 (GPT-5.3-Codex) and 53.7 → 61.0 (Gemma).

### 2.4 Techniques that recur across top systems

1. **Look at the data before committing** (ReFoRCE CE, APEX-SQL profiling, FlexSQL value tools, AutoLink explore, SOMA probing, SignalPilot "derive SQL from data", Databao DB overview). This appears in every system with a writeup.
2. **Iterative, tool-driven schema discovery instead of one-shot linking** (AutoLink, APEX-SQL, FlexSQL). Gains are measured in recall and tokens more than in final accuracy for strong models (ReFoRCE gen_sl, ReFoRCE gold-table +0.37).
3. **Execution-feedback repair loops with capped iterations**: 3–5 rounds (ReFoRCE 5, FlexSQL R=3, AutoLink 5, SOMA 5), with plan-level backtracking as a second tier (FlexSQL).
4. **Multiple candidates plus a selector.** Majority voting over execution results is the floor (ReFoRCE, APEX, FlexSQL, AutoLink). Pairwise LLM judging (DivSkill) and probe-grounded repair (SOMA) beat plain voting where measured. The DBT track (Databao) reports that run-level voting hurt.
5. **Confidence routing.** Expensive stages run only on low-agreement cases (ReFoRCE CE on ties; SOMA probing on disagreement dimensions).
6. **Offline context or knowledge layers**: ktx context layer, Genloop context graph, SignalPilot knowledge base (`dbt-workflow/SKILL.md:9-35`), SOMA synthetic logs, RelationalAI knowledge graph (entry title only).
7. **Skills and policy text as the main optimizable artifact**: DivSkill GEPA, FlexSQL as Claude Code skills (+8.3), SignalPilot skills, Databao's single linear policy, AutoFyn rounds.
8. **Restricting the action space and enforcing contracts** (Databao narrow tools and edit scope; SignalPilot YML contract, minimal edits, no bare `dbt run`; ReFoRCE one-SQL enforcement).
9. **Deterministic verifiers for shape and cardinality** (SignalPilot `check_model_schema`, `audit_model_sources`, `compare_join_types`; ReFoRCE empty-column and nested-value checks).
10. **Strong general coding agents as the base harness** (SignalPilot on the Claude Agent SDK; FlexSQL's Claude Code baseline 57.7 on Snow; Nodal's Claude Code agent 61.2 on Lite; SOMA probing via codex-cli).

---

## Part 3 — Synthesis table

Applicability rates transfer to ELT-Bench's two stages: EL (Airbyte or connector loading into Snowflake, graded by exact row counts) and T (dbt models, graded by name-matched column vectors under a fixed sort).

| Technique | Where used | Evidence of gain | Applicability to ELT-Bench |
|---|---|---|---|
| Pattern-based table-family collapsing plus compact name map | ReFoRCE stage 1 (`reconstruct_data.py:12-40`, `:264-269`, `:316-320`) | Removing DB-info compression costs −3.65 EX on Snow and −3.48 on Lite, the largest ReFoRCE ablation | **Med.** ELT-Bench schemas are smaller, but the always-visible name map plus on-demand detail is the right context shape; family collapsing helps with sharded or raw-companion streams. |
| Description/sample trimming under a size threshold | ReFoRCE (`utils.py:238-260`; 200,000-char threshold) | Part of the −3.65 above; not separated | **Med.** A cheap guard for wide loaded tables (JSON or VARIANT payloads) in catalog snapshots. |
| Per-table LLM Y/N schema linking | ReFoRCE stage 2 (`schema_linking.py:162-234`) | Long-context recall 85–86%; whole-set recall 98.4% | **Low.** One call per table is costly; ELT-Bench model specs already name their sources. |
| Generate-SQL-then-parse linking (sqlglot) | ReFoRCE gen_sl (`naive_parser.py`); AutoLink `@verify_schema` | P(recall=1) 95.98% (GPT-4o) to 99.27% (3-model union); "limited improvement in accuracy" | **Med.** Best used as an audit: parse draft model SQL and assert every referenced source or column exists in the loaded schema before `dbt run`. |
| Agentic iterative schema exploration with retrieval | AutoLink; APEX-SQL; FlexSQL | AutoLink recall 91.2 vs 64.0; w/o retrieve −6.7 recall; tokens 21.2K vs 66.7–171.9K | **Med.** Useful for wide warehouses after loading; less critical at ELT-Bench scale, but a column vector index over loaded tables is cheap. |
| Column-value exploration before final SQL (≤10 probes, results as few-shot) | ReFoRCE stage 6 (`prompt.py:83-104`, `agent.py:41-167`); APEX-SQL; FlexSQL tools | w/o CE −2.56 EX (Snow), −4.76 EX@8 (Lite); APEX guidance +0.74 to +4.27 EX@8 | **High.** Distinct values, date formats, VARIANT/JSON structure, and join-key overlap of loaded tables decide most dbt model bugs. |
| Fix propagation across queued probes | ReFoRCE (`agent.py:82-95`) | Not ablated | **High.** One quoting or casing fix (common after Airbyte loads into Snowflake) should update all pending queries and models. |
| Execution-feedback self-refinement, capped at 3–5 rounds | ReFoRCE (`agent.py:169-265`); FlexSQL R=3; AutoLink 5; SOMA 5 | ReFoRCE: 90/547 tasks need ~3 rounds and 50 hit the 5-round cap; FlexSQL w/o all repair −7.40 Majority@8 | **High.** Maps directly to `dbt run --select` and Airbyte sync loops. |
| Empty or degenerate result treated as an error | ReFoRCE (`sql.py:74-75`; `agent.py:198-204`, `:236-241`); SignalPilot `audit_model_sources` | Not separately ablated; ReFoRCE filters such candidates from votes (`utils.py:308-319`) | **High.** 0-row models, all-NULL or constant columns, and fan-out are the typical silent dbt failures; ELT-Bench row-length equality makes them fatal. |
| Plan-level backtracking (second repair tier) | FlexSQL | w/o plan backtracking −2.96 Majority@8 (SQLite, 120b) | **Med.** Helpful when a model's grain or join plan is wrong rather than its syntax. |
| SQL-or-Python hybrid execution | FlexSQL | w/o Python −11.85 Majority@8 (120b), −11.85 (20b) | **Low-med.** ELT-Bench grades dbt tables, so Python is useful for exploration, profiling, and verification, not as the deliverable (dbt Python models are possible on Snowflake but riskier). |
| Diverse plan sampling | FlexSQL (verbalized sampling); APEX (N=2 plans); ReFoRCE (temp 1.0) | FlexSQL w/o diverse planning −8.88 Majority@8 | **Med.** Worth it for ambiguous models; costly when each candidate must be materialized. |
| Result-based majority vote over candidates | ReFoRCE (`agent.py:334-396`); APEX; FlexSQL; AutoLink | ReFoRCE w/o vote −2.01 (Snow), −1.83 (Lite); SOMA shows vote 41.1 < judge 46.1 < probing 61.0 | **Med.** Feasible per model via scratch schemas and table fingerprints; Databao found run-level re-runs hurt on dbt, so vote at the model level, not over whole trajectories. |
| Vote as confidence router (spend more only on disagreement) | ReFoRCE (CE only on ties); SOMA (probe disagreement dimensions) | CE on all tasks: −1.46 EX but +5.75 EX@8, so routing keeps consensus while recovering hard cases | **High.** A compute-budget policy: escalate exploration and probing only for models whose candidates disagree or fail structural checks. |
| Pairwise LLM selection (order-swapped) | DivSkill-SQL; AutoLink (ties); APEX (ties) | DivSkill +11.11 (Snowflake) and +8.29 (BigQuery) over CHASE-SQL; SOMA judge +5.0 over vote | **Med.** A reasonable tie-break between candidate model tables when deterministic checks cannot separate them. |
| Disagreement-driven probing and repair of a seed | SOMA-SQL | Lite: probing 61.0 vs judge 46.1 vs vote 41.1; never-correct tasks 0.0 → 30.6 | **High.** Ambiguity in data-model specs (grain, which status counts, dedup) is resolved by probing the data where candidate SQLs differ. |
| Answer-format restriction (expected CSV header) | ReFoRCE v1 (`agent.py:123-127`; disabled in released scripts) | v1 only; no ablation; dropped later | **High (as contract enforcement).** ELT-Bench matches columns by exact name, so inject the spec's column list and verify built columns mechanically. |
| YML/spec contract and output-shape inference | SignalPilot (`dbt_local_system.md:17-18`; `dbt-workflow/SKILL.md:37-65`) | Part of the 65.6 package; no ablation | **High.** Exact names, materializations, and expected-shape comments map onto ELT-Bench's name-matched, row-positional grading. |
| Sibling-model pattern copying | SignalPilot (`dbt-write/SKILL.md:21-46`) | No ablation | **Med.** ELT-Bench projects start emptier than Spider2-DBT, but models within a pipeline share sources and conventions; reuse the first verified model's join and filter idioms. |
| Deterministic join and cardinality audit tools | SignalPilot (`model_verify.py:357-368`, `:617-648`) | No ablation | **High.** `compare_join_types` and fan-out/over-filter audits target exactly the row-count errors that fail ELT-Bench. |
| Independent verifier subagent with "do no harm" rules | SignalPilot (`dbt_verify_subagent.md`) | No ablation; integral to 65.6 | **High.** A separate verification pass (schema, types, row counts, value spot-checks) with a minimal-change policy fits both stages; it must rely on source-derived expectations, since ELT-Bench offers no reference tables. |
| Snapshot of pre-existing reference tables | SignalPilot (`dbt-workflow/SKILL.md:67-79`) | Not ablated; exploits a Spider2-DBT artifact | **Low.** ELT-Bench starts without target tables; the transferable part is snapshotting source row counts before transformations. |
| Upfront project and DB overview, summarized build logs | Databao | Qualitative: fixed many failures, including "do nothing" tasks | **High.** A one-shot inventory of sources, loaded tables, and counts plus dbt log summarization is cheap and directly helps long-horizon pipelines. |
| Narrow tool set, edit-scope limits, linear policy | Databao; SignalPilot (no bare `dbt run`) | Qualitative: removing general tools "dramatically reduced chaotic behavior"; prompt onion hurt | **High.** ELT-Bench's ~90-step horizon rewards constrained, auditable actions (dbt commands, Airbyte API calls) over free-form shell. |
| Determinism fixers (window-function tiebreakers, `current_date`) | SignalPilot (`nondeterminism_fixer.py`, `date_spine_fixer.py`) | No ablation | **Med.** Positional row comparison after `ORDER BY` makes non-unique orderings and run-date dependence real failure sources. |
| Offline context layer / knowledge base | ktx; Genloop; SignalPilot KB; SOMA synthetic log | SOMA log +2.7 (Codex) and +7.3 (Gemma) on Lite; others unablated | **Med.** Per-pipeline context (source docs, join keys, enum meanings) built once before modeling; cross-task memory is limited by ELT-Bench's diverse sources. |
| Skill text optimized against failure residuals | DivSkill-SQL (GEPA); AutoFyn rounds for SignalPilot; FlexSQL skills in Claude Code | DivSkill +8.3 to +11.1; FlexSQL skills +8.3 Pass@1 on Snow; AutoFyn led to the 65.6 DBT result | **High, with a held-out split.** Optimize gumbo's skills on a development subset and score on the rest; AutoFyn shows how easily this turns into test-set fitting. |
| Oracle-table upper-bound runs | Spider2 `gold-tables`; ReFoRCE ablation | Gold tables +0.37 EX but +6.95 EX@8; gold schema +8.26 EX (Snow subset) | **High (methodology).** Separates discovery errors from reasoning errors in gumbo's evaluation harness. |

### Highest-leverage takeaways for gumbo (ordered by expected ELT-Bench gain per unit cost)

1. **Contract-first generation plus mechanical shape checks.** ELT-Bench grades exact column names and row-positional values. Enforce the spec's column list, then verify column set, types, row counts, duplicate keys, and NULL/constant columns after every build (SignalPilot verifier; ReFoRCE format-restriction idea in contract form).
2. **Data probing before writing each model, and again on disagreement.** Up to about 10 cheap probes, with fixes propagated across probes (ReFoRCE CE: −2.6 to −4.8 when removed; SOMA probing: +15 over a judge).
3. **Capped execution-feedback repair that treats empty or degenerate output as an error** (ReFoRCE; FlexSQL two-tier repair).
4. **A constrained, linear workflow with a narrow toolset and an independent verifier** (Databao, SignalPilot: the two DBT systems at 60–66 versus about 40 for scaffold-plus-model entries).
5. **Spend extra compute only where confidence is low** (ReFoRCE routing; SOMA). Vote or judge per model, not per whole run, because Databao found that whole-run voting hurt on dbt.

### Tentative CS329Z concept hooks (for the synthesis pass)

Compression, name maps, and log summarization map to S2/S6 context engineering and management. Schema linking and retrieval map to S3 RAG and agentic RAG. Narrow MCP tools and tool restriction map to S4 tool use. Linear policy, verifier subagent, and repair loops map to S6 design patterns (ReAct, Reflexion) and S8 multi-agent (orchestrator plus verifier). Context layers, knowledge bases, and synthetic logs map to S7 semantic and procedural memory and skill libraries. DivSkill GEPA, AutoFyn, and FlexSQL skills map to S9 context optimization. Majority vote, EX@8, and pairwise judging map to S2 test-time scaling and S15 LLM-as-judge and pass@k. Oracle tables, evaluator fixes, and test-set optimization map to S13/S15 evaluation integrity.
