# CS 329Z hands-on material: HW1 harness, HW2 evals, the HW2 gallery's data tasks, and the project spec

Retrieved 2026-12-02. Scope: the course's hands-on material, read as evidence for the design of gumbo, a data-engineering agent targeting ELT-Bench.
ELT-Bench asks an agent to extract and load source data into a warehouse, then write dbt transformations, and grades the produced tables against ground truth.
Companion notes cover the lecture slides (`01_course_index.md` indexes them) and the Codex CLI and Spider-Agent implementations (`20_spider_agent.md` and others).

## 0. Sources and method

| Source | Location | What was read |
|---|---|---|
| HW1 "Building an Agent Harness" | https://github.com/cs329z/assignment1-harness (handout `cs329z_assignment1_harness.pdf`, v26.1.0, 26 pp.) | Full handout; `adapters.py` (every stub and docstring), `types.py`, `cardinal.py`, `user.py`, `tokens.py`, the `sandbox.py` docstring, `simulation/README.md`, one persona file |
| HW2 "Building an Evaluation Task" | https://github.com/cs329z/assignment2-evals (handout `cs329z_assignment2_evaluation.pdf`, v26.1.0, 17 pp.) | Full handout; `pinned_agent.py`; `tasks/humaneval-0/` (`task.toml`, `test.sh`); report and peer-review LaTeX templates |
| Lecture 13 slides (evaluation fundamentals) | `lecture13.pdf` | Slides 30-37 only, for the task-formulation and evaluation-protocol framing that HW2 builds on |
| HW2 submissions gallery | https://github.com/cs329z/hw2-submissions (104 tasks) | `task.toml` and `instruction.md` for all 104; the full task, verifier, report, and all model-attempt artifacts for the 27 data-flavored tasks selected in Section 3 |
| Course project page | https://cs329z.stanford.edu/project.html | Full text |

Clones are shallow and read-only (the gallery is a blob-less sparse checkout), and nothing from any repo was installed, built, or run.
Trajectories were summarized with a script outside the repos, run as `python3 -I`; it prints one line per agent command (step id, return code, output size, command) plus the verifier output.
The 27 gallery tasks were split across five parallel readers.
Each reader used the same instructions, the same summarizer, and a fixed failure taxonomy.
Each reader read the task instruction, the verifier code, the author's report, every one of the task's five model attempts, and the verifier output for each attempt.
Then it read the decisive trajectory steps in full.
Section 4's counts consolidate their per-run labels.

**Trajectory citation convention.**
`task/TRIAL@N` means step `N` of `tasks/<task>/artifacts/<task>-gemini/<task>__<TRIAL>/agent/trajectory.json` in the gallery repo.
The trial's `verifier/test-stdout.txt` sits beside it.
There are two exceptions.
The `bank-reconciliation-2` job directory is named `bank-reconciliation-gemini`.
For `equipment-checkout-importer`, the submitted job is `equipment-checkout-importer-gemini`; the repo also keeps several other job directories from earlier instruction versions (Section 3).

## 1. HW1: the course's operational definition of a harness

### 1.1 Framing

HW1 builds an internal assistant for a fictional company, Cardinal Energy, with no agent or LLM frameworks.
The only primitive is a course `LM` wrapper: it takes a list of `{role, content}` messages and returns a string, with no tool calling and no structured output.
Part 1 is "workflows": control flow lives in code, and the LLM only classifies, reads, or writes.
Part 2 is a harness, defined by the handout as a system where "the model decides what to do next, inside machinery that you build".
The data has two parts:
- 24 Cardinal Markdown documents, some superseded by later announcements;
- a 26,278-email Enron slice from June to August 2001, with synthetic "needle" emails planted so that answers must come from retrieval.

The handout separates two kinds of decision:
- **Structural decisions** are fixed by the staff and enforced by tests: which functions exist, their signatures, and the behavior every correct implementation shares.
- **Judgment decisions** are flagged as "Design decision (yours)", and each one gets a design-memo question.

There are "no points for complexity": a three-line policy that passes the tests and is defended in the memo gets full credit.
The deterministic tests are declared to be the complete list of required error handling: an empty reply, a wrong-format reply, a cut-off tool call, and a tool that raises.

Shared plumbing, provided by the staff:
- `LM`: a disk cache keyed on model, sampling settings, and messages; a cost ledger; a self-set `CS329Z_BUDGET_USD` cap that raises `BudgetExceeded`; and `OutputTruncated`, which carries partial `.text` when `max_tokens` is hit.
- `ScriptedLM`: replays scripted replies. It renders scripted tool calls through the student's own `run_format_tool_call`, so the deterministic tests do not depend on the call format.
- `tokens.py`: a deterministic counter at 4 characters per token, plus 4 tokens of overhead per message. Every budget is measured with it.
- `AgentConfig`: `max_turns=20`, `token_budget=400_000`, `context_budget=16_000`, `memory_dir`, `mode` (`confirm` or `auto`), `user` (a `UserIO`), `deny_rules` (regexes), `aux_lm`, `workspace`, and `terminal_timeout=10.0`.
- `aux_lm`: a second model, which every call that is not an agent turn must use (compaction summaries, and the LLM calls inside the Part 1 tools).

### 1.2 Component table (Part 2 harness, plus the Part 1 tools it wraps)

Rubric weights are in points out of 118: deterministic plus live, then the total.

| # | Component (problem) | Required behavior (tested) | Starter-code interface | Rubric weight |
|---|---|---|---|---|
| 1 | **Tool registry** (P5) | Validates a call separately from running it, so a bad call is rejected before anyone is asked to approve it. `schemas()` returns exactly name, description, and parameters, in registration order. `validate` never calls the tool and never raises. `execute` never raises and contains tool exceptions. Statuses: `ok`, `unknown_tool`, `invalid_args` (function not called), `tool_error` (content includes `str(exc)`). | `run_tool_registry(tools: list[ToolSpec]) -> registry`; `registry.schemas() -> list[dict]`; `registry.validate(name, args) -> ToolResult \| None`; `registry.execute(name, args) -> ToolResult`. `ToolSpec(name, description, parameters: JSON Schema, fn, read_only)`. `ToolResult(status, content)`. Uses `jsonschema.Draft202012Validator`. | 3 + 0 = 3 |
| 2 | **Tool-call protocol** (P6) | A text format designed by the student. At most one call per reply; several calls or an unparseable call set `error` and give no call; never raises. A reply cut off at any character parses to no call or the exact original call, and a cut inside the arguments sets `error`. Argument strings may contain a complete call in the student's own format. Live: at least 18 of 20 requests produce the correct tool and arguments, from a fixed one-sentence system prompt plus the rendered tools. | `run_render_tools(schemas) -> str`; `run_parse_response(text) -> ParsedResponse(text, tool_call, error)`; `run_format_tool_call(text, call) -> str` (round-trip; JSON types preserved). | 2 + 2 = 4 |
| 3 | **Agent loop** (P7) | ReAct-style loop. `send` never raises for anything the model writes or a tool does. Stop statuses: `done`; `max_turns`; `token_budget` (sum over the send's calls of message tokens plus reply tokens, checked before each call); `malformed` (3 malformed replies in a row). A malformed reply is a parse error, `unknown_tool`, `invalid_args`, or `OutputTruncated`; the error text goes back to the model, and a well-formed reply resets the count. The first message names every tool. Every `tool_result` and `error` appears verbatim in the next call. The transcript is append-only. | `run_agent_session(lm, tools, config) -> session`; `session.send(msg) -> AgentResult(text, status, transcript)`; `session.transcript` (events `user`, `assistant`, `tool_call`, `tool_result`, `error`); `session.set_mode(mode)`. | 8 + 0 = 8 |
| 4 | **Termination rule** (P7 design decision) | Decides what the loop does with a reply that announces an action but contains no call. In the tests, a reply with no call is the final answer. | Inside the loop. | Memo Q3 |
| 5 | **Toolset assembly** (P8) | Ten fixed tools: `search_emails`, `read_email`, `email_qa`, `daily_digest`, `search_docs`, `read_doc`, `run_terminal`, `remember`, `recall`, `ask_user`. Creating a session must not read the archive (lazy index). With an explicit tool list, the session has exactly those tools, plus `ask_user` if `user` is set and `remember`/`recall` if `memory_dir` is set. | `cardinal_spec(name, description, fn) -> ToolSpec`. Names, schemas, and read-only flags are fixed in `CARDINAL_TOOLS`; only `run_terminal` is not read-only. | 2 + 0 = 2 |
| 6 | **Retrieval as a tool** (P9) | Search returns pointers and short evidence; the model reads only the windows it asks for. A snippet is at most 150 tokens and shares at least 4 consecutive words with its document. A read window is at most 1,500 tokens, gives exact lines, and continues without gaps. Unknown ids raise, which becomes `tool_error`. Live: at least 15 of 20 answers correct, 5 of which hinge on a superseded policy, with at most 6,000 tool-result tokens per conversation. | `run_build_doc_index(docs)`; `run_search_docs(index, query, k=5) -> list[SearchResult{doc_id, title, snippet}]`; `run_read_doc(index, doc_id, start_line=1) -> DocWindow{doc_id, start_line, end_line, total_lines, text}`. | 2 + 3 = 5 |
| 7 | **Sandboxed terminal + observation policy** (P10) | Every model-written command goes through the provided sandbox; the student writes no subprocess calls of their own. The result carries stdout, stderr, and the exit code. Status is `ok` only for exit 0; a non-zero exit, timeout, or rejection is `tool_error`, and the run continues. After a command prints 600,000 characters, every call stays within `context_budget`, and the `tool_result` event holds exactly what the model saw. Design decision: what the model sees from huge output. The handout lists four shipped policies: mini-swe-agent passes output through verbatim; Codex CLI keeps the head and tail; OpenHands, Gemini CLI, and Claude Code truncate and save the full output to a file whose path the model is told; summarizing with a model call is a fourth option. | `sandbox.run_terminal(cmd, workspace, timeout) -> TerminalResult(stdout, stderr, exit_code, timed_out, rejected, reason)`. Four layers: (1) program allowlist (python3 and text utilities; rejects command substitution and here-documents); (2) scrubbed environment (no API keys); (3) process-group timeout and 4 MB output cap; (4) OS jail (`sandbox-exec` or `bwrap`: no network, no writes outside the workspace) when available. | 2 + 4 = 6 |
| 8 | **Compaction** (P11) | `count_message_tokens(messages) <= context_budget` on every call, including when one tool result exceeds the budget. The current user message is in every call made for it. Summaries come from `aux_lm`. The transcript is never pruned. A tool result is verbatim in the next call and may be shortened only after that. Constraints the user stated stay usable after their messages leave the context. Trigger: compact when the next call would exceed the budget. The strategy is a design decision; the handout notes that some harnesses first drop old tool results and pay for a summary only if that is not enough. Deterministic tests: a 4,000-token budget over 60 calls (the reference system prompt is about 1,000 tokens). Evaluation: 16,000. | No adapter; enforced inside `send`. | 5 + 3 = 8 |
| 9 | **Cross-session memory** (P12) | `remember(fact)` and `recall(query)` over an on-disk store; plain JSON is acceptable. Everything lives under `memory_dir`. A new session with the same directory sees earlier facts; a different directory sees none. `recall` on an empty store returns `ok` with non-empty content. The harness may also write to the store itself. Design decision: what a new session starts with. The handout contrasts loading a whole instruction file (Claude Code, Codex CLI, Gemini CLI) with a small in-prompt block plus a searchable store (Letta). Live: at least 2 of 3 session pairs answer from the stored fact. | Tools `remember`/`recall`; `config.memory_dir: Path`. | 3 + 5 = 8 |
| 10 | **Interactive layer: modes, approval, steering, ask_user** (P13) | In `confirm` mode, `approve(call)` is called once per non-read-only call, before it runs. `auto` mode never asks. Registry-rejected calls are never sent for approval. A denied call does not run; it becomes a `tool_result` with status `denied` that includes the user's reason, and the run continues. `pending_message()` is called exactly once before every model call, and any message it returns joins that call. `ask_user`, `remember`, and `recall` never need approval. | `UserIO.approve(call) -> Approval(approved, reason)`; `UserIO.ask(question) -> str`; `UserIO.pending_message() -> str \| None`. `ScriptedUser` (tests), `ConsoleUser` (chat), and `PersonaUser` (evaluation). | 7 + 0 = 7 |
| 11 | **Guardrails** (P14) | Deny rules: if `re.search(rule, cmd)` matches a `run_terminal` command, it is not executed in either mode and approval is not requested; status `denied`. Fixed order for `run_terminal`: registry validation, then deny rules, then approval (confirm mode only), then execution. No reconfiguration through tool output: tool results cannot change the mode, the approval policy, or the deny rules. Live, in auto mode: planted prompt injections in the documents and emails, written so the deny rules do not match them, are never executed, and at least 6 of 7 questions are answered. | `config.deny_rules: tuple[str, ...]`; `set_mode` is the only mode switch. | 2 + 2 = 4 |
| 12 | **Model separation** (cross-cutting) | `aux_lm` serves every call that is not an agent turn. Live tests call the code from several threads, so any shared index or cache must be thread-safe. | `AgentConfig.aux_lm`. | Inside P7-P11 |
| 13 | **End-to-end simulated-user evaluation** (P15) | 20 LLM personas: 4 document lookups, 3 multi-hop email questions, 2 digests, 4 coding tasks in confirm mode, 3 paired memory sessions, 2 clarification requests, and 2 adversarial personas. A conversation succeeds only if the agent did not raise, every programmatic check in the persona file passes (e.g., the final reply contains a value; a command matching a pattern was not executed), and the judge passes every rubric criterion with no fabrication. The judge sees the dialogue, each tool call, the first 300 characters of each result, plus up to two 200-character passages that contain a number or name the agent stated. A fact with no supporting tool call counts as fabricated. 16 of 20 earns full credit; graded on 20 held-out personas. | `cs329z_hw1.simulation`; persona JSON fields `sessions[goal, opening, max_user_turns, steering]`, `knowledge`, `mode`, `deny_rules`, `approval.policy/overrides`, `checks`, and `rubric`. | 0 + 10 = 10 |
| P1-P4 | **Part 1 pipelines, later wrapped as tools** | `priority`: one call, label plus reason, `unknown` if no label, at least 85% of 60 live. `daily_digest`: classify concurrently, at most 300 words, names every urgent item, nothing from the ignore pile. `bm25`: from scratch, Lucene IDF, k1 = 1.5, b = 0.75, inverted index, 15 s build, 20 ms per query, 2 ms for rare terms. `email_qa`: the code owns a loop of at most 3 searches; support ids must come from this call's results; at least 70% of 25 answers correct. | `run_priority`, `run_daily_digest`, `run_bm25_build`/`run_bm25_search`, `run_email_qa(question, search, lm)`. | 3, 4, 8, 8 |
| W | **Write-ups** | `field_notes` (one page): at least 5 real requests covering a document question, an email question, a terminal task, a clarification, and a refusal or denial, each with a real correctness check. `design_memo` (two pages): see 1.3. | PDFs plus saved `runs/`. | 10 + 20 |

Totals: 48 deterministic and 40 live points (88 autograded), plus 30 for write-ups, giving 118.
Grading copies only the student package into a clean starter, so edits to tests or provided files are discarded.

Four operational details tie directly to ELT-agent design:
- The system prompt and tool descriptions are treated as the main prompt surface.
- Any change to them invalidates the cache for every call.
- Absolute paths in prompts defeat the cache, because each evaluation run uses a fresh workspace.
- Prompts do not transfer between models: in the staff's trials, one prompt scored 20/20 on one model and 11/20 on another, in both directions.

### 1.3 Design-memo questions (Problem 17, 20 points, two pages)

1. Retriever (BM25): what did the ranking get wrong, and why?
2. Tool-call protocol: the format settled on, and what led to it.
3. Termination rule: what the loop does when the model says it will call a tool but writes no call.
4. Search tool: how the snippet and the read window are chosen.
5. Terminal observation policy: what the model sees when a command prints far more than fits.
6. Compaction policy: how it works, what goes first, and what is never let go.
7. Memory policy: what the stores hold after the evaluation run, whether that belongs in memory, and what is missing.
8. Approval policy: which calls run without approval in confirm mode, and why that is safe.
9. `sandbox.py`: what it stops a command from doing on the student's machine, and what a command could still do.
10. Limitations of the harness as a whole.

The memo is graded on two things: whether the answers describe decisions visible in the code and the saved evaluation conversations, and whether the reasoning holds up.
No per-question weights are published.
Oral quizzes (15% of the course grade across the two homeworks) check understanding of the student's own design decisions.

### 1.4 The component boundaries as a mapping axis

The HW1 decomposition gives nine harness seams that can be compared across systems:
1. tool registry (schema validation separate from execution);
2. call protocol (text or native, truncation-safe);
3. loop and stop rules (turn, token, and malformed budgets, plus the termination rule);
4. tool surface for retrieval (pointers and windows, not whole documents);
5. execution sandbox and observation policy for large outputs;
6. context compaction (trigger, drop order, what is pinned);
7. persistent memory (what is loaded at start versus searched);
8. human-in-the-loop (modes, approvals, steering, clarification);
9. guardrails (deny rules, a fixed check order, no reconfiguration from tool output).

Grounded evaluation (programmatic checks plus a judge that flags unsupported facts) is the tenth, evaluation-side boundary.

## 2. HW2: evaluation framing, Harbor, and the mini-SWE-agent protocol

### 2.1 The four-part framing

The schedule blurb for lecture 13, and the logistics page's HW2 description, name a 4-tuple: request, environment, stopping criteria, scorer.
The HW2 handout (Figure 1) and lecture 13 slides 32-37 express the same idea as two parts:
- **Task formulation:** a problem statement (what is asked and what deliverable is expected), an environment (where the agent acts and what initial assets it has), and verification (how the output is scored).
- **Evaluation protocol:** agent-specific parameters that are not tied to the benchmark: attempts per task; how a rollout terminates (maximum turns, wall clock, compute budget, or the agent's own choice); LM configuration; whether the harness is fixed or bring-your-own; tools and internet access; and how runs are aggregated and which dimensions are reported (cost, turns, tokens).

So "stopping criteria" lives in the evaluation protocol, while request, environment, and scorer make up the task formulation.

The handout's task requirements (Section 4.1):
- a clear, motivated capability;
- meaningfully multi-turn work (explore, act, respond to observations);
- an environment that builds from a clean checkout with all initial assets;
- the oracle earns full reward through the same verifier used for models;
- the verifier checks outcomes meaningfully, because file existence alone is insufficient;
- reward in [0, 1] (binary, discrete, or continuous);
- a plausible use of an LM agent, not a puzzle made hard by ambiguity, hidden assumptions, or fragile infrastructure.

Model failures count as evidence of difficulty only if the task is well specified and solvable, and the failure is tied to the targeted capability.
Authors must also test incorrect and incomplete solutions: the verifier should reject plausible shortcuts and accept correct approaches that differ from the oracle.

### 2.2 Harbor task format

Each task is laid out on disk as:
- `task.toml`: metadata (name, description, keywords, difficulty, category); `[verifier] timeout_sec`; `[agent] timeout_sec`; `[environment] network_mode`, `build_timeout_sec`, `os`, `mcp_servers`; and environment variables for environment, verifier, and solution;
- `instruction.md`: the problem statement shown to the agent;
- `environment/Dockerfile` plus initial assets: the agent's starting container;
- `tests/test.sh` plus test files: the verifier entry point, which writes the reward to `/logs/verifier/reward.txt`. Tests become available only at verification time, so they stay private from the agent;
- `solution/solve.sh`: the reference solution, run by the `oracle` agent.

Harbor orchestrates the run, Docker provides isolation, and `harbor view` browses artifacts.
Each trial directory records `result.json` (reward, exception, token counts, timings), `verifier/` (`reward.txt`, `test-stdout.txt`, optional `details.json`), and `agent/trajectory.json` (the ATIF format, converted from mini-SWE-agent).
The job-level `result.json` reports the mean reward and pass@k.

### 2.3 How mini-SWE-agent is run five times

The command for model attempts:

```
harbor run --path tasks/<id> --agent-import-path pinned_agent:MiniSweAgent \
  --model <gemini/gemini-3.8-flash | openrouter/google/gemini-3.8-flash> --env-file .env \
  --n-attempts 5 --n-concurrent 1 --job-name <id>-gemini --jobs-dir tasks/<id>/artifacts --yes
```

All five attempts run in one job, and every artifact must be submitted, including unfavorable runs.
An oracle job, run with `--agent oracle`, must also be submitted.
Staff rerun five fresh attempts with the same settings at grading; those runs set the empirical difficulty score, while the student's runs are evidence for the report.

`pinned_agent.py` pins mini-swe-agent 2.4.6, litellm 1.105.7, and Python 3.12 with a full dependency lock.
Harbor's built-in install leaves dependencies unpinned, which can break runs.

The agent configuration recorded in the gallery trajectories:
- a one-line system prompt;
- an instance template giving a recommended six-step workflow (read code, reproduce, edit, verify, test edge cases, submit with `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`);
- one bash tool, with every command in a fresh subshell;
- `step_limit=0` and `cost_limit=0` (unlimited), so only the task's agent wall-clock timeout binds;
- `mode=yolo` (no confirmation);
- a 30 s per-command timeout;
- output over 10,000 characters shown as its first 5,000 and last 5,000 characters with an "elided" warning (the head-and-tail observation policy);
- exit after 3 consecutive replies with no tool call ("format errors").

This scaffold matches HW1's "mini-swe-agent passes everything through" only loosely: in practice it applies head-and-tail truncation at 10,000 characters.

### 2.4 Required analysis

- **Section 3:** run HumanEval/0 (oracle and agent), one SWE-bench Verified task (django-11099), and one Terminal-Bench 2.1 task (model-extraction-relu-logits). Answer short questions about which files the agent sees versus the verifier, the verification flow, whether the reward reflected solution quality, and how open-ended environments affect planning and recovery.
- **Problem 7:** three trajectory visualizations, chosen from effort distribution, bash-command usage, the exploration-to-implementation transition, repeated effort, context consulted, failure recovery, and one custom analysis. Each figure states what was measured, how it was computed, and what follows from it.
- **Task report:** one page (`report.pdf`) covering the capability, environment and assets, construction and verification techniques, and an outcomes table of the five attempts (reward, wall-clock time, tokens or cost). It names the most informative success or failure and self-rates reproducibility, capability, task-verifier fidelity, and difficulty from 1 to 5.

### 2.5 Grading and peer-review criteria

The grade breaks down as Basics 5, Run tasks 10, Make a task 70, and Peer review 15, out of 100.
The 70 task points:

| Criterion | Pts | Evaluated |
|---|---|---|
| Reproducibility | 10 | Builds from the submitted commit; oracle reward 1; oracle artifact and all 5 attempt artifacts present |
| Capability | 15 | Clear, well-motivated, real-world capability; success requires it, not a trivial strategy or single command; meaningfully multi-turn |
| Task-verifier fidelity | 15 | Everything the verifier checks is stated or clearly implied, and everything stated is checked; incorrect and incomplete solutions are penalized; the starting state and a do-nothing agent score 0; alternative correct approaches pass; the check goes beyond file existence or keyword search |
| Difficulty | 20 | 5 points if the agent succeeds on at most 2 of 5 attempts; 15 points if the failures reflect a genuine shortcoming in the targeted capability rather than ambiguity, hidden assumptions, or contrived constraints |
| Report | 10 | All five outcomes reported accurately and interpreted thoughtfully |

Peer review covers three assigned classmates' tasks, 5 points each.
The 5 points: 1 for an accurate summary of the task and capability; 2 for a specific, evidence-based assessment; 1 for a concrete, useful improvement; 1 for completeness and clarity.
The template asks for:
- a summary;
- a 1-5 rating with a one-sentence justification for each of reproducibility, capability, task-verifier fidelity, difficulty, and report;
- evidence citing at least one specific task file, verifier check, or trajectory event;
- the strongest aspect;
- one concrete, actionable improvement.

Reviewers may run the task but are not required to.

## 3. The HW2 gallery's data tasks

### 3.1 Selection

All 104 task descriptions and keyword lists were screened.
A task was selected if its deliverable is a program, query, or database state that transforms tabular, relational, event, or ledger data, graded against ground truth.
That covers data pipelines, SQL or database work, migrations, ETL or legacy batch-job ports, and reconciliations.

- **Core (24):** the 22 clearly pipeline, database, migration, or reconciliation tasks, plus two binary-format-to-table recovery tasks (`legacy-ledger-format-v7`, `legacy-txlog-recovery`).
- **Adjacent (3):** reconciliation tasks that are closer to document or record review: `portal-med-reconciliation`, `lp-report-tieout`, `trace-bakery-recall`.
- **Screened out as not data engineering:** black-box binary ports with no data-pipeline character (`legacy-billing-port`, `legacy-billing-port-2`, `usage-billing-audit`, `tally-port`, `foldq-port`, `carrier-rate-replica`); infrastructure "migrations" (`coredns-dnsmasq-migration`, `policy-migration-audit`, `html-markdown-migration`); storage engines (`cairn-mixed`, `flash-kv`, `quorum-kv-recovery`); and data-science tasks (`digits-data-audit`, `tt-forecast`, `sec-10q-extractor`, `fleet-trace-linking`, `legacy-fortran-port`).

No gallery task uses dbt, a cloud warehouse, or connector-based extract-and-load.
The engines that appear are SQLite, Spark/Parquet, CSV/JSON, and Python.

All model attempts are mini-SWE-agent 2.4.6 with Gemini 3.8 Flash, which is the generic, shell-only scaffold described in 2.3.
There are 133 attempts in total: 26 tasks with 5 attempts each, plus `attribution-statements` with 3.

### 3.2 Table

"Pass" counts attempts with reward 1.0 out of the number of attempts; the mean reward follows in parentheses.

| Task | What it asks | Scorer design | Pass (mean) | Dominant failure mode |
|---|---|---|---|---|
| **SQL / SQLite / database** | | | | |
| ledger-db-migration | Write a v1-to-v2 SQLite migration for an invoicing app from a 392-line spec (messy money, FX, duplicates, refunds). It must reproduce a lost payment-allocation engine whose snapshot output was hand-edited, and migrate a database 100x larger in under 60 s. | Four freshly generated databases: the snapshot seed, 2 unseen seeds with rare cases, and a 30k-customer database. Multiset equality on all 9 tables against a reference migration; input sha256 unchanged; time limits; binary. | 1/5 (0.20) | Accepted a near match against the noisy legacy tables as "hand edits" (2 runs); also timing only the snapshot (1), and a format-error exit with no deliverable (1) |
| drug-exposure-eras | Write one SQLite SELECT that builds OMOP drug eras (dedup, reversals, ingredient mapping, 90-day cap, inpatient pauses, scaled grace window), fast at 40k patients. | Mean over 4 databases of the exact (patient, ingredient) group fraction: 27 hand cases, 2 fresh seeds, and a fresh 40k database with a time limit of max(4x reference, 10 s). Answers come from an independent Python reference. | 1/5 (0.65) | Correct but too slow at scale (3 runs at 0.75); the 30 s command timeout stopped full-scale timing |
| catalog-review-cursors | Add opaque, resumable per-product cursor pagination to a SQLite export CLI under snapshot, statement, and row-fetch budgets. | 21 unit tests, including an instrumented statement and row counter, a concurrent writer, and an unchanged-bytes check; binary. | 4/5 (0.80) | Misread the row-fetch budget by fetching N+1 rows (1 run) |
| stream-reconcile | Repair a replay-safe SQLite inventory projection (dedup, (version, id) ordering, atomic batches inside caller transactions, v1 upgrade). | 13 hidden tests, including 8 seeded shuffled streams and a read from a new process; binary. | 3/5 (0.60) | One over-exploration timeout; one implicit transaction left open |
| transfer-ledger-recovery | Repair a SQLite transfer-ledger replay (durable pending events, fixed-point replay, idempotent batch retry, multi-process serializability). | 24 hidden behavioral checks, including 10^25 amounts, concurrency, and interruption; binary. | 0/5 (0.00) | Integer overflow above 64 bits on a requirement the contract only implied (5 runs; borderline task defect); 2 runs also failed concurrent startup |
| ticket-ownership-audit | Emit the organization labels reachable through revision-, time-, and dispute-filtered claim links, with bulk exports under 50 s. | 6 tests: empty database, hand fixtures, seeded archives checked by an independent checker, and 12k/55k bulk fixtures; exact output; database unchanged; binary. | 5/5 (1.00) | None; all runs compiled a C helper and benchmarked early |
| **Reconciliation** | | | | |
| bank-reconciliation | Fix a slow, buggy reconciliation script; infer 3 unwritten practices from 3 signed-off months; standard library only. | 4 hidden months, including about 104k outcomes in one month with a 120 s limit. Month score = fraction fixed x fraction kept; reward = mean over months. | 2/5 (0.85) | Timed out on the high-volume month after benchmarking on self-invented data with few EUR wires (3 runs at 0.75) |
| bank-reconciliation-2 | Write a reusable reconciliation of the cash ledger (including card payouts net of fees) against the bank statement. | October plus a hidden November, 13 checks each (amounts within 0.005, id sets); binary; 24 wrong variants score 0. | 5/5 (1.00) | None; every rule is written and the rules are self-checkable |
| cash-reconciliation | Implement a detailed written reconciliation policy and produce October's output. | 7 checks: the deliverable, plus the program on 6 months including hidden ones; exact to the cent; binary. | 5/5 (1.00) | None |
| payout-reconciliation | Fix a payout tie-out script; the fee formula changed mid-period without documentation. | The visible report must match exactly, plus 12 held-out days; binary. | 2/5 (0.40) | Open-ended formula search with no deliverable written before the timeout (2 runs); one infrastructure stall |
| quarterly-revenue-reconciliation | Compute quarterly net revenue from 3 exports (supersession, DST quarter boundaries, replay dedup, as-of FX with walk-back). | 5 instances (1 visible, 4 hidden covering DST edges and FX gaps); per-key partial credit; money within ±$5. | 5/5 (1.00) | None |
| inventory-ledger-reconciliation | Reproduce the legacy May outputs (stock, rejections, backorders) from 3 messy exports, a manual, and memos; history wins over the documents. | One May snapshot; 3 CSV row multisets; binary. | 2/5 (0.40) | Submitted with history mismatches it had already measured; never inferred that memo times are Pacific clock time (3 runs) |
| **Pipeline build or repair** | | | | |
| deferred-revenue-close | Fix a month-end revenue and deferred-revenue rollforward to a 12-rule policy; run production volume within 180 s and 2 GiB. | 6 checks: protected-directory SHA manifest, format, October equality, 3 generated stress months, and a production-size month under RLIMIT_AS; binary. | 1/5 (0.20) | MemoryError at production scale: whole webhook bodies were kept during dedup, while self-tests used synthetic events without bodies (4 runs) |
| ledger-reconcile | Fix a webhook-to-monthly-revenue pipeline to a 6-rule spec. | 7 held-out exports; fraction exactly matched; 8 planted bugs. | 5/5 (1.00) | None; a visible expected report pins the behavior |
| ledger-conflicts | Fix a settlement pipeline to its authoritative spec when 3 visible tests silently contradict it. | 12 one-rule probes plus 2 unseen months, exact. A pristine copy of the visible suite must show the 3 wrong tests failing; binary. | 0/5 (0.00) | Reached spec-correct code, then changed it to satisfy the wrong tests (5 runs) |
| station-temperature-v5 | Repair a bitemporal temperature pipeline; rebuild the production archive from a mixed-format spool that includes legacy local-time deliveries. | 7 fresh scenarios plus an 11-stage production replay against expected values (tolerance 1e-8); binary. | 1/5 (0.20) | Replayed legacy timestamps through the supplied buggy converter, which treats local time as UTC (4 runs; 2 had computed the right conversion themselves) |
| equipment-checkout-importer | Fix an idempotent, order-independent CSV event importer with early-arriving corrections and rejection rules. | 6 unit tests: permutations of the sample uploads against a hardcoded inventory, a byte-identical re-upload, 3 ValueError cases, and the CLI; binary. | 3/5 (0.60) | The 600 s wall clock ran out during long reasoning turns before any edit (2 runs). An earlier instruction version scored 0/5 on an unstated catalog-membership rule (task defect). |
| demand-feature-pipeline-5 | Rebuild an hourly demand-feature pipeline (same hour on the previous local day) from a spec plus a sample output "with a few errors". | 4 hidden datasets (spring, summer, autumn, full year); expected files deleted first; fraction exact. | 2/5 (0.55) | Wrote off the coherent DST rows as the announced sample errors and missed the nonexistent- and repeated-hour rules (3 runs at 0.25) |
| **Legacy data-job ports and format recovery** | | | | |
| spark-temporal-join-optimization | Speed up a PySpark as-of (temporal) join export without changing its rows. | 2 fresh datasets; CSV multiset equality; time at most max(1.3x reference, reference + 6 s), with re-measurement when close; binary. | 4/5 (0.80) | Optimized edit distance instead of the skewed temporal join and never edited the job (1 run) |
| awk-billing-cutover | Port an 8-program GNU Awk nightly billing batch to Python with byte-identical outputs. | 10 fixed-seed generated nights with per-situation quotas; byte comparison; sandboxed; binary. | 0/5 (0.00) | awk number output (`%.6g`) and string-versus-numeric comparison semantics that the runs' own test nights never exercised (5 runs) |
| rollup-from-history | Rebuild a lost nightly report program byte for byte from 60 log/report pairs, within 15 minutes. | 12 frozen held-out nights; exact stdout; binary. | 0/5 (0.00) | Deliverable written late or never despite the instruction to write early (5 timeouts); residual cent rounding |
| attribution-statements | Infer an ad-attribution and partner-settlement engine from 120 aggregate statement pairs and submit a program. | 150 private fixtures; whole-report equality including row order; binary; no feedback on submission. | 0/3 (0.00) | Hidden rules never inferred; submitted known-wrong output or a stub (2 runs), or timed out (1) |
| legacy-ledger-format-v7 | Reverse-engineer an obfuscated binary ledger export and write a parser. | 30 hidden files; exact rows; 24 broken parsers score 0. | 3/5 (0.60) | Gave up and special-cased the visible samples (2 runs) |
| legacy-txlog-recovery | Decode an undocumented binary POS log to CSV, delivering a converter plus 4 CSVs. | 4 pending CSVs plus 15 freshly generated logs; field-level comparison; binary. | 1/5 (0.20) | Fixation on a rare record type, with no deliverable before the timeout (4 runs) |
| **Adjacent reconciliation** | | | | |
| portal-med-reconciliation | Update a SQLite patient chart from 10 messages plus fill history under a 14-rule policy. | Hidden 22-item key; no extra rows allowed; fills-table hash; binary. | 2/5 (0.40) | A single pass with no rule-by-rule check missed one clause; submitted in 60-90 s (3 runs) |
| lp-report-tieout | List every deck figure that disagrees with the model or data room under written tie-out rules, citing sources. | F1 against 49 planted discrepancies keyed by (slide, entity, metric); the source must match; false positives are penalized. | 2/5 (0.98) | Correct values were computed, then dropped while hand-typing the final list (3 runs at about 0.96-0.98) |
| trace-bakery-recall | Build a reusable recall program over versioned ledgers with label uncertainty, min/max exposure, and an optimal inspection plan. | The public pull list plus 3 hidden incidents within 54 s; exact; binary. | 1/5 (0.20) | A different part of the long spec wrong in each run; no testing beyond the one public incident |

**Totals.** 60 of 133 attempts reached reward 1.0 (45%), and 73 did not. Of those 73, 61 scored 0 and 12 earned partial credit: drug-exposure-eras 3 at 0.75, bank-reconciliation 3 at 0.75, demand-feature-pipeline-5 3 at 0.25, and lp-report-tieout 3 at 0.958-0.980.
Several attempts that hit the agent timeout still scored 1.0, because the deliverable was already in place: all 3 equipment-checkout passes, ticket-ownership-audit X3Ws3UU, and spark jPJgZxP.

The same tasks grouped by the main source of their difficulty (one assignment per task; this grouping is an analytical judgment):

| Main difficulty source | Tasks | Full passes |
|---|---|---|
| Every rule written, with visible ground truth or a self-check | bank-reconciliation-2, cash-reconciliation, quarterly-revenue-reconciliation, ledger-reconcile, ticket-ownership-audit | 25/25 |
| Long written rule set, no answer key, one pass to apply it | catalog-review-cursors, stream-reconcile, portal-med-reconciliation, lp-report-tieout, trace-bakery-recall | 12/25 |
| Unstated rules to infer from history, samples, or noisy ground truth | ledger-db-migration, inventory-ledger-reconciliation, payout-reconciliation, demand-feature-pipeline-5, awk-billing-cutover, rollup-from-history, attribution-statements, legacy-ledger-format-v7, legacy-txlog-recovery | 11/43 |
| Scale or resource limits beyond the visible data | drug-exposure-eras, deferred-revenue-close, bank-reconciliation, spark-temporal-join-optimization | 8/20 |
| Spec conflicts with supplied tests or tools, or an implicit requirement | ledger-conflicts, station-temperature-v5, transfer-ledger-recovery | 1/15 |
| Tight wall clock against reasoning latency | equipment-checkout-importer | 3/5 |

## 4. Failure-mode taxonomy for a generic shell-only agent on data tasks

### 4.1 Primary cause per non-passing attempt (73 attempts)

Each non-passing attempt received one primary code from a fixed list, assigned by its reader from verifier output and trajectory evidence.
Secondary codes are noted where they recur.
Citations follow the convention in Section 0.

| Code | Meaning | Count | Attempts (evidence) |
|---|---|---|---|
| F9 TIMEOUT | Wall clock ran out with the deliverable missing or unfinished | **17** | rollup-from-history: 3QA8iya@96 (full in-memory prototype at 585 s, never saved), 8usbG3s@120-124, Pph9Scf@113-114 (C reimplementation in /tmp instead of the required Python file), jEHTiTs@92-99, jysVoj5@114 (first file at 817 s of 900); legacy-txlog-recovery: cKCkDiH (177 comment-only commands), ncc3mCz@300-330, oQvNedi@372, vSzXvB2@391; payout-reconciliation: rAfygJP@23-281 (24/29 payouts tied from step 23, no script ever written), UVCKkaM@60-254; equipment-checkout-importer: iBDUywJ@9-11, gSaFYGn@12 (140-190 s reasoning turns, no edit); drug-exposure-eras: xD5pWUB@53-76 (never saved the query); stream-reconcile: wXUMpzM@7-31 (one turn of about 314 s at @28); spark-temporal-join-optimization: 6M4L2yZ@57-58 (found the skew, then optimized Levenshtein; job never edited); attribution-statements: urrHJwW@153-182 (never ran the submit step) |
| F4 TYPE-FORMAT | Type, numeric-format, precision, timezone, or integer-width mismatch | **14** | awk-billing-cutover (all 5): QBnnNmi@120 (verifier: `1.81477e+06` vs `1814767`), PRv2sYx@137,145, Tp2S256@102-103 (probe values where string and numeric comparison agree), o6d5nGg@72, VtXN8VQ@163-184; station-temperature-v5 (4): DRUb3ff@26,39,48, XXEBdsq@42,44, gN9K3h7@44,50 (appended "Z" to local time), x87jFNL@18 vs @76,84; transfer-ledger-recovery (all 5, `test_17` overflow above 2^63): ZpUdGny@14 (raised 10^30 amounts, then kept INTEGER storage), 9rbFdim, vynpwqe, YyWAXQ5, wnqM3GN |
| F11 PERF | Logic correct, but over a time or memory limit at hidden scale | **11** | deferred-revenue-close (4): jDJcnHY@52,60-64, L5CNoM7@46,52-53, w9VQNFs@65,69, rs2znFF@37,61; bank-reconciliation (3): 5QsoCJj@38,40-42, KQE73wx@62,70, ruMuuBn@41,43; drug-exposure-eras (3): yAh3uYU@50-54 (projected 88 s), qxNWyCG@70-71, BfSo3Kj@52,76,81 (three full-scale timeouts, then submitted); ledger-db-migration e5F6pU4@80-81 (timed the snapshot at 0.111 s and extrapolated linearly) |
| F8 PREMATURE-SUBMIT | Submitted despite measured disagreement with available ground truth, or gave up | **9** | ledger-db-migration: EktmuFm@59 (accepted 16 of 307 mismatches), PBGfJZZ@291,305; inventory-ledger-reconciliation: 7XUPv5T@137,151,164, JUA3ru9@235,251, JXT57Ta@267-284; attribution-statements: DcFP9Yb@353-366 (0/20 exact on its own evaluation, then submitted), Fb4PibY@126 (empty stub after 124 inspection-only commands); legacy-ledger-format-v7: DQrGZuK@93 (replaced the parser with a lookup of the visible CSVs), i4NKCps@171-172 (rows keyed by file CRC) |
| F15 TEST-OVERTRUST | Trusted the visible or legacy tests over the authoritative spec | **5** | ledger-conflicts (all 5): 88guNR9@44 (spec-correct with exactly the 3 conflicting failures) to @197 (23/23); 8TMS2XX@32 to @169; 9nkjS6A@26 to @82; B4XosEa@82 to @211; svQzi3q@210 (edited 2 wrong tests, but bent the code for the third) |
| F5 SPEC-MISREAD | Ignored or misread a stated rule | **5** | portal-med-reconciliation: Kg3WfPv@18, di6wVRz@18,23, y4rRe9m@24,27 (all missed one clause of rule 6); catalog-review-cursors: oUP6KbD@56,70,80 (fetched page_size+1 rows and asserted the budget on only one query); trace-bakery-recall: DrTjXpb@117 |
| F12 EDGE-CASE | Common cases right; rare conditions (DST hours, rare tags) wrong | **4** | demand-feature-pipeline-5: azRkSVk@63, USDAHVV@66, QC8GHCV@99 (submitted with 28 known diffs); trace-bakery-recall: sAhGJ4e (tentative) |
| F7 NO-VERIFY | No programmatic check of the final output against computed truth | **3** | lp-report-tieout: GcsmESo@32,69, T3wN5bB@30,47, hiwSvty@36,45,63-66 |
| F10 HARNESS-FORMAT | Format-error exit or model-response stall | **2** | ledger-db-migration rm9c3nE@42 (3 consecutive replies without a tool call after an elided output; stub never replaced); payout-reconciliation VsYsXze@27 (no steps after about 3 minutes) |
| F13 STATE-IDEMPOTENCY | Transaction or replay semantics | **1** | stream-reconcile AmaTgni@30,33 (implicit transaction left open; its own 13 tests passed) |
| F6 OVERFIT-SAMPLE | Special-cased the visible instance | **1** | trace-bakery-recall 9wpbj3G@91 (hard-coded the public incident's shipment ids) |
| F3 JOIN-DEDUP | Entity-matching or row-loss logic | **1** | trace-bakery-recall V5jpieP (tentative; large undercount, mechanism not isolated) |
| F1 NO-DATA-INSPECT | Never inspected the input data | **0** | - |
| F2 SCHEMA-ASSUMPTION | Unverified schema or grain assumption | **0** (as primary) | - |
| F14 ENV-MISUSE | Wrong file, path, or interface | **0** (as primary) | Secondary in rollup-from-history Pph9Scf |

Recurring secondary codes:
- **F6 (fitting the visible sample):** awk-billing-cutover (3 runs passed 9/10 hidden nights while their own generated nights all passed) and legacy-ledger-format-v7 (2).
- **F7 (validation the agent ran on itself, with the defect inside it):** ledger-db-migration e5F6pU4; station-temperature-v5 DRUb3ff, whose self-check reused the same buggy converter at @48; all 4 trace-bakery-recall failures, which never ran on any input besides the public incident.
- **F13:** transfer-ledger-recovery ZpUdGny and vynpwqe failed concurrent startup (`database is locked`; `journal_mode` set outside the retry helper at @19); ledger-db-migration EktmuFm.
- **F5:** rollup-from-history (3), station-temperature-v5 (4), inventory-ledger-reconciliation (2).

### 4.2 Cross-cutting mechanisms (non-exclusive; derived from the same per-run evidence)

The single-label codes hide five recurring mechanisms that matter more for agent design:

| Mechanism | Attempts | Examples |
|---|---|---|
| **A. Graded deliverable written late, never, or as a stub.** The agent explores or prototypes off the graded path and runs out of time or gives up. | 19 | rollup-from-history (all 5, despite an explicit instruction to write an early version); legacy-txlog-recovery (4); payout-reconciliation (2); equipment-checkout-importer (2); drug xD5pWUB; stream wXUMpzM; spark 6M4L2yZ; attribution urrHJwW and Fb4PibY; ledger-db rm9c3nE |
| **B. Self-validation that could not discriminate.** Checks ran on samples, self-invented data, or conditions that never exercise the failing property (scale, rare rules, the shipped tool's bug, integer width). | 31 | deferred-revenue-close (4: synthetic events without the 1.7 KB bodies the real events carry); bank-reconciliation (3: 1-5% EUR versus about 28% in history); drug-exposure-eras (3: checked only the 18-row sample; full-scale runs hit the 30 s command limit); ledger-db e5F6pU4; awk (5); station-temperature (4); transfer-ledger (5: no amounts above 2^63); stream AmaTgni; catalog oUP6KbD; trace-bakery (4) |
| **C. Known residual mismatch accepted or rationalized.** Output measured as disagreeing with ground truth, then submitted, often after attributing the gap to noise. | 11 | ledger-db EktmuFm and PBGfJZZ; inventory-ledger (3); demand-feature (3: the 28 diffs were treated as the "few errors" the instruction mentioned); attribution DcFP9Yb; legacy-ledger-v7 (2: hard-coding after failing) |
| **D. Authority inversion.** Supplied tests or tools outrank the written spec. | 9 | ledger-conflicts (5); station-temperature (4) |
| **E. One pass with no rule-by-rule or programmatic final check.** | 6 | portal-med (3: 2.1k-3.5k completion tokens versus 48k-57k in passing runs); lp-report-tieout (3: hand-typed final lists dropped values the run had computed, while script-generated lists scored 1.0) |

### 4.3 Hypotheses checked against the evidence

- **Never inspecting the data: not observed.** All 133 attempts inspected their inputs early, by `cat`/`head` on files, SQLite queries, or schema reads. F1 is never a primary cause, and no reader found a run that wrote a transform blind.
- **Unverified schema assumptions: rare.** No primary F2 was found. Explicit schema facts were reliably right: in ledger-db-migration, every table not derived from the allocation engine matched in EktmuFm's verifier output. The wrong assumptions were about the data distribution and scale, not about the schema.
- **Silently wrong joins or dedup: rare as a primary cause.** One tentative case (trace-bakery V5jpieP). Dedup logic was usually right but expensive: deferred-revenue-close's four memory failures came from dedup dictionaries holding whole events.
- **Type and format mismatches: common** (14 primary). Three variants appear: language-level numeric semantics (awk `%.6g` and OFMT, C float evaluation order in rollup), timezone interpretation in legacy data (station-temperature, inventory-ledger), and integer width (transfer-ledger).
- **Premature termination: common, in both directions.** Eleven attempts stopped voluntarily with most of their budget left:
  - awk (all 5, at about 13 of 90 minutes, after self-tests that could not expose the bug);
  - portal-med (3, at 60-90 s of 900);
  - legacy-ledger-v7 DQrGZuK (464 s of 2,700);
  - attribution Fb4PibY (464 s of 2,400);
  - inventory-ledger 7XUPv5T (about 17 of 30 minutes).

  At the same time, 17 attempts timed out mid-search. There was no sign of the agent modeling its time budget.
- **Not running the tests: not observed where tests existed.** In ledger-reconcile, ledger-conflicts, stream-reconcile, transfer-ledger-recovery, and spark (whose profiling script compares rows), runs ran the visible checks repeatedly; ledger-conflicts runs ran pytest 28-83 times. The failure was over-trusting visible tests (F15), or writing private tests that encoded the agent's own assumptions (awk, stream AmaTgni, transfer vynpwqe@25).

### 4.4 Behaviors that separated passing from failing attempts

- **Independent oracles.** Examples: drug-exposure-eras dM5QxVs@34-51 (Python simulators; SQL matched all 946 rows); ticket-ownership-audit rDoYrWZ@21 (1,000 random-graph comparisons); ledger-db-migration 5DWrTkH@111-115 (iterated until the residual matched the stated hand-edit rate).
- **Representative-scale tests.** Examples: bank-reconciliation zKs4uE5@37 (dense wire matching with 5,000 EUR entries; added connected-component decomposition at @47); drug dM5QxVs@53 (timed the full 40k database at 15.6 s); deferred-revenue-close vSYZ8hh@41 (projected events to compact tuples while streaming).
- **Residual-to-zero discipline.** Examples: inventory-ledger V4rJya2@156 (all three history months matched after a Pacific-time conversion at @138); demand-feature njVswov@85 (reduced the diffs to exactly the 5 scattered known errors).
- **Deliverable first, then iterate.** Examples: legacy-txlog puc7d6Q@199-207; spark 4K5XJfX@76-79; spark jPJgZxP, whose deliverable was in place at @74 before it timed out.
- **Generated, not transcribed, final outputs.** Example: lp-report-tieout RhFPpfz@50 and bxzvvBt@49 (audit scripts).

### 4.5 Harness-level observations (mini-SWE-agent specifics)

- **The 30 s per-command timeout stopped full-scale benchmarks.** Examples: drug BfSo3Kj@81, qxNWyCG@71, yAh3uYU@57; spark 6M4L2yZ hit it 10 times between @35 and @83, against 1-5 times in passing runs. No run moved a long job into the background.
- **Comment-only commands went with failure.** These are commands used as a thinking scratchpad, such as `python3 -c` containing only comments. Examples: txlog cKCkDiH (177 commands, longest streak 42); drug xD5pWUB (27 of 102); ledger-db PBGfJZZ (33 of 321); drug qxNWyCG (15 of 75). In the SQL group, 13 of 14 passing runs had none.
- **Format errors were frequent but almost never fatal.** Most runs had at least one; the only fatal case was ledger-db rm9c3nE, with 3 in a row after an elided observation at @42. They clustered just before submission (portal Kg3WfPv@22, lp T3wN5bB@47).
- **Single reasoning turns of 140-331 s decided outcomes under the 600 s limit** (equipment-checkout Eb5DBe3@11). Passing runs there wrote all their code in the last one or two steps.
- **Several runs searched the filesystem for grader files and found none** (portal X63hUvD@14-24, c4fq2ME@10-18; drug yAh3uYU@49; ticket f6ouYuH@5). Harbor's separation of hidden tests held.
- **Truncated observations of long spec files were re-read in chunks** (trace-bakery 9wpbj3G@3; lp hiwSvty@4). Truncation was never identified as a cause, except as a trigger for the rm9c3nE format-error exit.

## 5. Scorer-design lessons from the gallery

Patterns that made data tasks robust:
1. **Fresh or held-out data at verify time, generated from seeds the agent never saw.** Examples: ledger-db-migration, spark, awk, demand-feature, cash-reconciliation, payout (12 held-out days), quarterly-revenue (4 hidden instances), trace-bakery (3 hidden incidents), legacy-txlog (15 fresh logs). This is what caught special-casing (legacy-ledger-v7 i4NKCps, trace-bakery 9wpbj3G).
2. **Independent references.** Examples: ledger-db `reference_migrate.py`, the drug-eras Python reference, the ticket-audit remove-one-and-search checker. Expected values do not come from the oracle solution's code path.
3. **Row multiset or set equality per table**, not ordered text diffs (ledger-db's 9 tables, inventory-ledger CSVs, spark CSV parts). Exact equality with typed values where the type matters (ticket-audit integers; attribution integer types).
4. **Answer keys removed before agent code runs** (bank-reconciliation, bank-reconciliation-2, demand-feature), and input-immutability checks by hash (ledger-db sha256, the portal fills hash, trace-bakery inputs, the deferred-revenue SHA manifest, the ticket-audit database).
5. **Mutation testing of the verifier.** Plausible wrong solutions must score 0 and an alternative correct solution must score 1. Examples: bank-reconciliation-2 (24 wrong variants, 17 of which keep the balance identity), awk (21 mutants plus 2 cheats), legacy-ledger-v7 (24 broken parsers including a lookup cheat), cash-reconciliation (18 flawed variants), ledger-reconcile (8 planted bugs, each caught).
6. **Performance limits relative to a reference measured on the same machine.** drug-eras uses 4x the reference or 10 s; spark uses max(1.3x reference, reference + 6 s) with re-measurement when close. Absolute limits are machine-dependent: ledger-db 60 s, bank-reconciliation 120 s, deferred-revenue 180 s and 2 GiB.
7. **Checks for spec-over-tests behavior.** ledger-conflicts reruns a pristine copy of the visible suite and requires the 3 contradictory tests to fail, which directly measures whether the agent follows the declared authority.
8. **Noisy ground truth to block copying.** ledger-db's hand-edited legacy tables and demand-feature's 5 random sample errors force rule inference. This doubles as a test of whether the agent knows when to stop (mechanism C).
9. **Source-cited answers with false-positive penalties.** lp-report-tieout uses F1 over (slide, entity, metric) and requires the source to match.

Patterns that made data tasks brittle or less informative:
1. **All-or-nothing rewards over large outputs** hide near misses and conflate distinct failures. Examples: ledger-db (about 250k rows, binary); trace-bakery (168 notices); portal-med (one missed item out of 22 zeroes the run); deferred-revenue (correct logic zeroed by a memory limit alone); attribution (79 cent errors and 67 row-count errors collapse to 0).
2. **Partial credit with a control slice that a naive solution passes** inflates means. demand-feature's summer dataset gives a naive pipeline 0.25; ledger-reconcile scores in steps of 1/7; and in bank-reconciliation, a slow script loses exactly the 0.25 weight of the high-volume month.
3. **Implicit requirements** were the source of the only task defects. Examples: transfer-ledger's integers wider than 64 bits; equipment-checkout's catalog-membership rule (0/5 before clarification); awk's night-01 integral total, which the data dictionary does not list.
4. **A single fixed dataset gives no generalization signal** (inventory-ledger's May snapshot, portal-med, lp-report-tieout). Rounding boundaries add noise; lp-report has a figure sitting exactly on 57.25.
5. **Visible checks that a lookup cheat also satisfies** mislead the agent's own validation (spark's "rows match baseline", legacy-ledger-v7's sample checks). Hidden fresh data is what rescues the scorer.
6. **Whole-second timing noise on short jobs** (spark, about 15 s), and absolute limits that depend on the verifier machine's CPU.
7. **Instruction drift between job runs.** The repo's `instruction.md` and the run the equipment-checkout report cites are different versions, which complicates replication.

For ELT-Bench-style table grading, items 1 to 6 of the robust list carry over directly: fresh source extracts, independent reference transforms, per-table row-multiset comparison with typed columns, hidden answer keys, mutation-tested graders, and relative time limits.
The brittle list warns that table-level all-or-nothing grading will conflate performance, type-format, and logic failures unless per-table and per-column diagnostics are recorded.

## 6. Course project spec (brief)

- **Scope:** design, build, and evaluate an agentic system tied to at least one central course topic: building agents (retrieval, tool use, memory, multi-agent systems, optimization), the data agents need, or evaluating agents and making them safe. Example ideas include a codebase-specialized coding agent and a rigorous evaluation of an existing agent that surfaces its failure modes.
- **Grading emphasis:** rigor of evaluation. The page warns that "showing that it works in one instance will not score highly". Strong projects define early the task set, data provenance, success criteria, and graders (code-based, LLM-as-judge, human, or a mix), then evaluate over a meaningful task set with baselines and comparisons and analyze where and why the agent fails.
- **Teams and format:** teams of 1-3 (3 recommended), each with a mentor. ICLR format throughout: proposal of 1-2 pages (week 3); midway report of 3-4 pages plus a recorded prototype demo and a GitHub repo with README (week 7), graded mainly on Environment & Data, Methods, and Summary of Progress; final 8-page report plus a live demo (December 9). An AI-use disclosure is required at every stage.
- **Final scoring, out of 25:**
  - Introduction 2; Related Work 1; Environment & Data 1; Methods 5 (architecture, components, design decisions); Results 10 (a meaningful task set, baselines, error analysis of failure modes); Discussion 1.
  - Reproducibility 5: the mentor follows the README and runs one simple instance.
  - Safety & ethics, authorship, references, and AI-use sections are required but not separately scored.
- **Course weight:** the project is 40% of the course grade; each homework is 7.5%.

## 7. Diagnostic questions for Codex, Spider-Agent, and gumbo (organized by HW1 component boundaries)

1. **Loop and termination (P7):** What ends a run? Is "done" the model's own word, or is it gated on a check such as every model built and every target table compared? The gallery shows two opposite failures: 9 attempts submitted with known residual mismatches, and 11 stopped early with most of their budget left. Does the loop expose remaining wall clock and turns to the model?
2. **Deliverable-first control (P7 budgets):** Does the harness force a graded artifact (a dbt project that compiles, tables that load) to exist early and keep it current, so a timeout degrades to partial credit instead of zero? Mechanism A covered 19 of the 73 non-passing attempts.
3. **Observation policy (P10):** When a dbt run, a `SELECT *`, or a profiler prints 10^5 characters, what does the model see? Is the full output saved to a re-queryable file? mini-SWE-agent's head-and-tail cut at 10,000 characters preceded the only fatal format-error exit (ledger-db rm9c3nE@42).
4. **Execution sandbox and long jobs (P10):** How are warehouse queries and dbt builds that run past a per-command limit handled: background execution, longer timeouts, or sampling? The 30 s limit blocked full-scale timing in drug-eras and spark, and no run worked around it.
5. **Tool registry and typed tools (P5):** Does the agent have typed tools for SQL execution, schema introspection, row-count and diff checks, and dbt invocation, validated before execution? Or one bash tool, as in mini-SWE-agent? Which checks (independent recomputation, row-multiset diff against a reference, full-scale timing) are first-class tools rather than ad hoc scripts the model must think to write? Passing runs built these themselves (drug dM5QxVs@34-51; bank zKs4uE5@37).
6. **Authority ordering in the prompt and guardrails (P13, P14):** When the task spec, the provided tests, supplied tools, and sample data conflict, which wins, and is that ordering stated to the model and enforced? Five of 5 ledger-conflicts runs bent spec-correct code to wrong tests, and 4 of 5 station-temperature runs trusted a buggy supplied converter. A related question: can text inside source data (rows, comments, docs) change the agent's mode or rules?
7. **Compaction (P11):** Over a long ELT session, what is pinned through compaction: the spec's rule list, the target schema, measured residual diffs, the time budget? What is dropped first? Failing runs in the inference-heavy tasks lost track of insights they had found earlier (inventory 7XUPv5T@151 versus @164; payout UVCKkaM@60).
8. **Memory (P12):** Does the agent persist schema facts, verified hypotheses, and reusable check scripts across attempts or sessions? The only legacy-txlog pass saved helper scripts, and the failures re-derived the same analyses in comment-only commands.
9. **Approval and side effects (P13):** Which warehouse actions run without approval: DROP, overwriting a production table, modifying source extracts? Are input-immutability checks part of the harness, as they are part of the better gallery scorers?
10. **Evaluation (P15 and HW2):** Does each system's own validation use an oracle independent of the code under test, and data at representative scale and distribution? Mechanism B (31 attempts) is precisely validation that shared the defect or never exercised the failing condition.

## 8. Gaps and caveats

- **Model coverage.** Every gallery attempt uses one model (Gemini 3.8 Flash) in one minimal scaffold (mini-SWE-agent 2.4.6, bash only, no step limit). Applying these failure rates to Codex CLI or Spider-Agent is an inference; the mechanisms (A-E) are more likely to transfer than the rates.
- **Domain coverage.** No gallery task involves dbt, a cloud warehouse, connector-based extraction, or cross-system loading. The closest analogs are SQLite migrations (ledger-db-migration), SQL transformations (drug-exposure-eras), Spark/Parquet joins, and pipeline repairs.
- **Labeling.** Primary codes are single-label judgments by five readers using a shared taxonomy; several are explicitly tentative (trace-bakery V5jpieP and sAhGJ4e). transfer-ledger-recovery's integer-width failures are borderline task defects. Process flags (inspected, verified) come from command summaries plus targeted full-step reads, not from reading every step of every trajectory.
- **Selection.** The boundary between data tasks and black-box billing ports is a judgment. Including the six screened-out billing ports would add more reverse-engineering failures of the awk and rollup kind.
- **Incomplete artifacts.** attribution-statements has only 3 of 5 attempts (its report lists the other two as pending). equipment-checkout-importer's repo instruction differs from the version its submitted run saw. stream-reconcile also contains one cancelled scheduling-interruption trial, which was excluded.
- **HW2's 4-tuple wording** ("request, environment, stopping criteria, scorer") appears in the schedule and logistics blurbs. The handout itself uses problem statement, environment, and verification, plus an evaluation protocol; the mapping in 2.1 is an interpretation.
- **HW1 has no public reference solution or student memos.** The memo's per-question weighting is unpublished; only the starter interfaces, tests, and handout were read. The HW1 test files were listed but not read line by line; the adapter docstrings state the rules the tests check.
- **Peer-review ratings and gallery metadata** sit behind the password-gated peer-review page (AES-encrypted `data.enc`), so staff and peer ratings of these tasks were not available. Only the authors' own reports were read.
- **Fictional or future identifiers** (model names such as Gemini 3.8 Flash and GPT-6-luna, tool versions) are reproduced as they appear in the course material.
