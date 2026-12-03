# Codex CLI: action space and execution environment

Research notes for the gumbo design (an ELT-Bench data-engineering agent).
These notes cover what OpenAI's Codex CLI lets the model *do* and the environment those actions run in.
The core agent loop, base prompts, and context management belong to a sibling note and appear here only where a tool's behavior depends on them.

- Repository: https://github.com/openai/codex
- Pinned SHA: `d62166e0c83029d2be914c8debbaa9b9a2b37833` (commit dated 2026-12-02 08:36:59 +0000, "Require a client ID for config server OAuth discovery (#65200)")
- Method: shallow clone and static reading only. Nothing in the repository was built, installed, or executed.
- Citation convention: `path:line` or `path:start-end`. Paths are relative to `codex-rs/` unless they start with another top-level directory.
- Labels: "Sourced" marks a rationale taken from a code comment, README, or prompt text in the repository. "Inference" marks a rationale reconstructed from the code's shape. "Recollection" marks a claim about earlier Codex versions that this SHA does not let me verify.

## 0. Orientation: two layers of action

The most consequential fact about the current action space is that, for most bundled models, the model does not call shell or patch tools directly.

- `ToolMode` has three values: `Direct`, `CodeMode`, and `CodeModeOnly` (`protocol/src/openai_models.rs:364-368`).
- The requested mode comes from `model_info.tool_mode`. When that is absent, it comes from the `CodeModeOnly` or `CodeMode` feature flags, and otherwise defaults to `Direct` (`core/src/tools/mod.rs:69-79`, `81-91`).
- In `models-manager/models.json`, 13 of 14 bundled models set `"tool_mode": "code_mode_only"` (for example the first entry, `gpt-6.2-sol`, at lines 4 and 20). `gpt-5.5` is the exception, with `tool_mode: null` (slug at 1861, field at 1877), so it runs in `Direct`.
- In code mode, the model emits JavaScript through a freeform tool named `exec`, together with a companion `wait` tool (`code-mode-protocol/src/lib.rs:67-68`). The tool description reads: "Evaluates the provided JavaScript code in a fresh V8 isolate as an async module" and "Runs raw JavaScript -- no Node, no file system, no network access, no console" (`code-mode-protocol/src/description.rs:24-30`).
- Every side effect therefore goes through *nested tools* that the script awaits, such as `await tools.exec_command({...})`. The script can sequence calls, loop, filter output, and keep values across `exec` calls with `store()` and `load()` (`description.rs:36-46`).
- `ToolExposure` decides where each tool appears (`tools/src/tool_executor.rs:51-80`). Its values are `Direct`, `Deferred`, `DeferredModelOnly`, `DirectModelOnly`, `CodeModeOnly`, and `Hidden`. Tools registered with `registry.add` default to `Direct` (`tool_executor.rs:126-128`; `core/src/tools/registry.rs:533-538`).
- Under `CodeModeOnly`, tools with `Direct` exposure disappear from the model-visible list and are reachable only as nested tools (`core/src/tools/spec_plan.rs:891-901`, `903-914`). `DirectModelOnly` tools, such as `request_user_input`, stay at top level.

The rest of this note describes the nested tool set, since it is the same in both modes. It points out where code mode changes the observable behavior, which happens mainly with output truncation.

## 1. Tool inventory

### 1a. What

The tool router is assembled in `build_tool_router` (`core/src/tools/spec_plan.rs:~125`) and `finalize_tool_router` (`spec_plan.rs:369-575`). The table lists every tool a data-engineering task could plausibly touch.

| Tool | Kind | Enabled when | Citation |
|---|---|---|---|
| `exec` / `wait` (code mode) | freeform (Lark grammar) / function | effective tool mode is `CodeMode` or `CodeModeOnly`; user tools named `exec`/`wait` are removed to avoid collisions | `core/src/tools/code_mode/execute_spec.rs:5-26`; `spec_plan.rs:386-395`, `467`, `989` |
| `exec_command` (+ `write_stdin`) | function | `Feature::ShellTool` on and `model_info.shell_type != Disabled`; `write_stdin` only when `Feature::UnifiedExec` is on | `spec_plan.rs:1234-1271` |
| `exec_command` one-shot variant | function | as above, but UnifiedExec disabled (e.g. by managed requirements) | `core/src/tools/handlers/unified_exec/exec_command.rs:354-383` |
| `apply_patch` | freeform (Lark grammar) | `model_info.apply_patch_tool_type.is_some()` | `spec_plan.rs:1435-1438`; `core/src/tools/handlers/apply_patch_spec.rs:5-28` |
| `update_plan` | function | `config.update_plan_enabled` | `spec_plan.rs:1302`; `core/src/tools/handlers/plan_spec.rs:7-58` |
| `view_image` | function | `Feature::ViewImage` (stable, default on) | `spec_plan.rs:1449`; `core/src/tools/handlers/view_image_spec.rs:16-51` |
| `request_user_input` | function, `DirectModelOnly` | always registered; rejected in `codex exec` | `spec_plan.rs:1297-1462`; `exec/src/lib.rs:2446-2540` |
| `request_permissions` | function | `Feature::RequestPermissionsTool` (under development, off) | `core/src/tools/handlers/shell_spec.rs:141-176` |
| `list_mcp_resources`, `list_mcp_resource_templates`, `read_mcp_resource` | function | any MCP server configured, or mode is `CodeModeOnly` | `spec_plan.rs:1274-1294` |
| `mcp__<server>__<tool>` | function (from MCP `tools/list`) | per configured MCP server; deferred behind `tool_search` when the model supports search | `spec_plan.rs:199-291`; `codex-mcp/src/tools.rs:140-200` |
| `tool_search` | function | deferred tools exist and `model_info.supports_search_tool` | `spec_plan.rs:396-462`; `core/src/tools/handlers/tool_search_spec.rs` |
| `web_search` | hosted (Responses API) | `web_search_tool_type` set and provider is not `responses_lite` | `spec_plan.rs:713-743`; `core/src/tools/hosted_spec.rs:14-46` |
| `sleep`, `current_time`, `wait_for_environment` | function | `Feature::SleepTool` (stable); clock; multi-environment | `spec_plan.rs:1297-1462`; `features/src/lib.rs:1304` |
| `new_context_window`, `get_context_remaining` | function | token-budget feature | `spec_plan.rs:1297-1462` |
| `spawn_agent`, `send_message`, `wait_agent`, ... | function | multi-agent collaboration features | `spec_plan.rs:1465+` |
| plugin install helpers | function | ToolSuggest + Apps + Plugins features | `spec_plan.rs:1297-1462` |
| dynamic tools | function / namespace | supplied by an app-server client; rejected in `codex exec` | `protocol/src/dynamic_tools.rs:13-35` |

The table omits several things that are absent rather than overlooked:
- Core has no `read_file`, `list_dir`, `grep`, or `edit_file` tool. Reading and searching happen through the shell.
- There is no SQL, HTTP, or database tool.
- The legacy tool names `shell`, `shell_command`, and `local_shell` are now aliases. `ConfigShellToolType` has only `UnifiedExec` (with serde aliases `default`, `local`, and `shell_command`) and `Disabled` (`protocol/src/openai_models.rs:332-336`).
- The names `exec_command` and `shell_command` are reserved, and the registry refuses an external tool that tries to claim them (`registry.rs:614-622`).

An additional gate sits above all of these. `add_core_tool_sources` returns *no* core tools when `require_managed_sandbox` is set and the permission profile is not `Managed` (`spec_plan.rs:1177-1197`).

### 1b. Schemas

**`exec_command`** (`shell_spec.rs:9-95`) has `strict: false` and `additionalProperties: false`. Its description is "Runs a command in a PTY, returning output or a session ID for ongoing interaction." Its properties are:
- `cmd` (string, required).
- `workdir`.
- `tty`: "True allocates a PTY...; false or omitted uses plain pipes." The property is dropped from the spec when TTY is disallowed (`exec_command.rs:150-165`).
- `yield_time_ms`: "Defaults to 10000 ms; effective range is 250-30000 ms."
- `max_output_tokens`: "Defaults to 10000 tokens; larger requests may be capped by policy."
- `shell` and `login`.
- `environment_id`, present only in multi-environment turns.
- `sandbox_permissions`: enum `use_default` | `require_escalated`, plus `with_additional_permissions` when `ExecPermissionApprovals` is on.
- `justification`: "User-facing approval question for `require_escalated`."
- `prefix_rule`: array of strings.
- `additional_permissions`, gated by a feature flag.

The handler struct also accepts a hidden `timeout_ms` (`core/src/tools/handlers/unified_exec.rs:66-89`).

**`write_stdin`** (`shell_spec.rs:97-139`) takes `session_id` (required), `chars`, `yield_time_ms` ("Non-empty writes default to 250 ms and cap at 30000 ms; empty polls wait 5000-300000 ms"), and `max_output_tokens`.

**Unified exec output** (`shell_spec.rs:178-210` declares the structured schema): `chunk_id`, `wall_time_seconds`, `exit_code`, `session_id`, `original_token_count`, and `output`.

**One-shot `exec_command`** (`exec_command.rs:354-383`) changes the schema in three ways:
- The description becomes "Runs a command to completion... cannot be resumed".
- `tty` and `yield_time_ms` are removed.
- `timeout_ms` is added ("Defaults to 10000 ms").

**`apply_patch`** is freeform, so the model writes raw patch text that is constrained by the Lark grammar in `core/assets/tools/apply_patch.lark`. Its description begins: "The `apply_patch` tool can be used to edit files. This is a FREEFORM tool, so do not wrap the patch in JSON." (`apply_patch_spec.rs:5-28`). Section 2 covers the grammar.

**`exec` (code mode)** uses a Lark grammar that allows an optional first-line pragma `// @exec:{...}` followed by JavaScript source (`execute_spec.rs:5-26`). **`wait`** takes `cell_id`, `yield_time_ms`, `max_tokens`, and `terminate` (`description.rs:51-58`). Both default to a 10000 ms yield and 10000 tokens (`code-mode-protocol/src/runtime.rs:15-17`). Nested MCP tools receive a TypeScript-typed preamble so the model knows their signatures (`description.rs:60-135`).

**`update_plan`** takes `explanation` and `plan: [{step, status: pending|in_progress|completed}]`, with the rule "At most one step can be in_progress" (`plan_spec.rs:7-58`).

**`view_image`** takes `path`, `detail: high|original`, and `environment_id` (`view_image_spec.rs:16-51`).

**`web_search`** is a hosted Responses-API tool with modes `Cached`, `Indexed`, `Live`, and `Disabled` (`hosted_spec.rs:14-46`).

### 1c. Rationale

- Sourced: the unified-exec module doc says it exists to manage "interactive processes (create, reuse, buffer output with caps)", to support "completion-only calls", and to keep "policy logic and user interaction centralized while the PTY/process concerns remain isolated" (`core/src/unified_exec/mod.rs:1-24`).
- Inference: the action space is deliberately minimal (shell, patch, plan, image, plus MCP). Codex treats the shell as the universal adapter, and the model's pretraining knowledge of CLI tools serves as its library. Collapsing three shell tool variants into one removes a dimension along which models used to misroute calls.
- Inference: code mode moves orchestration out of the token stream. One `exec` call can run several commands, branch on their exit codes, and return only a digest. The sandboxed, I/O-free isolate means that move adds no new side-effect channel.
- Sourced: the `apply_patch` spec comment reads "Well-suited for GPT-5 models" (`apply_patch_spec.rs`). The schema is co-designed with what the model was trained to emit.

### 1d. ELT implications

- Every warehouse interaction would go through `exec_command`, as a CLI such as `snowsql`, `psql`, or `duckdb`, or as a Python one-liner. The only exception is an MCP server configured for it. Query results come back as terminal text, with no column types, row counts, or structured result handle.
- Because no file-read tool exists, reading `dbt_project.yml`, `sources.yml`, compiled SQL, or `target/run_results.json` also costs a shell call. In code mode those reads can be batched and post-processed in one `exec` call, a real token advantage when inspecting many dbt artifacts.
- A data-engineering agent gains the most leverage by adding domain tools that are structured where Codex is text-based:
  - a SQL tool that returns typed result sets with row counts and truncation metadata;
  - a schema/catalog introspection tool;
  - a dbt tool that parses `run_results.json` and `manifest.json`.
  The rest of the action space, shell and patch, should stay as generic as Codex's.

## 2. `apply_patch`

### 2a. What

`apply_patch` is a custom, line-number-free patch envelope. It covers file creation, deletion, update, and rename in one call.

### 2b. Mechanism

**Grammar** (`core/assets/tools/apply_patch.lark`, 19 lines):
- `*** Begin Patch` ... `*** End Patch` encloses one or more hunks.
- Hunks are `*** Add File: <path>` (lines prefixed `+`), `*** Delete File: <path>`, or `*** Update File: <path>`. An update can carry an optional `*** Move to: <path>`.
- An update contains change blocks introduced by `@@` or `@@ <context text>`. Change lines are prefixed with `+`, `-`, or a space. An optional `*** End of File` marker anchors a block at end of file.

**Parser** (`apply-patch/src/parser.rs`):
- The header doc says the parser is "a little more lenient than the explicit spec" (`parser.rs:1-24`).
- `PARSE_IN_STRICT_MODE = false` (`parser.rs:46-53`). The `ParseMode` doc explains that lenient mode exists because gpt-4.1 wrapped patches in heredocs (`parser.rs:154-190`). The lenient path strips `<<'EOF'` ... `EOF` wrappers (`parser.rs:217-245`).
- Errors are reported as `invalid patch: ...` or `invalid hunk at line N, ...`.

**Matching** (`apply-patch/src/seek_sequence.rs:1-111`) searches for the context and old lines in successive passes:
1. exact match;
2. trailing whitespace stripped;
3. both ends trimmed;
4. Unicode punctuation normalized (dashes, quotes, non-breaking spaces).

The comment says this "mirrors the fuzzy behaviour of git apply". `compute_replacements` (`apply-patch/src/file_update.rs:60-169`) locates `@@` context, failing with `Failed to find context '{ctx}' in {path}` (line 81). It then locates the old lines, failing with `Failed to find expected lines in {path}:\n{old_lines}` (line 156), and retries once without a trailing empty line.

**Verification before any write** (`apply-patch/src/invocation.rs:171-255`): `verify_apply_patch_args` computes the new content of every `Update` hunk and reads every `Delete` target ahead of time. It also rejects `multiple operations target {path}`. A context mismatch anywhere in the patch therefore fails before any file is touched.

**Application** (`apply-patch/src/lib.rs`):
- `apply_hunks_to_files` (`lib.rs:438+`) applies hunks sequentially (line 469). It is not transactional.
- When an I/O error occurs mid-way, `ApplyPatchFailure` carries the delta already committed (`lib.rs:282`). `AppliedPatchDelta` has an `exact` flag (`lib.rs:215`). The message "No files were modified." appears only when nothing was committed (`lib.rs:448`).
- Success prints `Success. Updated the following files:` followed by `A path`, `M path`, and `D path` lines (`lib.rs:826-830`).
- Parse errors surface as `Invalid patch: ...` or `Invalid patch hunk on line N: ...` (`lib.rs:329-366`).

**Shell interception.** `APPLY_PATCH_COMMANDS = ["apply_patch", "applypatch"]` (`invocation.rs:27`). A model that runs `apply_patch` inside `exec_command` is intercepted and routed through the same patch pipeline (`exec_command.rs:229-267`; `core/src/tools/handlers/apply_patch.rs:434-482`). A raw patch body passed as a command without the `apply_patch` verb yields `patch detected without explicit call to apply_patch. Rerun as ["apply_patch", "<patch>"]` (`lib.rs:86-90`).

**Handler pipeline** (`core/src/tools/handlers/apply_patch.rs`):
1. `prepare_patch_request` (587-601).
2. `prepare_parsed_patch` (603-632), which produces `apply_patch verification failed: ...`.
3. `prepare_verified_patch` (634-692).
4. `execute_prepared_patch` (694-734).
`PreToolUse` hooks can rewrite an intercepted patch (484-585). An optional streaming-diff consumer emits progress events (85-150, `Feature::ApplyPatchStreamingEvents`).

**Safety and approval** (`core/src/safety.rs:67-125`, wrapped by `core/src/apply_patch.rs:15-47`):
- An empty patch is rejected.
- `UnlessTrusted` always asks.
- When every write lands inside writable roots and a sandbox is available, the patch is auto-approved.
- Otherwise `Never` or granular policies reject, with "writing outside of the project; rejected by user approval settings" or "writing is blocked by read-only sandbox...", and interactive policies ask.

**Execution.** The patch is applied in-process through the environment filesystem with a `FileSystemSandboxContext`, not by spawning a subprocess (`core/src/tools/runtimes/apply_patch.rs:173-276`). Denials are detected at 256-271. The runtime sets `escalate_on_failure = true` (line 125) and `wants_no_sandbox_approval = true` for `OnRequest` and `UnlessTrusted` (139-146). A sandbox-denied patch under the default policy therefore produces an approval prompt for an unsandboxed retry. Section 4 shows that `exec_command` does not get this treatment.

**Prompt coupling.** The base prompt tells the model to use `apply_patch` for edits and not to re-read a file after a successful patch (`protocol/src/prompts/base_instructions/default.md:132`, `143`).

### 2c. Rationale

- Sourced: lenient parsing exists to absorb a known model habit, the gpt-4.1 heredoc wrapper (`parser.rs:154-190`).
- Sourced: the multi-pass fuzzy matching mirrors `git apply` (`seek_sequence.rs`).
- Inference: the format omits line numbers because models are unreliable at counting lines but reliable at quoting nearby context. File-level operations share one envelope so a refactor can be atomic from the model's point of view. Pre-verifying every hunk turns the most common failure, stale context, into a no-write error the model can repair by re-reading the file.
- Recollection, not verifiable at this SHA: OpenAI's GPT-4.1 prompting guidance published this same envelope as the recommended diff format, which suggests models are trained toward it.

### 2d. ELT implications

- **Strength.** dbt work is mostly small edits to many text files: `models/*.sql`, `schema.yml`, `sources.yml`, `dbt_project.yml`, `profiles.yml`, and connector JSON. A single patch can add a staging model, its `schema.yml` tests, and a source entry together, and a context mismatch writes nothing.
- **Weakness (inference).** The trim pass in `seek_sequence` can match a context line whose indentation differs from the file. For YAML, where indentation is semantics, a patch can apply "successfully" while the inserted lines use the model's indentation rather than the file's. A data agent should validate YAML after edits, for example with `dbt parse` or a YAML load, rather than trust the success message.
- **Weakness.** Application is not atomic once I/O starts. Mid-patch failures are rare on a local filesystem, but the reported partial delta must be read.
- For generated SQL that is long or entirely new, an `Add File` hunk works, but every line needs a `+` prefix. That costs one extra character per line of output and is a known source of model formatting errors.

## 3. Shell execution

### 3a. What

A single `exec_command` tool spawns a process, waits up to a yield deadline, and returns either the final output and exit code or a live `session_id`. `write_stdin` then feeds input to, or polls, that session.

### 3b. Mechanism

**Command construction**:
- `get_command` (`core/src/tools/handlers/unified_exec.rs:157-184`) resolves the shell. A model-supplied `shell` path is allowed.
- `login` defaults to `allow_login_shell`, which defaults to `true` (`core/src/config/mod.rs:4316`). When config disables login shells, an explicit `login: true` fails with "login shell is disabled by config".
- `derive_exec_args` (`core/src/shell.rs:24-51`) builds `bash|zsh|sh -lc <cmd>` (or `-c` when not login). PowerShell gets `-NoProfile` when not login, followed by `-Command`. `cmd` gets `/c`.
- With `Feature::ShellSnapshot` (stable, `features/src/lib.rs:1340`), the login-shell environment is captured once per session rather than sourced on every command (`core/src/shell_snapshot.rs`).

**Environment**:
- Every unified-exec process gets `NO_COLOR=1`, `TERM=dumb`, `LANG`/`LC_CTYPE`/`LC_ALL=C.UTF-8`, `COLORTERM=""`, `PAGER`/`GIT_PAGER`/`GH_PAGER=cat`, and `CODEX_CI=1` (`core/src/unified_exec/process_manager.rs:92-103`).
- `ShellEnvironmentPolicy` defaults to inherit `All` with `ignore_default_excludes = true` (`protocol/src/config_types.rs:252-283`). The default exclusion of `*KEY*`, `*SECRET*`, and `*TOKEN*` variables (`protocol/src/shell_environment.rs:148-150`) is therefore *skipped* by default, and credentials in the parent environment reach every command.

**PTY versus pipes.** `tty` defaults to `false` (`unified_exec.rs:121-123`), so commands use plain pipes unless the model asks for a PTY. Config can disable TTY entirely (`core/src/tools/handlers/unified_exec/preparation.rs:165-229`). `Feature::UnifiedExecTty` is stable (`features/src/lib.rs:1322`).

**Timeouts and yielding** (`core/src/unified_exec/mod.rs:69-78`, `212-219`):
- `exec_command` waits `yield_time_ms` (default 10000), clamped to 250..30000. Windows has a 10000 floor.
- A process still running at the deadline is stored, and its `session_id` is returned (`process_manager.rs:522+`).
- `write_stdin` with non-empty `chars` defaults to 250 ms and caps at 30000. An empty poll clamps to 5000..`background_terminal_max_timeout`, default 300000 (`process_manager.rs:1099-1107`), which is configurable via `background_terminal_max_timeout` (`config/src/config_toml.rs:358`).
- The one-shot variant instead uses `timeout_ms`, defaulting to `DEFAULT_EXEC_COMMAND_TIMEOUT_MS = 10_000` (`core/src/exec.rs:67`; `preparation.rs:231-345`). On expiry it reports "command timed out after N milliseconds" (`core/src/tools/mod.rs:133-143`).

**Streaming and buffering**:
- Output is collected until the deadline (`process_manager.rs:1644-1735`) into a `HeadTailBuffer` capped at `UNIFIED_EXEC_OUTPUT_MAX_BYTES = 1 MiB`. The buffer keeps the first and last halves and counts omitted bytes (`utils/head-tail-buffer/src/lib.rs:1-80`).
- Each call returns only the output produced since the previous read, identified by `chunk_id`.

**Truncation for the model**:
- The cap is the minimum of the requested `max_output_tokens` and the model's `truncation_policy`, which every bundled model sets to `{tokens, 10000}`. Requests can only lower the cap (`core/src/tools/context.rs:578-585`).
- Tokens are approximated as 4 bytes (`utils/string/src/truncate.rs:6`).
- Middle truncation keeps head and tail with a `…N tokens truncated…` marker (`truncate.rs:28-40`). A 1.2x serialization allowance applies (`utils/output-truncation/src/lib.rs:50-52`), and a `Total output lines` header is added (`lib.rs:54-79`).
- Captured streams carry `Warning: truncated output (original token count: N)` (`core/src/unified_exec/output.rs:35-62`).
- **In code mode the nested result is the raw, untruncated text unless `max_output_tokens` is set** (`context.rs:543-574`). Only what the script passes to `text()` reaches the model, and the `exec` and `wait` results are capped at their own 10000-token default.

**Result text** (`context.rs:596-647`): a header with `Chunk ID`, `Wall time: X seconds`, then either `Process exited with code N` or `Process running with session ID N`, then `Original token count`, then `Output:`. The function-call response always sets `success: Some(true)` (`context.rs:504-513`). Exit status exists only in the text. The legacy formatter writes `Exit code:`, `Wall time:`, `Total output lines:`, `Output:` (`core/src/tools/mod.rs:95-120`).

**Background processes**:
- At most `MAX_UNIFIED_EXEC_PROCESSES = 64` live sessions.
- When full, the manager prunes the least recently used session, preferring exited ones and protecting the 8 most recent (`process_manager.rs:1774-1845`).
- `supports_parallel_tool_calls` is `true` for `exec_command` (`exec_command.rs:167-169`).

### 3c. Rationale

- Sourced: the yield-then-session design supports both "interactive processes" and "completion-only calls" (`unified_exec/mod.rs:1-24`).
- Inference: the forced environment variables (`TERM=dumb`, `NO_COLOR`, pagers set to `cat`) remove the most common ways a CLI blocks or pollutes output in a non-interactive agent: pagers waiting for a keypress, ANSI escapes, and locale-dependent decoding.
- Inference: head plus tail truncation is tuned for build and test logs, where the command echo and setup appear at the top and the error and summary at the bottom.
- Inference: a 10 s default yield keeps turn latency low and makes long jobs explicit. The model must decide to wait.
- Inference: credentials are inherited by default because a coding agent that cannot run `git push` or `npm publish` is unhelpful. The sandbox, not environment scrubbing, is the security boundary.

### 3d. ELT implications

- **Long jobs.** `dbt run`, `dbt build`, `pip install`, and connector syncs routinely exceed 10 s. The model receives a `session_id` and must poll `write_stdin` with empty input (5–300 s per poll). Each poll is a turn, and in direct mode each turn is a full model call. Code mode can hide the polling loop inside one `exec` script. A data agent should add a "run to completion with a long timeout" path for known batch commands, or a dbt tool that blocks until `run_results.json` is written.
- **Wide query output.** Query output wider than the budget loses its middle rows, and nothing tells the model which rows survived. That makes it a poor channel for verifying table contents, which is exactly what ELT-Bench grades. A structured SQL tool should return counts, schemas, and a bounded sample with explicit truncation metadata. It should also push `COUNT(*)`, `DISTINCT`, and aggregate checks to the warehouse rather than print rows.
- **Log tails.** dbt prints its error summary at the end, so tail retention suits `dbt run` logs (inference).
- **Exit codes in prose.** Because `success` is always `true`, a model can misread a failed `dbt run` (exit 1) as success when it skims the output. A domain tool should return `status: error` as data.
- **No persistence across calls (inference from design).** Each `exec_command` is a fresh shell. `cd`, `export`, and virtualenv activation do not carry over, so commands should use `workdir` and explicit paths (`--project-dir`, `--profiles-dir`, `DBT_PROFILES_DIR=...`).
- **Login-shell PATH.** The login profile supplies PATH, so tools installed by the environment's profile, such as conda, pyenv, or a dbt venv, are visible.
- **Credentials.** Inherited credentials let `SNOWFLAKE_PASSWORD` or `AIRBYTE_*` variables reach `dbt` and connector CLIs without configuration. The same variables also reach anything else the model runs.

## 4. Sandboxing

### 4a. What

Codex runs commands, and applies patches, under an OS-level sandbox derived from a permission profile. A managed network proxy can sit in front of all egress.

### 4b. Mechanism

**Profiles and modes**:
- `PermissionProfile` has three variants: `Managed`, `Disabled`, and `External` (`protocol/src/models.rs:428-442`). The built-in profiles are `:read-only`, `:workspace`, and `:danger-full-access` (`models.rs:416-422`).
- The legacy `SandboxMode` is `read-only` | `workspace-write` | `danger-full-access` (`protocol/src/config_types.rs:116-126`).
- With no explicit `sandbox_mode`, a project with a trust decision gets `workspace-write`, and anything else gets `read-only` (`config/src/config_toml.rs:903-940`).
- `SandboxWorkspaceWrite` has `writable_roots`, `network_access` (default **false**), `exclude_tmpdir_env_var`, and `exclude_slash_tmp` (`config/src/types.rs:1334-1343`).
- `--add-dir` adds writable directories (`utils/cli/src/shared_options.rs:74-76`).
- Inside writable roots, `.git`, `.agents`, `.codex`, and `.aws` stay read-only (`protocol/src/permissions.rs:53-83`).

**macOS (Seatbelt)**:
- Commands run under `/usr/bin/sandbox-exec` (`sandboxing/src/seatbelt.rs:105`) with a base policy that begins `(deny default)` and is described as Chrome-inspired (`sandboxing/src/seatbelt_base_policy.sbpl:1-40`).
- Network policy (`seatbelt.rs:273-322`):
  - with network disabled and no proxy, the network section is empty, so **no network at all, including localhost**;
  - with network enabled: `(allow network-outbound)(allow network-inbound)`;
  - in proxy mode, only the local proxy ports are allowed.
- Unix sockets are handled separately (`seatbelt.rs:237-271`).

**Linux (bubblewrap + seccomp)** (`linux-sandbox/README.md:10-14`, `67-163`):
- `--ro-bind / /` makes the filesystem read-only, `--bind` restores each writable root, and protected subpaths are re-bound read-only.
- `--unshare-user`, `--unshare-pid`, and `--unshare-net` isolate the process.
- Seccomp blocks network syscalls and `io_uring`. In restricted mode `connect` is denied (`linux-sandbox/src/seccomp.rs:246`) and `socket` is allowed only for `AF_UNIX` (264-274). The deny action is `Errno(EPERM)` (358).
- A `ProxyRouted` mode permits only proxy-bound traffic (276-342).
- Legacy Landlock is retained but rejected for filesystem-restricted policies, and `UseLegacyLandlock` is deprecated (`features/src/lib.rs:1686`).

**Windows.** Codex uses either an elevated sandbox or a restricted-token sandbox (`core/README.md:23-88`), with Windows-specific approval guidance in the tool schema (`shell_spec.rs:319-324`).

**Managed network proxy** (`network-proxy/README.md`):
- Listeners: HTTP on `127.0.0.1:3128` and SOCKS5 on `8081`.
- Configured under `[permissions.<profile>.network]`: `enabled`, domain `allow`/`deny` lists, `mode = full|limited`, `allow_local_binding`, `unix_sockets`, and MITM hooks.
- Policy: allowlist-first, deny wins. Local and private addresses are blocked unless allowlisted. Limited mode permits only `GET`, `HEAD`, and `OPTIONS`. A block returns 403 with an `x-proxy-error` header.
- Optional credential substitution in bodies and AWS SigV4 re-signing (the `credential_masking` feature), so the sandboxed process can hold a placeholder rather than the real secret.
- Commands see `NETWORK_ACCESS_DENIED_MESSAGE = "Network access was denied by the Codex sandbox network proxy."` (`process_manager.rs:104-105`). Blocked hosts can raise a network approval with the reason `Network access to "<host>" is blocked by policy.` (`core/src/tools/orchestrator.rs:447`; `core/src/tools/network_approval.rs`).

**Native database ports (Linux).** The Linux README documents transparent TCP for non-HTTP protocols. Its example is `codex sandbox --transparent-tcp --permission-profile db -- psql -h pg.example`, and it advises "Use full managed SOCKS5 mode for native database ports." A private DNS stub maps names into `198.18.0.0/15`, and the relay forwards the original name and port to the proxy (`linux-sandbox/README.md:16-38`).

**Denial detection** (`sandboxing/src/denial.rs:13-72`):
1. If no sandbox was used or the exit code is 0, the command was not denied.
2. If any of stdout, stderr, or aggregated output contains one of `operation not permitted`, `permission denied`, `read-only file system`, `seccomp`, `sandbox`, `landlock`, or `failed to write file` (case-insensitive), it was denied.
3. Otherwise, exit codes 2, 126, and 127 mean not denied.
4. Otherwise, on Linux seccomp only, exit code 128+SIGSYS means denied.
5. Otherwise, not denied.

**Retry with escalation** (`core/src/tools/orchestrator.rs:114-578`). The orchestrator runs approval, then sandbox selection, then the first attempt. On a detected denial:
- It returns the error unchanged if `escalate_on_failure()` is false (402).
- It returns the error unchanged if `wants_no_sandbox_approval(policy)` is false (415). The code comment reads: "Under `Never` or `OnRequest`, do not retry without sandbox; surface a concise sandbox denial that preserves the original output." One exception exists: under `OnRequest`, a network-context denial with a restricted filesystem may still prompt.
- Otherwise it builds a retry reason, either the blocked host or `command failed; retry without sandbox?` (`orchestrator.rs:581-585`). It requests approval unless the original approval came from a user or hook and can be reused (`should_bypass_approval`, `core/src/tools/sandboxing.rs:352-358`). It then reruns with `SandboxType::None` (493-518).
- The default `wants_no_sandbox_approval` is `true` only for `UnlessTrusted`, and for `Granular` it follows `sandbox_approval` (`sandboxing.rs:367-374`). `apply_patch` overrides this to include `OnRequest`.

For `exec_command` under the default `on-request` policy, a sandbox denial therefore comes back to the model as output. The model must then decide to rerun with `sandbox_permissions: "require_escalated"`. The `on-request` prompt template instructs exactly that, including rerunning on "sandbox-related network errors (DNS/registry)" (`prompts/templates/permissions/approval_policy/on_request.md:26-32`). When a tool call errors with `SandboxDenied`, the handler returns the output and exit code with no session (`exec_command.rs:315-342`).

### 4c. Rationale

- Sourced: `--dangerously-bypass-approvals-and-sandbox` (alias `--yolo`) is "Intended solely for running in environments that are externally sandboxed" (`shared_options.rs:52-59`).
- Sourced: the orchestrator comment above explains why `Never`/`OnRequest` do not auto-retry. The goal is a concise denial that preserves the original output.
- Inference: the move from Landlock to bubblewrap trades a kernel-version-dependent filesystem LSM for mount-namespace isolation, which composes better with network namespaces and the transparent-TCP relay.
- Inference: denial detection is a heuristic because the OS gives no reliable signal that a failure came from the sandbox. Codex prefers false negatives (exit codes 2/126/127 are excluded) so that an ordinary usage error or missing binary is not turned into an escalation prompt.
- Inference: `.aws` is protected inside writable roots because a model editing credential files is a high-value attack path. `.git` is protected so the model cannot rewrite hooks that later run outside the sandbox.

### 4d. ELT implications

This section matters more for ELT-Bench than any other, because warehouses and connector APIs are network services.

- **Default network is off.** In `workspace-write`, network is off by default. On macOS that also blocks `localhost`, which rules out a Postgres or Airbyte container on `localhost:5432` or `localhost:8000`. On Linux, seccomp denies `connect` with `EPERM`. A Snowflake `dbt run` or an Airbyte API call fails until the run configuration grants network access. The options are `network_access = true`, a proxy allowlist (`*.snowflakecomputing.com`, the connector host), transparent TCP or SOCKS5 for native ports, `danger-full-access`, or an externally sandboxed container with `--yolo`.
- **Denial classification is uneven (inference from the keyword list).**
  - A connect denied by seccomp usually surfaces as "Operation not permitted", which matches.
  - A DNS failure ("could not translate host name", "nodename nor servname provided") or a proxy 403 relayed by a client library usually does not match. The model sees an ordinary connection error with no hint that sandbox policy caused it.
  - dbt exits with code 2 for unhandled errors. That passes the quick-reject only when no keyword appears.
  A data agent should classify network failures itself, with a probe of the target host and port and an explicit "network policy" field in its tool results.
- **DuckDB fits the default sandbox.** It is file-local and works under `workspace-write` as long as the `.duckdb` file and dbt's `target/` and `logs/` directories sit under a writable root.
- **Profiles outside the workspace.** `~/.dbt/profiles.yml` sits outside the workspace. Writing it under `workspace-write` fails unless `--add-dir ~/.dbt` is passed. The usual fix is a project-local profiles directory.
- **Credential masking helps cloud credentials.** The proxy's credential substitution and SigV4 re-signing are directly useful for S3- or GCS-staged loads (inference). The process can hold placeholders while the proxy injects real credentials, though only for HTTP(S) traffic that passes through the proxy.

## 5. Approval policy

### 5a. What

The approval policy decides which actions need a human (or automatic reviewer) yes before they run, and what happens to a sandbox denial.

### 5b. Mechanism

**Modes** (`protocol/src/protocol.rs:1181-1222`):
- `untrusted` maps to `UnlessTrusted`, documented as "Internal policy for projects marked untrusted". Setting it explicitly in config is an error (`UnsupportedUntrustedApprovalPolicyError`, `core/src/config/mod.rs:4203-4220`).
- `on-request` is the default. `on-failure` is now a serde alias for it.
- `granular` takes `GranularApprovalConfig { sandbox_approval, rules, skill_approval, request_permissions, mcp_elicitations }`.
- `never`.
- The defaults follow trust: a trusted project gets `OnRequest`, an untrusted one gets `UnlessTrusted`, and anything else gets the `OnRequest` default.

**Command classification** goes through execpolicy (`core/src/exec_policy.rs`):
- Rules are Starlark `prefix_rule(pattern, decision = allow|prompt|forbidden, justification, match, not_match)` plus `host_executable`. The strictest decision wins, and `codex execpolicy check` tests rules (`execpolicy/README.md`).
- Rules load from a `rules` directory with `default.rules` (`exec_policy.rs:61-63`).
- `create_exec_approval_requirement_for_parsed_commands` (`exec_policy.rs:366-517`) splits a command into segments. When **every** segment matches an explicit `allow` rule, the command is approved and **runs outside the sandbox** (`bypass_sandbox`, 496-510).
- A model-proposed `prefix_rule` becomes a `proposed_execpolicy_amendment` that the approver can persist.
- Overly broad prefixes are banned as suggestions (`BANNED_PREFIX_SUGGESTIONS`, line 64, including `/bin/bash`, `-c`, and `-lc`).

For commands that match no rule, `render_decision_for_unmatched_command_for_platform` (`exec_policy.rs:868-953`) decides:
- A dangerous command prompts, or is forbidden under `Never`.
- `Never` allows the command and relies on the sandbox.
- `UnlessTrusted` prompts.
- `OnRequest` allows the command. It prompts only when the filesystem is restricted *and* the model asked for a sandbox override (`require_escalated`).

**The "dangerous" heuristic is narrow.** It matches only `rm -f` / `rm --force`, including through `sudo`, `env`, `trap`, and nested shells up to depth 8 (`shell-command/src/command_safety/is_dangerous_command.rs:35`, `140-158`, `201-210`). Windows has its own rules (`windows_dangerous_commands.rs`). No known-safe command allowlist exists at this SHA. A search for `is_known_safe_command` finds nothing. Recollection: earlier Codex versions had `core/src/command_safety/is_safe_command.rs` with a read-only allowlist (`ls`, `cat`, `grep`, and so on). Its removal means safety now rests on the sandbox and explicit rules rather than on command-name classification.

**How escalation is phrased to the model** (`prompts/templates/permissions/approval_policy/on_request.md`):
- The template explains segmentation and states that advanced shell features are not rule-evaluated (1-22).
- To escalate, the model should "Provide the `sandbox_permissions` parameter with the value \"require_escalated\"", write a `justification` phrased as a question to the user, and optionally propose a `prefix_rule` (26-32).
- The template lists when to escalate (36-42) and gives prefix-rule guidance with examples (44-57).
- `never.md:1`: "Approval policy is currently never. Do not provide the `sandbox_permissions` for any reason, commands will be rejected."
- Supplying `justification` without `sandbox_permissions` is a parse error (`core/src/tools/handlers/mod.rs:99+`). Requesting escalation when the policy cannot prompt fails before execution with `approval policy is {policy:?}; reject command — you cannot ask for escalated permissions if the approval policy is ...` (`preparation.rs:303-310`).

**Automatic reviewer.** `--approve-for-me` (alias `--not-so-yolo`) routes approvals to "Guardian", an isolated synchronous reviewer, under `workspace-write` (`shared_options.rs:43-50`; `core/src/guardian/mod.rs:1-3`). Retry approvals granted by Guardian do not extend beyond the reviewed action (`orchestrator.rs`, comment above `retry_preapproved`).

**Exec mode** (`codex exec`):
- The run uses the config-derived policy unless `--yolo` is passed, which sets `DangerFullAccess` and `Never` (`exec/src/lib.rs:379-383`, `651`).
- When a human reviewer is configured and the policy is not `never`, it warns: "`codex exec` runs non-interactively and immediately rejects approval requests it receives." (`exec/src/approval_warning.rs:1-30`).
- The server-request handler rejects command, file-change, permission, `request_user_input`, and dynamic-tool requests with "... is not supported in exec mode" (`exec/src/lib.rs:2446-2540`). MCP elicitations are auto-cancelled (around line 2430).
- Relevant flags: `--json`, `--output-schema`, `--output-last-message`, `--ephemeral`, `--ignore-rules`, `--skip-git-repo-check` (`exec/src/cli.rs:23-109`).
- No `--full-auto` flag exists at this SHA.

### 5c. Rationale

- Sourced: `untrusted` is described as internal and tied to project trust, which explains why config cannot set it.
- Sourced: the `approval_warning.rs` comments note that "Even with every granular category disabled, a dangerous command can require approval to run within the existing sandbox", and that switching an untrusted project to `never` "would also allow ordinary sandboxed commands that currently require approval."
- Inference: with a strong sandbox as the default, the approval layer serves only to authorize leaving the sandbox. Command-name allowlists became redundant, and the remaining dangerous list covers only an action the sandbox cannot undo inside writable roots, a forced recursive delete.
- Inference: making an explicit allow rule bypass the sandbox lets an operator grant `dbt` or `snowsql` network and home-directory access by name without opening the whole session.

### 5d. ELT implications

- **Configure network up front.** An ELT-Bench harness runs headless, so every approval is a rejection. The sandbox and network posture must be chosen in advance. If the model reaches for `require_escalated` mid-task, it wastes a turn and sees a rejection. With `never`, the prompt tells it not to try. In a containerized benchmark the realistic configuration is `--yolo`, which leaves Codex's sandbox machinery out of the run entirely (inference about likely evaluation setups).
- **Prefix rules match the data-agent shape.** `prefix_rule(["dbt"], "allow")`, or `["snowsql"]`, or `["airbyte", ...]`, maps directly onto it: let the trusted data CLIs out of the sandbox and keep everything else in. Note that an allow rule bypasses the *whole* sandbox for that command, not just its network.
- **Warehouse-destructive SQL is unclassified.** Nothing flags `DROP TABLE`, `TRUNCATE`, or `CREATE OR REPLACE` against a warehouse, because they arrive as a string argument to a CLI. A data agent that cares about warehouse safety needs a SQL-level classifier, for example parse with sqlglot, flag DDL and DML against non-scratch schemas, and require confirmation or a dry run.

## 6. MCP

### 6a. What

Codex is an MCP client. It no longer ships an MCP *server* mode. Embedding happens through app-server (JSON-RPC) and exec-server.

### 6b. Mechanism

**Client**:
- Built on `rmcp`. Default timeouts are 30 s to start a server and 300 s per tool call (`codex-mcp/src/rmcp_client.rs:125-126`).
- Server config (`config/src/mcp_types.rs:232-312`) covers transport (stdio or streamable HTTP), auth/OAuth scopes, `environment_id`, `enabled`, and `required` (startup failure is fatal in `exec`). It also covers `startup_readiness`, `supports_parallel_tool_calls`, `tool_input_schema_max_bytes` (default 5000), `omit_tools_from`, `startup_timeout_sec`, `tool_timeout_sec`, `default_tools_approval_mode`, and `enabled_tools` / `disabled_tools` filters.
- Tool naming: `mcp__<server>__<tool>`, with delimiter `__` and a maximum name length of 128. Names are sanitized, and collisions get a 12-character hash suffix. In multi-environment sessions the name can carry an environment hash prefix (`codex-mcp/src/tools.rs:24`, `140-200`, `266-350`).
- When the model supports search, MCP tools are *deferred*. They stay out of the prompt until `tool_search` (BM25 in code mode) surfaces them (`spec_plan.rs:199-291`).
- In code mode, MCP tools become typed nested functions (`description.rs:60-135`, `284-286`).
- Resource tools expose MCP resources (`core/src/tools/handlers/mcp_resource*`).
- The `codex/sandbox-state` capability passes sandbox metadata to MCP servers in `_meta`, and a `codex/sandbox-launcher` lets a server launch processes under Codex's sandbox (`codex-mcp/README.md`).

**Output**:
- MCP results are formatted with a `Wall time ... Output:` header and truncated with the serialization allowance. The text-part truncation is `truncate_mcp_tool_result`, which adds a "Truncated tool output:" prefix (`utils/output-truncation/src/lib.rs:101-163`).
- `McpToolOutput` notes that "Code Mode keeps the raw result" (`core/src/tools/context.rs:180-280`).

**Server**:
- `cli/src/main.rs:144-222` lists the subcommands, and no `mcp-server` subcommand is among them. A vestigial reference remains at `codex-mcp/src/elicitation.rs:432`.
- `app-server` (JSON-RPC; `app-server/README.md`) and `exec-server` ("a JSON-RPC server for subprocesses and filesystem", `exec-server/README.md:1-25`) are the supported embedding surfaces.
- `message-board-mcp` is an unrelated `rmcp` server handler.

### 6c. Rationale

- Inference: deferring MCP tools behind search keeps the prompt prefix stable and small when many servers are attached, which matters for prompt caching. This topic belongs to the context-management note.
- Inference: dropping MCP-server mode in favor of app-server consolidates every client (IDE extensions, desktop, the exec CLI) on one richer protocol that can carry approvals, dynamic tools, and streaming events. MCP has no native way to express those.

### 6d. ELT implications

- MCP is how Codex would gain structured warehouse access, through a Snowflake, Postgres, or dbt MCP server. The design is sound for that: typed nested calls in code mode, a raw result that the script can filter, a 300 s default tool timeout suitable for queries, and per-server approval defaults.
- The 5000-byte default cap on tool input schemas (`tool_input_schema_max_bytes`) could clip rich connector-config schemas, such as Airbyte source specs (inference).
- A data agent that owns its own tools can expose them natively rather than through MCP. The useful lessons are tool deferral plus search for large connector catalogs, and the ability to hand a raw result to a code-mode filter.

## 7. Error recovery at the tool level

### 7a. What

Almost every tool failure becomes text returned to the model, which is expected to repair the call. Only a few classes abort the turn.

### 7b. Mechanism

**Error taxonomy.** `FunctionCallError` has four variants: `RespondToModel`, `FailedBeforeExecution`, `Blocked`, and `Fatal` (`tools/src/function_call_error.rs:5-16`).

**Argument errors**:
- Malformed JSON arguments produce `failed to parse function arguments: {err}` (`core/src/tools/handlers/mod.rs:90-97`).
- Unknown tools produce `unsupported call: {tool_name}` (`registry.rs:1344`).
- Patch grammar and verification errors are listed in section 2.

**Execution outcomes** (`ToolEmitter::finish`, `core/src/tools/events.rs:401-480`):
- A non-zero exit is returned to the model as content.
- Timeouts and denials format their output.
- Other runtime errors become `execution error: {err:?}`.
- User rejections become `exec command rejected by user` or `patch rejected by user`.

**exec_command failures** that are not denials become `exec_command failed: {err:?}`, middle-truncated to 900 bytes (`exec_command.rs:55`, `343-349`).

**Code mode**:
- Script exceptions return `Script error:\n...`.
- Status lines are `Script running with cell ID`, `Script terminated`, `Script completed`, and `Script failed` (`core/src/tools/code_mode/mod.rs:283-339`).
- A nested tool error is delivered to the script, which can catch it (`code_mode/mod.rs:395-458`, inference from the dispatch shape).

**Recovery paths**:
- A sandbox denial can be retried with approval (section 4).
- Shell-embedded patches are intercepted (section 2).
- A bare patch gets a corrective "Rerun as" message.
- Pre-verification keeps a failed patch from writing anything.

### 7c. Rationale

- Inference: error strings are written as instructions to the model ("Rerun as ...", "you cannot ask for escalated permissions if ..."). The error channel doubles as a prompt channel, and recovery relies on the model reading it rather than on harness-side retry logic.

### 7d. ELT implications

- dbt and warehouse errors arrive as raw CLI text inside a "successful" tool call. The model must find the failing model name, compiled SQL path, and database error within a head-and-tail-truncated log.
- A data agent can improve on this by parsing `run_results.json` (status per node, message, compiled path) and returning the first N failing nodes with their compiled SQL and database error as structured fields. That is a recovery-oriented error format.
- Codex has no notion of an idempotent retry for transient warehouse errors such as warehouse resume, rate limits, or lock timeouts. A data agent's warehouse tool should retry those itself and report only persistent failures.

## 8. Extensibility

### 8a. What

Codex offers hooks, a legacy notify command, plugins, skills, MCP servers, app-server dynamic tools, execpolicy rules, and layered config profiles.

### 8b. Mechanism

**Hooks** (`hooks/src/schema.rs:103-126`):
- Events: `PreToolUse`, `PermissionRequest`, `PostToolUse`, `PreCompact`, `PostCompact`, `SessionStart`, `UserPromptSubmit`, `SubagentStart`, `SubagentStop`, `Stop`, and `Interrupt`. The protocol also lists `SessionEnd` and `PreModelRequest` (`protocol/src/protocol.rs:1810-1823`).
- `PreToolUse` output can set `permissionDecision`, `permissionDecisionReason`, `updatedInput`, `additionalContext`, and `continue` (`hooks/schema/generated/pre-tool-use.command.output.schema.json`).
- For `exec_command`, the hook payload uses tool name `Bash` with `{"command": cmd}` (`exec_command.rs:402-413`). This mirrors the Claude Code hook convention (inference from the naming).
- `PostToolUse` can block and add context (`hooks/src/events/post_tool_use.rs`).
- Hooks must be trusted before they run unless `--dangerously-bypass-hook-trust` is passed (`shared_options.rs:61-64`).

**Notify.** Legacy `notify` runs a configured command with an `agent-turn-complete` JSON argument (`hooks/src/legacy_notify.rs:13-40`).

**Plugins.** A plugin lives at `.codex-plugin/plugin.json`, with manifest fields `name`, `version`, `description`, `keywords`, `paths { skills, onboarding_skill, mcp_servers, apps, hooks }`, and `interface` (`plugin/src/manifest.rs:8-36`). `Feature::Plugins` and `Feature::Apps` are stable (`features/src/lib.rs:2048`, `1874`).

**Skills.** Skills are `SKILL.md` directories. Bundled samples include `create-statusline`, `imagegen`, `openai-docs`, `review-agent`, `skill-creator`, and `skill-installer` (`skills/src/lib.rs:58-63`). Implicit skill invocation is detected for analytics (`core/src/skills.rs:238`).

**Dynamic tools.** App-server clients can register `Function` or `Namespace` tools with `name`, `description`, `input_schema`, and `defer_loading` (`protocol/src/dynamic_tools.rs:13-35`). `codex exec` rejects them. Extension tools live at `core/src/tools/handlers/extension_tools.rs`.

**Config profiles.** `--profile/-p <name>` layers `$CODEX_HOME/<name>.config.toml` over the base config (`shared_options.rs:34-36`). Related flags are `--cd`, `--worktree`, and `--add-dir` (66-76).

### 8c. Rationale

- Inference: there are two extension tiers. Declarative extensions (skills, rules, profiles, MCP config) need no code. Programmatic extensions (hooks, dynamic tools via app-server) need a host process. The headless CLI accepts only the declarative tier plus MCP, so `codex exec` stays reproducible.

### 8d. ELT implications

- An ELT-Bench run of Codex can be customized without forking it:
  - an `AGENTS.md` or skill containing dbt conventions;
  - a profile that enables network and adds `~/.dbt`;
  - execpolicy rules that let `dbt` out of the sandbox;
  - a `PostToolUse` hook that appends `dbt parse` diagnostics or a `run_results.json` summary as `additionalContext` after every `dbt` command;
  - a warehouse MCP server.
- That last hook is a cheap way to approximate a structured dbt tool, and gumbo should weigh it as a comparison point.
- Skills mirror a pattern gumbo could adopt: on-demand domain playbooks, such as connector setup, incremental models, and snapshot handling, loaded only when relevant.

## 9. Walkthrough: CSV to a warehouse, then a dbt model

The scenario: `data/orders.csv` must be loaded into DuckDB (variant A) or Snowflake (variant B). A dbt model `models/stg_orders.sql` must then be added, run, and checked. The tool calls below are illustrative reconstructions of how a code-mode Codex model would act, given the mechanisms cited above. The JavaScript shape follows `description.rs`, but the exact return value of nested calls is not reproduced here.

**Step 1: explore.** One `exec` call runs several nested shell calls.

```js
const a = await tools.exec_command({ cmd: "ls -la && head -5 data/orders.csv && wc -l data/orders.csv" });
const b = await tools.exec_command({ cmd: "cat dbt_project.yml; ls models; dbt --version" });
text(a); text(b);
```

Each nested `exec_command` runs in a fresh login shell under the sandbox with `TERM=dumb`. Code mode receives the raw output, and only what reaches `text()` enters context, so the model can grep the output down before printing it.

**Step 2: load.**
- Variant A (DuckDB): `exec_command({cmd: "python -c \"import duckdb; c=duckdb.connect('warehouse.duckdb'); c.execute(\\\"create or replace table raw.orders as select * from read_csv_auto('data/orders.csv')\\\")\""})`.
  - This works under `workspace-write` if `warehouse.duckdb` is under a writable root.
  - It fails if the `duckdb` Python package is missing, because `pip install` needs network, which is off by default.
  - In `codex exec` under `on-request`, the model's `require_escalated` retry is rejected outright.
  - Friction: package installation.
- Variant B (Snowflake): `snowsql -f load.sql`, or Python with `snowflake-connector-python`, running `PUT file://data/orders.csv @%orders` and then `COPY INTO`.
  - With network off, the connector fails at connect.
  - On Linux the `EPERM` from seccomp likely matches "operation not permitted", so the failure is classified as a denial. Under `on-request` it is still returned to the model rather than retried.
  - On macOS, DNS resolution can fail first, with a message that matches no keyword, so the model sees a plain connectivity error (inference).
  - Friction: the run needs network configured in advance (`network_access = true`, a proxy allowlist for `*.snowflakecomputing.com`, an allow rule for `snowsql`, or `--yolo`).
  - Credentials come from inherited environment variables, so no configuration is needed, and they are also visible to every other command.

**Step 3: write the model and config.** One `apply_patch` call:

```
*** Begin Patch
*** Add File: models/stg_orders.sql
+select
+    cast(order_id as integer) as order_id,
+    cast(order_date as date) as order_date,
+    lower(status) as status,
+    amount
+from {{ source('raw', 'orders') }}
*** Update File: models/sources.yml
@@ sources:
-  - name: raw
-    tables: []
+  - name: raw
+    tables:
+      - name: orders
*** End Patch
```

- All hunks are pre-verified. If the `sources.yml` context does not match, nothing is written and the model gets `Failed to find expected lines in models/sources.yml: ...`.
- The trim pass can accept a context line with different indentation, while the `+` lines keep the model's indentation (inference).
- Friction: a profile. When the project relies on `~/.dbt/profiles.yml`, writing it is outside the writable roots. The model must create `profiles.yml` in the project and pass `--profiles-dir .`, or the run must use `--add-dir ~/.dbt`.

**Step 4: run dbt.** `exec_command({cmd: "dbt run --select stg_orders --profiles-dir .", yield_time_ms: 30000})`.
- dbt startup and parse plus a Snowflake round trip often exceed 30 s, so the call returns `Process running with session ID N`.
- The model then polls with `write_stdin({session_id: N, chars: "", yield_time_ms: 120000})` until `Process exited with code N`.
- In direct mode each poll is a model turn. In code mode the script can loop on `wait`/`write_stdin` and return once.
- Friction: the success flag is always true, so a failed run (`exit code 1`) is detected only by reading the text. The dbt error usually survives truncation in the tail.

**Step 5: check.** `exec_command({cmd: "duckdb warehouse.duckdb -c 'select count(*), count(distinct order_id), min(order_date), max(order_date) from main.stg_orders'"})`, or the `snowsql` equivalent.
- Aggregate checks fit easily within the 10000-token cap.
- A `select *` over a large table is middle-truncated, which leaves an unrepresentative sample with no row-level marker of which rows were dropped.
- Friction: no structured result, no column types, and no way to diff against expected output except by printing it.

**Step 6: finish.** In `codex exec --output-schema`, the final message can be forced into JSON, which helps a benchmark harness collect artifacts.

**Friction summary for ELT-style tasks**:
1. Network posture must be decided before the run, since approvals cannot happen headless.
2. Batch commands run longer than the 10–30 s yield window and require polling.
3. Query and log output is plain text with a 10k-token head-and-tail cap.
4. Exit status is reported only in prose.
5. No SQL-aware safety or result tooling exists.
6. Paths outside the workspace (`~/.dbt`, connector configs in home directories) are read-only.
7. Package installation needs network.
8. Credentials are inherited by default. That makes setup easy but is a leak surface.

## Cross-cutting takeaways for gumbo

- **Adopt from Codex.** Gumbo can take several things directly:
  - a minimal generic core of shell plus a context-anchored, pre-verified patch format;
  - forced non-interactive environment variables;
  - head-and-tail truncation for logs;
  - yield-and-session handling for long processes;
  - a code-mode layer in which the model scripts multiple tool calls and filters raw output before it enters context;
  - execpolicy-style prefix rules that grant named CLIs elevated access;
  - deferred tool loading behind search for large connector catalogs.
- **Improve on Codex for data work.** Gumbo should add the following:
  - a SQL tool with typed results, row counts, and explicit truncation metadata;
  - catalog and schema introspection;
  - a dbt tool that reads `run_results.json` and `manifest.json` and blocks until completion with a generous timeout;
  - a SQL-level destructive-statement classifier;
  - network failures classified against the configured network policy, not keyword-matched;
  - exit status reported as data;
  - transient-error retry for warehouse calls;
  - project-local dbt profiles by default.

## Design-decision inventory

| Decision | Mechanism | Citation | Relevance to ELT-Bench |
|---|---|---|---|
| Code mode is the default action layer for most models | `tool_mode: code_mode_only` in 13/14 bundled models; JS in an I/O-free V8 isolate calls nested tools | `models-manager/models.json:20`, `1877`; `code-mode-protocol/src/description.rs:24-46`; `core/src/tools/mod.rs:69-91` | high |
| Shell is the universal adapter; no file-read, SQL, or HTTP tool | Core tool set is `exec_command`/`write_stdin`, `apply_patch`, `update_plan`, `view_image`, plus MCP | `core/src/tools/spec_plan.rs:1177-1462` | high |
| Legacy shell tool variants collapsed into unified exec | `ConfigShellToolType { UnifiedExec (aliases), Disabled }`; reserved names | `protocol/src/openai_models.rs:332-336`; `core/src/tools/registry.rs:614-622` | low |
| Yield-then-session process model | 10 s default yield (250–30000 ms); `session_id` for live processes; `write_stdin` polls 5–300 s | `core/src/unified_exec/mod.rs:69-78`, `212-219`; `process_manager.rs:1099-1107` | high |
| Up to 64 live sessions with LRU pruning | Prefer exited, protect 8 most recent | `core/src/unified_exec/process_manager.rs:1774-1845` | low |
| Forced non-interactive environment | `TERM=dumb`, `NO_COLOR`, pagers = `cat`, `C.UTF-8`, `CODEX_CI=1` | `core/src/unified_exec/process_manager.rs:92-103` | med |
| Login shell by default, environment snapshot | `-lc`; `allow_login_shell` defaults true; `ShellSnapshot` stable | `core/src/shell.rs:24-51`; `core/src/config/mod.rs:4316`; `core/src/shell_snapshot.rs` | med |
| Full environment inheritance including secrets | `inherit All`, `ignore_default_excludes = true` skips `*KEY*/*SECRET*/*TOKEN*` filter | `protocol/src/config_types.rs:252-283`; `protocol/src/shell_environment.rs:148-150` | med |
| Pipes by default, PTY on request | `tty` defaults false; can be disabled by config | `core/src/tools/handlers/unified_exec.rs:121-123`; `preparation.rs:165-229` | low |
| Token-based head+tail truncation at 10k tokens; requests can only lower it | 4 bytes/token; `…N tokens truncated…`; min(requested, policy) | `utils/string/src/truncate.rs:6`, `28-40`; `core/src/tools/context.rs:578-585` | high |
| Code mode sees raw (untruncated) nested output | `code_mode_result` returns raw text unless `max_output_tokens` set; 1 MiB head/tail buffer | `core/src/tools/context.rs:543-574`; `utils/head-tail-buffer/src/lib.rs:1-80` | high |
| Exit status only in prose; `success` always true | `Process exited with code N` header; `success: Some(true)` | `core/src/tools/context.rs:504-513`, `596-620` | high |
| Custom line-number-free patch format | Lark grammar; Add/Delete/Update/Move hunks; `@@` context anchors | `core/assets/tools/apply_patch.lark`; `apply_patch_spec.rs:5-28` | med |
| Lenient patch parsing for model habits | Heredoc stripping; non-strict mode | `apply-patch/src/parser.rs:46-53`, `154-245` | low |
| Four-pass fuzzy context matching | exact → rstrip → trim → Unicode punctuation normalization | `apply-patch/src/seek_sequence.rs:1-111` | med |
| Pre-verify every hunk, then apply sequentially (non-atomic) | `verify_apply_patch_args`; `ApplyPatchFailure` carries committed delta | `apply-patch/src/invocation.rs:171-255`; `apply-patch/src/lib.rs:282`, `438-469` | med |
| Shell-invoked `apply_patch` is intercepted | `APPLY_PATCH_COMMANDS`; handler routes to patch pipeline | `apply-patch/src/invocation.rs:27`; `exec_command.rs:229-267` | low |
| Patches applied in-process under a filesystem sandbox context | `FileSystemSandboxContext`; auto-approve inside writable roots | `core/src/tools/runtimes/apply_patch.rs:173-276`; `core/src/safety.rs:67-125` | med |
| OS sandbox per platform | Seatbelt `(deny default)`; bubblewrap + seccomp; Windows restricted token/elevated | `sandboxing/src/seatbelt_base_policy.sbpl:1-40`; `linux-sandbox/README.md:67-163`; `core/README.md:23-88` | med |
| Read-only by default; workspace-write for trusted projects | `derive_permission_profile` | `config/src/config_toml.rs:903-940` | high |
| Network off by default in workspace-write, including localhost on macOS | `network_access` default false; empty Seatbelt network policy; seccomp denies `connect` (EPERM) | `config/src/types.rs:1334-1343`; `sandboxing/src/seatbelt.rs:273-322`; `linux-sandbox/src/seccomp.rs:246`, `358` | high |
| Protected metadata inside writable roots | `.git`, `.agents`, `.codex`, `.aws` stay read-only | `protocol/src/permissions.rs:53-83` | low |
| Managed egress proxy with domain allowlists and credential substitution | HTTP 3128 / SOCKS5 8081; allow/deny; limited mode; SigV4 re-signing | `network-proxy/README.md` | high |
| Transparent TCP / SOCKS5 for native DB ports (Linux) | DNS stub + relay; `--transparent-tcp` | `linux-sandbox/README.md:16-38` | high |
| Keyword-heuristic sandbox-denial detection | 7 keywords, then exit-code quick-reject (2/126/127), SIGSYS on seccomp | `sandboxing/src/denial.rs:13-72` | high |
| No automatic unsandboxed retry for exec under on-request/never | `wants_no_sandbox_approval` false; denial returned to model | `core/src/tools/orchestrator.rs:412-436`; `core/src/tools/sandboxing.rs:367-374` | high |
| Patch denials do prompt for unsandboxed retry under on-request | `apply_patch` runtime overrides `wants_no_sandbox_approval` | `core/src/tools/runtimes/apply_patch.rs:125`, `139-146` | low |
| Model-initiated escalation via schema fields | `sandbox_permissions: require_escalated`, `justification`, `prefix_rule` | `core/src/tools/handlers/shell_spec.rs:9-95`; `prompts/templates/permissions/approval_policy/on_request.md:26-57` | med |
| `on-failure` folded into `on-request`; `untrusted` not user-settable | serde alias; config error | `protocol/src/protocol.rs:1181-1222`; `core/src/config/mod.rs:4203-4220` | low |
| No known-safe command list; dangerous list is only `rm -f` | `is_dangerous_command` with wrapper unwrapping (depth 8) | `shell-command/src/command_safety/is_dangerous_command.rs:35`, `140-210` | med |
| Explicit allow rules bypass the sandbox | Starlark `prefix_rule`; all segments allowed → `bypass_sandbox` | `core/src/exec_policy.rs:366-517`; `execpolicy/README.md` | high |
| Model-proposed rules become persistable amendments, broad prefixes banned | `proposed_execpolicy_amendment`; `BANNED_PREFIX_SUGGESTIONS` | `core/src/exec_policy.rs:64`, `366-517` | low |
| Headless exec rejects every approval request | Server requests answered "not supported in exec mode"; elicitations cancelled | `exec/src/lib.rs:2430-2540`; `exec/src/approval_warning.rs:1-30` | high |
| `--yolo` for externally sandboxed environments | `DangerFullAccess` + `Never` | `utils/cli/src/shared_options.rs:52-59`; `exec/src/lib.rs:379-383`, `651` | high |
| Automatic approval reviewer | `--approve-for-me` → Guardian | `utils/cli/src/shared_options.rs:43-50`; `core/src/guardian/mod.rs:1-3` | low |
| MCP client with namespaced, deferred, searchable tools | `mcp__server__tool`; deferral when search supported; 300 s tool timeout | `codex-mcp/src/tools.rs:140-350`; `core/src/tools/spec_plan.rs:199-291`; `codex-mcp/src/rmcp_client.rs:125-126` | med |
| MCP server mode removed; app-server/exec-server as embedding | No `mcp-server` subcommand | `cli/src/main.rs:144-222`; `exec-server/README.md:1-25` | low |
| Errors returned to the model as corrective text | `RespondToModel`; "Rerun as ...", "failed to parse function arguments" | `tools/src/function_call_error.rs:5-16`; `core/src/tools/events.rs:401-480`; `apply-patch/src/lib.rs:86-90` | med |
| Hooks with input rewriting and context injection | `PreToolUse.updatedInput`, `PostToolUse.additionalContext`; shell exposed as `Bash` | `hooks/src/schema.rs:103-126`; `exec_command.rs:402-413` | med |
| Plugins, skills, dynamic tools, layered profiles | `.codex-plugin/plugin.json`; `SKILL.md`; `DynamicToolSpec`; `--profile` | `plugin/src/manifest.rs:8-36`; `skills/src/lib.rs:58-63`; `protocol/src/dynamic_tools.rs:13-35`; `utils/cli/src/shared_options.rs:34-36` | med |
| Structured final output for automation | `--output-schema`, `--json`, `--output-last-message` | `exec/src/cli.rs:23-109` | med |
