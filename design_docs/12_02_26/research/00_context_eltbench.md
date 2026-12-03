# 00 Context: gumbo status in this repo, and ELT-Bench

Research notes for the gumbo design. Gumbo is a data-engineering agent meant to beat Spider-Agent and an OpenAI Codex CLI baseline on ELT-Bench. This file is meant to be read without any other file.

## Pins and sources

| Source | Pin | Notes |
|---|---|---|
| Local repo `agentic-catalog-interface` | `main` @ `0cdc097765af66134d7bee1872c7a9eae6358034` | Several files cited below are untracked at this HEAD: `papers/`, `design_docs/12_01_26/`, `design_docs/12_02_26/`, `writeups/midway_report/demo/*`. |
| ELT-Bench, default branch `elt_bench++` | `dd8139a30c34fa0fb654bfa1474d0a21f2e1d7d2` | Commit dated 2026-12-01 ("Update supplementary material for ELT-Bench++"). Repo: https://github.com/uiuc-kang-lab/ELT-Bench. Shallow sparse clone at `scratchpad/eltbench_repo/elt`; only one task schema directory (`address`) was checked out. Cited as `[++]`. |
| ELT-Bench, branch `eltbench` (the original VLDB artifact) | `f11d73620800a3baccde5a62731e648526b2998b` | Commit dated 2025-12-05 ("Add OpenHands"). Shallow clone at `scratchpad/eltbench_repo/elt_orig`. Cited as `[orig]`. |
| Other remote branches | `eltbench_old`, `fixes`, `inspect`, `update` | Not inspected. |
| ELT-Bench paper, VLDB version | PVLDB 19(2):84-98, 2025, doi 10.14778/3773749.3773750, https://www.vldb.org/pvldb/vol19/p84-jin.pdf | Cited as `[VLDB]`. |
| ELT-Bench paper, arXiv | https://arxiv.org/abs/2504.04808 (v1 2025-04-07, v2 2025-04-14) | Cited as `[arXiv]`. Has fewer agents than the VLDB version. |
| ELT-Bench-Verified | https://arxiv.org/abs/2603.29399 (v1 2026-03-31, v2 2026-04-02); artifact https://github.com/uiuc-kang-lab/ELT-Bench/pull/18 | Cited as `[Verified]`. Authors: Zanoli, Giovannini, Jin, Klimovic, Perlitz (IBM Research, ETH Zurich, UIUC). |
| ELT-Bench++ supplementary | `[++] materials/supplementary.pdf`, pp. 16-23 | Cited as `[++supp]`. The ELT-Bench++ main paper was not found publicly (see Gaps). |
| HF dataset | https://huggingface.co/datasets/tttjjj/elt_bench | Ground-truth CSVs per warehouse and audit versions; no leaderboard. |

No ELT-Bench code was installed or executed. Every statement about code behavior below comes from reading the source.

---

## 1. Gumbo status in this repo

**Gumbo is not mentioned anywhere in the repo.** These searches all returned zero hits:

- `grep -rni gumbo` over the working tree, excluding `.venv`, `.lm_cache`, `.git` and `.runs`;
- `git log --all -i --grep=gumbo`;
- `git grep -i gumbo` over 200 revisions (the repo has 126 commits in total).

There is no gumbo code, plan, design document or commit message. All gumbo planning has to be built from the material below.

### Planning that bears on gumbo (all untracked at HEAD)

**`design_docs/12_01_26/comparisons.md:1-16`** is the only forward plan that names ELT-Bench.

- Line 1: "use elt-bench, ade-bench, and spider as benchmarks".
- Line 3 is an unchecked checklist item. It plans to evaluate Claude Code with Opus 5.5 (max), Codex with Sol (max), mini-swe-agent with Qwen4-max (xhigh), and Spider-Agent.
- Line 5: the model and agent pairs were chosen from the Terminal-Bench leaderboards (https://www.tbench.ai/). The choice mixed popular agents with open-source ones whose architecture can be inspected.
- Line 7: Gemini4 neon/carbon is a fallback if OpenRouter credits run out.
- Lines 9-15 are recap notes:
  - ELT-Bench evaluated only Spider-Agent and SWE-agent. This is true of arXiv but outdated: the VLDB version adds Augment and OpenHands.
  - Spider-Agent with a thinking model did best.
  - Spider2's best result was o1-preview in Spider-Agent.

**`papers/elt_bench_vldb2025.notes.md:1-15`** is an unfilled template.

- Its only content says the paper evaluated "Spider 2.0" and "SWE-Agent" and that "Each agent was run with 6 LLMs".
- That matches arXiv v1/v2, not the VLDB version with 4 agents.

**`papers/spider_2_iclr2025.notes.md`** and **`papers/swe_agent_neurips2024.notes.md`** are four-line stubs.

- Line 4 of the SWE-agent stub says ELT-Bench "runs the spider agent". This looks like a copy-paste slip, since ELT-Bench runs both agents.

**`papers/ade_bench_coalesce2025.video_notes.md:1-33`** holds notes on the ADE-bench talk at Coalesce 2025.

- It lists competitors (ThoughtSpot, Julius, Hex).
- Lines 22-33 pose open questions:
  - how ELT and ADE agents are built, and which design choices help;
  - strong vs. weak models;
  - whether the Spider-Agent and SWE-agent results can be reproduced;
  - what performance range to expect;
  - "the key 1-2 design characteristics" of a winning agent.

**`design_docs/proposal_feedback/attachments/feedback.md`** is the course grader's feedback. It asks for:

- more motivation;
- a pruned sweep that keeps the fair with-tools vs. without-tools comparison;
- "1-2 really AMAZING things".

**`design_docs/proposal_feedback/agent_ideas__codex.md`, `agent_ideas__claude.md` and `agent_ideas_2__codex.md`** contain:

- claim A: a cheap model with better tools is at least as good as a generic frontier agent;
- claim B: the agent avoids lures and traps;
- fairness rules: the same raw access, budget and prompt-tuning effort, and a held-out split;
- tiered sweep pruning;
- the pivot to the catalog steward (Section 2).

**The proposal PDF**, "Is the Gap an Interface Gap? Agent Tool Interfaces for Data Catalogs":

- hypothesizes that tools matter more than harness or model;
- plans an MCP/CLI catalog interface over Unity Catalog REST, DuckDB, the dbt manifest and sqlglot, with evidence IDs;
- plans 180 questions;
- plans to compare mini-SWE-agent, OpenCode, DeepSeek Harness, Codex CLI and Claude Code through an ACP driver;
- cites Databricks Genie Code (a coding agent with MCP solved 32%) and the Terminal-Bench finding that the model matters more than the harness.

**`design_docs/harness/`** and **`design_docs/data/`** are empty directories.

So the repo has a benchmark choice (ELT-Bench, ADE-bench, Spider2) and a list of planned competitor pairs. It has no gumbo architecture, no ELT-Bench harness code, and no ELT-Bench runs.

---

## 2. Existing prototype and transferable parts

### What exists

The repo's working system is the **catalog steward**, at `README.md:1-100`.

- It is an agent that reviews dbt/DuckDB catalog metadata and catalog changes on ten fixture episodes.
- It runs `openai/gpt-6-luna` (low effort) through OpenRouter with a $10 budget.

Its modules:

- **Evidence bundle**, `src/catalog_steward/evidence.py` (617 lines).
  - `EvidenceStore` redacts paths and gives every item a content-hashed ID (`_evidence_id`).
  - `evidence_tools()` (lines 514-590) exposes nine read-only tools: `get_catalog_metadata`, `get_dbt_schema`, `get_model_sql`, `get_sql_facts`, `get_manifest_node`, `get_lineage`, `profile_model`, `get_change_diff`, `read_project_file`.
  - DuckDB runs with `enable_external_access: False`.
- **Driver**, `src/catalog_steward/steward.py` (416 lines).
  - `StewardRun.collect_evidence()` (lines 85-102) builds the bundle up front: catalog metadata, dbt schema, model SQL, SQL facts, manifest node, one-hop lineage, model profile, change diff.
  - `run(max_turns=12)` is at lines 110-147.
- **Plan validator**, `steward.py:181-212` (`_validate_plan`). It is deterministic and checks:
  - the JSON schema;
  - that the asset is in scope;
  - that the action class is allowed for the issue type;
  - that every cited evidence ID resolves;
  - that the required evidence kinds are present.
  - The agent gets one bounded repair attempt after a failure.
- **Executor and ledger.**
  - `_execute_finding` deduplicates findings with a sha256 `_finding_key`.
  - `_apply_catalog_patch` (`steward.py:255-302`) writes `catalog/overrides.json`. It then checks that the field equals the declared value and that `dbt parse` succeeds, and rolls back on failure.
  - `ALLOWED_PATCH_FIELDS` is limited to description, owner, lifecycle, grain and canonical.
- **Protocol.**
  - `src/catalog_steward/agent.py` (205 lines) defines `AgentConfig(max_turns=12, max_consecutive_errors=3, final_repair_turns=1)`.
  - `src/catalog_steward/protocol.py` (`parse_response`) parses exact text-JSON `{"type":"tool"|"final"}` messages and returns errors the model can read.
- **LM layer**, `src/catalog_steward/llm.py`.
  - It has a content-addressed cache and a cost ledger.
  - The budget is checked before each cache miss, so it is a soft limit, not a hard cap.
- **Codex CLI baseline**, `src/catalog_steward/codex_baseline.py` (1127 lines).
  - It prepares the workspace, checks that label material does not leak, sets isolation flags, verifies findings after the run, and maps output to the steward plan format (`to_steward_plan`).
  - It ran Codex CLI 0.167.0 with `--sandbox workspace-write` under two conditions: codex-matched (gpt-6-luna, low) and codex-frontier (gpt-6.1-sol, medium).

### Midpoint results

From `writeups/midway_report/report.md` Table 1, `README.md:100` and `experiments/results/codex_baseline_v1/analysis.md`:

| Condition | Episode success | Precision | Recall | TP/FP/FN |
|---|---|---|---|---|
| Steward | 5/10 | 0.60 | 0.90 | 9/6/1 |
| codex-matched | 6/10 | 0.58 | 0.70 | 7/5/3 |
| codex-frontier | 7/10 | 0.73 | 0.80 | 8/3/2 |

- The steward was capped at 12 turns. Codex had no turn cap inside a 30-minute timeout.
- The steward had the highest recall. Only the steward caught a uniqueness claim and a legacy copy.
- Codex patched the catalog in 3 (matched) and 4 (frontier) of the 6 change-review episodes, which are review-only. The scorer still passed those runs.
- With the same model, the steward and Codex made the same wrong-grain error.
- No condition ran `dbt test`.
- `report.md:101`: frontier Codex read selectively and reported about half as many extra findings.
- `design_docs/review_midway_report/agent_reivew__codex.md` recomputed the numbers independently. It found TP/FP/FN of 4/0/6, 5/4/5 and 9/6/1 for the static, generic and steward conditions, and a pilot cost of $0.01724133. It also notes that the weak verifier is not a semantic test.

### Transfer assessment for ELT-Bench

The prototype solves a different problem: catalog review on DuckDB, with no ingestion and no warehouse. Its architecture still maps onto ELT-Bench's failure modes (Section 7).

| Prototype part | Transfers? | ELT-Bench form |
|---|---|---|
| Evidence store with content-hashed IDs and a profiler | Yes, adapted | Per-source and per-column evidence. This covers source profiles, null and sentinel markers (`'NA'`, `'None'`, empty string), trailing spaces, leading-zero identifiers, timestamp formats, and the column requirements parsed from `data_model.yaml`. The grader and its audits show these exact details decide many models (Section 7.4). |
| Deterministic plan validator with one bounded repair | Yes, as pre-submit checks | Before finishing, run schema checks: the model name matches the YAML, the model sits in the expected schema, every required column exists, the grain and row count make sense, text formats follow the description, and integer columns are not rounded. These directly target the grader's hard failures (Section 4). |
| Ledger plus idempotency keys | Yes, strongly | Airbyte connections use `full_refresh_append`, and Stage 1 now hashes table content (Section 4.1). A second sync duplicates rows and fails Stage 1. An action ledger that refuses to re-trigger a sync once one has succeeded maps directly onto this. |
| Verifier (written value equals declared value, plus `dbt parse`) | Must be strengthened | ELT-Bench needs `dbt run`/`dbt build`, reconciliation queries (row counts against sources, key uniqueness, NULL counts), and self-checks against the spec. A parse-only verifier would miss the dominant failure class, which is SQL that runs but is semantically wrong (Section 7.3). |
| LM cache and cost ledger | Yes | ELT-Bench runs cost $1-6 per task in the 2025 paper and about $3 per task in the Verified runs. A hard budget cap is needed; the current check is soft. |
| Codex CLI isolation harness (label scrubbing, sandbox flags, post-hoc verification) | Yes, as baseline methodology | ELT-Bench++'s own "Codex Agent" is not the Codex CLI (Section 6.4). A fair Codex CLI baseline needs its own adapter, and this harness is the template for one. |
| Midpoint lesson: selective reading beat exhaustive bundles | Yes | ELT tasks have more than 10 source tables in 24 of 100 tasks. Pushing the whole bundle up front would hit context limits, so evidence should be fetched on demand. |
| Midpoint lesson: audit the grader and labels | Yes | ELT-Bench-Verified found that 33% of unmatched columns were benchmark errors (Section 8.2). |
| 12-turn cap | No | Successful ELT runs take 50-100 steps (Section 5; 83.6 steps per successful Spider-Agent/Claude-3.7 case, `[VLDB]` Section 6). All baselines use 100 turns plus context management. |
| Text-JSON protocol | Probably not | Every current ELT-Bench++ baseline uses native tool calling. Parse failures were the top cause of Spider-Agent early termination (Section 7.1). |
| Catalog hygiene contract and episodes | No | These are domain-specific. |

---

## 3. ELT-Bench task anatomy

### Corpus

From `[VLDB]` Section 3 and Table 2:

- **100 tasks** (databases): 78 come from BIRD and 22 from Fivetran dbt packages.
- The original version has **203 target data models** (123 + 80). ELT-Bench++ has **202**, because `microsoft_ads__url_report` was removed in audit stage 4 (`[++] REPRODUCE.md:390-456`; HF dataset versions `original`, `after_stage1` through `after_stage5`).
- `[++] evaluation/sort_key.json` has 100 databases and 203 entries. `[++] evaluation/table.json` has 100 databases and 835 source tables. `[++] evaluation/sql/` has 202 SQL files.

Complexity, from `[VLDB]` Table 2:

- 60 tasks use all 5 source categories.
- 24 tasks have more than 10 source tables.
- 30 tasks need more than 200 lines of Terraform.
- 50, 22 and 28 tasks have 1, 2 and 3 or more target models.
- 73 tasks have more than 200 SQL tokens per model.

### Environment

From `[VLDB]` Section 3, `[++] README.md` and `[++] agents/README.md`:

- **Sources** run in Docker on network `elt-docker_elt_network`:
  - PostgreSQL;
  - MongoDB;
  - a custom REST API;
  - S3, emulated with LocalStack;
  - flat files, given as Google Drive CSV links.
- **Ingestion** uses Airbyte OSS 1.5.1 (run through `abctl`), configured through the Airbyte Terraform provider `airbytehq/airbyte` 0.6.5. `[++] setup/main.tf` contains only the provider block. The agent writes the sources, destination and connections in Terraform, runs `terraform apply`, then triggers sync jobs through the Airbyte API.
- **Warehouse**: Snowflake in the original. ELT-Bench++ adds Databricks and Redshift (`[++supp]` Appendix B):
  - Snowflake X-Small;
  - Databricks 2X-Small with 1-5 clusters;
  - Redshift Serverless at 8 RPU.
  - All three share the same `elt-bench/schemas`.
- **Transformation** uses dbt: the agent runs `dbt init`, writes models, and runs `dbt run`. ELT-Bench++ provides an offline Terraform provider mirror and `dbt_utils` 1.3.0 for runs with restricted networking (`[++] agents/README.md`).

### Per-task inputs (example: `address`)

`[++] setup/write_config.py:101-180` builds each workspace. It copies:

- the task directory;
- `schemas/`;
- `documentation/`;
- `check_job_status.py`;
- `elt/main.tf`.

It also injects credentials.

**`elt-bench/<warehouse>/<task>/config.yaml`** (`[++] elt-bench/snowflake/address/config.yaml:1-59`) holds:

- Airbyte source and destination definition IDs and `server_url`;
- per-source blocks: `aws_s3` (LocalStack), `custom_api` tables, `flat_files` (Drive CSV links), `mongodb` and `postgres`, each with host, credentials and table list;
- the destination block (Snowflake database, role, schema, warehouse);
- `sync_mode: full_refresh_append` on every source.

**`data_model.yaml`** (e.g., `[++] elt-bench/snowflake/address/data_model.yaml`) holds:

- the target model names (`states`);
- a natural-language description per column. These carry the real spec: tie-break rules, "replace NULL values with 0", 1/0 flag encodings, output formats.

**`schemas/<task>/*.csv`** has two columns, `column_name,column_description`, one file per source table.

**`documentation/`** holds trimmed vendor documentation:

- `airbyte_Provider`, `connection`, `databricks_authentication`;
- `destination_{databricks,redshift,snowflake}`;
- `source_{custom_api,file,mongodb_v2,postgres,s3}`;
- `trigger_job`.

`[VLDB]` Section 7.2 shows this documentation is essential. Without it, Stage 1 success falls from 21% to 1% for Claude-3.5 and from 15% to 0% for GPT-4o.

### Workspace namespace in ELT-Bench++

- `set_task_namespace` (`[++] agents/codex_agent/run.py:270-285`) rewrites the destination config. Each task gets its own schema (named after the task) inside one shared experiment database.
- The Snowflake templates originally used one database per task with a fixed `AIRBYTE_SCHEMA`. That is still how `[orig]` works: models had to land in `<db>.AIRBYTE_SCHEMA` (`[orig] evaluation/eva_stage2.py:57-88` and the eval SQL, e.g. `SELECT * FROM superstore.airbyte_schema.products ORDER BY product_id;`).
- In `[++]`, eval SQL is written as `<task>.<table>` (e.g. `[++] evaluation/sql/address/states.sql`: `select * from address.states order by abbreviation`). The connector rewrites it to `database.schema.table` (`[++] evaluation/db_connectors.py:85-152`).

### Instructions given to agents

All runners share the same instruction skeleton, `TASK_INSTRUCTION` at `[++] agents/codex_agent/run.py:163-189`.

**Stage 1 hints:**

1. Configure the provider.
2. Read the docs.
3. Define connections with streams.
4. Run `terraform apply`.
5. Take connection IDs from the tfstate.
6. Trigger jobs through the API.
7. Wait with `check_job_status.py`.
8. Do not modify the provided files.

**Stage 2 hints:**

1. Run `dbt init`.
2. Read `data_model.yaml`.
3. Read the schemas, and check that table locations are right. Line 184: on "table not found", re-read `config.yaml` and go back to Stage 1.
4. Run `dbt run`.
5. Terminate.

The agent ends by printing `RESULT: SUCCESS` or `RESULT: FAIL`.

The system prompt (`run.py:121-145`) gives a data-engineer persona and says only `/workspace/elt` may be modified. Spider-Agent's `ELT_SYSTEM` prompt (`[orig] agents/spider-agent/spider_agent/agent/prompts.py:260-309`) has the same hints. It adds a "Verify Results" step using `SNOWFLAKE_EXEC_SQL`.

### Transform-only variant

ELT-Bench++ has an isolated transformation study (`[++] agents/common/transform_only.py`; `[++] REPRODUCE.md:390-456`, Tables 7/8).

- The workspace is restricted to `data_model.yaml`, `schemas/` and the destination config.
- Source data is preloaded.
- The `[VLDB]` Table 5 equivalent ("isolated transformation") is reported in Section 5.

---

## 4. Grading mechanics and what it rewards

### 4.1 Stage 1 (extract and load), SRDEL

**Original** (`[orig] evaluation/eva_stage1.py:18-80`; `[VLDB]` Section 4.1):

- For each task, every expected source table must exist as a BASE TABLE in `<db>.AIRBYTE_SCHEMA`.
- Table names are upper-cased.
- `COUNT(*)` must equal the expected count in `table.json`.
- Content is not checked.

**ELT-Bench++ has two Stage 1 checks:**

- `[++] evaluation/eva_stage1.py:36-73` keeps the row-count check. It writes `Success:`/`Error:` lines to `results.log`, which gates which tasks Stage 2 evaluates at all (`[++] evaluation/eva_stage2.py:293-302`).
- `[++] evaluation/eva_stage1_stored.py:1-45` compares table content and decides the headline SRDEL (`[++] REPRODUCE.md:350-372`). It works as follows:
  - Airbyte metadata columns (`_AIRBYTE_*`, `_AB_*`) and `_ID` are ignored.
  - Values are canonicalized to strings by fixed rules.
  - An order-independent `HASH_AGG` is taken per table and per column.
  - A task passes only if every table is identical to the reference.
- `[++] evaluation/legacy_exceptions.py` (2026-10-22) whitelists a legacy `creation_date` format and fixes a `LONEST` to `LONGEST` typo.

**Metric definition** (`[++] REPRODUCE.md:350-372`):

- SRDEL = tasks with `"passed": true` in `stage1_stored.json`, divided by 100.
- SRDT = models with `"match": true` in `stage2.json` that belong to a Stage-1-passed task, divided by 202.

### 4.2 Stage 2 (transformation), SRDT

**Original comparator** (`[orig] evaluation/eva_stage2.py:20-88`; `[VLDB]` Section 4.1):

- Runs the eval SQL `SELECT * ... ORDER BY <unique key>` and compares against `./gt/<db>/<table>.csv`.
- The row count must be equal.
- Every gold column must exist. The check is a case-sensitive `gold_col in df.columns`.
- Extra agent columns are ignored.
- Numeric values pass within a uniform 1% relative tolerance.
- **A NaN against a numeric value passes silently**, because comparisons against NaN are False and so never trigger the failure branch.
- All other types require exact `a != b` equality on pandas-inferred dtypes. Snowflake `NUMBER` values serialized as `0E-9` therefore failed against `0.0` (documented in the `[++]` docstring, `eva_stage2.py:14-23`).

**ELT-Bench++ comparator** (`[++] evaluation/eva_stage2.py`, 400 lines):

- **Inputs.** Both CSVs are read with `dtype=str`. Tables come from the ground-truth directory. Queries come from `sql/<schema>/<table>.sql`, or from `fetch_table` when no SQL file exists (lines 323-372).
- **Sorting** (`sort_by_keys`, lines 113-133):
  - Both frames are sorted by the keys in `sort_key.json`, matched case-insensitively.
  - Then **every remaining column of that frame, in the frame's own column order**, is appended as a tie-breaker.
  - Sort keys are type-coerced (lines 98-110): numeric if every non-null value parses, otherwise trimmed lower-case strings. NaNs sort last.
- **Column matching** (`check_corretness`, lines 250-287):
  - The loop runs over gold columns only, matched case-insensitively.
  - A missing gold column counts as "missed".
  - Extra agent columns are ignored.
  - A model matches only when no column is unmatched and none is missed.
- **Default "typed" rule** (docstring lines 25-40; `_vectors_match_typed`, lines 209-247):
  - Lengths must be equal.
  - If every gold value is whole, the column is an integer column and values must be exact, allowing float noise below 0.5. Beyond 2^53, values are compared digit by digit.
  - Otherwise the column is fractional. A value passes only if it is within 1% relative AND within one unit of the last decimal place the two columns share (at least one decimal).
  - Text is compared after strip plus lower-case.
  - A NULL on only one side fails.
- `--rule rtol` restores the old uniform 1% tolerance (`_vectors_match`, lines 148-178).
- **Identifier resolution** (`[++] evaluation/db_connectors.py:85-152`):
  - Snowflake identifiers are emitted unquoted, so they resolve upper-case (`_quote` returns the identifier unchanged; `_norm` upper-cases).
  - Stage 1 lists BASE TABLEs only.

### 4.3 What the grading rewards (and legitimate quirks)

All of these follow from the code above. None of them is a shortcut that would game the benchmark; each is a requirement that an agent should satisfy deliberately.

1. **Stage 1 gates everything.** A task that fails Stage 1 scores zero on all its models, even correct ones (`REPRODUCE.md:350-372`). Getting Airbyte ingestion right comes before any dbt work.
2. **Exactly one clean load.** Every connection is `full_refresh_append`, so each extra sync appends a full copy of the data. Under the original row-count check, this failed through inflated counts (`[VLDB]` Section 5.1 reports repeated sync triggers in up to 12 tasks). Under the `[++]` content hash it fails as well. Type drift fails the hash too, for example a column loaded as a different type through a different source definition. Rewarded behavior: trigger each sync once, wait for completion with `check_job_status.py`, and never re-sync a connection that has already succeeded unless the destination is reset first.
3. **Location and naming are exact.**
   - The model must be a relation named exactly as in `data_model.yaml`, in the task's schema (`[++]`) or in `AIRBYTE_SCHEMA` (`[orig]`). The eval SQL hard-codes `<task>.<model>`.
   - dbt's default `generate_schema_name` joins a custom `+schema` onto the target schema, which produces names like `asana_asana`. This leaves the model where the grader never looks. The `[VLDB]` Section 5.2 "wrong schema" dbt errors (33.3% for Spider-Agent/Claude-3.5) are this class.
   - On Snowflake, quoted lower-case identifiers create case-sensitive names that the grader's unquoted lookups do not resolve. Unquoted identifiers are the safe default.
4. **Every gold column must be present.** Extra columns are free. Column-name matching is case-insensitive in `[++]` and case-sensitive in `[orig]`. Emitting every column named in `data_model.yaml`, spelled exactly, costs nothing and avoids "missed" failures. Adding helper columns does not hurt correctness scoring, with one sorting caveat in item 7.
5. **Row count must match exactly.** Grain mistakes fail the whole model: a wrong JOIN type, a missing DISTINCT, or a missing group-by dimension. In `[VLDB]` Section 5.2, 32% of OpenHands/Claude-3.5 semantic errors were wrong row counts.
6. **Value encodings are compared as text unless numeric.**
   - Booleans, timestamps, dates and categorical labels must follow the format the column description states (e.g., 1/0 flags, a specific timestamp format).
   - Text is trimmed and lower-cased in `[++]` and exact in `[orig]`.
   - Integer columns must be exact: no rounding, and no float averaging where the gold is integer.
   - Fractional columns pass if the agent's output keeps at least as many decimals as the gold, within 1%. Rounding to fewer decimals than the gold shares fails.
   - NULL vs. 0 matters. "Replace NULL values with 0" is stated explicitly in descriptions, and a one-sided NULL fails in `[++]`, though it passed silently in `[orig]`.
7. **Sorting determinism.** Rows are aligned by sorting on the `sort_key.json` keys, then by every remaining column in each frame's own order. When the keys are not unique (`[++supp]` Appendix A cites `microsoft_ads ad_group_report`), the tie-break depends on column order and on any extra columns. A model whose columns follow `data_model.yaml` order with no leading extras gets the same tie-break order as the gold, which is the safe habit.
8. **Single-run noise is large.** In `[++supp]` Table 9, two Snowflake runs of Claude Opus 4.7 disagree on 23.8% of models (95% interval [15.8, 32.7]). Cross-warehouse disagreement is 21.3-22.8%, not detectably different from run-to-run noise. A one-run SRDT difference of a few points between gumbo and a baseline is not meaningful. Multiple runs, or pass^k-style reporting, are needed.
9. **The final `RESULT:` line is not scored.** The grader reads only the warehouse, so a self-reported success has no effect.
10. **The benchmark still has residual errors.** `[++supp]` Appendix A documents ground-truth SQL errors, ambiguous definitions and grader artifacts that the ELT-Bench++ audit fixed. ELT-Bench-Verified (Section 8.2) found that 33% of the original unmatched columns were benchmark-attributable. The ++ ground-truth SQL is not released (`[++] mutation_testing/README.md`), so gold behavior can only be inferred from descriptions and gold CSVs.

---

## 5. Baseline results

### 5.1 Original ELT-Bench, arXiv v2 Table 4 (Snowflake, single run)

| Agent | Model | SRDEL | SRDT | Avg cost/task | Avg steps |
|---|---|---|---|---|---|
| Spider-Agent | Claude-3.5 Sonnet | 23% | 0% | $3.51 | 63.3 |
| Spider-Agent | GPT-4o | 15% | 0% | $2.03 | 43.7 |
| Spider-Agent | DeepSeek-R1 | 0% | 0% | $0.38 | 18.4 |
| Spider-Agent | Llama-3.1-405B | 0% | 0% | $0.39 | 22.0 |
| Spider-Agent | Qwen2.5-Coder-32B | 0% | 0% | $0.50 | 37.3 |
| SWE-agent | Claude-3.5 Sonnet | 37% | 1% | $5.22 | 60.0 |
| SWE-agent | GPT-4o | 0% | 0% | $5.22 | 114.3 |
| SWE-agent | DeepSeek-R1 | 0% | 0% | $3.16 | 66.9 |
| SWE-agent | Llama-3.1-405B | 0% | 0% | $2.90 | 73.9 |
| SWE-agent | Qwen2.5-Coder-32B | 0% | 0% | $0.48 | 39.1 |
| Spider-Agent | Claude-3.7 Sonnet (extended thinking) | **57%** | **3.9%** | $4.30 | 89.3 |

### 5.2 VLDB version Table 4 (adds two agents; the rows above are unchanged)

| Agent | Model | SRDEL | SRDT | Avg cost/task | Avg steps |
|---|---|---|---|---|---|
| Augment Agent | Claude-3.5 Sonnet | 45% | 2.5% | $1.11 | 50.9 |
| Augment Agent | GPT-4o | 1% | 0% | $0.79 | 30.4 |
| OpenHands CodeActAgent | Claude-3.5 Sonnet | **73%** | **11.3%** | $1.41 | 72.2 |
| OpenHands CodeActAgent | GPT-4o | 0% | 0% | $1.00 | 38.9 |

**Isolated transformation, `[VLDB]` Table 5** (source data preloaded, SRDT only):

- OpenHands/Claude-3.5: 15.8%
- Spider-Agent/Claude-3.7: 11.8%
- SWE-agent/Claude-3.5: 4.9%
- OpenHands/DeepSeek-R1: 4.9%
- Spider-Agent/Claude-3.5: 3.5%
- MAC-SQL text-to-SQL with GPT-4o or Claude-3.5: 15.3% each (`[VLDB]` Fig. 16)

Even with ingestion handed over, transformation success stays below 16%.

**Repeated runs, `[VLDB]` Section 7.1:**

- Stage 1: GPT-4o reaches 57% pass@5 vs. 15% pass@1.
- Stage 2 stays at 0%.
- pass^5 (all five runs succeed) is 0%.

### 5.3 ELT-Bench-Verified (original 203 models, Snowflake)

From `[Verified]` abstract and Sections 4-5:

| Agent | Model | Benchmark | SRDEL | SRDT | Cost |
|---|---|---|---|---|---|
| SWE-agent | Claude Sonnet 4.5 | original | 96% | 22.66% (46/203) | $343 total, 2 days 7 hours wall clock |
| LangGraph ReAct baseline | Claude Sonnet 4.5 | original | 98% | 20.20% | $293 total |
| SWE-agent | Claude Sonnet 4.5 | Verified | 96% | **32.51%** (66/203) | same trajectories, re-graded |
| LangGraph ReAct | Claude Sonnet 4.5 | Verified | 98% | **32.51%** | same trajectories, re-graded |

Ablation on SWE-agent: refining the scripts alone gives 30.05%, and removing ground-truth columns alone gives 24.63%.

The decision-relevant reading:

- With a 2025-era frontier model, Stage 1 is close to solved (96-98%).
- Transformation correctness is the bottleneck: about 20-33% of models.
- Measured SRDT depends heavily on which grader is used.

### 5.4 ELT-Bench++ (202 models, three warehouses)

- `[++] REPRODUCE.md:56-65` defines the Table 4 agent roster, listed in Section 6.4.
- **The ELT-Bench++ main-paper Table 4 numbers are not public.** No arXiv version was found, PR #22 has no results, and the HF card has no leaderboard. The SRDEL/SRDT values for Claude Opus 4.7, GPT-5.4 and the others are unknown here.
- The supplementary publishes only:
  - run-to-run noise (Table 9);
  - recovery statistics (Table 10);
  - error taxonomies (Tables 11-12);
  - warehouse-semantics analyses.

---

## 6. How baselines were adapted

### 6.1 Spider-Agent (`[orig]` and `[++]`, `agents/spider-agent/`)

**Settings** (`[orig] run.py:54-62`): `max_steps` 100, `max_memory_length` 25, `temperature` 0, `top_p` 0.9, `max_tokens` 2500.

**ReAct text protocol** (`prompts.py:260-309`): free-text "Thought: ... Action: ..." with a fixed action vocabulary (`agent/agents.py:69`):

- `Bash`, `Terminate`, `CreateFile`, `EditFile`;
- `SNOWFLAKE_EXEC_SQL`, `SF_GET_TABLES`, `SF_GET_TABLE_INFO`, `SF_SAMPLE_ROWS`.

`SNOWFLAKE_EXEC_SQL` can save results to a file (`action.py:241`, `is_save`/`save_path`).

**Memory** is trimmed to the last 25 turns (`agents.py:171-172`). There is no summarization.

**Loop** (`agents.py:207-250`):

- The run stops after more than 3 consecutive parse failures.
- A repeated action first gets a warning, then an `ERROR: Repeated action` stop.
- **Bug: every non-repeated action executes twice.** `self.env.step(action)` is called at line 233, unconditionally, and again at line 242 in the `else` branch for a new action. The same code is in `[++]` at the same lines and in upstream Spider2 `methods/spider-agent-dbt/spider_agent/agent/agents.py` (checked through raw.githubusercontent on the main branch; no SHA pinned).
  - Idempotent actions (file reads, `CreateFile` with the same content) are unaffected.
  - Non-idempotent Bash actions run twice: a `curl` that triggers an Airbyte sync, `terraform apply`, `dbt run`.
  - With `full_refresh_append`, a doubled sync trigger can duplicate rows if Airbyte accepts the second job. Whether Airbyte 1.5.1 rejects a second job while one is running was not verified.
  - This may contribute to the "repeated sync" row-count failures in `[VLDB]` Section 5.1, but that link is unverified.

**README model list:** gpt-4o, llama-405b, qwen2.5-coder-32b, deepseek-r1, claude-3-7, claude-3-5.

### 6.2 SWE-agent (`[orig] agents/SWE-agent/`)

- `config/elt_fc.yaml` (77 lines) gives the system and instance templates with the same hints. The tools are the registry, defaults, search, `edit_replace`, `submit`, and bash. It uses function calling.
- History is cut to `last_n_observations` with n = 25.
- Variants: `elt.yaml` and `elt_ta.yaml` (thought-action text format).
- `[VLDB]` Section 4.2: $6 cost limit per instance, no step limit. In `[++] agents/SWE-agent/run_elt.py:153-170`, `per_instance_cost_limit` and `execution_timeout` are configurable.

### 6.3 Other original-branch agents

From `[VLDB]` Section 4.2:

- **Augment Agent** (`[orig] agents/augment-swebench-agent/run_agent_on_eltbench.py`): its ensemble is disabled and it gets 100 steps.
- **OpenHands CodeActAgent** (`[orig] agents/OpenHands`): 100 steps with the condenser.

### 6.4 ELT-Bench++ agents (`[++] REPRODUCE.md:56-87`, `agents/run.py`, `[++supp]` Appendix B)

`agents/run.py` dispatches `codex`, `claude`, `openhands`, `swe`, `joyagent` and `deepanalyze`.

| Agent | Implementation | Model(s) | Limits and effort |
|---|---|---|---|
| Claude Agent | Claude Agent SDK (`claude-agent-sdk` 0.2.162) driving the Claude Code CLI 2.1.119 inside the task container (`docker_claude.sh`) | `claude-opus-4-7` | 100 turns, effort xhigh, automatic compaction |
| Codex Agent | **OpenAI Agents SDK (`openai-agents`), not the Codex CLI**, with the Codex-native `shell` and `apply_patch` tools routed through `docker exec` (`agents/codex_agent/run.py:1-25`) | `openai/gpt-5.4-2026-03-05`; `DEFAULT_MODEL` line 199 is gpt-5.4 for the SDK and `gpt-6-astra` for the CLI | 100 turns (`--max_turns`, line 1048), no reasoning effort sent, full trajectory resent each call |
| OpenHands | OpenHands SDK: file editor, terminal, search, glob, condenser | Kimi K3 and GLM-5.3 via Together; GPT-5.4 | 100 turns, effort high |
| SWE-agent | File view, search-and-replace, shell, submit | gpt-5.4 | $6 cost limit, no turn limit, last 25 observations (`REPRODUCE.md:243-244`) |
| JoyAgent | Plan-and-execute | GPT-5.4 | 100 turns |
| DeepAnalyze | DeepAnalyze-8B, code blocks | DeepAnalyze-8B | 128K context |

The Claude and Codex runners are the most relevant to gumbo.

**Codex runner details** (`[++] agents/codex_agent/run.py`):

- Image `elt-swe`, network `elt-docker_elt_network`, 600-second bash timeout (lines 113-118).
- `/workspace` is mounted read-only except `/workspace/elt`.
- `KEEP_STATUSES` is at line 197.
- `--backend cli` runs the real Codex CLI, but `REPRODUCE.md:220-224` says it "does not reproduce the paper". **No published ELT-Bench result uses the Codex CLI.**

**Claude runner details** (`[++] agents/claude_agent/run.py`):

- A PreToolUse hook refuses Write/Edit outside `/workspace/elt` (lines 1-26).
- `ALLOWED_TOOLS` is Read, Write, Edit, Glob, Grep and Bash. WebFetch, WebSearch, Agent/Task and Notebook tools are disallowed (lines 222-231).
- `setting_sources=[]` and strict MCP mean no user settings or extra MCP servers load.
- `permission_mode="acceptEdits"`, with `max_turns` passed through (lines 777-791).

**Shared harness details:**

- Restricted networking for the Claude and OpenHands runs (`[++] agents/README.md`): an allowlist proxy and firewall block GitHub and Hugging Face, so agents cannot fetch the ground truth.
- Databricks and Redshift runs add a one-minute sync delay (`REPRODUCE.md:67-87`).

---

## 7. Failure modes

### 7.1 Harness and runtime (original paper)

From `[VLDB]` Sections 5.1-5.2 and Fig. 3 and Fig. 7:

- **Unparsable actions.** Spider-Agent/Claude-3.5 ended 47% of tasks early on unparsable actions (GPT-4o: 7%). SWE-agent/GPT-4o produced malformed code in 28% of tasks (Claude: 4%). Text ReAct protocols are fragile.
- **Invalid actions.** These caused 71.1% of Augment's runtime errors.
- **Context overflow.** 17.5% of SWE-agent/Claude runtime errors.
- **Early termination.** 42.9% of Spider-Agent/GPT-4o runtime errors.
- **Inefficiency.** 2.6-66.7% of runtime errors across settings.
- **Excessive iterations.** For Spider-Agent/Claude-3.7, the Stage 2 errors were 28.7% excessive iterations, 24.3% incorrect SQL and 21.7% invalid actions (`[VLDB]` Section 6).

### 7.2 Stage 1 (Airbyte/Terraform)

From `[VLDB]` Section 5.1:

- **Destination credential configuration.** Snowflake password-field failures occurred in 8-98% of tasks, depending on the setting. GPT-4o also used outdated Terraform provider syntax.
- **Repeated sync triggers** inflated row counts in up to 12 tasks.
- **Multiple flat files** each need their own source and connection blocks. This affected 24 instances, and SWE-agent/GPT-4o failed all of them.
- **MongoDB** sources were a frequent failure point (`[VLDB]` Section 6).
- **Planning order.** Runs that read the documentation first succeeded in 21 of 27 tasks, against 6 of 73 for runs that went straight to configuration (`[VLDB]` Fig. 6).

In ELT-Bench++, Airbyte/Terraform errors are mostly recoverable. `[++supp]` Table 10 counts 47 episodes, of which 31 were recovered (66.0%), and all 16 unrecovered episodes were GLM-5.3. Sync errors were 75 recovered out of 76.

### 7.3 Stage 2 (dbt and SQL)

- **dbt compile and config errors** (`[VLDB]` Section 5.2): wrong schema (33.3% for Spider-Agent/Claude-3.5) and syntax errors (14.3%). In `[++supp]` Table 10 these are almost always recovered: 142 of 144 dbt config/command episodes and 46 of 46 model-SQL compile episodes.
- **SQL that runs but is semantically wrong** is the dominant class. It made up 66.2% of OpenHands/Claude-3.5 errors (`[VLDB]` Section 5.2), split into 10% missing columns, 32% wrong row count and 58% flawed logic.
- **Data-correctness errors are the least recoverable.** `[++supp]` Table 10 shows 50 of 73 recovered (68.5%; 65.2-75% per setting). Output-location errors recovered 43 of 53, and exploration-SQL errors 69 of 88.
  - The Claude Opus 4.7 Snowflake row covers 3, 25, 47, 5, 4, 4 and 6 episodes across the seven categories.
  - The annotation used Codex with gpt-6-astra (high effort) over 500+ trajectories (`[++] analysis/error_recovery/`, 527 episodes).
- **ELT-Bench-Verified agent-attributable errors**, out of 660 unmatched columns (`[Verified]` Section 5):

| Error | Count | Share |
|---|---|---|
| Flawed SQL logic | 221 | 33.5% |
| Wrong JOIN type | 157 | 23.8% |
| Wrong source table | 38 | 5.8% |
| Missing domain knowledge | 16 | 2.4% |
| Key generation | 6 | |
| NULL handling | 4 | |

### 7.4 ELT-Bench++ residual-error taxonomy

From `[++supp]` Tables 11-12 and Sections E-F:

**E1, task logic and output conventions** (76 model instances):

- 50 output-spec mismatches (20 by Claude);
- 6 unrequested transformations;
- 21 incorrect computations.

**E2, interpretation** (137 instances):

- 62 data-content misinterpretations (21 by Claude);
- 32 missing records or NULL mishandling (15 by Claude);
- 56 schema misinterpretations (22 by Claude).

E2 examples:

- a BMI boundary on a float;
- DISTINCT at the wrong grain;
- a literal `'None'` string used as a NULL marker;
- LEFT JOIN without COALESCE where the spec wants 0;
- misreading `user_creation_time` semantics.

**E3, residual ambiguity:**

- a max-price tie-break when all prices are NULL;
- filling inactive periods with zeros.

**F, cross-warehouse semantics** (`[++] analysis/warehouse_semantics/taxonomy.json` lists six challenges):

- `numeric_identifier`;
- `null_ordering`: Databricks sorts NULLs first in ascending order;
- `integer_avg`;
- `division_precision`;
- `time_units`: `datediff` semantics;
- `trailing_spaces`: Redshift ignores trailing spaces when comparing.

### 7.5 Benchmark-side errors (relevant to what is still worth chasing)

From `[++supp]` Appendix A:

- **Loader artifacts.**
  - pandas turned the string `'NA'` into NULL (mondial_geo, works_cycles).
  - Chunk-dependent type inference turned card_games `frameVersion` `'future'` into NULL, and dropped the leading zeros of `CharterNum` in 48 values.
- **Data-model definitions.**
  - Ambiguous boolean, timestamp-format and tie-break specs.
  - Typos ("Burban").
  - Grain too coarse: superstore `products` needs region.
- **Ground-truth SQL.**
  - Wrong joins, aggregates and filters.
  - A missing quantity multiplier in car_retails `customers`.
- **Eval scripts.**
  - A non-unique ORDER BY (microsoft_ads `ad_group_report`).
  - Type-dependent sorting (text `'10'` < `'2'`).
  - Representation sensitivity: `'0E-9'`, case-sensitive column names, one-sided NULLs.
  - The 1% tolerance passed a wrong integer sum (music_tracker `tags`, off by 0.14%).

`[++] mutation_testing/README.md` (`REPRODUCE.md:458-476`, Table 1) validates the ++ grader with nine mutation operators: `drop_filter`, `join_type`, `join_key`, `aggregate`, `boundary`, `distinct`, `null_handling`, `tie_break`, `scale`. These are the error types the ++ grader is now designed to catch, and so the error types gumbo's self-verification should target.

---

## 8. Newer work (as of 2026-12-02)

### 8.1 ELT-Bench++ (default branch `elt_bench++`)

- PR #22 was merged into `elt_bench++` on 2026-11-17. The README is titled "ELT-Bench++" (`[++] README.md`).
- Changes relative to the original:
  - 202 audited models;
  - Snowflake, Databricks and Redshift;
  - the typed comparator;
  - the Stage 1 content hash;
  - restricted networking with an offline Terraform mirror and `dbt_utils`;
  - transform-only mode;
  - mutation testing;
  - new agents.
- **Codex and Claude Code both appear here.**
  - "Claude Agent" is the Claude Agent SDK wrapping Claude Code CLI 2.1.119 with Opus 4.7 at xhigh effort.
  - "Codex Agent" is the OpenAI Agents SDK with Codex tools and GPT-5.4, which is not the Codex CLI. The CLI backend is explicitly non-reproducing.
- The supplementary uses `gpt-6-astra` through Codex only as an annotator and analyst (Tables 6 and 10; `REPRODUCE.md:458-476`).
- Headline numbers for both are not public.

### 8.2 ELT-Bench-Verified

`[Verified]`, arXiv 2603.29399.

**Method:** an Auditor-Corrector pipeline.

- The auditor is Claude Opus 4.5 with human adjudication. Agreement is Fleiss κ 0.851 and 0.755.
- It examined 660 unmatched columns across 81 tasks and 136 models.

**Benchmark-attributable errors: 218 of 660 (33.0%):**

- evaluation false positives: 156 (23.6%);
- ambiguous descriptions: 32 (4.8%);
- ground-truth errors: 30 (4.5%).

**Agent-attributable errors: 442 (67.0%).**

- 82.7% of failed tasks contain at least one benchmark error.
- After correction, 67.5% of models still fail.

**Corrector changes:**

- boolean normalization;
- float tolerance;
- percent formats;
- NULL equivalence;
- order-insensitive row comparison;
- removal of 30 ground-truth columns.

**Results:** Section 5.3. The PR #18 artifact contents were not inspected (see Gaps).

### 8.3 What was not found

No public paper or leaderboard reports any of the following on ELT-Bench:

- the Codex CLI;
- a stock Claude Code CLI run, as opposed to the SDK-wrapped run in ++;
- any agent newer than the ++ roster.

The HF dataset card (`tttjjj/elt_bench`, 3.53 GB, versions `original` through `after_stage5`) has no leaderboard.

---

## 9. Open questions

1. **Which ELT-Bench version is the target?**
   - Original, with 203 models and the old comparator: the published 2025 baselines and the Verified re-grades are comparable to it.
   - Verified: the 32.51% Sonnet 4.5 numbers.
   - ++, with 202 models, the typed comparator and the content hash: the current default branch, but its Table 4 numbers are not public.
   - Gumbo's claims have to name one. ++ is the maintained branch, but its comparison numbers would have to be produced locally.
2. **Which warehouse?** Snowflake is the only one with published baselines across all three versions. Databricks and Redshift add semantic traps (Section 7.4 F) and a one-minute sync delay.
3. **How are the Codex and Claude Code baselines defined?**
   - The repo plan (`comparisons.md:3`) names "codex with sol" and "claude-code with opus5.5". ELT-Bench++'s runners use the Agents SDK for Codex and the SDK-wrapped Claude Code CLI with Opus 4.7.
   - A faithful Codex CLI baseline needs either the non-reproducing `--backend cli` path or an adapter like `src/catalog_steward/codex_baseline.py`.
   - The model, effort, turn cap, compaction and network policy must be held equal to gumbo's.
4. **How much does the Spider-Agent double-execution bug cost?**
   - Fixing it changes the "Spider-Agent" baseline. Reporting both the stock and fixed versions would keep the comparison honest.
   - Whether Airbyte rejects a second concurrent sync is unverified.
5. **How many runs are needed?** With 23.8% model-level disagreement between runs (Table 9), a credible comparison needs several runs per condition, plus confidence intervals or pass^k. The cost was about $300 per full original-benchmark run for Sonnet 4.5 (`[Verified]`). Frontier-model runs at xhigh effort may cost more.
6. **Infrastructure cost and feasibility.**
   - Airbyte OSS through `abctl`, five Docker sources and LocalStack must run locally.
   - A Snowflake account (X-Small warehouse) is needed.
   - Ground truth must be downloaded from HF (gt_snowflake).
   - None of this was attempted here.
7. **Is a transform-only result worth reporting separately?** Stage 1 is close to solved for frontier models (96-98% in Verified). Most of gumbo's possible advantage lies in Stage 2 semantic correctness. The transform-only mode (`[++] agents/common/transform_only.py`) isolates that.
8. **How much of the remaining gap is benchmark noise?** After the Verified and ++ audits, residual ambiguity (E3) and the ground-truth SQL being unreleased limit how far a spec-driven verifier can go. Which residual errors gumbo can actually avoid, as opposed to ones only the grader can fix, is open.
9. **ADE-bench and Spider2 overlap.** The repo plan names both as additional benchmarks (`comparisons.md:1`). How gumbo's design should trade off across them was not researched here.

## Gaps in this research

- The ELT-Bench++ main paper (Table 4 SRDEL/SRDT for the Claude Agent, Codex Agent, OpenHands, SWE-agent, JoyAgent and DeepAnalyze) was not found publicly.
- The contents of ELT-Bench-Verified PR #18 were not inspected; the corrected grader may differ from both `[orig]` and `[++]`.
- Nothing was run. All behavior described is from reading source and papers.
- ADE-bench was not researched.
- The Databricks and Redshift Stage 1 evaluators (`eva_stage1_databricks.py`, `eva_stage1_stored_redshift.py`) were only skimmed.
- Upstream Spider2 was checked on its main branch without pinning a SHA.
- Only the `address` task's schema directory was checked out. Statements about task content generalize from that task plus the corpus-level JSON files.
