# Spider-Agent family (Spider2 `methods/`): design notes for an ELT-Bench agent

## Provenance and conventions

- Source: https://github.com/xlang-ai/Spider2, `methods/` (plus `spider2-dbt/evaluation_suite/` and `spider2-dbt/examples/spider2-dbt.jsonl` for evaluation coupling).
- Pinned commit: `cafb867313aab4e674652054198f383cf4018943` (commit date 2026-08-12, message "Remove HTML span tags from news section").
- Retrieval: shallow, blobless, sparse clone; sparse set `methods spider2-dbt/evaluation_suite`, plus two single blobs read with `git show` (`spider2-dbt/examples/spider2-dbt.jsonl`, `spider2-dbt/examples/activity001/profiles.yml`). No repository code was installed or executed; Python was used only to parse files with `ast`/`json`.
- Permalink form: `https://github.com/xlang-ai/Spider2/blob/cafb867313aab4e674652054198f383cf4018943/<path>#L<line>`.
- Path abbreviations used in citations (all relative to the repo root at the pinned SHA):
  - `DBT/` = `methods/spider-agent-dbt/`
  - `LITE/` = `methods/spider-agent-lite/`
  - `SNOW/` = `methods/spider-agent-snow/`
  - `TC/` = `methods/spider-agent-tc/`
  - `EVAL/` = `spider2-dbt/evaluation_suite/`
  - Inside the Docker variants, `.../agent/` means `spider_agent/agent/`, `.../envs/` means `spider_agent/envs/`, `.../controllers/` means `spider_agent/controllers/`.
- "Inference:" marks a conclusion drawn from reading code or library defaults rather than from a README or paper statement.
- ELT-Bench details are not part of this source. Statements about ELT-Bench below are limited to the project brief (agents build extract/load into a warehouse, then dbt transformations, graded by comparing produced tables) and are labeled as assumptions where they go further.

## 1. Summary of distinctive design decisions

1. **Plain-text ReAct, one action per turn.** The model emits `Thought: ... Action: <Name>(args)`; actions are recovered with per-action regexes, not native function calling (Docker variants). The tool-call variant switches to an XML `<tool_call>` text protocol, still parsed by regex.
2. **Tiny, generic action space.** dbt tasks get exactly five actions: `Bash`, `CreateFile`, `EditFile`, `LOCAL_DB_SQL` (read-only DuckDB/SQLite query), `Terminate`. dbt itself is driven through `Bash` (`dbt run`). There is no dbt-aware tool (no compile, no lineage, no manifest reader, no test runner).
3. **Discovery over provision.** The dbt agent receives only the one-sentence task plus a hint list; the project files, YAML specs and DuckDB schema are discovered with `ls`/`cat`/SQL. The SQL variants instead pre-stage schema documents (DDL.csv plus per-table JSON with sample rows) and external-knowledge files in the workspace.
4. **Fixed step budget with no budget awareness per step.** 30 steps for dbt, 20 for lite/snow, 25 rounds for the tool-call variant; the budget is printed once in the system prompt, and no remaining-step counter is shown.
5. **Sliding-window memory with raw observations.** Up to 25 (dbt, lite) or 30 (snow) observation/action pairs are kept verbatim; older pairs are dropped wholesale, with no summarization. Each observation is truncated at 30,000 characters (dbt) or 40,000 (lite/snow). The tool-call variant keeps the full history but truncates each tool output to 2,000 characters.
6. **Shallow recovery heuristics.** Exact-duplicate-action detection against only the previous action (second repeat aborts the episode), a parse-failure nudge with a cumulative cap of four, LLM-API retry with exponential backoff, and oldest-pair eviction on context overflow.
7. **Evaluation by artifact handoff.** For Spider2-dbt the agent must `Terminate` with the DuckDB file name; the submission script copies only that file, and the grader compares selected tables and selected columns against a gold DuckDB, ignoring column names and row order with a 0.01 numeric tolerance. An agent that exhausts its budget without terminating scores 0 even if the database is already correct.
8. **Greedy, single-sample decoding.** dbt defaults to `gpt-4o`, temperature 0, top_p 0.9, 2,500 max output tokens; no self-consistency, voting or reflection pass. The tool-call variant supports multiple rollouts but picks one terminated rollout at random.
9. **One disposable Docker container per task** with the task directory copied into a host folder and bind-mounted read-write at `/workspace`; the mutated host folder is the evaluated artifact.
10. **A dbt-variant-only execution bug:** every non-repeated action is executed twice, which changes several observations the model sees (Section 3.1, 3.4).

## 2. `methods/` directory listing (at the pinned SHA)

| Subdirectory | One-line description |
|---|---|
| `methods/gold-tables/` | Two JSONL files (`spider2-lite-gold-tables.jsonl`, `spider2-snow-gold-tables.jsonl`, 547 lines each) mapping each `instance_id` to its ground-truth table list (`{"instance_id": ..., "gold_tables": [...]}`), offered as an "oracle tables" setting. |
| `methods/spider-agent-dbt/` | Docker-based Spider-Agent configured for Spider 2.0-DBT (68 DuckDB dbt projects); the deepest-studied variant here. Carries legacy BigQuery/Snowflake/Postgres/ClickHouse prompt branches from the original Spider2 setting. |
| `methods/spider-agent-lite/` | Docker-based Spider-Agent for Spider 2.0-Lite (BigQuery, Snowflake, SQLite); schema documents pre-staged in the workspace; final answer is a CSV. |
| `methods/spider-agent-snow/` | Same codebase as lite, hard-wired to the Snowflake prompt and action set for Spider 2.0-Snow. |
| `methods/spider-agent-tc/` | Docker-free "tool-call" Spider-Agent for Spider 2.0-Snow: XML-tagged text tool calls, a FastAPI tool server (bash, Snowflake SQL, terminate), thread-pool parallelism, multiple rollouts; final answer is a SQL string. |

No other method directories exist at this SHA. In particular, no ReFoRCE directory (or any non-Spider-Agent method) is present under `methods/`; any such method covered elsewhere must come from another commit or repository.

Shared lineage: `DBT/`, `LITE/` and `SNOW/` each vendor a near-identical `spider_agent` package (agent, actions, prompts, LLM wrapper, Docker env, controllers). `diff -r LITE/spider_agent SNOW/spider_agent` differs only in `agents.py` and `envs/spider_agent.py`. `TC/` is an independent re-implementation.

### 2.1 Parameter and behavior differences across variants

| Setting | dbt | lite | snow | tc |
|---|---|---|---|---|
| Max steps | 30 (`DBT/run.py:55`) | 20 (`LITE/run.py:55`) | 20 (`SNOW/run.py:55`) | 25 rounds (`TC/run.sh:13`) |
| History window (pairs) | 25 (`DBT/run.py:57`) | 25 (`LITE/run.py:57`) | 30 (`SNOW/run.py:57`) | unbounded |
| Temperature / top_p | 0 / 0.9 (`DBT/run.py:61-62`) | 0.5 / 0.9 (`LITE/run.py:61`) | 0.5 / 0.9 (`SNOW/run.py:61`) | 0.7 / 0.9 (`TC/run.sh:10-11`) |
| Max output tokens | 2,500 (`DBT/run.py:63`) | 2,500 | 2,500 | 12,000 (`TC/run.sh:12`) |
| Default model | `gpt-4o` (`DBT/run.py:60`) | `gpt-4o` | `gpt-4o` | `claude-3-7-sonnet-20250219` (`TC/run.sh:9`) |
| Observation cap | 30,000 chars (`DBT/.../envs/spider_agent.py:32`) | 40,000 chars (`LITE/.../envs/spider_agent.py:31`) | 40,000 chars | 2,000 chars per tool (`TC/servers/tools/bash_tool.py:10`, `snowflake_tool.py:13`) |
| Action set | Bash, Terminate, CreateFile, EditFile, LOCAL_DB_SQL (`DBT/.../agent/agents.py:82`) | per type; BigQuery: Bash, Terminate, BIGQUERY_EXEC_SQL, CreateFile, EditFile (`LITE/.../agent/agents.py:67`) | Bash, Terminate, SNOWFLAKE_EXEC_SQL, CreateFile, EditFile (`SNOW/.../agent/agents.py:68`) | execute_bash, execute_snowflake_sql, terminate (`TC/prompts/spider_agent.txt:22-63`) |
| Bash parse regex | escape-aware double-quoted string (`DBT/.../agent/action.py:67`) | non-greedy to first `)` (`LITE/.../agent/action.py:67`) | same as lite | XML tags (`TC/agent/message_processor.py:77-91`) |
| Each action executed | twice (bug, `DBT/.../agent/agents.py:250,259`) | once (`LITE/.../agent/agents.py:246`) | once | once |
| Final answer | DuckDB file name | CSV file name (or text) | CSV file name | SQL string |
| Task field | `instruction` | `question` (`LITE/.../agent/agents.py:64`) | `instruction` | `instruction` |

## 3. Deep dive: `spider-agent-dbt`

### 3.1 Agent loop

**(a) What it does.** A single-threaded ReAct loop: build the message list, call the LLM once, parse one action, execute it in the container, feed the observation back, repeat until `Terminate` or a stop condition.

**(b) Mechanism.**

- Driver: `DBT/run.py:129-221` iterates tasks sequentially; for each it builds `Spider_Agent_Env` (`DBT/run.py:199-204`), calls `agent.set_env_and_task(env)` (`:206`), then `agent.run()` (`:209`), then writes `spider/result.json` with `finished`, `steps`, `result`, `result_files` and the full trajectory (`:212-217`), then stops and removes the container (`:221`).
- Agent constructor defaults (`DBT/.../agent/agents.py:27-36`) are overridden by `run.py` arguments (`DBT/run.py:104-112`).
- Loop: `DBT/.../agent/agents.py:227-270`.
  - Initial observation is the literal string "You are in the folder now." (`:232`).
  - `while not done and step_idx < self.max_steps` (`:236`).
  - `predict(obs)` (`:238-240`) builds `messages = history + [user "Observation: {obs}"]` (`:119-128`), calls `call_llm` with `model, messages, max_tokens, top_p, temperature` (`:129-135`), retries in a `while not status` loop (`:118-141`), parses the action and the thought (`:144-153`), then appends the observation and a re-serialized assistant turn to history (`:158`, `:172-192`).
  - Parse failure (`action is None`): increment a cumulative `retry_count`; if it exceeds 3, break; otherwise set the observation to a fixed nudge (`:241-247`). The step counter still advances (`:268`), so parse failures consume budget.
  - Execution: `obs, done = self.env.step(action)` runs unconditionally (`:250`); then, if the action equals the previous one, the observation is replaced with a warning (first repeat) or the episode returns `(False, "ERROR: Repeated action")` (second consecutive repeat) (`:252-257`); otherwise the action is executed a second time and its observation replaces the first (`:258-261`).
  - Termination: `env.step` sets `done=True` only for `Terminate` (`DBT/.../envs/spider_agent.py:233-235`); the agent then records `action.output` as the result (`DBT/.../agent/agents.py:263-267`).
- Per-action wall-clock limit: `DEFAULT_TIME_OUT = 200` seconds (`DBT/.../envs/spider_agent.py:31`), enforced with `SIGALRM` (`DBT/.../envs/utils.py:34-47`, used at `DBT/.../envs/spider_agent.py:207`); a timeout produces the observation "Action execution time exceeded!" (`:238-239`).

**Step anatomy (as sent to the model at step k):**

```
[system]    DBT_SYSTEM with {work_dir}, {action_space}, {max_steps}, {task} filled in
[user]      Observation: You are in the folder now.
[assistant] Thought: <thought 1>\n\nAction: <repr(action 1)>
[user]      Observation: <obs 1>
...
[user]      Observation: <obs k-1>\n          <- appended only for this call
```

The assistant turns stored in history are reconstructions (`"Thought: {}\n\nAction: {}"` with `str(action)`, `DBT/.../agent/agents.py:182-190`), not the raw model output.

**Budget exhaustion.** When `step_idx` reaches 30, the loop exits with `done=False, result=""` (`DBT/.../agent/agents.py:270`). `run.py` still writes `result.json` with `"finished": false` and `"result": ""`. The submission extractor maps an empty result to `answer_type: "answer"` with an empty answer and copies no file (`DBT/get_spider2_submission_data.py:78-79`), and the evaluator only runs `duckdb_match` for `answer_type == "file"` (`EVAL/evaluate.py:58-101`), so the task scores 0 regardless of the database state left on disk. The same holds for the early exits (4 parse failures, 2 consecutive repeats).

**The double-execution bug (dbt only).** Comparing `DBT/.../agent/agents.py:249-261` with `LITE/.../agent/agents.py:238-248` shows line 250 was added in the dbt copy without removing the original call at line 259. Consequences (inference from the controller code):

- `CreateFile` on a new path: the first call writes the file; the second returns "File ... already exists." (`DBT/.../controllers/python.py:233-234`). The model therefore never sees a creation success message for a new model file; it sees what looks like a conflict.
- Non-idempotent shell commands (`mv`, `rm`, `>>` appends, `dbt run` side effects) run twice; the model sees only the second, possibly failing, output (for example `rm` reporting a missing file it just deleted).
- `dbt run` costs up to two 200-second slots per step.
- `EditFile`, `LOCAL_DB_SQL` and `Terminate` are effectively idempotent.

**(c) Rationale.** No README rationale beyond "An Agent Method Baseline for Spider 2.0 based on Docker environment" (`DBT/README.md:3`). Inference: the design is a minimal, model-agnostic baseline that any chat-completion API can drive (text protocol, no native tools), sequential to keep the `SIGALRM` timeout valid (signals only fire in the main thread).

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: simple to port to a new environment; one action per step makes trajectories easy to log and replay; per-action timeout bounds runaway commands.
- Weaknesses: 30 steps is tight for a pipeline that must inspect sources, configure loading, write many dbt models, run, debug and verify; no planning phase or task decomposition; no budget awareness, so the agent cannot ration exploration; termination is required for credit in Spider2-dbt (ELT-Bench may grade the warehouse directly, which would remove this coupling, but the loop has no "finalize before budget runs out" mechanism either way); the double-execution bug corrupts feedback for exactly the file-creation actions dbt work depends on; a 200-second ceiling may be short for warehouse-scale `dbt run` or load jobs.

### 3.2 Prompts

**(a) What it does.** A single system prompt per task type carries the role, the full action-space documentation, task-type hints, the response format, a skeletal example and the task text. There is no separate user task message and no few-shot trajectory.

**(b) Mechanism.**

- Selection: `task_config['type'] == 'DBT'` (from each JSONL row, e.g. `{"instance_id": "playbook001", ..., "type": "DBT"}`) selects `DBT_SYSTEM` and the five-action set (`DBT/.../agent/agents.py:81-84`). The action-space text is the concatenation of each class's `get_action_description()` (`:83`).
- Template: `DBT/.../agent/prompts.py:122-158`. Structure:
  1. Role line: "You are a data scientist proficient in database, SQL and DBT Project." (`:123`).
  2. Environment and budget: starts in `{work_dir}`; only listed actions; "The maximum number of steps you can take is {max_steps}." (`:124-126`).
  3. `# ACTION SPACE #` with `{action_space}` (`:128-129`).
  4. `# DBT Project Hint#`, ten numbered directives (`:131-141`). Key ones: read dbt project files first; data is in DuckDB, explore with `LOCAL_DB_SQL`, "do **not** use the DuckDB CLI" (`:133`); "The project is an unfinished project." (`:135`); use the YAML to find incomplete model SQLs; "you must not attempt to modify the yml file" (`:136`); "After writing all required SQL, run `dbt run` to update the database." (`:137`); "do not easily assume the task is complete" (`:138`); "verify the new data models generated in the database" (`:139`); "you do not need to modify existing SQL files" unless clearly unfinished (`:140`); "terminate the DuckDB file name, DON't TERMINATE with CSV FILE." (`:141`).
  5. `# RESPONSE FROMAT #`: one analysis with prefix `Thought: `, one action with prefix `Action: ` (`:143-146`).
  6. `# EXAMPLE INTERACTION #`: an empty skeleton (`Observation: ...`, `Thought: ...`, `Action: ...`) (`:148-152`), not a worked example.
  7. `# TASK #` followed by `{task}` (`:154-155`).
- Size: the assembled DBT system prompt without the task is 4,642 characters (about 1.2k tokens), of which 2,225 characters are action documentation (measured by parsing the files with `ast`).
- Task text: Spider2-dbt instructions are short natural-language requests (mean 173 characters over 68 tasks), for example "Complete the project of this database to show the metrics of each traffic source ..." (`spider2-dbt/examples/spider2-dbt.jsonl`, row `playbook001`). Rows carry only `instance_id`, `instruction`, `type`.
- Optional plan injection: `--plan` appends `REFERENCE_PLAN_SYSTEM` with `task_config['plan']` (`DBT/run.py:75`, `DBT/.../agent/agents.py:65-66,94-95`, `DBT/.../agent/prompts.py:251-256`). No dbt task row contains `plan`, so this path would raise at runtime if enabled (inference).
- Legacy branches in the same file: `PG_SYSTEM` (`DBT/.../agent/prompts.py:202-239`) is a dbt-on-Postgres variant that additionally requires exporting every model to CSV via `psql \COPY` and terminating with a comma-separated CSV list; `CH_SYSTEM` (`:161-198`) for ClickHouse; `BIGQUERY_SYSTEM`, `SNOWFLAKE_SYSTEM`, `LOCAL_SYSTEM` (`:1-119`). `run.py` always launches `spider_agent-image` (`DBT/run.py:190`), so the Postgres and ClickHouse images (`DBT/spider_agent/images/spider_agent_postgres-image/`, `.../spider_agent_clickhouse-image/`) are not selected by the current driver (inference: vestigial).
- Provider adaptation: for Claude the system message is merged into the first user turn (`DBT/.../agent/models.py:160-163`); for `o1*` models the system role is rewritten to `user` (`:76`).

**(c) Rationale.** Inference: the hints encode the Spider2-dbt task contract (pre-existing YAML defines target models; the agent fills missing SQL; the YAML is ground truth and must not be edited; the DuckDB file is the deliverable). The emphatic capitals and repeated warnings (e.g. against CSV termination) suggest they were added in response to observed failure modes.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: the "YAML is the spec; do not edit it; verify generated models" guidance transfers directly to dbt-stage work where schema YAML describes target models; the prompt is short, leaving room for observations.
- Weaknesses: no guidance on extraction/loading, source connectors, warehouse DDL, or dependency order between models; no worked example of a successful dbt trajectory; the role ("data scientist") and hints assume a pre-scaffolded project with one local DuckDB file, which an ELT pipeline built from scratch will not have; the hints are DuckDB-specific ("do not use the DuckDB CLI") and the terminate contract is file-based.

### 3.3 Action space and parsing

**(a) What it does.** Five text-encoded actions; the parser extracts the action substring from the response and tries each action class's regex in a fixed order.

**(b) Mechanism.**

| Action | Syntax shown to the model | Parse regex | Executor |
|---|---|---|---|
| `Bash` | `Bash(code="shell_command")` (`DBT/.../agent/action.py:60-62`) | `Bash\(code="((?:\\.|[^"\\])*)"\)`, last match, then `unicode_escape` decoding (`:67-76`) | `docker exec bash -c <code>` in tracked cwd (`DBT/.../controllers/python.py:81-95`) |
| `CreateFile` | `CreateFile(filepath="path"):` then a fenced block (`:109-117`) | `CreateFile\(filepath=(.*?)\).*?```[ \t]*(\w+)?[ \t]*\r?\n(.*)[\r\n \t]*```` (greedy body to the last fence) (`:122`) | refuses if the file exists; `mkdir -p` then `echo "<escaped>" > path` (`DBT/.../controllers/python.py:224-242`) |
| `EditFile` | `EditFile(filepath="path"):` then a fenced block; full overwrite (`:147-155`) | same shape as CreateFile (`:160`) | refuses if the file is missing; `echo "<escaped>" > path` (`DBT/.../controllers/python.py:244-255`) |
| `LOCAL_DB_SQL` | `LOCAL_DB_SQL(file_path="db", command="sql", output="file.csv" or "direct")` (`:181`) | `LOCAL_DB_SQL\(file_path=(.*?), command=(.*?), output=(.*?)\)` (`:189`) | writes a Python script from `LOCAL_SQL_TEMPLATE`, runs it in the container (`DBT/.../controllers/python.py:116-125`) |
| `Terminate` | `Terminate(output="literal_answer_or_output_path")` (`:555`) | `Terminate\(output=(.*?)\)` (`:567`) | sets `done=True` (`DBT/.../envs/spider_agent.py:233-235`) |

Parsing pipeline (`DBT/.../agent/agents.py:194-223`):

1. Extract the action substring with the first matching pattern among `Action:? (.*?)Observation`, `Action:? (.*?)Thought`, `Action:? (.*?)$`, `^(.*?)Observation` (DOTALL) (`:199-205`); fall back to the whole response (`:206-207`).
2. Try classes in the order `[Bash, Terminate, CreateFile, EditFile, LOCAL_DB_SQL]` (`:82`, `:210-214`); first non-None wins.
3. If nothing matched, replace `\_` with `_` and `'''` with a triple backtick, then retry (`:215-221`).
4. Thought is `Thought:(.*?)Action` or the whole response (`:146-150`).

Parse-failure handling: observation "Failed to parse action from your response, make sure you provide a valid action." (`:247`); four failures per episode end it (`:243-246`).

Details that matter in practice (inference from the code):

- `LOCAL_DB_SQL` opens DuckDB with `read_only=True` (`DBT/.../agent/sql_template.py:311`), so the agent can inspect but cannot create tables through SQL; all writes go through `dbt run`.
- The SQL text is embedded in a Python f-string (`command = f"""{sql_command}"""`, `DBT/.../agent/sql_template.py:334`), and the whole script is written with a shell `echo "..."` that escapes only `"`, backtick and `$` (`DBT/.../controllers/python.py:103,113`). SQL containing `{...}` (DuckDB struct literals, Jinja) is evaluated as Python, and backslashes or `"""` can corrupt the script.
- File writes use the same `echo` path (`DBT/.../controllers/python.py:225,240,253`), so file content passes through bash double-quote processing: `\\` collapses to `\`, and a trailing newline is added.
- `Bash` decoding via `unicode_escape` (`DBT/.../agent/action.py:76`) mangles non-ASCII text (UTF-8 bytes reinterpreted as Latin-1).
- Each `Bash` call is a fresh `bash -c`; only the cwd is tracked, and only when the command starts with `cd ` (`DBT/.../controllers/python.py:87-93`). For `cd X && cmd`, `cmd` runs but its output is replaced by a "changed directory" message. Environment variables do not persist. Any command containing the substring `venv` runs but returns a refusal message (`:85-86`).
- The action docs are internally inconsistent: `LOCAL_DB_SQL` examples use `output="directly"` while the description says `"direct"` (`DBT/.../agent/action.py:182-184`); any non-`.csv` output prints (`DBT/.../agent/sql_template.py:321-325`), so both work.
- History shows `CreateFile` re-serialized with `'''` delimiters by the overriding `__repr__` (`DBT/.../agent/action.py:129-130`), not the documented triple-backtick form; the `'''` fallback at `DBT/.../agent/agents.py:216` suggests models imitated it. `Bash` is re-serialized without re-escaping inner quotes (`DBT/.../agent/action.py:78-79`), so a model copying its own history can produce syntax the strict regex rejects.

**(c) Rationale.** README lists the actions with one-line purposes (`DBT/README.md:94-103`). Inference: text actions allow any chat model; `CreateFile`/`EditFile` exist because writing multi-line SQL through `Bash` heredocs is error-prone; whole-file overwrite avoids diff/patch parsing; read-only SQL prevents the agent from writing tables outside dbt, keeping the dbt project the single source of truth.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: `Bash` is general enough to call `dbt`, a loader CLI or `curl` an API; read-only exploration SQL protects the warehouse from ad hoc writes; whole-file writes are simple and avoid patch drift.
- Weaknesses: no remote-warehouse SQL action for dbt tasks (ELT-Bench's target warehouse, if remote such as Snowflake, would need one; verify against the ELT-Bench repo); no dbt-specific tools (`dbt compile`/`dbt ls`/selective `--select` runs, `dbt test`, manifest or lineage reading) beyond what the model types into Bash; brittle quoting through regex plus Python f-strings plus `echo`; whole-file `EditFile` forces rewriting long models to change one line; one action per turn makes multi-file scaffolding slow under a 30-step cap.

### 3.4 Observations

**(a) What it does.** Every action yields a single string observation, truncated to a fixed length and wrapped as `Observation: ...` in the next user turn.

**(b) Mechanism.**

- Truncation: `MAX_OBS_LENGTH = 30000` characters; longer outputs are cut and suffixed with "[Observation too long, truncated; Try other commands to get the left part.]" (`DBT/.../envs/spider_agent.py:32,245-250`). Head-only truncation; no tail retention.
- Bash: combined stdout and stderr from `exec_run` (exit code ignored), UTF-8 decoded with `errors="ignore"` and stripped (`DBT/.../controllers/python.py:83,95`); empty output becomes "Command executed successfully. No output." (`DBT/.../envs/spider_agent.py:256-258`).
- SQL: `pd.read_sql_query(command, conn)` then either `df.to_csv(output)` plus "Output saved to: ..." or `print(df)` (`DBT/.../agent/sql_template.py:318-325`); errors become `ERROR: <exception>` (`:326-327`); empty output becomes "SQL command executed successfully. No output." (`DBT/.../envs/spider_agent.py:266-267`). Inference from pandas defaults (no display options are set): printed frames longer than 60 rows show only the first and last 5 rows, and wide frames are column-elided to fit the default display width, so the "direct" mode hides most of a wide or long result while CSV mode hides all of it until the agent `cat`s the file.
- Files: after `CreateFile`/`EditFile`, `.csv`, `.json`, `.xml`, `.yaml`/`.yml` files are parse-checked (`DBT/.../envs/utils.py:15-32`); success prints "File X created and written successfully." or "File X edited successfully."; a parse error prints "Falied to validate file X, error: ..." (`DBT/.../envs/spider_agent.py:271-291`). `.sql` files are not validated.
- Double-execution effects (Section 3.1): the visible observation for a new `CreateFile` is "File ... already exists."; for other actions it is the second execution's output.
- dbt output: whatever `dbt run` prints, including per-model status lines and compile/database errors; `profiles.yml` sets `use_colors: True` (e.g. `spider2-dbt/examples/activity001/profiles.yml`), so ANSI codes may appear (inference; depends on dbt's TTY detection, and `exec_run` allocates no TTY).

**(c) Rationale.** Inference: a large cap (30k chars) favors showing whole YAML/SQL files at the cost of context; truncation with an explicit hint pushes the model toward `head`/`grep`/`sed -n`.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: raw error text from dbt and DuckDB is passed through, which supports self-correction; YAML syntax validation catches broken schema edits.
- Weaknesses: no structured observation (exit code, changed files, row counts, dbt run summary); head-only truncation drops the end of long `dbt run` logs where failures and the summary usually are; pandas repr elision hides columns needed to verify wide marts; misleading observations from the double execution.

### 3.5 History and context

**(a) What it does.** Keeps the system prompt plus the most recent N observation/action pairs verbatim; drops the oldest pair when the provider reports an overflow-like error.

**(b) Mechanism.**

- Window: after each step, if `len(history) > 2*max_memory_length + 1`, keep `[system] + history[-2*max_memory_length:]` (`DBT/.../agent/agents.py:191-192`), i.e. 25 pairs with the dbt default (`DBT/run.py:57`). With 30 steps, the window starts evicting from step 26; the evicted turns are the earliest, typically the project and YAML reads.
- Stored assistant turns are reconstructed `Thought` plus `repr(action)` (`DBT/.../agent/agents.py:182-190`); raw responses are kept only in the trajectory log (`:161`, `:272-287`).
- Overflow handling: if `call_llm` returns `False` with one of `context_length_exceeded`, `rate_limit_exceeded`, `max_tokens`, `unknown_error`, drop the oldest user/assistant pair (`history[0] + history[3:]`) and retry (`:137-139`); any other failure code raises (`:140-141`).
- Inference about the default GPT path: `requests.post` does not raise on HTTP errors, so an error body produces `KeyError` on `['choices']`, which has no `.response`, so the code becomes `unknown_error` after three attempts with 8, 16 and 32 second sleeps (`DBT/.../agent/models.py:34-58`). A genuine context overflow is therefore handled as `unknown_error`: about 56 seconds of backoff per evicted pair. A persistent non-context error (e.g. invalid key) empties the history to the system prompt and then retries indefinitely, because `[system] + [system][3:]` no longer shrinks.
- No token counting is performed despite `tiktoken` in `DBT/requirements.txt:10`.

**(c) Rationale.** Inference: a fixed pair window is the simplest bound on prompt growth; the system prompt is pinned because it holds the task and action docs.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: the task and tool docs never fall out of context; recent errors stay verbatim for repair.
- Weaknesses: worst case 25 pairs times 30k characters (about 190k tokens) exceeds many context windows, so eviction is driven by provider errors instead of a budget; no summary or scratchpad of discovered facts (source schemas, model-to-file mapping, completed models), which an ELT pipeline with many tables needs; eviction removes exactly the early discovery turns that later steps depend on.

### 3.6 Environment

**(a) What it does.** One fresh Docker container per task with the task's dbt project and DuckDB file copied into a host directory that is bind-mounted read-write at `/workspace`.

**(b) Mechanism.**

- Per-task output directory `output/<model>-<suffix>/<instance_id>` is deleted and recreated (`DBT/run.py:130-131,173-177`).
- Container name `<experiment_id>-<instance_id>` (`DBT/run.py:194`); any existing container with that name is stopped and removed (`DBT/.../envs/spider_agent.py:117-125`); the mount directory is emptied (`:127-129`); the container runs detached with a TTY and stdin open, volume `{abs(mnt_dir): {'bind': '/workspace', 'mode': 'rw'}}` (`:131-140`); 2-second start-up delay (`:30,154`). If the image is missing it is built from `spider_agent/images/<name>/Dockerfile` or pulled (`:141-149`).
- Setup: `copy_all_subfiles` copies `spider2-dbt/examples/<instance_id>/` into the mount directory (`DBT/run.py:191`, `DBT/spider_agent/configs/general.py:86-98`). A SHA-256 snapshot of all files is taken after setup to later report added/changed files (`DBT/.../envs/spider_agent.py:83,159-170,190-202`).
- Image: `python:3.11` with pandas, duckdb, google-cloud-bigquery, snowflake-connector-python, scikit-learn and others, plus `dbt-duckdb`, all unpinned (`DBT/spider_agent/images/spider_agent-image/Dockerfile:1-21`). Network access is not disabled (no `network_disabled` passed), so `pip install` and `dbt deps` are possible.
- Task workspaces: 69 project directories under `spider2-dbt/examples/` (68 graded tasks), each with `dbt_project.yml`, `profiles.yml`, `models/`; 47 ship pre-vendored `dbt_packages/` (counted from the git tree). DuckDB files are not in git; they are downloaded via `gdown` and merged by `spider2-dbt/setup.py:67-76`. The profile points dbt at a project-local DuckDB file (`path: "./activity.duckdb"`, `schema: main` in `activity001/profiles.yml`).
- dbt invocation: only through `Bash`, e.g. `dbt run` from `/workspace` (prompt hint `DBT/.../agent/prompts.py:137`).
- Database access: `LOCAL_DB_SQL` runs a generated Python script inside the container, opening the DuckDB file read-only (Section 3.3).
- Reset: none within an episode; isolation comes from a fresh copy and container per task. `env.close()` stops and removes the container (`DBT/.../envs/spider_agent.py:101-104`), leaving the mutated workspace on the host.
- Inference: after a 200-second timeout, the in-container process (e.g. a long `dbt run`) keeps running and holding the DuckDB write lock, so later read-only opens or `dbt run` calls can fail with lock errors.

**(c) Rationale.** README: "based on Docker environment" (`DBT/README.md:3`). Inference: Docker gives reproducible tooling and keeps agent shell access off the host; bind-mounting makes the evaluated artifact simply the host folder.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: clean per-task isolation and a natural artifact boundary; the workspace-as-artifact pattern also captures generated configs and SQL for debugging.
- Weaknesses: the environment models only a local file database; ELT-Bench's extract/load stage presumably requires reaching source systems and a warehouse over the network with credentials, which this environment provides only by accident (open network, credentials files copied in by setup for the SQL variants); no snapshot/rollback of database state within an episode; unpinned dependencies make results drift.

### 3.7 Knowledge provision

**(a) What it does.** For dbt, nothing about the project, schema or data is placed in the prompt. Everything is discovered with tools.

**(b) Mechanism.**

- Up front: only the system prompt (role, action docs, hints, task sentence) (`DBT/.../agent/agents.py:81-84`) and the observation "You are in the folder now." (`:232`).
- Project structure and YAML: discovered with `Bash` (`ls`, `cat`); the hints direct the agent to read the YAML first and to treat it as the spec (`DBT/.../agent/prompts.py:132-136`).
- Schema and data: discovered with `LOCAL_DB_SQL` (e.g. querying `information_schema` or `SHOW TABLES` in DuckDB, sampling rows).
- External knowledge: Spider2-dbt rows have no `external_knowledge` field (`spider2-dbt/examples/spider2-dbt.jsonl`); one project ships a root `README.md` (`qualtrics001`).
- Contrast (lite/snow): the setup scripts copy schema documents per database (`DDL.csv` plus one JSON per table with columns, types, descriptions and sample rows) and the task's external-knowledge markdown into each workspace (`LITE/spider_agent_setup_lite.py:100-142`, `SNOW/spider_agent_setup_snow.py:42-57,80-87`); prompts direct the agent to read them and forbid `INFORMATION_SCHEMA` queries (`LITE/.../agent/prompts.py:14-15`, `SNOW/.../agent/prompts.py:55-57`). The tool-call variant inlines the external-knowledge text and an `ls` of the schema directory into the first user message (`TC/agent/prompt_builders.py:38-59`).

**(c) Rationale.** Inference: Spider2-dbt is framed as a repository-level task ("a comprehensive, repository-level text-to-SQL task", top-level `README.md:28`), so understanding the repository is part of what is measured; the SQL variants pre-stage schema because live schema discovery on large BigQuery/Snowflake catalogs is slow and costly.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: discovery generalizes to unseen layouts; the YAML-as-spec habit is valuable for the transformation stage.
- Weaknesses: discovery spends scarce steps (the tool-call sample result shows 24 of 25 rounds spent on schema reading, Section 4.3); no automatic digest of `dbt_project.yml`, `schema.yml`, `sources.yml`, model DAG or warehouse catalog; no retrieval over documentation. An ELT agent likely benefits from a pre-computed project and source digest delivered up front (the lite/snow approach) plus targeted tools for detail.

### 3.8 Error handling and recovery

**(a) What it does.** A handful of fixed heuristics; no reflection, critique, or verification pass beyond prompt advice.

**(b) Mechanism.**

- Repeated action: dataclass equality with the immediately previous action only. First repeat: observation replaced by a three-times-repeated warning, "you MUST provide a DIFFERENT SQL code or Python Code or different action." (`DBT/.../agent/agents.py:252-257`). Second consecutive repeat: episode ends with "ERROR: Repeated action" (`:253-254`). Alternating loops (A, B, A, B) are not detected.
- Parse failures: nudge observation; cumulative cap of 4 per episode (`:241-247`).
- LLM API errors: up to 3 attempts per call with exponential sleeps (GPT: `4 * 2**(i+1)` seconds; Azure/Claude: `10 * 2**(i+1)`) (`DBT/.../agent/models.py:34-58,113-130,177-197`); on `content_filter`, append a note that the data is fictional and retry (`:49-51`); on overflow-like codes, evict the oldest pair (Section 3.5).
- Stop sequences `["Observation:", "\n\n\n\n", "\n \n \n"]` are defined (`DBT/.../agent/models.py:25`) but passed only on the Azure, Groq and DashScope paths (`:115,232,338`), not on the default GPT path; the action-extraction regex cuts at a hallucinated `Observation` instead (`DBT/.../agent/agents.py:199`).
- Execution errors: surfaced as raw text (dbt errors, Python tracebacks, `ERROR: <exception>` from SQL); per-action timeout message; YAML/JSON/CSV parse validation after file writes.
- Prompt-level self-correction: "do not easily assume the task is complete" and "verify the new data models" (`DBT/.../agent/prompts.py:138-139`).
- Resumability: `--retry_failed` reruns tasks whose `result.json` is unfinished or contains "FAIL"/"error" (`DBT/run.py:165-171`).

**(c) Rationale.** Inference: the repeat detector targets the common degenerate loop of resubmitting the same failing SQL; the content-filter note targets Azure filtering of benchmark data.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: cheap guards against the most common degenerate loops; raw errors give the model what it needs to fix SQL.
- Weaknesses: no error classification (compile vs. runtime vs. data mismatch), no automatic `dbt run --select` of the failing model, no row-count or schema check against the YAML, no test execution, no rollback; aborting on a second repeat can throw away a nearly finished pipeline; no "stuck" detection beyond exact repeats.

### 3.9 Evaluation coupling (Spider2-dbt)

**(a) What it does.** The agent's `Terminate(output=...)` names the artifact; a post-processing script packages that file; the evaluator compares specified tables and columns in it against a gold DuckDB.

**(b) Mechanism.**

- Required agent output: `Terminate(output="<name>.duckdb")`; the hint forbids CSV termination (`DBT/.../agent/prompts.py:141`).
- Packaging: `get_spider2_submission_data.py` reads each `spider/result.json`, strips a `/workspace/` prefix, and if the named path exists copies only that file into `<submission>/<instance_id>/` with `answer_type: "file"`; an empty result becomes `answer_type: "answer"` with no file; a nonexistent path becomes a text answer (`DBT/get_spider2_submission_data.py:63-122`). It writes `results_metadata.jsonl` (`:131-133`).
- Grader: `EVAL/evaluate.py` merges gold and results by `instance_id` over the intersection only (`:35-40`), so instances without a `result.json` drop out of the denominator rather than counting as failures (`:118-123`). For `answer_type == "file"` with `func == "duckdb_match"`, it calls `duckdb_match(result_db, gold_db, condition_tabs, condition_cols, ignore_orders)`; any exception scores 0 (`:96-101`).
- `duckdb_match` (`EVAL/eval_utils.py:184-243`): for each table in `condition_tabs`, `SELECT * FROM <table>` from both files (`:211-215`); a missing table scores 0 (`:221-224`); for each gold column in `condition_cols`, some predicted column must match as a whole vector (`EVAL/eval_utils.py:109-149`). Matching ignores column names and column order, allows extra predicted columns, optionally sorts values per column (`ignore_order`), requires equal row counts, treats NaN as equal, and compares numbers with `abs_tol=1e-2` (`:111,113-130`).
- Gold configuration: all 68 entries in `EVAL/gold/spider2_eval.jsonl` use `duckdb_match` with explicit `condition_tabs`, explicit column-index subsets, and `ignore_orders` all true (counted by parsing the file). Example: `playbook001` checks table `attribution_touches`, columns `[15, 16, 17, 18]` (`EVAL/gold/spider2_eval.jsonl:1`).

**(c) Rationale.** Inference: checking only the task's target tables and a column subset tolerates incidental differences (extra helper columns, column naming) and focuses credit on the values the task asks for.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: grading on materialized tables, not SQL text, matches ELT-Bench's table-comparison grading in spirit.
- Weaknesses: Spider-Agent's habits are tuned to a lenient grader (names ignored, extra columns allowed, 0.01 tolerance). If ELT-Bench matches columns by name or checks types and exact values (assumption to verify against its evaluator), naming discipline and exact schema conformance become critical and nothing in Spider-Agent enforces them. The termination-to-credit coupling and single-file handoff are Spider2-specific; an ELT agent should leave the warehouse in its final state continuously rather than rely on a final handoff.

### 3.10 Models and settings

**(a) What it does.** One sample per step at fixed decoding settings; a provider switch keyed on the model-name prefix.

**(b) Mechanism.**

- Defaults: `--model gpt-4o`, `--temperature 0`, `--top_p 0.9`, `--max_tokens 2500`, `--max_steps 30`, `--max_memory_length 25` (`DBT/run.py:55-63`).
- Providers by prefix (`DBT/.../agent/models.py:26-477`): `gpt*` raw HTTPS to the OpenAI chat-completions endpoint (`:26-58`); `o1*` with `max_completion_tokens=10000` and no temperature/top_p (`:60-104`); `azure/*` via `AzureOpenAI` (`:106-130`); `claude*` and `gemini-1.5-pro-latest` via a hard-coded third-party OpenAI-compatible relay URL authenticated with `GEMINI_API_KEY` (`:132-197`, `:418-477`); `mixtral*` via Groq (`:200-251`); `deepseek*` (`:252-302`, which returns after one attempt because the `return` sits inside the loop at `:302`); `qwen*`/`llama3.1*` via DashScope (`:306-354`); `codellama*`/`mistralai*` via Together (`:360-414`).
- No self-consistency, best-of-n, voting, critic model or reflection. `--plan` (reference plan) is the only augmentation (Section 3.2).

**(c) Rationale.** Inference: temperature 0 for dbt (vs. 0.5 for lite/snow) favors reproducible long code edits; a long provider list supports leaderboard benchmarking of many models with the same scaffold.

**(d) ELT-Bench strengths and weaknesses.**

- Strengths: deterministic decoding eases debugging; model-agnostic.
- Weaknesses: 2,500 output tokens per step can truncate a long dbt model or a multi-file response, and there is no continuation mechanism; no use of extended reasoning or sampling diversity to escape local failures; provider wrappers have inconsistent error semantics (Section 3.5).

## 4. How the other variants differ from `spider-agent-dbt`

### 4.1 `spider-agent-lite` (Spider 2.0-Lite: BigQuery, Snowflake, SQLite)

- Loop: identical structure, but each action executes once (`LITE/.../agent/agents.py:216-257`, single `env.step` at `:246`). 20 steps, temperature 0.5 (`LITE/run.py:55,61`).
- Task routing: `run.py` sets `type` from the instance-id prefix: `bq`/`ga` to Bigquery, `local` to Local, `sf` to Snowflake (`LITE/run.py:151-157`); instruction field is `question` (`LITE/.../agent/agents.py:64`).
- Actions: BigQuery tasks get `Bash, Terminate, BIGQUERY_EXEC_SQL, CreateFile, EditFile` (`LITE/.../agent/agents.py:67`); the schema-introspection actions `BQ_GET_TABLES`, `BQ_GET_TABLE_INFO`, `BQ_SAMPLE_ROWS` exist in `action.py` but are not offered, because schema comes from pre-staged files; Snowflake tasks get `SNOWFLAKE_EXEC_SQL` (`:71`); local tasks get `LOCAL_DB_SQL`.
- Remote SQL actions: `BIGQUERY_EXEC_SQL(sql_query=..., is_save=True|False, save_path=...)` and `SNOWFLAKE_EXEC_SQL(...)` (`LITE/.../agent/action.py`, same definitions as `DBT/.../agent/action.py:199-313`) run generated Python scripts that load credentials from `/workspace/*_credential.json`, then either save a CSV or `print(df)` (`LITE/.../agent/sql_template.py:91-166`). Snowflake's `cursor.execute` sits outside the `try`, so SQL errors surface as full tracebacks (`:143`).
- Bash parser is weaker: `Bash\(code=(.*?)\)` stops at the first `)` (`LITE/.../agent/action.py:67`), so commands containing parentheses (Python one-liners, subshells, SQL) are truncated. The dbt variant's escape-aware regex fixes this.
- Prompts: BigQuery prompt directs the agent to `DB_schema` folders with `DDL.csv` and per-table JSON, and forbids `INFORMATION_SCHEMA` queries (`LITE/.../agent/prompts.py:11-20`). Terminate must name a CSV (`LITE/.../agent/action.py:443`). Lite's own `DBT_SYSTEM` is an older, shorter version with a truncated sentence (`LITE/.../agent/prompts.py:140-175`, `:152`).
- Observation cap 40,000 characters (`LITE/.../envs/spider_agent.py:31`).
- Knowledge: schema documents and external-knowledge markdown copied into each workspace by `LITE/spider_agent_setup_lite.py:100-142`; credentials copied per task (`:146-169`).
- Evaluation coupling: CSV result files compared by the lite evaluation suite (`LITE/README.md:48-66`); local SQLite/DuckDB files are deleted from the output folder after the run (`LITE/run.py:223-232`); empty answers are written as a one-cell CSV (`LITE/get_spider2lite_submission_data.py`, diff against the dbt script).

### 4.2 `spider-agent-snow` (Spider 2.0-Snow)

- Same code as lite except: always the Snowflake prompt and action set, regardless of task type (`SNOW/.../agent/agents.py:68-70`); instruction field `instruction`; history window 30 pairs (`SNOW/run.py:57`).
- Snowflake prompt (`SNOW/.../agent/prompts.py:51-78`, identical to lite's): read markdown first; read `DDL.csv` then table JSON; never query `INFORMATION_SCHEMA` or `SHOW DATABASES/TABLES`; final result "MUST be a CSV file"; tips to use fully qualified `DATABASE.SCHEMA.TABLE` names and to double-quote column names.
- Setup: `SNOW/spider_agent_setup_snow.py` copies schema folders by `db_id` (`:42-57`), external knowledge (`:80-87`) and credentials.

### 4.3 `spider-agent-tc` (tool-call format, Spider 2.0-Snow)

- Architecture: Docker-free. A FastAPI tool server (`TC/servers/serve.py:14-52`) loads tools by module discovery (`TC/servers/utils/tool_registry.py:36-54`) and runs them in a thread pool; the agent (`TC/agent/llm_agent.py`) processes tasks with a `ThreadPoolExecutor` of 16 workers (`TC/run.sh:14`, `TC/agent/llm_agent.py:168-182`) over a shuffled task list (`:143`).
- Protocol: the system prompt documents three functions in an XML schema and requires replies of the form `<tool_call><function=name><parameter=p>value</parameter></function></tool_call>`, "one tool_call at a time", with reasoning before the call (`TC/prompts/spider_agent.txt:20-88`). The prompt opens with "You are Qwen, a helpful AI assistant" even when run with Claude (`:1`). Inference: the format mirrors the XML function-calling style used by OpenHands-like agents and Qwen coder models.
- Parsing: only the first `<tool_call>` is parsed and anything after it is dropped from the stored assistant message (`TC/agent/message_processor.py:57-72`); parameters by regex (`:86-91`); `execute_bash` gets a `work_dir` defaulting to the task's schema directory (`:93-94`). A response with no tool call gets a format reminder ("Please follow the <tool_call> tag format ...") and consumes a round (`:13-25`).
- Tools: `execute_bash` with a 30-second timeout and 2,000-character cap, returning stdout on success and only stderr on failure (`TC/servers/tools/bash_tool.py:9-70`); `execute_snowflake_sql` returning CSV text cut at 2,000 characters on a line boundary with a note giving total rows and characters (`TC/servers/tools/snowflake_tool.py:12-120`); non-query statements are committed (`:93-95`) despite the prompt saying the tool is query-only; `terminate(answer)` (`TC/servers/tools/terminator_tool.py:6-18`). The agent-side HTTP call to the tool server times out at 30 seconds (`TC/agent/message_processor.py:112-116`), shorter than the Snowflake 60-second network timeout (inference: long queries surface as "API error").
- History: full conversation, no window; tool results are sent back as `user` messages (`TC/agent/message_processor.py:50-53`).
- Knowledge: the first user message contains the question, the full external-knowledge text (or "None"), an `ls` of the schema directory, and a reminder to use three-part names (`TC/agent/prompt_builders.py:38-59`).
- Recovery: up to 500 LLM retries with 0.2-second sleeps (`TC/agent/llm_agent.py:33-64`); no repeated-action detection; no context-overflow handling.
- Output and sampling: `terminate` carries the final SQL; `rollout_number` rollouts per task are supported; the converter picks one terminated rollout at random and writes `<instance_id>.sql` (`TC/convert_to_submission_format.py:29-36,62-76`); unterminated runs are skipped. This is sampling without selection, not self-consistency.
- Bundled evidence: the one committed result (`TC/results/claude-3-7-sonnet-20250219_temp0.7_rounds25_rollout1_exp4/sf_bq024.json`) is an unterminated 25-round run with 24 `execute_bash` calls and 1 `execute_snowflake_sql` call, and 14 of 25 tool outputs truncated at the 2,000-character cap (counted by parsing the JSON). It illustrates the exploration-exhausts-budget failure mode.
- Rationale: README says it enables "quick benchmarking without Docker dependency" with performance matching the Docker agent (`TC/README.md:3-5`).

## 5. Implications for an ELT-Bench agent (inference unless cited)

- **Stage coverage.** Spider-Agent covers only the transformation half of an ELT task, and only for a pre-scaffolded project over a local DuckDB file. Extract/load (source inspection, connector configuration, warehouse DDL, load verification) has no dedicated actions, prompts or knowledge in any variant. An "adapted Spider-Agent" for ELT-Bench must therefore add at least warehouse SQL execution and loader control; the adaptation details should be taken from the ELT-Bench repository, not inferred from this code.
- **Budget and planning.** A 30-step, one-action-per-step loop with no plan, no decomposition and no budget display is the main structural ceiling for multi-model pipelines. Batch file writes, a plan/checklist artifact, and remaining-budget display are direct remedies.
- **Context.** Replace the raw sliding window with a persistent fact store (source schemas, model inventory, run status) and summarized older turns; truncate observations head-and-tail.
- **Tooling for dbt.** Add `dbt compile`/`dbt run --select`/`dbt test`/`dbt ls` wrappers with structured results (status per model, error per model, row counts), a YAML-to-model checklist, and post-run schema conformance checks against the YAML.
- **Feedback integrity.** Avoid the dbt variant's double execution and lossy shell-echo file writing; write files through a direct file API and return exit codes.
- **Grader alignment.** Spider-Agent is tuned to a grader that ignores column names and tolerates extra columns; the ELT-Bench grader's exact matching rules should drive naming and typing checks inside the agent.
- **Termination.** Spider2-dbt only credits terminated runs; an ELT agent should keep the warehouse continuously in its best state and finalize early rather than depend on a last-step handoff.

## 6. Design-decision inventory

| Decision | Mechanism | Citation | Variant(s) | Relevance to ELT-Bench |
|---|---|---|---|---|
| Text-protocol ReAct (Thought/Action) | System prompt response format; regex extraction of the action substring | `DBT/spider_agent/agent/prompts.py:143-146`; `DBT/spider_agent/agent/agents.py:194-223` | dbt, lite, snow | med |
| XML tool-call text protocol | `<tool_call><function=...><parameter=...>` parsed by regex; first call only | `TC/prompts/spider_agent.txt:67-88`; `TC/agent/message_processor.py:57-101` | tc | med |
| One action per step | Classes tried in fixed order, first match wins; `matches[-1]` within a class | `DBT/spider_agent/agent/agents.py:210-214`; `DBT/spider_agent/agent/action.py:70` | all | high |
| Fixed step budget, shown once | `--max_steps` in prompt; no per-step counter | `DBT/run.py:55`; `DBT/spider_agent/agent/prompts.py:126`; `LITE/run.py:55`; `TC/run.sh:13` | all | high |
| Score 0 when budget runs out | Empty result maps to empty text answer; grader only checks files | `DBT/spider_agent/agent/agents.py:270`; `DBT/get_spider2_submission_data.py:78-79`; `spider2-dbt/evaluation_suite/evaluate.py:58-101` | dbt (lite/snow analogous) | high |
| Minimal five-action set for dbt | Bash, Terminate, CreateFile, EditFile, LOCAL_DB_SQL | `DBT/spider_agent/agent/agents.py:82` | dbt | high |
| dbt driven only via Bash | Hint "run `dbt run`"; no dbt tool | `DBT/spider_agent/agent/prompts.py:137` | dbt | high |
| Read-only exploration SQL | DuckDB opened `read_only=True`; writes only via dbt | `DBT/spider_agent/agent/sql_template.py:311` | dbt, lite (local) | high |
| Remote-warehouse SQL actions | Generated Python scripts with credential files, CSV save or print | `LITE/spider_agent/agent/sql_template.py:91-166` | lite, snow | high |
| Whole-file create/overwrite edits | CreateFile refuses existing; EditFile requires existing; `echo >` | `DBT/spider_agent/controllers/python.py:224-255` | dbt, lite, snow | med |
| Shell-echo file writing | Escapes only `"`, backtick, `$`; bash double-quote processing applies | `DBT/spider_agent/controllers/python.py:225,240,253` | dbt, lite, snow | med |
| SQL embedded in Python f-string | `command = f"""{sql_command}"""` | `DBT/spider_agent/agent/sql_template.py:334` | dbt, lite | low |
| Escape-aware Bash regex | `Bash\(code="((?:\\.|[^"\\])*)"\)` plus `unicode_escape` | `DBT/spider_agent/agent/action.py:67-76` | dbt | med |
| Non-greedy Bash regex | `Bash\(code=(.*?)\)` truncates at first `)` | `LITE/spider_agent/agent/action.py:67` | lite, snow | med |
| Double execution of each action | `env.step` at line 250 and again at 259 | `DBT/spider_agent/agent/agents.py:250,259` | dbt | high |
| Stateless shell with tracked cwd | Fresh `bash -c`; cwd updated only for commands starting `cd ` | `DBT/spider_agent/controllers/python.py:81-95` | dbt, lite, snow | med |
| Per-action timeout | `SIGALRM` 200 s; timeout text as observation | `DBT/spider_agent/envs/spider_agent.py:31,207,238-239`; `DBT/spider_agent/envs/utils.py:34-47` | dbt, lite, snow | med |
| Tool timeouts and caps | Bash 30 s / 2,000 chars; Snowflake CSV 2,000 chars with row-count note | `TC/servers/tools/bash_tool.py:9-55`; `TC/servers/tools/snowflake_tool.py:12-84` | tc | med |
| Head-only observation truncation | 30k (dbt) or 40k (lite/snow) chars plus hint text | `DBT/spider_agent/envs/spider_agent.py:32,245-250`; `LITE/spider_agent/envs/spider_agent.py:31` | dbt, lite, snow | high |
| Unstructured SQL output | `print(df)` at pandas defaults or CSV file | `DBT/spider_agent/agent/sql_template.py:318-327` | dbt, lite, snow | med |
| File syntax validation after writes | CSV/JSON/XML/YAML parse check; SQL not checked | `DBT/spider_agent/envs/utils.py:15-32`; `DBT/spider_agent/envs/spider_agent.py:271-291` | dbt, lite, snow | med |
| Sliding-window history of raw pairs | Keep system plus last 2N messages | `DBT/spider_agent/agent/agents.py:191-192`; `DBT/run.py:57`; `SNOW/run.py:57` | dbt, lite, snow | high |
| Full unbounded history | All turns kept; tool output as user turns | `TC/agent/message_processor.py:27-53` | tc | med |
| Reconstructed assistant turns | `Thought` plus `repr(action)` replaces raw output in history | `DBT/spider_agent/agent/agents.py:182-190`; `DBT/spider_agent/agent/action.py:129-130` | dbt, lite, snow | low |
| Overflow handling by evicting oldest pair | On listed error codes drop `history[1:3]` and retry | `DBT/spider_agent/agent/agents.py:137-141`; `DBT/spider_agent/agent/models.py:34-58` | dbt, lite, snow | med |
| Exact-repeat detection vs previous action | Warn once, abort on second consecutive repeat | `DBT/spider_agent/agent/agents.py:252-257` | dbt, lite, snow | med |
| Parse-failure nudge with cap | Fixed message; 4 failures end episode | `DBT/spider_agent/agent/agents.py:241-247` | dbt, lite, snow | low |
| Format-reminder on missing tool call | Inject reminder user turn; consumes a round | `TC/agent/message_processor.py:13-25` | tc | low |
| LLM retry with backoff | 3 tries, exponential sleeps; content-filter note | `DBT/spider_agent/agent/models.py:34-58,49-51` | dbt, lite, snow | low |
| High retry count, short sleep | 500 tries, 0.2 s | `TC/agent/llm_agent.py:33-64` | tc | low |
| Stop sequences only on some providers | Defined globally, passed on Azure/Groq/DashScope only | `DBT/spider_agent/agent/models.py:25,115,232,338` | dbt, lite, snow | low |
| Prompt-only verification | Hints to verify models and not assume completion | `DBT/spider_agent/agent/prompts.py:138-139` | dbt | high |
| YAML as immutable spec | "must not attempt to modify the yml file" | `DBT/spider_agent/agent/prompts.py:136` | dbt | high |
| Discovery-based knowledge for dbt | No project, schema or YAML content in prompt | `DBT/spider_agent/agent/agents.py:81-84,232` | dbt | high |
| Pre-staged schema documents | DDL.csv plus per-table JSON with samples copied into workspace | `LITE/spider_agent_setup_lite.py:110-142`; `SNOW/spider_agent_setup_snow.py:42-57` | lite, snow | high |
| External knowledge as file vs inline | Copied into workspace (lite/snow) or inlined in first user turn (tc) | `LITE/spider_agent_setup_lite.py:105-107`; `TC/agent/prompt_builders.py:40-44` | lite, snow, tc | med |
| Ban on catalog queries | Do not query `INFORMATION_SCHEMA`/`SHOW TABLES` | `SNOW/spider_agent/agent/prompts.py:57`; `TC/prompts/spider_agent.txt:9` | lite, snow, tc | low |
| Optional reference plan injection | `--plan` appends task-provided plan | `DBT/run.py:75`; `DBT/spider_agent/agent/prompts.py:251-256` | dbt, lite | low |
| Per-task fresh Docker container | Remove same-name container; new container per task | `DBT/spider_agent/envs/spider_agent.py:112-157` | dbt, lite, snow | med |
| Host bind mount as artifact | Task copied to host folder, mounted rw at `/workspace` | `DBT/spider_agent/envs/spider_agent.py:127-131`; `DBT/spider_agent/configs/general.py:86-98` | dbt, lite, snow | med |
| File-change snapshot | SHA-256 of files after setup; added/changed list in result | `DBT/spider_agent/envs/spider_agent.py:159-202` | dbt, lite, snow | low |
| Unpinned toolchain image | `python:3.11`, unpinned pip packages, `dbt-duckdb` | `DBT/spider_agent/images/spider_agent-image/Dockerfile:1-21` | dbt, lite, snow | low |
| Docker-free tool server with parallelism | FastAPI tools, thread pools for tools and tasks | `TC/servers/serve.py:14-67`; `TC/agent/llm_agent.py:168-182` | tc | med |
| Terminate with artifact name | `Terminate(output="<db>.duckdb")`; only that file packaged | `DBT/spider_agent/agent/prompts.py:141`; `DBT/get_spider2_submission_data.py:72-83` | dbt | med |
| Lenient table grader | Selected tables and column subsets; names ignored; 0.01 tolerance; order ignored | `spider2-dbt/evaluation_suite/eval_utils.py:109-149,184-243`; `spider2-dbt/evaluation_suite/gold/spider2_eval.jsonl:1` | dbt | high |
| Denominator over submitted instances only | Intersection of gold and results ids | `spider2-dbt/evaluation_suite/evaluate.py:35-40,118-123` | dbt | low |
| Greedy single-sample decoding | temperature 0, top_p 0.9, 2,500 tokens | `DBT/run.py:60-63` | dbt | med |
| Higher-temperature single sample | temperature 0.5 | `LITE/run.py:61`; `SNOW/run.py:61` | lite, snow | low |
| Multiple rollouts, random pick | Random choice among terminated rollouts | `TC/convert_to_submission_format.py:29-36` | tc | med |
| Multi-provider prefix switch | Model-name prefix selects HTTP client and message adaptation | `DBT/spider_agent/agent/models.py:26-477` | dbt, lite, snow | low |
