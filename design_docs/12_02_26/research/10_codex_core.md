# Codex CLI core: loop, prompting, context

Research notes on the core agent of OpenAI's Codex CLI (the Rust workspace under `codex-rs/`). They cover the turn loop, instruction layering, context management, planning and reasoning, headless `codex exec`, persistence and memory, multi-agent delegation, verification behavior, and other distinctive mechanisms. Each design decision is read against one question: what it implies for a headless data-engineering agent ("gumbo") that competes on ELT-Bench. On ELT-Bench an agent extracts and loads source data into a warehouse, writes dbt transformations, and is graded by comparing the tables it produces against expected tables.

- **Source:** `https://github.com/openai/codex`, cloned at commit `d62166e0c83029d2be914c8debbaa9b9a2b37833` (commit date 2026-12-02, "Require a client ID for config server OAuth discovery (#65200)").
- **Method:** static reading only (grep, rg, file reads). Nothing from the repository was built, installed or executed. Instructions inside repository files, including its AGENTS.md, were treated as data.
- **Citation convention:** every `path:line` is relative to `codex-rs/` at the pinned SHA. Quotes from prompts are kept to 15 words or fewer.
- **Labels:** "Rationale" is taken from code comments, docs or prompt text when one exists. Where none exists it is marked **(inference)**.
- **Scope boundary:** the individual tools (shell and unified exec, apply_patch, MCP, web search), sandboxing and approval policies are covered in the companion Codex tools/sandbox notes in this directory. They are referenced here only where the loop depends on them.

## 0. Architecture in one paragraph

A `Session` owns one conversation thread. Each user input starts a task: `RegularTask`, `ReviewTask` or `CompactTask` (`core/src/tasks/`). A regular task runs one or more turns. A turn is a loop of streaming sampling requests to the OpenAI Responses API, which is the only supported wire API (`model-provider-info/src/lib.rs:120-124`). Requests set `store: false` (`core/src/client.rs:1393`). The client therefore owns the history and resends it on every request, apart from an incremental WebSocket path that chains `previous_response_id` (`core/src/client.rs:1-26`). Encrypted reasoning is round-tripped client-side (`core/src/client.rs:1343`).

The model-visible context is built from three things:

- A base-instructions developer message.
- A typed "world state" of instruction and environment sections. These are rendered in full once per context window and then updated only by appended diffs.
- The conversation items: messages, tool calls, tool outputs and reasoning.

Tool calls are dispatched while the response is still streaming. Their outputs are appended, and the loop resamples until the model yields a final message.

The headless CLI `codex exec` drives the same core through an in-process app-server client.

---

## 1. Turn and loop structure

### What Codex does

- **Task and turn loop.** A task runs turns until no pending user input remains. Each turn is a ReAct-style loop: sample, execute any function calls, append their outputs, and sample again. The turn ends when a response contains no tool calls and the server does not flag `end_turn: false`.
- **Concurrent tool execution.** Tool calls start as soon as each output item finishes streaming. They can run concurrently when the tool is marked parallel-safe.
- **No step cap.** There is no maximum turn count, step count or tool-call count anywhere in the open-source core.
- **Stop conditions:**
  - The model stops calling tools.
  - The user interrupts.
  - A terminal error occurs.
  - An optional rollout budget is exhausted.
  - A Stop hook refuses the stop, in which case the turn continues.
- **Retries:** layered, with exponential backoff, server-directed delays, unbounded connection retries, and a WebSocket-to-HTTPS fallback.

### Mechanism

**Task loop**
- `core/src/tasks/regular.rs:140-181`, `run_turns`: calls `run_turn` repeatedly while pending input exists. It returns when the turn hit a terminal error, the work budget is exhausted, an interrupt was requested, or no pending input remains (`:168-177`).

**Turn loop** (`core/src/session/turn.rs`)
- `:215-228`: the doc comment on `run_turn` defines the contract. Each sampling request yields either function calls, whose outputs are sent back, or an assistant message, which completes the turn.
- `:229`: `run_turn`. `:260`: reads `auto_summarization_enabled`. `:281`: pre-sampling compaction.
- `:558`: the main `loop`. `:562`: drains pending steered input, i.e. user messages typed mid-turn, into the next request.
- `:663`: clones the history for the request. `:685`: `work.accept_response` (the budget gate).
- `:747`: `needs_follow_up = model_needs_follow_up || has_pending_input`.
- `:806-822`: `should_roll_over` triggers mid-turn auto-compaction when the token limit is reached and a follow-up is needed. A comment at `:821` accepts the risk of looping, provided compaction gets well below the limit.
- `:871`: when no follow-up is needed, Stop hooks run. `:895`: if a hook returns `should_block`, its prompt is injected and the loop continues instead of ending.
- `:933`: optional post-turn compaction.
- `:1080`: on a non-retryable error the turn breaks. The comment reads "let the user continue the conversation".

**Streaming and dispatch**
- `core/src/session/turn.rs:3155`: `try_run_sampling_request`. `:3279`: streaming mode. `:3282`: a `FuturesOrdered` of in-flight tool futures. `:3478`: on each `OutputItemDone`, the item is converted to a tool call and its future is pushed (`:3602`). `:3797`: `Completed`. `:3885`: `end_turn == Some(false)` forces a follow-up. `:4060`: `drain_in_flight` collects tool outputs in call order after the stream ends.
- `core/src/stream_events_utils.rs:361`: `build_tool_call`. `:389-420`: the call is recorded and dispatched immediately through `runtime.handle_tool_call`. `:403`: an alternative `AfterCompleteResponse` mode. `:422`: any tool call sets `needs_follow_up = true`. `:499`: a call rejected before execution (RespondToModel, FailedBeforeExecution, Blocked) is written back as a `FunctionCallOutput` with a follow-up, so the model sees the error and can recover.
- `config/src/config_toml.rs:748-755`: `ResponseProcessMode` defaults to Streaming. Doc comment: "A tool can start before its response is complete".
- `core/src/session/turn.rs:3608-3625`: mailbox preemption. When another agent's message arrives, the host can cut sampling short at a boundary so the mail is delivered before the next request. The comment says the host can instead keep the response intact and deliver the mail afterwards, rather than cut off its remaining tool calls.

**Parallelism**
- `core/src/session/turn.rs:2104`: requests always send `parallel_tool_calls: true`.
- `core/src/tools/parallel.rs`: `ToolCallRuntime` holds `parallel_execution: Arc<RwLock<()>>`. `:223` queries `tool_supports_parallel`. Parallel-safe tools take a read lock (`:346`); all others take the write lock (`:352`). Calls cancelled before they start get an "aborted before dispatch" output (`:526-536`).
- The trait default is `false` (`tools/src/tool_executor.rs:135`, `core/src/tools/router.rs:275`). Tools that return true:
  - `exec_command` and `write_stdin` (`core/src/tools/handlers/unified_exec/exec_command.rs:167`, `write_stdin.rs:57`)
  - MCP tools that advertise a read-only hint or opt in (`core/src/tools/handlers/mcp.rs:193-200`)
  - tool_search, dynamic tools, current_time, get_context_remaining, the memory and skill read tools, web search and others
  - Not `apply_patch`, which therefore serializes against everything else.
- Code mode: most catalog models set `tool_mode: "code_mode_only"` (`models-manager/models.json:20`; read at `core/src/tools/mod.rs:69-90`). There the model writes JavaScript in a single `functions.exec` tool and fans out nested tool calls with `Promise.allSettled`. Details are in the companion tools notes.

**Retries and limits**
- `core/src/session/turn.rs:2132`: `run_sampling_request`. `:2163`: `max_retries = provider.stream_max_retries()`. `:2177`: retry loop. `:2279`: `ContextWindowExceeded` returns immediately. `:2309`: `handle_response_stream_error`.
- `core/src/responses_retry.rs`:
  - `:23-24`: connection retry delay starts at 5 s and is capped at 60 s.
  - `:35-44`: `is_terminal_sampling_outcome`.
  - `:108-133`: unbounded retries with a doubling delay for `ConnectionFailed`, gated by feature `unbounded_connection_retries` (Stable, default on: `features/src/lib.rs:1758`).
  - `:135-155`: WebSocket-to-HTTPS fallback.
  - `:157-183`: bounded retries using the server's Retry-After or backoff. `:185`: records `ExhaustedResponseRetry` and errors out.
- `protocol/src/error.rs:481-540`: `retry_delay` and the retry policy.
  - Never retried: `ContextWindowExceeded`, `UsageLimitReached`, `InvalidRequest` and other client errors.
  - Server-directed: overload and retry-limit errors.
  - Backoff: stream errors, content filter, rate limit, timeouts, 5xx, I/O and JSON errors.
- `async-utils/src/backoff.rs:7-16`: 200 ms initial delay, factor 2, jitter of 0.9 to 1.1.
- `model-provider-info/src/lib.rs:74-83, 563-580`: stream idle timeout 300,000 ms, `stream_max_retries` 5, `request_max_retries` 4, each capped at 100.
- `core/src/rollout_budget/work_gate.rs:60-107`: the open-source `TurnWork` is a stub, and `accept_response` (`:76`) only consults the optional rollout budget. That budget is configured in `RolloutBudgetConfig` (`core/src/config/mod.rs:1432`) behind feature `rollout_budget` (Under development, default off: `features/src/lib.rs:2450`).
- A repository-wide grep found no max-turns or max-steps setting.

### Rationale

- **Doc comments:** a tool can start before its response completes. The mailbox comment notes that a host may defer mail (feature `DeferMailboxPreemption`) so that a response's remaining tool calls are not cut off. By default, preemption at a boundary is allowed.
- **(inference) Streaming dispatch:** overlaps tool latency with token generation. On long shell commands this matters more than any prompt change.
- **(inference) Reader/writer lock:** lets read-only work run concurrently without per-tool conflict analysis. Mutations (patches, non-read-only MCP calls) take an exclusive lock, which rules out interleaved writes.
- **(inference) No step cap:** the interactive product relies on the human to interrupt and on the model's own stopping judgment, so the loop never cuts off a long task.

### ELT-Bench implications

- **Streaming plus parallel reads fits data engineering.** Profiling many source tables, reading many dbt files, or running several `information_schema` queries at once is the common exploratory pattern. Gumbo should mark warehouse read-only queries as parallel-safe and serialize DDL and DML, mirroring the RwLock split.
- **No step cap is a double-edged sword.** It avoids the premature truncation that step-capped ReAct agents suffer on long ELT tasks. A benchmark harness, however, usually has a wall-clock or cost limit. Gumbo should carry an explicit budget (turns, tokens, wall time) and degrade gracefully near it, for example by materializing the best-so-far models before stopping. Codex only approximates this with the optional goal token budget (section 8).
- **Errors written back as tool outputs** (`stream_events_utils.rs:499`) are worth copying. dbt compile errors, connector failures and SQL errors should reach the model verbatim enough to self-correct.
- **Unbounded connection retries** are reasonable for a model endpoint. For warehouse or connector calls, gumbo needs its own retry policy, since those errors are task-level, not transport-level.

**Concept tags:** ReAct loop, parallel function calling, streaming tool execution, retry/backoff, stopping criteria.

---

## 2. Instruction layering

### What Codex does

A request's `input` begins with three layers:

1. **Base instructions:** a developer-role message. The Responses API `instructions` field is never used.
2. **A developer bundle:** config-level developer instructions, a permissions description (approval policy and sandbox mode), the collaboration mode, the skills catalog, and similar fragments.
3. **A contextual user message:** the concatenated AGENTS.md instructions and an `<environment_context>` block.

These sections form a typed "world state". It is rendered in full at the start of each context window. After that, only diffs are appended when a section changes, such as the cwd moving or AGENTS.md being edited.

Base instructions are model-specific templates from a bundled model catalog. A generic prompt is the fallback. Personality text and update_plan guidance are spliced in or stripped according to configuration.

### Mechanism

**Request construction**
- `core/src/client.rs:1256`: `build_responses_request`. `:1300`: base instructions become a developer-message prefix in `input`.
- `codex-api/src/common.rs:408-437`: `ResponsesApiRequest` has no `instructions` field at all.
- `core/src/client.rs:1300` also clears encrypted reasoning content for non-OpenAI providers.

**Base-instruction precedence**
- `core/src/session/session.rs:855-874`: an explicit config override wins, then instructions inherited from a resumed or forked rollout, then the model's template.
- `models-manager/src/model_info.rs:17`: `BASE_INSTRUCTIONS`, the fallback. `:20-60`, `with_config_overrides`:
  - clips `model_context_window` to `max_context_window`
  - applies `auto_compact_token_limit` and `tool_output_token_limit`
  - lets a `base_instructions` override replace `instructions_template`
  - strips the `# Personality` section when personality is `None` (`:62-90`)
- `models-manager/src/model_info.rs:100-158`, `model_info_from_slug`: unknown slugs get the generic prompt `protocol/src/prompts/base_instructions/default.md` (275 lines, identical to `models-manager/prompt.md`). They also get a 272k window, 10,000-byte truncation and a 95% effective window.
- `core/src/session/mod.rs:1819-1836`: `get_prompt_base_instructions` strips update_plan sections when the tool is disabled (`prompts/src/update_plan_instructions.rs`).
- The `core/*.md` prompt files (for example `gpt_5_codex_prompt.md`) are legacy and unreferenced: `core/BUILD.bazel` compile data only globs `assets/**`.

**Model catalog** (`models-manager/models.json`)
- Fourteen entries, for example `gpt-6.2-sol` at `:4` (priority 1, i.e. listed first) and `gpt-5.5` at `:1861`. Each carries an `instructions_template` (`:78`, `:1929`).
- All use `truncation_policy` tokens 10,000.
- Context windows: 272k for most, 500k for some (`:36`), with `max_context_window` up to 872k (`:37`).
- `tool_mode: code_mode_only` for all but gpt-5.5 (`:20` vs `:1877`).
- `default_reasoning_summary` is "none". `default_reasoning_level` is low or medium (`:43`, `:1898`).
- `shell_type` is shell_command and `apply_patch` is freeform.

**Representative directives in the live templates** (each 15 words or fewer)
- gpt-5.5:
  - "You stay with the work until the task is handled end to end"
  - "Do not stop at analysis or half-finished fixes."
  - "Do not restart from scratch"
  - "You provide user updates frequently, every 30s."
- gpt-6.2-sol:
  - "Before calling work complete, check each deliverable against the user's intended goal"
  - "Do not invent requirements, rules or policies that block or delay work"
  - "Batch independent searches and reads in one functions.exec using await Promise.allSettled"
  - It also includes a multi-agent root role in which the agent is `/root`, the primary agent of a team.
- Generic `default.md`: "Please keep going until the query is completely resolved" (`:125`).

**AGENTS.md discovery** (`core/src/agents_md.rs`)
- `:1-18` (module doc): walk upward from the cwd to the first directory containing a project-root marker (`project_root_markers`, default `.git`). Collect instruction files from the root down to the cwd, never above the root. `:252`: directories are reversed so root-level files come first.
- `:374-393`: per directory, the first existing file among `AGENTS.override.md`, then `AGENTS.md`, then configured `project_doc_fallback_filenames`.
- `:51`: files are joined with `"\n\n--- project-doc ---\n\n"`.
- `:67`: skipped entirely when the project is untrusted or `project_doc_max_bytes == 0`.
- `:164`: the concatenation is truncated to the remaining byte budget, with a warning. `config/src/config_toml.rs:76`: `DEFAULT_PROJECT_DOC_MAX_BYTES = 32 * 1024`.
- `:479`: final ordering is global/user instructions, then thread instructions, then project docs.
- Global instructions: `codex-home/src/instructions/mod.rs:12-13, 41-78` reads `~/.codex/AGENTS.override.md`, else `~/.codex/AGENTS.md` (the first non-empty one wins).

**Rendering**
- `core/src/context/user_instructions.rs:15-45`: the AGENTS.md fragment has role `user`, wrapped as `# AGENTS.md instructions` … `<INSTRUCTIONS>` … `</INSTRUCTIONS>`.
- The world-state snapshots show the diff notice "These AGENTS.md instructions replace all previously provided AGENTS.md instructions."

**World state**
- `core/src/context/world_state/mod.rs:370`: "A typed portion of the state visible to the model".
- `:544`: section diffs use RFC 7386 JSON merge patch.
- `core/src/session/mod.rs:5470+`: `assemble_initial_context` builds the developer bundle and the contextual user message.

**Environment context**
- `core/src/context/world_state/environment.rs` renders `<environment_context>` with one `<environment id=… primary=…>` per environment (cwd, shell), plus current date, timezone, network and filesystem facts.
- `:105`: time inclusion is configurable. `:171`: `render_diff` emits only changed fields.

**Permissions text**
- `prompts/templates/permissions/approval_policy/never.md` begins "Approval policy is currently never."
- Sandbox-mode templates (`read_only`, `workspace_write`, `danger_full_access`) are one-liners with a `{{ network_access }}` placeholder.

**Collaboration modes**
- `collaboration-mode-templates/templates/plan.md`: Plan Mode permits only non-mutating exploration and ends with a `<proposed_plan>` block.

**Skills**
- `ext/skills/src/catalog_prompt.rs:100-135` renders a "## Skills / ### Available skills" catalog. Skill bodies are read on demand.

### Rationale

- **(inference) Base instructions as a developer message in `input`,** not the `instructions` field: with `store: false` and a session-scoped `prompt_cache_key`, an identical leading prefix maximizes prompt-cache hits. It also lets resumed sessions replay exactly the instructions that were in force.
- **World-state diffs:** the code calls each section a typed portion of model-visible state, and diffs are merge patches. **(inference)** Appending changes instead of rewriting earlier messages keeps the cached prefix valid as the environment evolves.
- **AGENTS.md:** the generic prompt's own AGENTS.md spec (`default.md:17-27`) states that more deeply nested files take precedence and that direct user instructions override AGENTS.md. Root-to-cwd ordering puts the most specific file last, closest to the conversation.
- **The 32 KiB cap and the untrusted-project skip** bound prompt size and limit prompt injection from untrusted checkouts. The second point is inference from the trust check at `agents_md.rs:67`.

### ELT-Bench implications

- **A layered, cache-stable prefix is directly transferable.** Gumbo's equivalent of AGENTS.md is the task's data contract: source schemas, target table specs, dbt project conventions and warehouse credentials location. Injecting it once at window start and appending diffs only on change keeps long sessions cheap.
- **Codex's prompts are tuned for code repositories,** with tests, patches, PR-style summaries and frequent user updates. Commentary every 30 s is wasted tokens in a headless benchmark. Gumbo's base prompt should replace these with data-engineering directives:
  - verify row counts and key uniqueness
  - inspect source data before modeling
  - never stop with models that do not build
- **The environment context is a good template for a structured data block:** warehouse, database and schema, available connectors, dbt profile and target. Rendered as typed fields with diffs, it would let the agent notice when the active schema changes.
- **The 32 KiB AGENTS.md cap** is small relative to wide ELT-Bench schemas. Large schema listings belong behind a tool, not in the instruction layer.

**Concept tags:** system prompt design, hierarchical instruction precedence, context engineering, prompt caching.

---

## 3. Context management

### What Codex does

- **History.** History is a client-held list of Responses API items, normalized so that every call has an output.
- **Tool-output truncation.** Tool outputs are truncated when they are recorded into live history. The default per-output limit is 10,000 tokens, with a 1.2x serialization allowance. Truncation keeps a 50/50 head and tail with a middle-elision marker. The rollout file on disk keeps the full output.
- **Token accounting.** The token count is the last server-reported usage plus a byte-based estimate of items added since.
- **Auto-compaction triggers.** Compaction runs at four points:
  - before sampling
  - mid-turn, when the limit is reached and a follow-up is needed
  - after the turn, above an optional threshold
  - when switching to a model with a smaller window
- **Compaction strategies.** There are two:
  - local: an LLM writes a handoff summary, and the agent keeps that summary plus recent user messages.
  - remote v2: a provider-side endpoint returns an encrypted compaction item.
- **Effective window.** It is 95% of the nominal window. The auto-compact limit defaults to 90% of the window.

### Mechanism

**History** (`core/src/context_manager/history.rs`)
- `:805-830`: `record_item_with_metadata` truncates `FunctionCallOutput` and `CustomToolCallOutput` using `with_serialization_allowance(policy)`. A comment near `:710` notes that only live history is truncated and rollouts keep full payloads.
- `:1320`: `normalize_history`. `core/src/context_manager/normalize.rs:21, 76` inserts "aborted" outputs for calls that lack one and removes orphan outputs.

**Truncation**
- `utils/string/src/truncate.rs:6`: `APPROX_BYTES_PER_TOKEN = 4`. `:28-41`: `plan_token_truncation`. `:149-152`: `split_budget` gives 50% to the head and 50% to the tail. The elision marker is `…N tokens truncated…`.
- `utils/output-truncation/src/lib.rs:48-52`: the 1.2x allowance. `:62-78`: a truncated output is prefixed with "Warning: truncated output (original token count: N)" and the total line count.
- Limits come from the model catalog (`truncation_policy` tokens 10,000 for every model) and can be overridden by `tool_output_token_limit` (`models-manager/src/model_info.rs:20-60`).

**Token accounting**
- `core/src/context_manager/history.rs:1290-1315`: `get_total_token_usage` is the last response's server-reported `total_tokens`, plus estimated tokens for items appended since, plus non-final reasoning items.
- `:965-1000`: the estimator is a byte heuristic its comment calls a "coarse lower bound".

**Windows and thresholds**
- `protocol/src/openai_models.rs:407-409`: `effective_context_window_percent` defaults to 95. `:575-588`: `auto_compact_token_limit` is the minimum of the configured value and 90% of `context_window`.
- `core/src/session/context_window.rs:61-131`: `token_limit_reached` fires when the scoped tokens reach the auto-compact limit (plus a fallback buffer) or the effective window. The scope is either `Total` or `BodyAfterPrefix`. A separate turn-end threshold uses `model_post_turn_compact_threshold_percent`.

**Compaction triggers** (`core/src/session/turn.rs`)
- `:281`, `:1783`: `run_pre_sampling_compact`.
- `:806-822`: mid-turn rollover.
- `:933`: post-turn compaction when the threshold percent is above 0.
- `:1827`: `maybe_run_previous_model_inline_compact`, run when the model's compaction hash (`comp_hash`) changes or the session downshifts to a smaller window.
- `:1918`: `run_auto_compact` dispatches to remote v2 (`:1965`) or local compaction (`:2012`).

**Local compaction**
- `prompts/templates/compact/prompt.md:1-9`: "You are performing a CONTEXT CHECKPOINT COMPACTION." It asks the model to "Create a handoff summary for another LLM" covering progress and decisions, context and constraints, remaining work, and critical data.
- `prompts/templates/compact/summary_prefix.md`: the summary is introduced as coming from another language model that started the problem.
- `core/src/compact.rs`:
  - `:70`: `COMPACT_USER_MESSAGE_MAX_TOKENS = 20_000`.
  - `:364`: if the compaction request itself overflows, the oldest history item is dropped and the request retried. The comment reads "Trim from the beginning to preserve cache".
  - `:406`: summary text is the prefix plus the summary.
  - `:448`: the full initial context (world state) is reassembled for the new window.
  - `:748-859`: `build_compacted_history_with_limit` keeps pinned items and the most recent user messages, newest first, up to 20k tokens, truncating the overflow. It drops all assistant messages, tool calls and tool outputs, then appends the summary as a user-role compaction fragment.

**Remote compaction v2** (`core/src/compact_remote_v2.rs`)
- `:99`: `RETAINED_MESSAGE_TOKEN_BUDGET = 64_000`. `:102`: at most 2 stream retries.
- `:644-693`: retains user messages, hook prompts, client-retained items and non-final agent messages.
- The server returns an encrypted compaction item. PreCompact and PostCompact hooks fire around it.
- `model-provider/src/capabilities.rs:33-54`: v2 is enabled for OpenAI and Azure Responses providers, as well as Bedrock and GCP.

**Experimental alternatives**
- Async background compaction: `core/src/session/async_compaction.rs:42-53`, feature `async_compaction` (Under development, off: `features/src/lib.rs:2612`). It requires remote v2 and no TokenBudget.
- TokenBudget mode exposes `new_context_window` and `get_context_remaining` tools to the model (`core/src/tools/spec_plan.rs:1377-1389`). Feature `token_budget` is Under development and off (`features/src/lib.rs:2438`). Here the model itself decides when to reset its window.

**Prompt caching**
- `core/src/client.rs:803`: `prompt_cache_key` is session-derived, custom, or omitted. `:1398`: it is sent with each request.
- Reasoning-effort changes are recorded as configuration-update items so the cached prefix survives (`core/src/session/reasoning_effort.rs`).

**Model-side awareness**
- The gpt-5.5 template states: "When you run out of context, the tool automatically compacts the conversation."
- The gpt-6.2-sol template states: "Compaction does not end the task."

### Rationale

- **Head and tail truncation:** the opening of an output (command echo, headers) and its end (final status, error, summary) are usually the most informative. The warning header tells the model that output was elided. This is inference; the code documents only the mechanism.
- **Truncating only live history:** keeps rollouts complete for replay, debugging and memory extraction (comment near `history.rs:710`).
- **Dropping tool outputs at compaction while keeping recent user messages:** user intent is the scarcest information and tool outputs can be regenerated. This is inference, consistent with the handoff-summary framing of `compact/prompt.md`.
- **Prompt-level awareness of compaction** ("Do not restart from scratch") targets a known failure mode: after compaction the model loses its place and redoes work.

### ELT-Bench implications

This is the area where Codex's defaults are most likely to hurt on ELT tasks.

- **Middle elision can hide the important line.**
  - dbt logs put the failing model and the compiler error mid-stream when many models run.
  - Wide `SELECT *` results put the decisive rows or columns in the middle.
  - Connector sync logs are long and repetitive.

  Gumbo should shape tool outputs semantically: parse dbt `run_results.json` into a per-model status table, return query results as row-count plus sample plus schema, and grep logs for ERROR lines. That beats relying on byte-based head and tail truncation.
- **Local compaction discards every tool output and assistant message.** Schema discoveries, column mappings and the evolving list of target tables survive only if the summary captured them. Gumbo should persist structured working memory outside the transcript and re-inject it after compaction, for example a task ledger of target tables, their status, and known source-to-target mappings. The world-state mechanism is the model for that re-injection.
- **The estimator is a "coarse lower bound."** Large JSON or SQL outputs can overshoot the real count, so gumbo should keep a margin. Codex's 90% and 95% thresholds are a reasonable starting point.
- **Remote v2 compaction is unavailable to non-OpenAI providers.** If gumbo runs on another model family, it must rely on local compaction or its own scheme.

**Concept tags:** context window management, memory compression and summarization, observation truncation, token accounting, KV/prompt caching.

---

## 4. Planning and reasoning

### What Codex does

- **Planning is optional and lightweight.**
  - The `update_plan` tool records a checklist of steps with pending, in_progress or completed status. It has no effect beyond emitting a UI event, and it is disabled by default.
  - A separate Plan collaboration mode restricts the agent to read-only exploration and asks for a `<proposed_plan>`.
- **Reasoning.** Reasoning is native model reasoning with a configurable effort level and an optional summary. The encrypted reasoning items are round-tripped across requests, so the chain survives between tool calls.
- **Preamble and commentary.** Brief messages before tool calls are a prompt convention. Newer models separate "commentary" from "final" messages.

### Mechanism

**update_plan**
- `core/src/tools/handlers/plan_spec.rs:7-58`: the schema is `explanation` plus `plan: [{step, status}]`, with "At most one step can be in_progress".
- `core/src/tools/handlers/plan.rs:85-96`: rejected in Plan mode. Otherwise it emits `EventMsg::PlanUpdate` and returns the string "Plan updated".
- `core/src/config/mod.rs:2930-2936`: `resolve_update_plan_enabled` defaults to false and requires `tools.update_plan.enabled`. When disabled, the plan sections are stripped from the base prompt (`core/src/session/mod.rs:1819-1836`).
- The generic prompt teaches planning at `protocol/src/prompts/base_instructions/default.md:52-121` and `:267-275`. The latter includes "There should always be exactly one `in_progress` step".

**Plan mode**
- `collaboration-mode-templates/templates/plan.md`: non-mutating exploration only. The output is a `<proposed_plan>`.

**Reasoning parameters**
- `core/src/client.rs:1233`: `build_reasoning`.
  - The effort defaults to the model's `default_reasoning_level`.
  - A summary is sent only when the model supports it and the setting is not none.
  - A responses-lite path asks for reasoning context on all turns.
- `core/src/client.rs:1343`: `include: ["reasoning.encrypted_content"]`.
- `protocol/src/openai_models.rs:76-89`: `ReasoningEffort` values are none, minimal, low, medium (default), high, xhigh, max, ultra, persistent and custom. The extra levels map to product behaviors, including auto-delegation for ultra.
- `prompts/templates/persistent_mode.md` covers proactive follow-ups.
- `core/src/session/reasoning_effort.rs`: mid-session effort changes are applied as configuration-update items that preserve the cache. gpt-5.5 declares `supports_reasoning_effort_updates: false`.

**Preambles and channels**
- `default.md:31-50`: "Before making tool calls, send a brief preamble".
- The gpt-6.2-sol template: "If the user's request requires calling tools, start with a message in the `commentary` channel."
- `core/src/session/turn.rs:2450-2468`: `AssistantMessages` keeps `final_answer` and `trailing_commentary` separate, so commentary after a final cannot replace the answer of a stopped root turn.

### Rationale

- **update_plan as a pure UI event:** the tool's value is to the human watching and to the model's own self-organization. Since it returns only "Plan updated", any planning benefit comes from the model writing the plan into its context. This is inference from `plan.rs:85-96`.
- **Defaulting it off:** newer models plan internally through reasoning, so the explicit tool was demoted. This is inference from the default and the prompt stripping.
- **Round-tripping encrypted reasoning:** keeps the reasoning chain across tool calls even with `store: false`.

### ELT-Bench implications

- **ELT-Bench tasks decompose naturally:** connectors, then staging models, then marts, then verification, often with many target tables. A visible plan has more value here than in a single-file bug fix. Gumbo should keep a persistent, machine-readable plan tied to concrete target tables, so it can be checked against the warehouse and survive compaction. A cosmetic checklist does not do that.
- **Plan mode's read-only exploration phase is a useful pattern:** explore sources first, then write. Gumbo can enforce it, for example by requiring a profiling pass before the first `dbt run`.
- **Reasoning effort is a cost and quality knob.** High effort on schema-mapping decisions and low effort on mechanical file edits is a plausible routing policy. Codex does not route effort automatically except through the `ultra` and `persistent` product modes.
- **Frequent commentary is overhead in headless runs.** Gumbo should suppress user updates and keep the reasoning budget for decisions.

**Concept tags:** planning, task decomposition, chain-of-thought and reasoning effort, plan-then-execute.

---

## 5. Headless `codex exec`

### What Codex does

- **Non-interactive run.** `codex exec` runs one prompt to completion without a TUI. It can optionally emit a JSONL event stream, write the last message to a file, and constrain the final message with a JSON Schema. Stdin can supply or augment the prompt.
- **Approvals.** Every approval request is rejected immediately, and every user-input request is cancelled. Unless the dangerous bypass flag is given, the configured approval policy is left in place, so anything that would need human approval simply fails.
- **Final answer.** The final answer is the last agent message, or the last plan if no message exists.
- **Exit status.** The exit status is 1 on any non-retried error or on a failed or interrupted turn.

### Mechanism

**CLI** (`exec/src/cli.rs`)
- `:56-110`: flags.
  - `--skip-git-repo-check`, `--ephemeral` (no rollout persistence), `--ignore-user-config`, `--ignore-rules`
  - `--output-schema FILE`, `--json` (alias `--experimental-json`), `-o/--output-last-message FILE`
  - a positional PROMPT. `:108`: when a prompt is also given, piped stdin is appended as a `<stdin>` block (`exec/src/lib.rs:2701`).
- `:197-354`: subcommands `resume` (`--last`, `--all`), `fork` and `review` (`--uncommitted`, `--base`, `--commit`).

**Runtime**
- exec drives the core through an in-process app-server client (`exec/src/lib.rs`).
- `:651`: `approval_policy` is forced to Never only with `--dangerously-bypass-approvals-and-sandbox`.
- `exec/src/approval_warning.rs`: when the effective policy asks a human, exec warns that it "immediately rejects approval requests it receives". It suggests setting the approvals reviewer to `auto_review` (the guardian reviewer covered in the companion notes) or setting `approval_policy="never"`.
- `exec/src/lib.rs:2422-2530`, `handle_server_request`: auto-cancels MCP elicitation (comment at `:2430`). It rejects command-execution approvals (`:2446`), file-change and apply_patch approvals, `request_user_input` (`:2470`) and dynamic tool calls.

**Output schema**
- `exec/src/lib.rs:2556`, `load_output_schema`: reads the file.
- `core/src/session/turn.rs:2113`: passes it as `output_schema`.
- `codex-api/src/common.rs:535-553`, `create_text_param_for_request`: emits a `json_schema` text format named `codex_output_schema` with `strict: true` (not strict for guardian sessions).
- **(inference)** Because the format applies to every sampling request in the turn, it constrains assistant text output, and tool calls proceed normally.

**Event stream**
- `exec/src/exec_events.rs:11-37` (`ThreadEvent`): `thread.started`, `turn.started`, `turn.completed` (with usage), `turn.failed`, `item.started`, `item.updated`, `item.completed` and `error`.
- `:98-133` (`ThreadItemDetails`, from `:107`): `agent_message`, `reasoning`, `command_execution`, `file_change`, `mcp_tool_call`, `collab_tool_call`, `web_search`, `todo_list` and `error`. With an output schema, `agent_message` text is the JSON string.

**Final answer and exit** (`exec/src/event_processor_with_jsonl_output.rs`)
- `:387-403`, `final_message_from_turn_items`: the last agent message, else the last plan.
- `:485-492`: updated on each completed `agent_message` (`:490`).
- `:515-570`: completed, failed and interrupted handling.
- `exec/src/event_processor.rs:48-70`: writes the final message to the `-o` file. If there is none, it writes an empty file and warns.
- `exec/src/lib.rs:1439-1580`, `finish_turn`: error notifications that are not being retried, or a failed or interrupted turn, set `error_seen`. `:1578` exits with status 1 when an error was seen or output was cut off by an interrupt. In that case the last-message file is not overwritten (comment at `:1573-1574`).

### Rationale

- **Rejecting approvals:** a non-interactive run cannot block on a human. The warning text explains the choice and points to the TUI or an automated reviewer.
- **A strict schema on the final message:** makes Codex usable as a component in scripts and CI, where a downstream program parses the answer. This is inference from the naming and the `-o` pairing.
- **Exit code 1 on any unrecovered error:** lets wrappers detect failure without parsing events.

### ELT-Bench implications

- **ELT-Bench runs are headless,** so exec's behaviors are the relevant baseline. The decisive configuration is the sandbox and approval pair.
  - With a workspace-write sandbox and network restricted, commands that reach the warehouse or connector APIs can be blocked or need approval, and exec will reject them.
  - A competitive run must allow network and full execution inside the benchmark container, either with the bypass flag or with `approval_policy=never` plus an appropriate sandbox. Without that, Codex fails for configuration reasons, not reasoning ones. The companion sandbox notes cover the policy matrix.
- **The final message does not matter for ELT-Bench,** which grades warehouse tables. Codex's design centers the final message (schema, `-o`, last-message selection), so nothing in exec checks that the target tables exist. Gumbo should define "done" in terms of warehouse state, not the final message.
- **The JSONL event stream** (command executions, file changes, usage per turn) is a good trace format for offline analysis of benchmark runs. Gumbo should emit a comparable stream for failure analysis and cost accounting.
- **`--ephemeral` and `--ignore-user-config`** give reproducible, isolated runs, which a benchmark harness needs. Gumbo should make hermetic execution its default.

**Concept tags:** non-interactive and autonomous execution, structured outputs, observability and tracing, human-in-the-loop policies.

---

## 6. Session persistence and memory

### What Codex does

- **Rollout files.** Every session is persisted as a JSONL rollout file of typed items: session metadata, model items, compaction records, turn context, token usage, world-state snapshots and events.
- **Resume and fork.** Sessions can be resumed (latest, or by id) or forked from a past turn. On resume, base instructions are inherited from the recorded history.
- **Cross-session memory.** An optional pipeline mines idle rollouts into memories, then consolidates them into a `~/.codex/memories` store. A consolidation subagent does the consolidating. Memory tools (read, list, search) expose the store. The feature is Stable but off by default.

### Mechanism

- **Storage:** `rollout/src/lib.rs:88-89` puts sessions under `sessions/` and archives under `archived_sessions/`. `rollout/src/recorder.rs:1` persists rollouts as JSONL.
- **Item types:** `history/src/lib.rs:424-445`, `RolloutItem` variants (SessionMeta, ResponseItem, Compacted, TurnContext, TokenUsageRecord, WorldState, EventMsg and others).
- **Full payloads:** rollouts keep untruncated tool outputs (comment near `core/src/context_manager/history.rs:710`).
- **Resume and fork:**
  - The CLI subcommands are at `exec/src/cli.rs:197-354`.
  - Base-instruction inheritance from history is at `core/src/session/session.rs:855-874`.
  - Multi-agent forks copy parent turns into the child (`fork_turns`, section 7).
- **Memories:** `memories/README.md` describes two phases.
  - Phase 1 extracts `raw_memory` and `rollout_summary` per idle rollout into a state database.
  - Phase 2 consolidates them into `~/.codex/memories`, using a git baseline and a consolidation subagent that runs with no approvals and no network.
- **Memory tools:** `ext/memories/src/tools/{read,list,search}.rs`, all parallel-safe.
- **Feature flag:** `memories` is Stable with default off (`features/src/lib.rs:1596`).

### Rationale

- **JSONL rollouts:** append-only and crash-tolerant, they support resume, fork, auditing and later memory mining. This is inference; the recorder documents only persistence.
- **Consolidating with an isolated subagent:** keeps memory writes out of the user's main loop and sandboxed, consistent with the README's no-approvals, no-network constraint.

### ELT-Bench implications

- **Within a task, rollouts help with crash recovery and analysis but do not improve the score.** Each ELT-Bench task starts fresh, so cross-session memory has no effect in a single benchmark episode. Memory could carry dbt idioms or connector quirks learned on earlier tasks, but that risks contaminating evaluation. Gumbo should treat cross-task memory as a deliberate, documented choice, ideally a curated static knowledge base, not an automatic memory store.
- **The full-payload rollout is the right debugging artifact.** Gumbo should keep untruncated tool outputs on disk even when the model saw truncated versions, so that failures can be traced to elided information.

**Concept tags:** episodic memory, long-term memory consolidation, persistence and replay, session state.

---

## 7. Multi-agent and delegation

### What Codex does

**Multi-agent v2**
- Most catalog models enable it. The root agent can:
  - spawn named subagents
  - send them messages, either without starting a turn or as a follow-up task that starts one
  - wait on a mailbox
  - close or interrupt them
- **Concurrency and depth:** concurrency is capped at 4 threads including the root, and default depth is 1. A child inherits the model and, by default, the parent's full history ("fork all turns").
- **Results:** a child's final answer comes back to the parent as an assistant-role message with a typed header.

**Review mode**
- A one-shot sub-thread with its own rubric prompt.
- Web search and collaboration tools are disabled and approvals are set to never.
- It returns JSON findings parsed from its last message.

**Other subagents**
- Memory consolidation and the guardian approval reviewer also run as subagents.

### Mechanism

**Configuration** (`core/src/config/mod.rs`)
- `:285-295`: v1 `DEFAULT_AGENT_MAX_THREADS = 6` and `DEFAULT_AGENT_MAX_DEPTH = 1`.
- `:286-290`: v2 maximum concurrent threads is 4, root included. Wait timeouts are 10 s minimum, 3600 s maximum and 30 s default. The tool namespace is "collaboration".
- `:1860-1895`: the version comes from features or the model catalog. `core/src/session/mod.rs:599`: `resolve_multi_agent_version`.
- The catalog sets `multi_agent_version: "v2"` on most models (`models-manager/models.json:21`) but null on gpt-5.5 (`:1878`). Feature `multi_agent_v2` is Stable with default off (`features/src/lib.rs:1808`), so the catalog value is what enables it.

**Tools** (`core/src/tools/handlers/multi_agents_spec.rs`)
- `:802-840`: `spawn_agent`. Tasks are named by path, for example `/root/task1/task_3`. `fork_turns` is `all` or `none`, default `all` (`:695-698`). The child inherits the model.
- Companion tools: `send_message` (no new turn), `followup_task` (triggers a turn), `wait` (mailbox), and close and interrupt.
- Among the v2 handlers, only `list_agents` is marked parallel-safe (`core/src/tools/handlers/multi_agents_v2/list_agents.rs:13`; the wrapper delegates at `core/src/tools/multi_agent_tool.rs:120`). Spawn, message, wait and follow-up calls therefore serialize through the tool write lock.

**Result return**
- `core/src/context/inter_agent_completion_message.rs`: the child's final answer is inserted into the parent's history as an assistant-role item with `Message Type: FINAL_ANSWER`, task name, sender and payload.
- Mailbox mail can preempt the parent's sampling at a boundary (`core/src/session/turn.rs:3608-3625`).

**Prompting**
- The gpt-6.2-sol template opens a root-role section that frames the agent as the primary agent of a team.

**Review**
- `core/src/tasks/review.rs`, `start_review_conversation`, spawns a sub-Codex thread with:
  - base instructions set to the review prompt
  - web search and collaboration disabled
  - approval set to never
  - `review_model` or the current model
- The JSON review output event is parsed from the last agent message.
- `prompts/templates/review/rubric.md` (95 lines) holds flagging guidelines and a JSON schema with `findings[]`, `overall_correctness` and confidence scores.
- It is exposed as `codex exec review` (`exec/src/cli.rs:197-354`).

### Rationale

- **Path-named tasks and a mailbox:** make delegation addressable and asynchronous, so the root can keep working while children run.
- **Forking all turns by default:** gives children full context at the cost of tokens. **(inference)** It trades cost for fewer context-starved subagents.
- **The low thread cap and depth 1:** bound cost and coordination complexity. This is inference from the constants.
- **Isolating review with no tools:** prevents the reviewer from mutating state and keeps its output a pure judgment.

### ELT-Bench implications

- **ELT pipelines parallelize naturally by target table or by source.** One child per mart, or one per connector, with the root holding the schema contract, is a plausible gumbo design. Two Codex choices fit well: only the child's final answer returns, which keeps the root's context small, and 3 concurrent children bound warehouse contention.
- **Forking the full history into each child** is expensive on long ELT sessions. Gumbo should pass a scoped brief instead: the target table spec, the relevant source schemas and conventions. Codex's `fork_turns: none` is the analogous option.
- **Shared mutable state is the hazard.** Concurrent `dbt run` invocations on one project, or concurrent DDL on one schema, conflict. Codex has no notion of a resource lock across agents beyond the per-session tool RwLock. Gumbo needs explicit coordination, for example one writer per schema, or having children write models while only the root runs dbt.
- **A review-style verifier subagent** that reads the final dbt project and queries the warehouse read-only could catch missing tables or wrong grain before stopping. Codex's review mode is code-diff oriented and would need a data-oriented rubric.

**Concept tags:** multi-agent orchestration, hierarchical delegation, message passing, critic/reviewer agents.

---

## 8. Verification behavior

### What Codex does

- **Verification is prompt-driven, with optional programmatic hooks.**
  - The base prompts tell the model when to run tests and lint, and to report what it could not verify.
  - The newest prompt tells the model to check each deliverable against the user's goal, but also to skip writing new tests unless asked.
- **No built-in verifier.** Nothing in the core runs tests, checks outputs or gates completion by default.
- **Optional gates:**
  - Stop hooks can block a stop and inject a prompt.
  - The goal extension, on by default but active only when a goal is set, adds an auto-continuation prompt with an explicit completion audit.
  - Review mode is a separate, explicitly invoked critic.

### Mechanism

**Generic prompt** (`protocol/src/prompts/base_instructions/default.md`)
- `:149-163`, the validation section. `:161`: when the approval policy is never, the model should proactively run tests and lint. In interactive approval modes it should hold off until the user is ready.

**gpt-5.5 template**
- "You let test coverage scale with risk and blast radius"
- "If you weren't able to do something, for example run tests, you tell the user."

**gpt-6.2-sol template**
- "Before calling work complete, check each deliverable against the user's intended goal"
- "Skip new tests unless requested, required by the repo, or needed"

**Stop hooks**
- `core/src/session/turn.rs:871-895`: when the model would stop, Stop hooks run. A blocking outcome injects the hook's prompt and continues the turn.
- The hook event list is at `protocol/src/protocol.rs:1810-1825`. It includes Stop, PreToolUse, PostToolUse, SubagentStop and others.
- Handlers can be commands, MCP tools, prompts or agents.
- Feature `hooks` is Stable with default on (`features/src/lib.rs:1668`).

**Goal extension**
- The model or user sets a goal through `create_goal`, `update_goal` and `get_goal` (`ext/goal/src/spec.rs:9-11`). The objective can carry an optional token budget (`:25-45`).
- `ext/goal/src/runtime.rs:516`, `continue_if_idle`: starts an automatic continuation turn while the goal is active.
- `ext/goal/templates/goals/continuation.md` (52 lines):
  - `:19` classifies the previous turn as progress, a verified wait, or no progress.
  - `:31-32`, the "Completion audit", tells the model to "treat completion as unproven" and verify against current state.
  - `:46`: "blocked" requires the same blocker on three consecutive goal turns.
- `ext/goal/src/accounting.rs:172, 245`: the goal stops automatically after 3 consecutive failed-execution turns or 3 consecutive empty turns.
- `budget_limit.md`: a wrap-up prompt for when the token budget runs out.
- Feature `goals` is Stable with default on (`features/src/lib.rs:2432`).

**Review mode:** see section 7.

### Rationale

- **The approval-never test directive** reflects an interaction-design choice. Autonomous runs should verify on their own, while interactive runs should not spend the user's time on unrequested test runs (`default.md:149-163`).
- **"Skip new tests unless requested"** in the newest prompt reduces scope creep and diff noise in human-reviewed code. This is inference from the surrounding emphasis on not inventing requirements.
- **The goal audit's "treat completion as unproven"** targets premature completion claims in long autonomous runs.

### ELT-Bench implications

- **Codex's verification is aimed at code correctness (tests, lint), not data correctness.** ELT-Bench grades table contents, and a model that "checks each deliverable against the user's intended goal" will not necessarily check the following:
  - that every target table exists
  - column names and types
  - row counts against sources
  - key uniqueness and grain
  - null rates on required columns
- **Prompting alone does not enforce any of this.** The strongest transferable mechanism is a Stop-hook-style gate, which Codex already has the plumbing for. Before the agent may stop, a programmatic checker queries the warehouse for every expected target table. On failure it injects a concrete discrepancy report and forces continuation.
- **The goal extension's no-progress classification and 3-strike stopping** are useful anti-loop safeguards for gumbo's verify-fix cycle.
- **"Skip new tests unless requested" works against ELT tasks.** dbt schema tests (`unique`, `not_null`, `relationships`) are cheap, local and directly predictive of grading outcomes. Gumbo should generate and run them by default.
- **In a headless run, Codex's default approval mode** determines whether the generic-prompt directive ("proactively run tests") applies at all. Exec with approval never gets the proactive behavior; exec without it gets the hold-off behavior. Gumbo should not make verification depend on an approval setting.

**Concept tags:** self-verification, critic loops, termination conditions, test-time feedback, reward hacking/premature completion.

---

## 9. Other distinctive mechanisms

### Model routing and catalog
- **The bundled catalog (`models-manager/models.json`) drives a great deal per model:**
  - prompt template
  - tool mode (code mode or direct)
  - multi-agent version
  - truncation policy
  - context window
  - reasoning defaults and effort-update support
  - shell type and apply_patch format
  - a compaction hash (`comp_hash`)
- **Model-switch compaction.** Switching to a model with a different `comp_hash` or a smaller window triggers inline compaction before the next request (`core/src/session/turn.rs:1827`).
- **Model choice for sub-threads.** Review uses `review_model` when set, and subagents inherit the parent model.
- **(inference)** Behavior is co-designed with each model, so swapping in a non-catalog model falls back to the generic prompt and defaults (`models-manager/src/model_info.rs:100-158`). That fallback is likely less tuned.

### Feature flags
- **Stages and defaults.** `features/src/lib.rs` declares each feature with a stage (UnderDevelopment, Stable, deprecated) and a default. Examples:
  - `unified_exec` and `shell_snapshot`: Stable, on (`:1316`, `:1340`)
  - `code_mode`: Under development, off (`:1428`), although the catalog's `tool_mode` overrides it per model
  - `guardian_approval`: Stable, on (`:2318`)
  - `goals`: on; `hooks`: on
  - `memories`, `multi_agent_v2`: Stable, off
  - `token_budget`, `rollout_budget`, `async_compaction`: Under development, off
- **Override order.** Catalog fields can override feature defaults. Behavior therefore depends on three layers: feature default, then model catalog, then user config.

### Hooks
- **Fourteen lifecycle events** (`protocol/src/protocol.rs:1810-1825`): PreToolUse, PermissionRequest, PostToolUse, PreCompact, PostCompact, SessionStart, SessionEnd, UserPromptSubmit, SubagentStart, SubagentStop, Stop, Interrupt, PreModelRequest and PostModelRequest.
- **Handler types:** command, MCP tool, prompt, agent.
- **Stop-hook continuation** (section 8) is the hook with the largest effect on the loop.

### Other
- **Steering and pending input.** User messages typed mid-turn are queued and drained into the next sampling request (`core/src/session/turn.rs:562`), not deferred to a new turn.
- **Transport.** WebSocket with prewarm and `previous_response_id` chaining, with fallback to HTTPS (`core/src/client.rs:1-26`, `core/src/responses_retry.rs:135-155`).
- **Skills.** A catalog of skill names and descriptions sits in context. Bodies are loaded on demand (`ext/skills/src/catalog_prompt.rs:100-135`).

### ELT-Bench implications
- **A per-model catalog is a sound pattern for gumbo** if it uses several models: prompt variant, truncation limits and tool mode keyed by model.
- **Hooks are the cleanest extension point** for domain-specific behavior without forking the loop:
  - a PostToolUse hook that parses dbt output into structured summaries
  - a Stop hook that verifies warehouse tables
  - a PreCompact hook that snapshots a task ledger
- **Feature-flag layering makes Codex's effective behavior on a benchmark depend on version and config.** Any head-to-head comparison should pin the Codex version and record the resolved feature and model settings.

**Concept tags:** model routing, configuration and feature gating, lifecycle hooks, extensibility.

---

## Design-decision inventory

| decision | mechanism | citation | relevance to ELT-Bench |
|---|---|---|---|
| Stateless full-history loop on the Responses API | `store:false`; history resent each request; encrypted reasoning round-tripped | `core/src/client.rs:1343,1393`; `model-provider-info/src/lib.rs:120-124` | med |
| Turn ends on no tool calls (and `end_turn` not false) | `needs_follow_up` from tool calls, pending input, `end_turn` | `core/src/session/turn.rs:747,3885`; `core/src/stream_events_utils.rs:422` | high |
| No max turns or steps | No cap in loop; only optional rollout budget (off) | `core/src/tasks/regular.rs:140-181`; `core/src/rollout_budget/work_gate.rs:60-107` | high |
| Tools dispatched during streaming | `OutputItemDone` builds and dispatches the call immediately; `FuturesOrdered` drain | `core/src/stream_events_utils.rs:389-420`; `core/src/session/turn.rs:3282,3602,4060`; `config/src/config_toml.rs:748-755` | med |
| Read/write-lock tool parallelism | Parallel-safe tools take a read lock, others the write lock; default false | `core/src/tools/parallel.rs:223,346,352`; `tools/src/tool_executor.rs:135` | high |
| Code mode for most models | `tool_mode: code_mode_only`; JS `functions.exec` with `Promise.allSettled` | `models-manager/models.json:20`; `core/src/tools/mod.rs:69-90` | med |
| Tool errors returned to the model | Rejected or failed calls become `FunctionCallOutput` with follow-up | `core/src/stream_events_utils.rs:499` | high |
| Layered retries and backoff | 5 stream / 4 request retries; 200 ms x2 jitter; Retry-After; unbounded connection retries; WS to HTTPS fallback | `core/src/responses_retry.rs:23-24,108-185`; `async-utils/src/backoff.rs:7-16`; `model-provider-info/src/lib.rs:563-580` | low |
| Base instructions as first developer message | No `instructions` field; developer-message prefix | `core/src/client.rs:1300`; `codex-api/src/common.rs:408-437` | low |
| Per-model prompt templates from bundled catalog | `instructions_template`; generic fallback for unknown slugs; personality stripping | `models-manager/models.json:78,1929`; `models-manager/src/model_info.rs:20-158` | med |
| Persistence directives in prompt | "handled end to end", "Do not restart from scratch" | gpt-5.5 template, `models-manager/models.json:1929` | high |
| AGENTS.md hierarchical discovery | Root-to-cwd walk to `.git`; override then AGENTS.md then fallbacks; 32 KiB cap; skipped if untrusted | `core/src/agents_md.rs:1-18,51,67,164,252,374-393`; `config/src/config_toml.rs:76` | med |
| World-state sections with diff updates | Typed sections rendered at window start; RFC 7386 merge-patch diffs | `core/src/context/world_state/mod.rs:370,544`; `core/src/context/world_state/environment.rs:171` | high |
| Structured environment context | `<environment_context>` with cwd, shell, date, network, filesystem | `core/src/context/world_state/environment.rs:105,171` | med |
| Tool-output truncation at 10k tokens, head/tail 50/50 | Truncate on record; 1.2x allowance; warning header; full payload in rollout | `core/src/context_manager/history.rs:805-830`; `utils/string/src/truncate.rs:6,28-41,149-152`; `utils/output-truncation/src/lib.rs:48-78` | high |
| Hybrid token accounting | Last server usage plus byte-heuristic estimate | `core/src/context_manager/history.rs:965-1000,1290-1315` | low |
| Auto-compaction at 90% / 95% effective window | Pre-sampling, mid-turn, post-turn and model-switch triggers | `protocol/src/openai_models.rs:407-409,575-588`; `core/src/session/context_window.rs:61-131`; `core/src/session/turn.rs:281,806-822,933,1827` | high |
| Local compaction drops tool outputs | Handoff summary plus up to 20k tokens of recent user messages; world state reinjected | `core/src/compact.rs:70,406,448,748-859`; `prompts/templates/compact/prompt.md:1-9` | high |
| Remote compaction v2 | Server-side encrypted compaction; 64k retained-message budget; OpenAI/Azure/Bedrock/GCP only | `core/src/compact_remote_v2.rs:99,102,644-693`; `model-provider/src/capabilities.rs:33-54` | med |
| Model-driven context reset (experimental) | `new_context_window` / `get_context_remaining` tools under TokenBudget (off) | `core/src/tools/spec_plan.rs:1377-1389`; `features/src/lib.rs:2438` | low |
| Session-derived prompt cache key | `prompt_cache_key`; cache-preserving effort updates | `core/src/client.rs:803,1398`; `core/src/session/reasoning_effort.rs` | med |
| update_plan as cosmetic, off by default | Emits `PlanUpdate`, returns "Plan updated"; prompt sections stripped when off | `core/src/tools/handlers/plan.rs:85-96`; `core/src/config/mod.rs:2930-2936`; `core/src/session/mod.rs:1819-1836` | med |
| Plan collaboration mode | Read-only exploration ending in `<proposed_plan>` | `collaboration-mode-templates/templates/plan.md` | med |
| Reasoning effort from model default; summaries off | `build_reasoning`; effort enum incl. ultra/persistent | `core/src/client.rs:1233`; `protocol/src/openai_models.rs:76-89` | med |
| Commentary vs final channels | Preamble directives; `AssistantMessages` separates final from commentary | `protocol/src/prompts/base_instructions/default.md:31-50`; `core/src/session/turn.rs:2450-2468` | low |
| Headless exec rejects all approvals | `handle_server_request` rejects approvals and user input; Never only with bypass flag | `exec/src/lib.rs:651,2422-2530`; `exec/src/approval_warning.rs` | high |
| Strict output schema for final message | `--output-schema` to `codex_output_schema` `json_schema` strict | `exec/src/lib.rs:2556`; `core/src/session/turn.rs:2113`; `codex-api/src/common.rs:535-553` | low |
| Final answer = last agent message | Last `agent_message`, else last plan; `-o` file; exit 1 on error | `exec/src/event_processor_with_jsonl_output.rs:387-403,485-492`; `exec/src/event_processor.rs:48-70`; `exec/src/lib.rs:1578` | med |
| JSONL event stream | thread/turn/item events with usage and typed items | `exec/src/exec_events.rs:11-37,98-133` | med |
| JSONL rollouts with resume and fork | Typed `RolloutItem`s; base instructions inherited on resume | `rollout/src/lib.rs:88-89`; `history/src/lib.rs:424-445`; `core/src/session/session.rs:855-874` | low |
| Two-phase cross-session memory (off) | Extract per rollout, consolidate via sandboxed subagent; memory tools | `memories/README.md`; `features/src/lib.rs:1596` | low |
| Multi-agent v2 with mailbox | `spawn_agent`/`send_message`/`followup_task`/`wait`; 4 threads incl. root; depth 1; fork all turns by default | `core/src/config/mod.rs:285-295`; `core/src/tools/handlers/multi_agents_spec.rs:695-698,802-840` | med |
| Child result as typed assistant message | `FINAL_ANSWER` item into parent history; mailbox preemption | `core/src/context/inter_agent_completion_message.rs`; `core/src/session/turn.rs:3608-3625` | med |
| Isolated review sub-thread | Review prompt and rubric; no web/collab; approval never; JSON findings | `core/src/tasks/review.rs`; `prompts/templates/review/rubric.md` | med |
| Prompt-level verification only | Test/lint guidance by approval mode; "skip new tests unless requested" | `protocol/src/prompts/base_instructions/default.md:149-163`; gpt-6.2-sol template `models-manager/models.json:78` | high |
| Stop hooks can force continuation | Blocking Stop outcome injects prompt and continues | `core/src/session/turn.rs:871-895`; `protocol/src/protocol.rs:1810-1825` | high |
| Goal auto-continuation with completion audit | `continue_if_idle`; "treat completion as unproven"; 3-strike stop | `ext/goal/src/runtime.rs:516`; `ext/goal/templates/goals/continuation.md:19,31-32,46`; `ext/goal/src/accounting.rs:172,245` | high |
| Steered input drained mid-turn | Pending user input merged into next sampling request | `core/src/session/turn.rs:562,747` | low |
| Feature-flag and catalog layering | Feature stage/default, overridden by model catalog, then user config | `features/src/lib.rs`; `models-manager/models.json` | med |
