# CS 329Z sessions S4-S6: tools, frameworks, harnesses, and design patterns

Scope: Stanford CS 329Z "Engineering AI Agents" (Fall 2026), sessions S4 "Tool Use & Function Calling", S5 "Frameworks & Orchestration", and S6 "Agent Design Patterns & Scaffolds", with their required (P) and additional (A) readings and the S5 lecture code.
Purpose: a stand-alone concept map for designing "gumbo", an ELT-Bench agent meant to beat Spider-Agent (text-parsed ReAct) and the Codex CLI (native function calling, a shell tool and apply_patch).

## 0. Provenance and conventions

- Decks: `lecture04.pdf` (68 pp, Diyi Yang), `lecture05.pdf` (132 pp, Diyi Yang, Michael Ryan, John Yang), `lecture06.pdf` (86 pp, same three instructors), retrieved from web.stanford.edu/class/cs329z/slides on 2026-12-02.
- Page references are **PDF page numbers** (for example "L4 p48"). In lecture 4 the printed slide number is often one to three higher than the PDF page (PDF p14 prints "15"); citations here always use the PDF page.
- Every page of all three decks was read, either from the extracted text layer or from a rendered image. Figure-heavy pages and the demo backup slides were viewed as images; the numbers quoted from charts are read off the figure and marked "approx." where the figure gives no label.
- S5 lecture code: `github.com/cs329z/lecture5-frameworks` (shallow clone, read only): `lecture5.ipynb`, `tinycal/sdk.py`, `README.md`. The 70-odd S5 "backup slides" are screenshots of this notebook, and they were checked against it.
- Readings were read from arXiv HTML (Toolformer 2302.04761, Gorilla 2305.15334, DSPy 2310.03714, ReAct 2210.03629, Reflexion 2303.11366, CodeAct 2402.01030) and from the original web pages (MCP spec 2025-06-18 overview plus its Tools, Resources, Prompts and Elicitation pages; LangGraph overview; Arena.ai HarnessTax blog plus the per-pair chart data that the HarnessTax project site publishes as JSON; Anthropic "Building Effective Agents"; LangChain "Context Engineering for Agents").
- Quotes are at most 15 words; everything else is paraphrase.
- IDs: `C-S04-nn`, `C-S05-nn`, `C-S06-nn` for concepts; `F-nn` for cross-cutting frameworks in Section 3.

---

## 1. Per-session overview

**S4 Tool Use & Function Calling (L4).**
S4 argues that LLMs need tools for three separate reasons: they cannot reliably compute (arithmetic, multi-step deduction, exact operations), they never saw some facts (long-tail, post-cutoff, private data), and they cannot reach some things (APIs, databases, the physical world, live state) (L4 p17).
It then traces two ways to close the gap. The first changes the model to fit the tools (Toolformer's self-supervised call insertion, ToolkenGPT's tool tokens, ToolLLM's 16k RapidAPI APIs, Gorilla's retrieval-aware fine-tuning). The second changes how tools are described so any model can use them, at runtime, through REST, then JSON-schema function calling, then MCP (L4 p47-56).
It closes on evaluation (BFCL's AST, execution and state-based checking; ToolBench; τ-bench's pass^k reliability metric) and a three-level taxonomy of tool-use failure modes (single call, multi-step chain, conversation) (L4 p58-67).
The S4 thesis for harness design: tool use is an interface-contract problem as much as a model-capability problem, and reliability across repeated trials, not single-shot accuracy, is the bar.

**S5 Frameworks & Orchestration (L5).**
S5 frames "engineering" agents as building on three pillars (data, system/model, evaluation plus metric) and places systems on an agency spectrum: a bare model, then a workflow or compound AI system where control flow lives in the program, then an agent where control flow is the model's job (L5 p10-16).
It demonstrates two workflow/program frameworks, DSPy (signatures, modules, optimizers including GEPA) and LangGraph (state, nodes, conditional edges), and shows that both reduce an agent to a few lines (`dspy.ReAct`, `create_agent`) (L5 p21-77).
It then defines the agent harness (the software around the model that manages tools, memory, context and execution), tours four open-source harnesses (mini-SWE-agent, OpenHands, Pi, OpenClaw), and presents evidence that the harness matters, citing HarnessTax and the automated harness search Meta-Harness (L5 p78-89).
It covers durable orchestration (Temporal) and observability (MLflow, LangSmith, Langfuse) as reliability infrastructure, and ends with best practices: keep it simple, make failures observable and recoverable, ground every design decision in a custom domain eval, and know what runs under the abstractions (L5 p90-130).
The S5 thesis: frameworks are useful abstractions but the harness is a first-class design object that is measured and iterated, and the design cycle is build, run, evaluate, improve.

**S6 Agent Design Patterns & Scaffolds (L6).**
S6 presents design patterns as "half-baked" starting points to adapt (L6 p4-5).
It contrasts workflows (control flow in code, predictable) with agents (control flow in the LLM, adaptable), and notes that real systems combine them (L6 p9-12).
It catalogs Anthropic's five workflow patterns (prompt chaining, routing, parallelization, orchestrator-workers, evaluator-optimizer) and shows that STORM and Archon are compositions of them (L6 p13-30).
For agents it covers reasoning/acting patterns: ReAct (reason before acting), Reflexion (verbal self-reflection grounded in external feedback, with the caveat that intrinsic self-correction hurts), CRITIC (a tool-using verifier), CodeAct (code as the action format), and plan-then-execute (ReWOO, LLMCompiler) (L6 p31-54).
It then treats context management as its own design axis, with two principles (focus the context, preserve continuity) and five composable patterns (persistent event log, memory offloading, compaction, observation masking, context isolation including progressive disclosure), mapped onto LangChain's write/select/compress/isolate taxonomy (L6 p55-75).
It ends with a case study of Pi, a deliberately minimal harness (L6 p76-83).
The S6 thesis: an agent is "LLMs using tools based on environmental feedback in a loop" (Building Effective Agents), and the performance-relevant decisions are how it reasons, how it acts (the action format), and what it keeps in context.

---

## 2. Concept catalog

### S4: Tool Use & Function Calling

#### C-S04-01 Why tools: the three capability gaps
- **Definition.** A taxonomy of LLM limits that tools address: (1) what LLMs cannot compute, (2) what they never saw in training, and (3) what they cannot reach. Each limit is paired with a tool class.
- **Sources.** L4 p15-17 (Dziri et al. 2023 on accuracy collapse as problem size grows, p16); Toolformer §1.
- **Key claims and evidence.** Zero-shot accuracy collapses as multiplication digits, puzzle size or dynamic-programming length grow (L4 p16). The pairings are: compute → calculator, code interpreter, symbolic solver, verifier, deterministic execution; unseen → web search, live APIs, RAG over private corpora; unreachable → function calling or MCP for APIs and databases, browsers and robots, clocks and sensors (L4 p17).
- **Design levers.** Which gap each tool closes; deterministic execution in place of model "computation".
- **Diagnostic questions.**
  1. Which gap does each of the agent's tools close? Do any computations (row counts, aggregates, joins, type checks) still happen "in the model's head"?
  2. Is live warehouse state (current schemas, row counts, load status) reachable through a tool, or does the agent infer it from earlier observations?
  3. Is private project knowledge (dbt project files, source docs, task spec) retrieved on demand or front-loaded?
- **ELT relevance.** ELT correctness depends on exact operations (counts, types, keys, joins) that belong to deterministic execution (SQL, dbt, Python), never to model estimation. All three gaps are present: computing, unseen source schemas, and live warehouse state.

#### C-S04-02 What a tool is, and the tool-scenario taxonomy
- **Definition.** An LM-used tool is a function interface to a program that runs outside the LM. The LM generates the call and its arguments (Wang et al. 2024 survey). Tools fall into five scenario categories: knowledge access, computation, interaction with the world, non-textual modalities, and special-skilled LMs.
- **Sources.** L4 p18-20.
- **Key claims and evidence.** The scenario table lists typed signatures, for example `sql_executor(query: str) -> answer: any`, `python_interpreter(program: str) -> result: any`, and `worksheet.insert_row(row: list, index: int) -> None` (L4 p19). Each tool is presented as a typed function signature.
- **Design levers.** Tool granularity (one general `sql_executor` versus many narrow tools); typed inputs and outputs; whether tools return values or only side effects (`-> None`).
- **Diagnostic questions.**
  1. Is each tool a typed function with a single responsibility, or a free-form channel (raw shell) that hides many operations?
  2. Do side-effecting tools return a confirmation or a state summary, or nothing?
  3. Which categories are covered (knowledge access over docs and schemas, computation over SQL and Python, world interaction with the warehouse and filesystem)?
- **ELT relevance.** An ELT agent's core tools are knowledge access (source docs, schemas), computation (SQL, Python), and world interaction (loading data, running dbt). Signature design for each is a lever.

#### C-S04-03 RAG failure taxonomy (retrieval-side, reader-side, loop-side)
- **Definition.** A three-column taxonomy of agentic RAG failures. Retrieval-side: recall ceiling, stale index, permission leak. Reader-side: lost in the middle (position bias), distraction by similar but irrelevant content, evidence conflict. Loop-side: compounding error, no stopping rule, prompt injection through retrieved text.
- **Sources.** L4 p4-13 (RAG wrap-up; Liu et al. 2023 "lost in the middle"; citation-hallucination study; needle-in-a-haystack).
- **Key claims and evidence.** GPT-3.5-Turbo scores about 56% closed-book versus about 88.5% when given only the relevant document (L4 p6). RAG accuracy saturates after 10-20 retrieved documents even as retriever recall climbs slowly toward 90% (L4 p7). LLM-generated citations read as useful but have low precision and recall (L4 p8-10). Needle-in-a-haystack heatmaps show retrieval degrading with context length and fact depth (L4 p12).
- **Design levers.** Number of documents in context; ordering; explicit stopping conditions; treating retrieved text as untrusted.
- **Diagnostic questions.**
  1. How many documents or observations does the agent hold at once, and where does the critical one sit?
  2. Does the loop have an explicit stopping rule beyond a step cap?
  3. Can retrieved content (README text, data values) steer the agent's actions?
- **ELT relevance.** ELT task specs, source docs and dbt project files are retrieved context. Overloading the window with full files or large query outputs is the reader-side failure, and an agent that never terminates hits the loop-side one.

#### C-S04-04 Toolformer: self-supervised learning of when and how to call tools
- **Definition.** The LM annotates a plain-text corpus with candidate API calls (in-context sampling), executes them, and keeps only the calls whose results lower the loss on the following tokens. It is then fine-tuned on the augmented corpus, which teaches it which API to call, when, with what arguments, and how to use the result.
- **Sources.** L4 p22-31; Toolformer §2 (sampling, executing, filtering, fine-tuning, inference), §3 (tools), §4 (experiments), §5 (decoding), §7 (limitations).
- **Key claims and evidence.**
  - Filter: keep a call if L⁻ − L⁺ ≥ τ_f, where L⁺ is the weighted loss with the call and its result as prefix and L⁻ is the minimum of no call and call-without-result (§2; L4 p27-29). The calls are plain text in brackets, so no vocabulary change is needed.
  - Five tools: QA (Atlas), calculator, Wikipedia BM25 search, NLLB translation, calendar.
  - Results versus GPT-J 6B and GPT-3 175B (L4 p30): fact completion 18.3 / 33.3 / 24.7; QA 25.3 / 31.0 / 39.3; math 7.7 / 37.7 / 14.7; temporal 4.0 / 27.0 / 1.0; multilingual 11.0 / 11.0 / 4.0 (GPT-J / Toolformer / GPT-3).
  - Perplexity is not degraded (WikiText 10.3 for both the CCNet-finetuned baseline and Toolformer with tools disabled).
  - Tool-use ability emerges at about 775M parameters (§4.4; L4 p31).
  - Decoding: calling a tool whenever `<API>` is in the top-k tokens raises call rates from 40.3% (greedy) to 98.1% on T-REx (§5).
- **Limitations stated.** No tool chaining (each tool's calls are sampled independently), no interactive use (cannot browse or refine search results), sample-inefficient (over a million documents yield a few thousand useful calculator calls), and no account of a call's cost (§7).
- **Design levers.** The usefulness criterion (does the tool output reduce downstream uncertainty?); call thresholds; call cost.
- **Diagnostic questions.**
  1. Does the agent have any notion of whether a tool call was useful (reduced uncertainty) versus wasted?
  2. Is there a cost model for tool calls (a long query versus a cheap schema lookup)?
  3. Can the agent chain tools and refine queries interactively? Toolformer could not.
- **ELT relevance.** The "keep calls that reduce uncertainty" idea suggests ranking exploration actions (profiling a column, sampling rows) by information value under a budget. The listed limitations (no chaining or interaction) are exactly what ELT needs, so a prompted or RL-trained agent loop is the relevant lineage, not Toolformer-style fine-tuning.

#### C-S04-05 ToolkenGPT: tools as tokens
- **Definition.** Each tool is represented as a new token ("toolken") with a learned embedding while the LM stays frozen. When a toolken is predicted, the LM switches to an argument-completion mode with in-context demos, the tool executes, and its result re-enters reasoning mode.
- **Sources.** L4 p32-35.
- **Key claims and evidence.** The loss is computed only at toolken positions; training data is ground-truth or synthetic calls (L4 p34). ToolkenGPT scores 0.33 on GSM8K-XL (4 tools) and 0.73 / 0.15 on FuncQA one-hop / multi-hop (13 tools), versus ReAct's 0.32 / 0.57 / 0.06 and CoT's 0.18 / 0.20 / 0.03. Accuracy degrades more slowly than ICL as tool count grows to 234 (L4 p35).
- **Design levers.** Tool selection as a learned classifier versus a prompt-described choice; mode switching between selection and argument filling.
- **Diagnostic questions.**
  1. Is tool selection separated from argument construction, for example a router choosing the tool and a focused prompt filling arguments?
  2. Does accuracy fall off as the tool count rises?
- **ELT relevance.** Mainly conceptual. Separating "which operation" from "fill the arguments" mirrors a routing workflow (C-S06-04) for ELT sub-steps.

#### C-S04-06 ToolLLM / ToolBench: scaling to 16k real APIs with an API retriever
- **Definition.** Crawl 16k+ RapidAPI APIs (from 6,000+ services), generate realistic single-tool and multi-tool instructions, fine-tune LLaMA into ToolLLaMA on ReAct-style traces from ChatGPT, and pair it with a neural API retriever that recommends APIs per instruction.
- **Sources.** L4 p37-38, p61-62.
- **Key claims and evidence.** Instruction types are single-tool, intra-category multi-tool, and intra-collection multi-tool (L4 p62). Retrieval narrows the tool set before the model chooses.
- **Design levers.** Tool retrieval (dynamic tool exposure) versus a static tool list.
- **Diagnostic questions.**
  1. Are all tools always in the prompt, or are tools retrieved per step?
  2. With many similar tools, how does the agent avoid confusion?
- **ELT relevance.** An ELT agent may face many connectors, warehouses and dbt commands. Retrieving or progressively disclosing tool docs (C-S06-19) keeps the prompt small.

#### C-S04-07 Gorilla: retrieval-aware training and AST-based hallucination measurement
- **Definition.** A LLaMA-7B model fine-tuned on self-instruct {instruction, API} pairs over 1,645 ML APIs (TorchHub, TensorHub, HuggingFace), optionally with retrieved API documentation appended during training, so that it learns to use or ignore the docs. Evaluation uses AST sub-tree matching, which distinguishes *hallucination* (calling an API that exists nowhere in the database) from *error* (calling a real API wrongly).
- **Sources.** L4 p39-45; Gorilla §3.1-3.3, §4.1-4.3.
- **Key claims and evidence.**
  - GPT-4 hallucinates a model and Claude picks the wrong library on the same prompt, while Gorilla is correct (L4 p39).
  - Zero-shot Gorilla beats GPT-4 by 20.43% and ChatGPT by 10.75% (§4.1).
  - Training with oracle retrieval adds 12.37% (TorchHub) and 23.46% (HuggingFace), but realistic retrievers at evaluation degrade accuracy by 29.20% (GPT-Index) and 52.27% (BM25) relative to the oracle, so retrieval can hurt (§3.2, §4.1).
  - TorchHub with GPT-retriever accuracy: LLaMA 14.51, GPT-3.5 60.21, GPT-4 59.13, Claude 60.21, Gorilla 61.82 (L4 p44).
  - Retrieval-aware training lets the model follow test-time documentation changes, such as a new backbone or a new registry (§4.2).
  - Constraint-aware calls (for example parameter count or accuracy bounds) are a separate difficulty (§4.3).
- **Design levers.** Docs in context versus knowledge in weights; robustness to bad retrieval; structural (AST) validation of generated calls.
- **Diagnostic questions.**
  1. Does the harness structurally validate generated calls (parse the SQL or dbt YAML, check that referenced tables and columns exist) before executing them?
  2. Does the agent consult current documentation (installed dbt version, warehouse dialect) or rely on memorized API shapes?
  3. How does it behave when retrieved docs are wrong or irrelevant?
- **ELT relevance.** The SQL and dbt analog of "hallucinated API" is a reference to a nonexistent table, column, macro or dbt config key. AST or catalog validation against the live warehouse and the dbt manifest is a cheap pre-execution guard.

#### C-S04-08 Learning-to-use-tools comparison (Toolformer, ToolkenGPT, ToolLLM, Gorilla)
- **Definition.** A summary table comparing the four "change the model" approaches along six axes. It is reproduced as F-03.
- **Sources.** L4 p45.
- **Key claims and evidence.** The tool-call representation varies: text, one new token, ReAct-style trace, and text plus API-call code. The scale ranges from 5 tools to 16k APIs.
- **Design levers.** How a call is represented; what is trained (weights, embeddings, or nothing); the label source.
- **Diagnostic questions.**
  1. Where on these axes does the agent sit? Neither Codex nor Spider-Agent fine-tunes for the ELT task, so both are "learns what: in-context".
  2. Would a small fine-tune or RL pass on ELT trajectories pay off (the ReAct fine-tuning result, C-S06-10)?
- **ELT relevance.** It positions gumbo's choices: prompt-only versus trained, and the action representation.

#### C-S04-09 Change the model vs. change the description (why standard interfaces)
- **Definition.** Two strategies for tool use. Fine-tune the model per API (Toolformer, ToolkenGPT, Gorilla), where every new API means more training; or describe tools with a machine-readable schema at runtime (REST, function calling, MCP), so any model can use them without fine-tuning.
- **Sources.** L4 p47.
- **Key claims and evidence.** The course frames the runtime-schema approach as the scalable default.
- **Design levers.** Investing in tool descriptions versus model training.
- **Diagnostic questions.**
  1. Is the agent's competence carried by tool descriptions and schemas (portable across models) or by model-specific prompt tuning?
  2. Can the model be swapped without rewriting the tool layer?
- **ELT relevance.** Gumbo should keep its ELT competence in tools and descriptions so it survives model swaps. HarnessTax (C-S05-11) shows models carry over across harnesses.

#### C-S04-10 Three generations of tool interfaces: REST → function calling → MCP
- **Definition.** REST is human-facing: endpoints plus docs, per-service auth, and the model must read docs and hand-write requests with no machine-readable contract. Function calling is model-facing: a JSON schema per tool, the model emits name plus arguments, and the harness validates and dispatches, but schemas live in the codebase and must be rewritten per API vendor. MCP is ecosystem-facing: one protocol for any client, servers expose tools, resources and prompts, discovery happens at runtime, and a server is written once and reused across hosts.
- **Sources.** L4 p48-50.
- **Key claims and evidence.** For function calling, the harness validates and dispatches (L4 p48), so the schema is an enforceable contract. The stated limits: a REST call requires knowing the URL, parameter names and response shape (p49), and a function-calling tool written for one API must be rewritten for the next (p50).
- **Design levers.** Where validation happens (in the harness against a schema, or implicitly in a regex parser); portability.
- **Diagnostic questions.**
  1. Who validates an action before it executes: a JSON-schema validator, a regex, or nothing?
  2. Does the model emit name plus structured arguments, or free text that the harness must parse?
  3. Are tool definitions portable to other hosts (MCP), or tied to one harness?
- **ELT relevance.** This is the axis on which Spider-Agent (regex-parsed text) and Codex (schema-validated function calls) differ most visibly. Section 3, F-01 develops the course's view of the tradeoff.

#### C-S04-11 MCP architecture and primitives
- **Definition.** MCP is a JSON-RPC 2.0 protocol with stateful connections and capability negotiation between **hosts** (LLM applications), **clients** (one connector per server inside the host), and **servers** (services exposing context and capabilities).
  - Server features: **tools**, model-controlled functions; **resources**, application-driven context identified by URI, with templates, subscriptions and list-changed notifications; **prompts**, user-controlled templates such as slash commands.
  - Client features: **sampling** (server-initiated LLM calls), **roots** (filesystem or URI boundaries), **elicitation** (server-initiated structured requests to the user, new in 2025-06-18).
  - Utilities: configuration, progress, cancellation, error reporting, logging.
- **Sources.** L4 p51-54; MCP spec 2025-06-18 Overview ("Key Details", "Security and Trust & Safety"), Server/Tools, Server/Resources, Server/Prompts, Client/Elicitation.
- **Key claims and evidence.**
  - `tools/list` is paginated and returns name, optional title, description, `inputSchema`, optional `outputSchema`, and optional annotations. `tools/call` returns a `content` array (text, image, audio, `resource_link`, embedded resource) and optionally `structuredContent`, for which the serialized JSON should also be returned as a text block for compatibility.
  - Two error channels: JSON-RPC protocol errors (unknown tool, invalid arguments, server error) and **tool execution errors** reported inside a normal result with `isError: true` (API failure, invalid input data, business-logic error), which keeps the error text visible to the model.
  - Servers with `listChanged` notify clients when the tool list changes.
  - Security: tool annotations are untrusted unless they come from a trusted server; hosts must obtain consent before tool invocation. Servers MUST validate inputs, enforce access control, rate-limit and sanitize outputs. Clients SHOULD confirm sensitive operations, show inputs, validate results before passing them to the LLM, apply timeouts and log usage.
  - The slide's `tools/list` example also carries a `ttlMs` cache hint (L4 p53), which does not appear in the 2025-06-18 Tools page example.
- **Design levers.** Exposing data as resources (application-selected) versus tools (model-selected); structured outputs with an output schema; the error channel; dynamic tool lists.
- **Diagnostic questions.**
  1. Are execution errors returned to the model as readable results (the `isError` pattern), or do they abort the step?
  2. Are tool outputs structured (an output schema) so they can be validated and post-processed, or raw text only?
  3. Is read-only context (schemas, docs, the dbt manifest) exposed as resources the harness selects, or does the model always fetch it through tools?
  4. Are tool inputs validated and outputs sanitized before reaching the model?
- **ELT relevance.** A warehouse or dbt MCP server (query, describe table, list models, run tests) is the natural packaging for gumbo's tools. Structured results with row counts and schema metadata make outputs easy to truncate and summarize.

#### C-S04-12 REST-to-MCP generation and inbound vs. outbound auth
- **Definition.** `FastMCP.from_openapi` turns an OpenAPI spec into MCP tools, one per REST route. Auth is split into inbound (agent → MCP server, for example a static token verifier) and outbound (MCP server → backend API, for example a bearer token from the environment), so the agent never holds backend credentials.
- **Sources.** L4 p55-56.
- **Key claims and evidence.** Shown with a course LMS example: three routes become `list_assignments`, `get_submissions` and `post_grade`, served over HTTP.
- **Design levers.** Auto-generated versus hand-designed tools; credential isolation.
- **Diagnostic questions.**
  1. Are tools auto-generated one-per-endpoint (granular, possibly too many) or hand-designed around tasks?
  2. Does the model ever see warehouse credentials, or are they held behind the tool boundary?
- **ELT relevance.** ELT sources are often REST APIs. Auto-generating tools from OpenAPI is quick but yields endpoint-shaped tools rather than task-shaped ones, and keeping credentials outside model context is a safety property.

#### C-S04-13 BFCL: evaluating function calling
- **Definition.** The Berkeley Function-Calling Leaderboard evaluates function invocation three ways: offline abstract-syntax-tree matching, real execution, and state-based checking for multi-step and multi-turn calls. It covers categories including multiple functions, parallel functions, and relevance detection (refusing when no provided function fits), across Python, Java, SQL and other languages.
- **Sources.** L4 p58-60.
- **Key claims and evidence.** In the example, with only `add` available the correct response to a multiplication request is an error message, not a misuse of `add` (L4 p60). The November 2025 leaderboard snapshot splits agentic (web search, memory), multi-turn and single-turn scores (L4 p58).
- **Design levers.** Evaluating final state versus call syntax; testing irrelevance.
- **Diagnostic questions.**
  1. Does the agent's evaluation check end state (warehouse tables) or only that commands succeeded?
  2. Does the agent recognize when no available tool fits and escalate or improvise safely?
- **ELT relevance.** ELT-Bench grading is state-based (produced tables compared against ground truth), the strictest of BFCL's three modes. Gumbo's internal self-checks should also be state-based.

#### C-S04-14 τ-bench and pass^k reliability
- **Definition.** τ-bench simulates tool-agent-user interaction: an LLM-simulated user, domain policy in the system prompt, and database-backed tools. It scores by comparing the final database state. **pass^k** is the probability that *all* k sampled trials succeed, as opposed to pass@k, the probability that at least one does.
- **Sources.** L4 p63-66.
- **Key claims and evidence.**
  - τ-retail has 500 users, 50 products, 1,000 orders, 7 write plus 8 non-write tools and 115 tasks. τ-airline has 500 users, 300 flights, 2,000 reservations, 6 write plus 7 non-write tools and 50 tasks (L4 p64).
  - pass^1 with function calling: gpt-4o 61.2 retail / 35.2 airline; claude-3-opus 44.2 / 34.7; meta-llama-3-70B 14.8 / 14.4, run through text-ReAct because no function calling was available (L4 p65 table).
  - **Function calling beats text-ReAct, which beats Act**, on τ-retail pass^1 for every GPT model shown. Approximate values (FC / ReAct / Act): gpt-4o 61 / 53 / 40; gpt-4-turbo 57 / 38 / 34; gpt-4-32k 56 / 40 / 19; gpt-3.5-turbo 20 / 8 / 9 (L4 p65 figure).
  - pass^k falls steeply with k: gpt-4o goes from about 61 at k=1 to below 25 by k=8 in τ-retail (L4 p65).
  - The benchmark later added τ²-bench (dual control), τ-knowledge, task audits, and τ-voice (L4 p66).
- **Design levers.** Measuring consistency across seeds; action format (FC vs. ReAct vs. Act).
- **Diagnostic questions.**
  1. What is the agent's pass^k on a fixed task set, not only pass@1? Does it solve the same task on every run?
  2. Which action format does it use, and has FC been compared with text-ReAct on its own tasks?
  3. Does it obey policy constraints (no destructive writes to sources) on every trial?
- **ELT relevance.** A one-shot ELT-Bench run favors whoever is consistent. pass^k exposes variance that pass@1 hides, and τ-bench is the course's main quantitative evidence that native function calling beats text-parsed ReAct.

#### C-S04-15 Failure modes in tool use (single call, multi-step chain, conversation)
- **Definition.** A failure-mode taxonomy in three columns. Single call: wrong tool or a tool when none was needed; made-up fields or wrong types and units; a hallucinated tool. Multi-step chain: skipping a prerequisite call or the wrong order; retrying the same failing call instead of backing off; non-determinism (passes once, fails on retry). Conversation: acting where policy forbids; assuming instead of asking the user.
- **Sources.** L4 p67; summary p68. Reproduced as F-04.
- **Key claims and evidence.** Conceptual taxonomy that links back to BFCL (single call), ToolBench (multi-step) and τ-bench (conversation).
- **Design levers.** Schema validation (catches made-up fields and types), prerequisite ordering (workflows or state machines), repeat detection and backoff, pass^k testing.
- **Diagnostic questions.**
  1. What happens when the same failing command is issued twice? Spider-Agent aborts on the second consecutive repeat; what does Codex do?
  2. Are prerequisite steps (inspect source, create schema, load, then transform) enforced or left to the model?
  3. Are wrong types and units caught before execution?
- **ELT relevance.** ELT pipelines have strict ordering (extract and load before transform; dbt dependencies), heavy typing (column types, timestamp units), and frequent flaky commands. Every cell of this taxonomy occurs in ELT runs.

### S5: Frameworks & Orchestration

#### C-S05-01 Three pillars of AI systems
- **Definition.** Engineering an AI system means co-designing three pillars. **Data** covers training data, rollouts, demonstrations and human feedback. **System or model** covers the language model, compound AI system, workflow and agentic system. **Evaluation plus metric** covers pass rate, exact match, LLM judge and cost/latency.
- **Sources.** L5 p10-13, p18, p36.
- **Key claims and evidence.** The course syllabus maps onto the pillars (L5 p13). DSPy optimizers are presented as the place where all three meet: a program, a dataset and a metric (L5 p36).
- **Design levers.** Investment balance between system design, data collection and eval construction.
- **Diagnostic questions.**
  1. Does the agent's development have all three: a curated task set, a system, and a metric that matches the benchmark grader?
  2. Are rollouts kept as data for later optimization?
- **ELT relevance.** Gumbo's edge may come as much from a faithful local ELT-Bench-style evaluator and a trajectory corpus as from the harness itself.

#### C-S05-02 Agency spectrum and the framework landscape
- **Definition.** Systems lie on a spectrum of where control flow lives. A **model** is a small part of a larger system (OpenAI API, Anthropic API, LiteLLM). In a **workflow or compound AI system**, logic and orchestration live in the program (DSPy, LangGraph). In an **agent**, control flow is the model's role (SWE-agent, OpenHands). A cross-cutting layer adds **reliability** (Temporal) and **observability** (Langfuse, MLflow).
- **Sources.** L5 p14-16, p20, p79, p91, p124; L6 p9-12.
- **Key claims and evidence.** GitHub-star and job-listing screenshots are offered as evidence that these frameworks are used in practice (L5 p17). Reproduced as F-06.
- **Design levers.** How much control flow to give the model at each stage.
- **Diagnostic questions.**
  1. For each ELT phase, does control flow sit in code (fixed stages) or in the model?
  2. Is there a reliability layer (retries, durable state) and an observability layer (traces)?
- **ELT relevance.** ELT has a stable macro structure (discover, extract and load, transform, verify) and open-ended micro steps. Neither pure workflow nor pure agent is obviously right, so the spectrum is a primary design axis.

#### C-S05-03 Abstractions in frameworks (and their costs)
- **Definition.** Frameworks abstract away system details the way PyTorch abstracts hand-written backprop. The course uses them to teach abstractions but requires understanding the underlying mechanisms.
- **Sources.** L5 p4-5, p129; Building Effective Agents ("When and how to use frameworks").
- **Key claims and evidence.** The stated limitations are three. Abstractions lift developers away from what is under the hood. In complex systems it is hard to locate failures, so traces must be inspected (the "show me the prompt" meme, L5 p129). And framework dependencies need ongoing maintenance. Building Effective Agents recommends starting with direct LLM API calls and notes that wrong assumptions about framework internals are a common source of error.
- **Design levers.** Framework versus hand-rolled harness; visibility of the actual prompts.
- **Diagnostic questions.**
  1. Can the exact prompt and tool schema sent on every call be printed?
  2. Which behaviors come from framework defaults that were never chosen deliberately?
- **ELT relevance.** Both reference agents are hand-rolled. Gumbo should be too, or at least fully inspectable, since prompt-level visibility drives the iteration loop.

#### C-S05-04 DSPy signatures
- **Definition.** A signature declares *what* an LM call must do as typed input and output fields, optionally with a docstring instruction, instead of *how* to prompt. DSPy expands it into a prompt and parses the outputs into typed fields.
- **Sources.** L5 p22-28; DSPy paper §3.1; lecture code cells 13-18.
- **Key claims and evidence.**
  - String signatures (`"message -> sentiment"`) produce inconsistent output formats such as "positive", "Negative" and "negative". Typed signatures (`Literal['positive','negative','neutral']`, `confidence: float`) fix that (L5 p26-27).
  - A class signature (`ExtractEvent`) yields typed `date`, `time` and `int` fields with `None` for absent values (cell 17).
  - The paper argues that signatures handle formatting and parsing so programs avoid brittle string manipulation (§3.1).
- **Design levers.** Typed outputs; field descriptions as micro-instructions; `None` for "not present".
- **Diagnostic questions.**
  1. Are the agent's intermediate LLM outputs (plans, schema mappings, verification verdicts) typed and parsed, or free text?
  2. Does the harness enforce enumerations (for example materialization in {table, view, incremental})?
- **ELT relevance.** Sub-tasks such as mapping source fields to target columns, classifying a table's grain, or judging whether outputs match the spec are signature-shaped and benefit from typed outputs.

#### C-S05-05 DSPy modules (inference strategies as composable layers)
- **Definition.** A module binds a signature to an inference strategy (`Predict`, `ChainOfThought`, `BestOfN`, `ReAct`, `RLM`) and can be composed with ordinary Python control flow inside a `forward` method, like PyTorch layers.
- **Sources.** L5 p29-34, p45-51; DSPy §3.2; lecture code cells 20-23, 35.
- **Key claims and evidence.**
  - `UpdateCalendarFromEmail` composes two chain-of-thought calls with a Python `if` that skips non-event emails, then calls a tool (cell 22).
  - `dspy.ReAct("request -> summary", tools=tinycal.TOOLS)` is a full agent in one line (cell 35; L5 p45-48).
  - The paper treats prompting techniques as parameterized modules whose parameters are the LM, the instructions and, most importantly, the demonstrations (§3.2).
- **Design levers.** Choice of inference strategy per step; mixing deterministic code with LM calls.
- **Diagnostic questions.**
  1. Which steps use plain prediction, which use reasoning, and which use sampling plus selection?
  2. Is deterministic logic (skip, branch, validate) in code rather than in the prompt?
- **ELT relevance.** Gumbo can be a program of modules: a schema-inspection agent, a model-writing agent, and a verification predictor, glued by deterministic dbt and SQL steps.

#### C-S05-06 DSPy optimizers (teleprompters), including GEPA
- **Definition.** An optimizer takes a program, a (possibly small, label-light) training set and a metric, and returns an improved program. It does this by bootstrapping demonstrations (rejection-sampling traces that pass the metric), searching instructions, fine-tuning, or changing control flow (for example ensembles). GEPA uses a stronger reflection LM that reads metric feedback text to rewrite the instructions.
- **Sources.** L5 p35-44; DSPy §3.3, §4 (three compiler stages), §6-7 (results); lecture code cells 24-33.
- **Key claims and evidence.**
  - Demo: Gemma-3-12B goes from 55% to 100% exact match on a 20-email test set after GEPA with 100 metric calls (about 3 minutes), reflecting with gpt-5.4-nano. Only the instruction text changed (L5 p41-44; cells 29-33).
  - The metric returns both a score and per-field feedback text ("expected X, got Y") that GEPA shows to the reflection model (cell 27; L5 p39).
  - Paper: compiled programs raise GSM8K from 33% to 82% (GPT-3.5) and from 9% to 47% (llama2-13b-chat), and HotPotQA from 32% to 46% and from 22% to 41%. A compiled T5-Large reaches 39.3% EM with 200 labeled questions (§1, §7).
- **Design levers.** The metric with textual feedback; train/test split; the reflection model; the parameters being optimized (instructions, demos, weights).
- **Diagnostic questions.**
  1. Are the agent's system prompt and tool descriptions hand-written once, or optimized against a metric on held-out tasks?
  2. Does the evaluator produce *diagnostic feedback* (which table or column mismatched) and not only pass/fail?
  3. Is there a held-out split so optimization does not overfit the benchmark?
- **ELT relevance.** An ELT grader can emit rich feedback (missing table, wrong row count, column type mismatch), which is exactly the input GEPA-style prompt optimization needs. Contamination and overfitting controls are mandatory.

#### C-S05-07 RLM (recursive language model) for long inputs
- **Definition.** The long input is loaded as a *variable* in a code (REPL) environment instead of being pasted into the prompt. The root LM writes code to inspect, split and search it, spawns sub-LM calls on pieces, and returns a final answer.
- **Sources.** L5 p50; lecture code cell 36 (`dspy.RLM("inbox, question -> event_names: list[str], dates: list[str]", max_iters=8)` over all 50 emails).
- **Key claims and evidence.** The figure shows the root LM printing a 100-character prefix, splitting by chapter, calling sub-queries per part, and assembling the answer. The demo answers a cross-inbox question in about 9 seconds.
- **Design levers.** Data as environment state versus context; recursion depth; iteration cap.
- **Diagnostic questions.**
  1. When a query returns 100k rows or a file is huge, does the agent see the raw text or hold it as a variable and inspect it programmatically?
  2. Can sub-tasks over large artifacts be delegated to fresh contexts?
- **ELT relevance.** Large source files and query results are standard in ELT. Holding them in a Python or DuckDB session and inspecting with code instead of reading them into context is the RLM, CodeAct and "isolate in environment" idea (C-S06-19).

#### C-S05-08 LangGraph: state, nodes, edges, conditional edges
- **Definition.** A workflow or agent is a graph over a shared, typed **state**. **Nodes** are functions that read state and return partial updates. **Edges** define control flow, and **conditional edges** route on state. Every graph has START and END. An agent is the special case of an LLM node and a tools node in a loop over message-history state (`create_agent`).
- **Sources.** L5 p52-76; LangGraph Overview; lecture code cells 39-56; L6 p11.
- **Key claims and evidence.**
  - The same calendar task is built as a deterministic graph (extract → conditional route → pick emoji → add to calendar) and as an agent (model ⇄ tools) (L5 p58, p73-75; L6 p11).
  - The overview describes LangGraph as a low-level orchestration runtime that prescribes neither prompts nor architecture. Its listed capabilities: deterministic and agentic steps in one graph, persistence by checkpointing (resume after failure or pause), human-in-the-loop (pause, inspect or edit state, continue), short- and long-term memory, and streaming.
- **Design levers.** State schema (what persists and what the model sees); explicit routing; checkpoints.
- **Diagnostic questions.**
  1. What is the agent's state beyond the message list (task spec, discovered schemas, models written, tests run)?
  2. Are stage transitions explicit (conditional edges) or implicit in the model's next action?
  3. Can a run resume from a checkpoint after a crash?
- **ELT relevance.** A typed state (sources discovered, tables loaded, models built, checks passed) gives an ELT agent explicit progress tracking and lets deterministic gates sit between stages.

#### C-S05-09 What an agent harness is, and what differentiates harnesses
- **Definition.** An agent harness is the system around the LLM core: planning and reasoning, memory, tools, and agent actions (tool calls, interaction, responses), which observe and act on an environment. Harnesses differ in their design choices over **tools, memory, context management, and execution**, and they trade off **task success, cost, latency, and user control** according to the use case.
- **Sources.** L5 p80-81 (figure credited to L1).
- **Key claims and evidence.** The course states that no single harness is best and that the right balance depends on the use case. The four-dimension checklist is reproduced as F-07.
- **Design levers.** Each of the four dimensions; target objective weights.
- **Diagnostic questions.**
  1. For Codex and Spider-Agent, what is each choice on tools, memory, context management and execution?
  2. Which objective does each optimize (Spider-Agent: benchmark success at low cost; Codex: general interactive coding)?
- **ELT relevance.** This four-dimension checklist is the template for describing and differentiating gumbo.

#### C-S05-10 Harness case studies: mini-SWE-agent, OpenHands, Pi, OpenClaw
- **Definition.** Four reference harnesses with sharply different choices.
  - **mini-SWE-agent:** bash is the only tool; history is completely linear (append only); every action is an independent `subprocess.run`, with no persistent shell.
  - **OpenHands:** every step is stored as an event (one JSON file per event) and the model input is rebuilt from events each step; a persistent tmux terminal keeps `cd`, environment variables and virtualenvs; a stuck detector ends the run after four repeats of the same action and result.
  - **Pi:** four tools (read, write, edit, bash) and a system prompt under 1,000 tokens; no permission system; history stored as a tree; no plan mode and no sub-agent tool.
  - **OpenClaw:** a 30-minute self-wake heartbeat that can reply NO_REPLY; one long-lived gateway process; identity assembled from Markdown files injected into the system prompt; a nightly 3 AM memory consolidation into MEMORY.md.
- **Sources.** L5 p82-85; L6 p76-83 (Pi deep dive).
- **Key claims and evidence.** The course presents these as points in the design space, not a ranking. Pi's competitiveness is quantified in C-S05-11.
- **Design levers.** Tool count; stateless versus persistent shell; linear versus event-sourced versus tree history; loop detection; memory consolidation.
- **Diagnostic questions.**
  1. Stateless or persistent shell? A stateless shell avoids hidden state; a persistent one keeps virtualenv and `cd`.
  2. How is repetition detected? OpenHands: four identical action-and-result pairs. Spider-Agent: two consecutive identical actions.
  3. Is history linear, event-sourced or a tree, and can a run branch or roll back?
- **ELT relevance.** dbt and warehouse sessions carry environment state (profiles, credentials, virtualenv), which argues for persistent shells or explicit environment setup in each command. Loop detection matters because dbt error loops are common.

#### C-S05-11 HarnessTax: how much the harness (vs. the model) moves coding-agent scores
- **Definition.** A controlled study (Pan, Yang, Arabzadeh, Chiang, Stoica, Zaharia; Arena.ai blog, 16 Sept 2026) of 21 model-harness pairs: seven models across Claude Code, Codex CLI and Pi. Each pair ran on the same 30 sampled tasks from SWE-bench Lite and from Terminal-Bench 2.0, three runs per task, with native configuration, high-effort setting and a 100-turn cap. Success uses each benchmark's official evaluator; cost uses a fixed direct-API price list; 95% CIs come from 10,000-resample bootstraps.
- **Sources.** L5 p86 (Terminal-Bench 2 chart); HarnessTax blog (all sections); HarnessTax project chart data (`system-harness-effect-swe`, `system-harness-effect-tb`, `system-agent-context-swe`).
- **Key claims and evidence.**
  1. **Harness affects cost more than correctness.** The average harness effect on success is within about ±2 points on SWE-bench Lite and about ±5 on Terminal-Bench 2.0. The same model can reach similar success at up to 5x the cost. Claude Fable 5 solves 97.8% in Claude Code, 96.7% in Codex and 96.7% in Pi on SWE-bench Lite, with Claude Code about twice Pi's cost ($1.33 vs. $0.67). By geometric mean of cost ratios, Claude Code costs about 2.0x Pi and 1.6x Codex on SWE-bench Lite, and 1.5x Pi on Terminal-Bench 2.0.
  2. **A simple harness can be competitive.** Pi reaches the Pareto frontier on both benchmarks with four tools. Turn counts can match while cost differs (Fable 5: 15.4 vs. 15.3 turns in Pi vs. Claude Code). Claude Code's mean initial context is more than 10x Pi's.
  3. **Models can do better outside their provider's harness.** Across six Anthropic and OpenAI models and both benchmarks, a non-native harness had the highest observed success in 9 of 12 comparisons. GPT-5.6 Sol scores 83.3% in Pi versus 78.9% in Codex on Terminal-Bench 2.0 at about half the cost ($0.42 vs. $0.76). Sonnet 4.6 scores 68.9% in Codex versus 66.7% in Claude Code on SWE-bench Lite.
- **Per-pair data (project JSON; success delta vs. Pi in points, cost ratio vs. Pi).**
  - Terminal-Bench 2.0 success deltas range from −6.7 (Haiku 4.5 in Claude Code) to +6.7 (Opus 5.5 in Codex, the only clearly nonzero one). Cost ratios range from 1.05x to 1.81x (GPT-5.6 Sol in Codex).
  - SWE-bench Lite success deltas range from −7.8 (Haiku 4.5 in Claude Code) to +6.7 (Opus 4.8 in Codex). Cost ratios reach 5.09x (GPT-5.6 Luna in Claude Code) and 3.50x (GPT-5.6 Sol in Claude Code); Codex versus Pi ranges from 1.01x to 1.86x.
  - **First-call context on SWE-bench Lite:**

    | Harness | Version | Tools | Tool-schema chars | Instruction chars | First-call tokens |
    |---|---|---|---|---|---|
    | Pi | 0.85.1 | 4 | ~2.9k | ~2.5k | ~2.0k |
    | Codex | 0.146.0 | 7.4 avg | ~18.1k | ~23.5k | ~11.3k |
    | Claude Code | 2.1.224 | 23 | ~77.0k | ~13.5k | ~27.0k |

  - **The L5 p86 slide (Terminal-Bench 2, success / cost per rollout)** shows a larger spread for the weakest model. Claude Haiku 4.5: Pi 47.8%, Codex 31.1%, Claude Code 41.1%, a 16.7-point spread at similar cost ($0.21-0.25). Claude Fable 5: Pi 71.1%, Codex 72.2%, Claude Code 75.6%. Opus 4.8: 72.2 / 72.2 / 68.9. Sonnet 4.6: 65.6 / 63.3 / 62.2. The published pairwise JSON has no Haiku Codex-vs-Pi pair on Terminal-Bench 2.0, so that 16.7-point gap rests on the slide figure only.
- **Caveats stated by the authors.** n = 30 tasks per benchmark with wide CIs. The two benchmarks are public and may be in training data. Results may differ on other workloads. Richer harness features may help other models, workloads or interaction settings, so harness complexity is an empirical tradeoff.
- **Design levers.** Tool count and schema size; instruction length; caching; turn efficiency; matching the harness to the model.
- **Diagnostic questions.**
  1. What is the harness's first-call context (tool schemas plus instructions), and does it earn its tokens on ELT tasks?
  2. With the model held fixed, how much do success and cost move when the harness is swapped (Codex vs. Pi-style minimal vs. gumbo)?
  3. Is there a per-model effect? Weaker or cheaper models may be more harness-sensitive (the Haiku spread).
  4. Is cost reported alongside success, since ELT-Bench leaderboards may compare cost?
- **ELT relevance.** For frontier models on coding benchmarks, the harness mostly buys cost efficiency, so beating Codex on ELT-Bench by harness alone needs *domain-specific* leverage (ELT tools, verification, context policy), not generic scaffolding. Generic scaffolding barely moves success. The larger spread for weaker models suggests harness gains are bigger when the model is near its capability boundary, which a hard ELT benchmark may be.

#### C-S05-12 Meta-Harness: automated harness search
- **Definition.** An outer-loop agent reads a filesystem holding every prior candidate harness's source code, execution traces and scores, proposes new harness code, evaluates it on tasks, stores all logs as a new directory, and repeats.
- **Sources.** L5 p87-88 (arXiv 2603.28052, figures only).
- **Key claims and evidence.** On Terminal-Bench 2 with Claude Haiku 4.5, Meta-Harness scores 37.6% versus human-written harnesses Goose 35.5, Terminus-KIRA 33.7, mini-SWE-agent 29.8, Terminus-2 28.3 and Claude Code 27.5. On text classification it beats ACE, TTT-Discover and OpenEvolve, and matches the next-best method's final accuracy after 4 evaluations (L5 p88).
- **Design levers.** Treating the harness as an optimizable artifact; keeping full traces as optimizer input.
- **Diagnostic questions.**
  1. Are harness variants (prompts, tool sets, context policies) logged with traces and scores so they can be searched systematically?
  2. Is there budget for automated harness search on an ELT dev split?
- **ELT relevance.** With a local ELT evaluator and trace store, gumbo's harness itself can be searched, extending DSPy and GEPA from prompts to code.

#### C-S05-13 Durable execution (Temporal): activities, workflows, workers, retries, timers
- **Definition.** Temporal splits work into **activities** (units that can fail, such as LLM calls and I/O) and **workflows** (deterministic code that links activities and is replayed from recorded history). **Workers** pull from activity and workflow task queues, and the server persists execution history and state.
- **Sources.** L5 p92-117; lecture code cells 59-69.
- **Key claims and evidence.**
  - Motivation: METR task horizons are growing (L5 p92), agents run for a long time, and the infrastructure must be reliable (p93).
  - Workflows must be deterministic, with no LLM calls or I/O of their own (cell 60).
  - A retry policy (initial interval 1 s, up to 5 attempts) plus `start_to_close_timeout` absorbs a flaky activity that fails twice with a 503 (cells 64-65; L5 p107-111).
  - A workflow can sleep server-side. Killing the worker mid-sleep leaves it RUNNING; restarting it completes the workflow without re-running recorded LLM steps, so the side effect happens once (one lab meeting, not two) (cells 67-69; L5 p112-117).
- **Design levers.** Activity boundaries; retry and timeout policy; idempotency; replay.
- **Diagnostic questions.**
  1. If the harness process crashes mid-run, can it resume without redoing completed loads or duplicating writes?
  2. Are flaky operations (network extraction, warehouse connections) retried with backoff at the tool layer, separately from the model's reasoning?
  3. Are side-effecting steps idempotent?
- **ELT relevance.** Extraction and load are the classic durable-workflow use case: retries, idempotent loads and no duplicated rows. Even inside a benchmark container, tool-level retries and idempotent loads prevent wasted turns and duplicate data.

#### C-S05-14 Observability and telemetry
- **Definition.** Tracing and monitoring of model calls, tool calls, state changes and errors, with platforms such as MLflow (DSPy autologging), LangSmith and Langfuse, to debug and monitor agents.
- **Sources.** L5 p118-122, p125; LangChain context-engineering blog (tracing token usage before applying context engineering).
- **Key claims and evidence.** The course recap says evals, monitoring and durable execution separate *building* agents from *engineering* them (L5 p122). The LangChain post recommends tracking token usage per agent step to decide where context engineering pays.
- **Design levers.** Trace granularity; token accounting per step and tool.
- **Diagnostic questions.**
  1. Can every step's prompt, tool call, observation, tokens and latency be reconstructed after a run?
  2. Where do tokens go (observations vs. reasoning vs. actions)? See C-S06-18 for the 84% observation share in coding agents.
- **ELT relevance.** Error analysis over ELT-Bench failures (wrong grain, missing table, timeout) needs full traces, and token accounting shows whether large query outputs dominate the budget.

#### C-S05-15 Make failures observable and recoverable (and meta-agent supervision)
- **Definition.** Best practice: trace everything, set timeouts, retry limits and execution budgets, log outputs and diagnose failures, monitor system state, and *raise errors back to the agent* so it can try again. A meta-agent can supervise an agent's execution: observe it, intercept it, revert it, or fork it.
- **Sources.** L5 p125-126 (Shepherd, arXiv 2605.10913, figures only).
- **Key claims and evidence.**
  - The L5 p125 example is a harness error that blocks a wasteful command (a long sleep followed by a grep) and tells the agent which mechanism to use instead. The error message itself carries the recovery path.
  - Shepherd's charts: on CooperBench pair coding, runtime intervention lifts pass rate from 28.8% (no meta-agent) to 45.3% (Sonnet 4.6 meta-agent) and 54.7% (Opus 4.7). Counterfactual optimization on LiveCodeBench reaches 51.0% (CRO) versus 48.7% (GEPA), 40.0% (MetaHarness) and 30.7% unoptimized (approx.). Meta-agent-guided tree RL improves Terminal-Bench 2 for Qwen3.5 35B-A3B and Nemotron-3-Super over base (L5 p126).
- **Design levers.** Error messages that state the fix; budgets; revert and fork primitives; supervisor agents.
- **Diagnostic questions.**
  1. When an action fails, does the observation tell the agent *what to do next*, or only that it failed?
  2. Are there step, time and token budgets, and does the agent know them (Spider-Agent puts `max_steps` in the system prompt)?
  3. Can a bad trajectory be reverted to a checkpoint (warehouse snapshot, git state) instead of patched forward?
- **ELT relevance.** dbt and warehouse errors are verbose but rarely prescriptive. Rewriting them into actionable observations (missing relation X; available relations are Y) is a cheap ACI win, and warehouse snapshots allow revert.

#### C-S05-16 Run evaluations, on a custom domain eval
- **Definition.** Ground design decisions in evals: choose metrics (accuracy, cost, latency), and test representative tasks, edge cases and failure scenarios. Unless the system is a general coding harness, climbing standard coding benchmarks (Terminal-Bench, SWE-bench, DeepSWE) is the wrong target; build a custom domain eval.
- **Sources.** L5 p127-128.
- **Key claims and evidence.** Evaluation is called one of the most important steps in building an AI system, and it enables optimization (L5 p127).
- **Design levers.** Eval set design; metric choice; held-out splits.
- **Diagnostic questions.**
  1. Does the development loop use an ELT-specific eval that mirrors ELT-Bench grading (table-level comparison), including cost and time?
  2. Are failure scenarios represented (malformed sources, type drift, missing keys)?
- **ELT relevance.** This is a direct mandate for gumbo: a local ELT-Bench-faithful evaluator plus extra domain edge cases, so the harness is not tuned on generic coding signals.

#### C-S05-17 Engineering cycle: build → run → evaluate → improve; start simple
- **Definition.** Agent engineering is a cycle. Start simple and justify added complexity. A workflow is sometimes right, and when building an agent, pick tools carefully. Design for failure and recovery. Use evidence for quality, cost and latency. Understand the whole system.
- **Sources.** L5 p124, p130; Building Effective Agents ("When (and when not) to use agents", "Summary").
- **Key claims and evidence.** Building Effective Agents: the most successful implementations used simple, composable patterns rather than complex frameworks, and complexity should be added only when it demonstrably improves outcomes.
- **Design levers.** Complexity budget; ablation discipline.
- **Diagnostic questions.**
  1. For each harness feature, is there an ablation showing it helps on the ELT eval?
  2. What is the simplest baseline (for example a Pi-style four-tool harness with the same model), and by how much does gumbo beat it?
- **ELT relevance.** HarnessTax shows a minimal harness is a strong baseline. Each gumbo feature should beat a Pi-style baseline on the ELT eval to justify its context cost.

#### C-S05-18 Tools as typed, documented functions with recoverable errors (tinycal)
- **Definition.** The lecture's tool layer is a plain Python SDK in which every public function is typed and documented (argument formats, defaults, return shape), so the same functions can be passed to `dspy.ReAct` or LangChain's `create_agent` as tools. Bad inputs raise an error whose human-readable message is what the agent should see.
- **Sources.** Lecture code `tinycal/sdk.py` (module docstring; `add_event`, `update_event`, `find_free_slots`, `CalendarError`); `README.md`.
- **Key claims and evidence.**
  - Docstrings specify exact formats ("YYYY-MM-DD", 24-hour "HH:MM"), defaults (one hour when neither end nor duration is given), alternatives (`duration_minutes` as an alternative to `end`), and return shapes (an event dict with listed keys).
  - `update_event` with no fields raises a message naming the requirement.
  - A server-down error names the command that starts the server.
  - `api()` prints a condensed tool listing.
- **Design levers.** Docstrings as the schema source; error text as guidance; condensed tool listings.
- **Diagnostic questions.**
  1. Does every tool document input formats, defaults and the return shape?
  2. Do tool errors name the violated constraint and the fix?
- **ELT relevance.** Gumbo's tools (run a query, load a file, run dbt) should document dialects, path conventions and return shapes, and their errors should say how to recover.

### S6: Agent Design Patterns & Scaffolds

#### C-S06-01 Design patterns are half-baked; workflows vs. agents
- **Definition.** Patterns are starting points to adapt to the environment (Martin Fowler's framing). Workflows put control flow in code: fixed branches, routes and loops, predictable and suited to clear repeatable structure. Agents put control flow in the LLM, which chooses the next step from observations, suiting exploration and flexible decisions. Real systems often combine both.
- **Sources.** L6 p3-12; Building Effective Agents ("What are agents?").
- **Key claims and evidence.** The same calendar task is drawn as a deterministic LangGraph (extract → pick_emoji → add_to_calendar) and as a model ⇄ tools agent (L6 p11). Building Effective Agents defines workflows as orchestration through predefined code paths and agents as LLMs directing their own process and tool use.
- **Design levers.** Which sub-tasks are fixed and which are model-directed.
- **Diagnostic questions.**
  1. Which parts of the reference agents are workflow (fixed stages, termination handling) and which are agent?
  2. Does the agent repeat structure that could be hard-coded (always inspect the dbt project first, always run tests at the end)?
- **ELT relevance.** ELT has repeatable structure that can be hard-coded as workflow, leaving model autonomy for schema mapping, transformation logic and debugging.

#### C-S06-02 Augmented LLM (the building block)
- **Definition.** The basic unit of agentic systems is an LLM augmented with retrieval, tools and memory, which it can actively use: it writes its own search queries, picks tools, and decides what to retain. The implementation should be tailored to the use case and give the model an easy, well-documented interface.
- **Sources.** Building Effective Agents ("Building block: The augmented LLM"); L6 p32 (agent diagram).
- **Key claims and evidence.** MCP is offered as one way to implement the augmentations.
- **Design levers.** Which augmentations exist; interface quality.
- **Diagnostic questions.**
  1. Which augmentations are available (retrieval over docs, tools, memory), and is each documented for the model?
  2. Can the model write its own retrieval queries over the dbt project and source docs?
- **ELT relevance.** For ELT, retrieval means the project, docs and schemas; tools are SQL, dbt and the shell; memory is notes on discovered schemas and decisions.

#### C-S06-03 Prompt chaining
- **Definition.** Decompose a task into a fixed sequence of LLM calls, each processing the previous output, with optional programmatic **gates** between steps that check the process is on track.
- **Sources.** L6 p15-16; Building Effective Agents ("Workflow: Prompt chaining").
- **Key claims and evidence.** Trades latency for accuracy by making each call easier. Fits tasks that decompose cleanly into fixed subtasks.
- **Design levers.** Step boundaries; gate checks.
- **Diagnostic questions.**
  1. Are there programmatic gates between phases (for example "all source tables exist in the warehouse" before writing dbt models)?
  2. Is the task decomposed into fixed steps or left to one long loop?
- **ELT relevance.** Extract → load (gate: row counts match source) → transform (gate: `dbt run` succeeds) → verify (gate: tests and target tables exist) is a chain with natural gates.

#### C-S06-04 Routing
- **Definition.** Classify the input and send it to a specialized follow-up (prompt, model or tool set). This separates concerns and can save cost by sending easy cases to cheaper models.
- **Sources.** L6 p17; Building Effective Agents ("Workflow: Routing").
- **Key claims and evidence.** Without routing, optimizing for one input type can hurt others. Routing requires accurate classification by an LLM or a classical model.
- **Design levers.** Category design; per-route prompts, tools and models.
- **Diagnostic questions.**
  1. Do different source types (CSV, JSON API, database dump) or warehouses get specialized prompts and tools?
  2. Are cheap models used for simple sub-steps?
- **ELT relevance.** ELT-Bench tasks vary by source connectors and transformation complexity. Routing by source type or task class can specialize prompts and tools.

#### C-S06-05 Parallelization (sectioning and voting)
- **Definition.** Run LLM calls concurrently and aggregate programmatically. **Sectioning** splits independent subtasks; **voting** runs the same task several times for diverse outputs or confidence.
- **Sources.** L6 p18; Building Effective Agents ("Workflow: Parallelization").
- **Key claims and evidence.** Separate calls for separate considerations tend to beat one call handling all of them (for example a guardrail screen running alongside the main response).
- **Design levers.** Independence of subtasks; vote aggregation and thresholds.
- **Diagnostic questions.**
  1. Are independent sources extracted and loaded in parallel?
  2. Is voting or best-of-n used on high-stakes steps such as the final SQL for a target table?
- **ELT relevance.** Multiple sources and multiple target models are often independent. Sectioning cuts wall-clock time, and voting over candidate transformations, checked by execution, can raise accuracy.

#### C-S06-06 Orchestrator-workers
- **Definition.** A central LLM dynamically decomposes the task, delegates subtasks to worker LLMs, and synthesizes their results. Unlike parallelization, the subtasks are not predefined.
- **Sources.** L6 p19; Building Effective Agents ("Workflow: Orchestrator-workers").
- **Key claims and evidence.** It fits tasks whose number and nature of subtasks cannot be predicted, such as coding changes across many files.
- **Design levers.** Worker context (isolated vs. shared); synthesis step.
- **Diagnostic questions.**
  1. Does the agent spawn sub-agents per target model or source, and what context does each receive?
  2. How are worker outputs reconciled, for example consistent naming and keys across dbt models?
- **ELT relevance.** One worker per target table or dbt model fits ELT-Bench tasks with many targets, at the cost of tokens and coordination (C-S06-19).

#### C-S06-07 Evaluator-optimizer
- **Definition.** One LLM generates and another evaluates and gives feedback in a loop. The course lists two necessary conditions: clear, articulable feedback criteria, and an LLM able to provide that feedback. The generator must also be able to improve from the feedback.
- **Sources.** L6 p20; Building Effective Agents ("Workflow: Evaluator-optimizer").
- **Key claims and evidence.** Building Effective Agents names two signs of fit: responses improve when a human gives feedback, and the LLM can produce such feedback.
- **Design levers.** Evaluator grounding (execution results vs. LLM judgment); iteration cap.
- **Diagnostic questions.**
  1. Is the evaluator grounded in execution (query results, dbt tests, row-count and schema diffs), or is it an LLM judging SQL by reading it?
  2. Does the loop stop on a verified condition or a fixed count?
- **ELT relevance.** ELT outputs are checkable by execution, which makes evaluator-optimizer strong here. Combine with C-S06-11 (Reflexion, CRITIC): external feedback works and intrinsic self-judgment does not.

#### C-S06-08 Composition of patterns; STORM and Archon
- **Definition.** Real systems compose basic patterns.
  - **STORM**, which writes Wikipedia-like articles, is annotated as prompt chaining (survey → outline → refine), orchestrator-workers (identify perspectives, close to parallelization here), roughly evaluator-optimizer (a writer-expert question loop), and parallelization (conversations gathered).
  - **Archon** searches over compositions of inference-time techniques (Generator, Fuser, Critic, Ranker, Verifier, Unit Test Generator, Unit Test Evaluator) with Bayesian optimization, given a benchmark, call budget and available LLMs.
- **Sources.** L6 p21-30 (STORM arXiv 2402.14207; Archon arXiv 2409.15254).
- **Key claims and evidence.**
  - STORM beats direct generation, RAG and outline-RAG on ROUGE-1 (45.82 vs. 44.26 for oRAG) and entity recall (14.10 vs. 12.57). Removing the outline stage drops ROUGE-1 to 26.77 (L6 p25).
  - Archon's averaged score over ArenaHardAuto, MATH and CodeContests rises from about 53% at a 10k-token budget to about 76% at 100k, exceeding AFlow, ADAS, MoA and o1 (about 69) at higher budgets (L6 p29, approx.).
  - The Archon technique taxonomy, with inputs, outputs and call costs, is reproduced as F-10.
- **Design levers.** Which techniques to stack; inference budget.
- **Diagnostic questions.**
  1. Is the agent a recognizable composition of patterns, and which pattern carries the most weight?
  2. Does it use generate → verify with unit tests (Archon's verifier and unit-test components) on generated SQL?
- **ELT relevance.** "Generate candidates → execute and test → rank or fuse" maps cleanly to SQL and dbt model generation with data tests, and Archon shows gains scale with inference budget.

#### C-S06-09 Autonomous agent loop
- **Definition.** An agent is an LLM using tools on environmental feedback in a loop. It plans and acts independently after the task is clear, gains "ground truth" from the environment at each step (tool results, code execution), may pause for human input at checkpoints, and stops on completion or a stopping condition such as max iterations.
- **Sources.** L6 p32, p56; Building Effective Agents ("Agents").
- **Key claims and evidence.**
  - Building Effective Agents: implementation is usually simple, so the toolset and its documentation must be designed carefully. Autonomy brings higher cost and compounding errors, so test extensively in sandboxes with guardrails.
  - The course diagram: in addition to the tools themselves, *how* the LLM reasons and interacts must be designed (L6 p32).
- **Design levers.** Stopping conditions; checkpoints; environment grounding.
- **Diagnostic questions.**
  1. How does the agent decide it is done? Spider-Agent must emit `Terminate` with an output file name; budget exhaustion scores zero.
  2. Is every step grounded in an observation from the warehouse or filesystem?
- **ELT relevance.** ELT-Bench gives no partial credit for a correct database if the agent never terminates properly, so explicit completion criteria and a safe finish path matter.

#### C-S06-10 ReAct: interleaved reasoning and acting
- **Definition.** Augment the action space with free-form language "thoughts" that do not affect the environment but update the context. The model interleaves Thought, Action and Observation: it reasons to plan and adjust actions, and acts to gather information for reasoning.
- **Sources.** L6 p33-36; L5 p49; ReAct paper §1-4.
- **Key claims and evidence.**
  - PaLM-540B prompting: HotpotQA EM Act 25.7 vs. ReAct 27.4 (CoT 29.4); FEVER accuracy 58.9 vs. 60.9 (CoT 56.3) (L6 p36; §3.3).
  - ReAct → CoT-SC and CoT-SC → ReAct back-off heuristics do best.
  - Failure analysis: hallucination is CoT's main failure (56% of its failures), while ReAct's errors include non-informative search (23% of error cases) and repetitive loops of earlier thoughts and actions (§3.3).
  - ALFWorld success: best ReAct 71% vs. best Act 45% (BUTLER 37%); even the worst ReAct trial (48%) beats the best Act. WebShop: +10 points absolute success over the previous best (§4).
  - IM-style dense external-feedback thoughts score 53% vs. ReAct's 71% on ALFWorld, so high-level goal decomposition matters (§4).
  - Fine-tuning on 3,000 ReAct trajectories makes PaLM-8B beat every PaLM-62B prompting method and PaLM-62B beat every 540B prompting method. The course notes that fine-tuning for agentic behavior is now standard in post-training (L6 p35; §3.3).
  - The original action space was deliberately weak: `search[entity]` returning the first five sentences, `lookup[string]`, and `finish[answer]` (§3.1).
- **Design levers.** Thought density (dense for reasoning tasks, sparse for long decision tasks); action space; step caps (7 for HotpotQA and 5 for FEVER, because more steps did not help); back-off strategies.
- **Diagnostic questions.**
  1. Does the agent reason explicitly before each action? With reasoning models this may be internal; Spider-Agent prompts an explicit `Thought:`.
  2. How does it escape repetitive thought-action loops?
  3. Are observations informative enough? Non-informative search derailed ReAct in 23% of its errors.
- **ELT relevance.** ReAct is the shared loop skeleton of both reference agents. The paper's failure modes (loops, non-informative observations) map to ELT failures such as repeated failing `dbt run` and truncated or unhelpful query output.

#### C-S06-11 Reflexion, the limits of self-reflection, and CRITIC
- **Definition.**
  - **Reflexion** wraps an Actor (CoT or ReAct), an Evaluator (exact match, heuristics, an LLM, or self-generated unit tests) and a Self-Reflection LLM. The reflection LLM turns sparse reward and the trajectory into a verbal lesson, which is stored in episodic memory (bounded to 1-3 entries) and conditions the next trial.
  - **The self-reflection limit:** asking an LLM to judge its own answers without external feedback lowers accuracy (Huang et al., arXiv 2310.01798).
  - **CRITIC** makes the verifier agentic by giving it external tools (search, code interpreter, text APIs).
- **Sources.** L6 p37-42; Reflexion paper §3-5 (A reading).
- **Key claims and evidence.**
  - Reflexion: HumanEval pass@1 91% vs. GPT-4's 80%. Gains of 22% on ALFWorld (130 of 134 tasks with a heuristic that triggers reflection after 3 identical action-observation cycles or 30 actions), 20% on HotpotQA, and 11% on HumanEval.
  - The HotpotQA episodic-memory ablation shows reflection adds about 8 points over replaying the last trajectory (L6 p40; §4.2).
  - Code ablation on the 50 hardest HumanEval-Rust problems: dropping self-generated test execution gives 52% vs. the 60% baseline, and dropping the reflection step gives no gain. Flaky self-written tests can create false positives (§4.3).
  - Intrinsic self-correction: GPT-4-Turbo on GSM8K goes from 91.5 standard to 88.0-91.0 after self-correction rounds, and CommonsenseQA from 84.0 to 74.5-83.5 depending on the feedback prompt (L6 p41).
  - CRITIC on AmbigNQ: F1 rises from about 65 to about 75 over three iterations with tools, while CRITIC without tools stays near 66-67 (L6 p42, approx.).
  - The course's position: this finding predates reasoning models, which do self-correct during reasoning, and self-reflection is now usually built into reasoning rather than enforced explicitly (L6 p41, p54).
- **Design levers.** Feedback source (environment vs. self); memory of lessons across attempts; tool-equipped verifiers; reflection triggers (repeat or step heuristics).
- **Diagnostic questions.**
  1. Is self-correction triggered by *external* signals (dbt test failures, row-count mismatches, SQL errors), or by asking the model to re-read its work?
  2. Are lessons from failed attempts kept in a form that survives context truncation?
  3. Does the verifier itself have tools (query the output tables, compare against the spec)?
  4. Can self-written checks give false positives? Reflexion found flaky tests do.
- **ELT relevance.** ELT verification can be fully environment-grounded (query the produced tables), which is exactly when Reflexion and CRITIC work. Self-written data tests can also pass wrong outputs, so checks should be derived from the task spec, not only the model's own assumptions.

#### C-S06-12 CodeAct: executable code as the action format
- **Definition.** All of the agent's actions toward the environment are Python code run by an interpreter, with execution results and errors returned as observations. Code replaces text- or JSON-formatted tool calls, so loops, conditionals, variables and composition of many tools fit in one action, existing libraries can be used directly, and tracebacks serve as automatic feedback.
- **Sources.** L6 p43-46, p54; CodeAct paper §1-2.4, §5 (A reading).
- **Key claims and evidence.**
  - Across 17 LLMs on API-Bank and the new M3ToolEval (82 multi-tool tasks), CodeAct gets up to 20% higher success. On M3ToolEval it has higher success for 12 of 17 models and fewer turns for 12 of 17.
  - Best model gpt-4-1106-preview: +20.7 points absolute over the next best format (text) with 2.1 fewer turns on average. The best open-source model reaches 13.4% versus 74.4% for the best closed model (§2.3; L6 p46).
  - The paper's comparison table favors code on four axes: plentiful pretraining data; complex operations native through control and data flow; existing packages usable directly; built-in automated feedback through tracebacks (§1).
  - **Caveat for the FC debate:** CodeAct's "JSON" and "Text" baselines are prompt-formatted actions parsed from model text (Appendix F formatting instructions), not a provider's native function-calling API.
- **Design levers.** Code vs. JSON vs. text actions; interpreter persistence; library availability.
- **Diagnostic questions.**
  1. Can one action compose several operations (loop over source files, load each, check counts), or does each need its own turn?
  2. Are execution errors (Python tracebacks, SQL errors) passed back verbatim or summarized?
  3. Is there a persistent interpreter state for intermediate data (DataFrames, connections)?
- **ELT relevance.** Shell and Python actions are code actions. Spider-Agent's `Bash` action and Codex's shell tool both give code-level composition. What differs is the envelope (C-S04-10, F-01) and whether a persistent Python or DuckDB session exists for data work.

#### C-S06-13 Plan then execute: ReWOO and LLMCompiler
- **Definition.**
  - **ReWOO** (Reasoning WithOut Observation): a Planner writes the whole plan with evidence variables (#E1, #E2...) up front, Workers execute the tools, and a Solver composes the answer. This avoids re-sending growing observation history at every step.
  - **LLMCompiler:** a function-calling planner emits a DAG of tasks; a task-fetching unit resolves dependencies and dispatches independent calls *in parallel*; dynamic replanning is allowed.
- **Sources.** L6 p47-54 (ReWOO arXiv 2305.18323; LLMCompiler arXiv 2312.04511).
- **Key claims and evidence.**
  - ReWOO reaches higher accuracy with fewer tokens than ReAct (approx. 0.61 at about 1.3k tokens vs. ReAct about 0.59 at about 3.7k on the public set) (L6 p49).
  - LLMCompiler on HotpotQA with GPT: 62.00% accuracy, 3.95 s, 1.80x speedup vs. ReAct† (62.47%, 7.12 s), and vs. OpenAI parallel function calling (62.05%, 4.42 s, 1.61x). Movie Rec: 77.13% at 3.74x speedup. ParallelQA: 89.38% at 2.15x. Game of 24 vs. Tree-of-Thoughts: 2.89x (L6 p52).
  - The course's position: planning still matters, compiled workflows are now mostly done with *parallel tool calls*, and workflows are still used for sub-agent orchestration (L6 p54).
- **Design levers.** Up-front plan vs. interleaved; parallel dispatch; replanning triggers.
- **Diagnostic questions.**
  1. Does the agent emit an explicit plan (target tables, dependencies) before acting, and does it revisit it?
  2. Can independent actions be issued in one turn? Native parallel tool calls can do this; one-action-per-turn text protocols cannot.
  3. Does it replan when an observation invalidates the plan?
- **ELT relevance.** The dbt DAG is an explicit dependency graph. A plan that mirrors it (sources → staging → marts), with parallel execution of independent nodes and replanning on failure, is LLMCompiler in ELT form.

#### C-S06-14 Context engineering principles: focus the context, preserve continuity
- **Definition.** Two principles. **Focus the context:** keep only what the current task needs, since the full history does not need to be in context and excess is context bloat. **Preserve continuity:** manage the context so requirements, goals, constraints and progress survive, which in practice also means keeping the KV cache intact.
- **Sources.** L6 p55-59 (Anthropic effective-context-engineering figure, needle-in-a-haystack heatmap).
- **Key claims and evidence.** The context manager wraps the LLM call between the human and the environment (L6 p56). Prompt engineering is single-turn; context engineering *curates* what enters each step from docs, tools, memory files, domain knowledge and history (L6 p57). Retrieval degrades with length and depth (L6 p58).
- **Design levers.** What enters each call; append-only prefixes for cache reuse; pinned goals and constraints.
- **Diagnostic questions.**
  1. Are the task spec and success criteria pinned in context throughout, or can they be truncated away?
  2. Is the prompt prefix stable across steps so caching works, or is it rewritten each step?
  3. What fraction of each call is stale observation?
- **ELT relevance.** ELT tasks carry long specs (source descriptions, target schemas). Losing them to a sliding window is a continuity failure, and a stable cached prefix lowers cost.

#### C-S06-15 Persistent event log (OpenHands)
- **Definition.** Every action and observation is recorded exactly as it happened in an append-only (immutable) event stream. The LLM input is rebuilt from the log on every call, so the input can be transformed (truncated, summarized) without losing the record. External observers can hook the log to monitor state.
- **Sources.** L6 p62-63 (OpenHands arXiv 2407.16741; OpenHands SDK events docs); L5 p83.
- **Key claims and evidence.** The OpenHands architecture diagram: user interfaces feed an event stream of Action/Observation pairs; the agent maps event history to the next action; the runtime (Docker sandbox with bash, IPython and browser) maps action to observation (L6 p62).
- **Design levers.** Separating the record from the view; replay; hooks.
- **Diagnostic questions.**
  1. Does the harness keep a full immutable trajectory separate from what it sends the model?
  2. Can the model view be recomputed under a different context policy, for offline experiments?
- **ELT relevance.** An event log lets gumbo apply aggressive context policies while keeping full traces for evaluation, debugging and optimization (C-S05-12, C-S05-14).

#### C-S06-16 Memory offloading (MemGPT)
- **Definition.** Store knowledge in external memory or files (working-context appends, recall storage search) so parts of the context can be pruned and fetched back later when relevant.
- **Sources.** L6 p64 (MemGPT arXiv 2310.08560).
- **Key claims and evidence.** The example: under memory pressure, facts are written to working context; later a recall search retrieves an older conversation to answer correctly (L6 p64).
- **Design levers.** What to offload; retrieval triggers.
- **Diagnostic questions.**
  1. Does the agent write durable notes (discovered schemas, column mappings, decisions) to a file or state that survives truncation?
  2. Does it read them back when needed?
- **ELT relevance.** Discovered source schemas and mapping decisions are exactly what a sliding window drops. Spider-Agent drops older pairs wholesale with no summary, so an ELT notes file is a direct improvement.

#### C-S06-17 Compaction
- **Definition.** An LLM summarizes earlier reasoning-action-observation turns into a compressed description that replaces them. It can help if the compaction step is itself agentic.
- **Sources.** L6 p65; L6 p81 (Pi compaction layout: system prompt, summary, then messages kept from a cut point); LangChain blog ("Compressing Context").
- **Key claims and evidence.** The LangChain blog notes Claude Code auto-compacts at 95% of the context window. Summarization can sit at agent-agent hand-offs or after token-heavy tool calls. Capturing specific decisions in a summary is hard; Cognition uses a fine-tuned summarizer.
- **Design levers.** Trigger threshold; what the summary must keep (goals, decisions, open issues); agentic vs. fixed summaries.
- **Diagnostic questions.**
  1. When context fills, does the agent summarize, truncate, or drop?
  2. Does the summary schema force inclusion of task requirements, completed steps and unresolved errors?
- **ELT relevance.** Long ELT runs (many sources, many models, many dbt iterations) benefit from structured compaction that keeps the "done / remaining / known issues" ledger.

#### C-S06-18 Observation masking
- **Definition.** Instead of LLM summarization, truncate or hide *old tool observations* while keeping reasoning and actions. This suits coding agents, whose observations are long.
- **Sources.** L6 p66-68 (arXiv 2508.21433).
- **Key claims and evidence.** In a raw coding agent's tokens, observations are **83.9%**, reasoning 9.6% and actions 6.5% (L6 p66). Across Gemini 2.5 Flash, Gemini 2.5 Flash (thinking) and Qwen3-Coder 480B, both masking and LLM summaries match or beat the raw agent's solve rate at roughly half the per-instance cost. For example, Qwen3-Coder raw is about 54% at about $1.28, while masking is about 55% at about $0.62 (L6 p68, approx.).
- **Design levers.** Which observations to mask (age, size, type); placeholder text; per-tool output caps.
- **Diagnostic questions.**
  1. What share of tokens are observations in the agent's ELT traces?
  2. Are old observations masked, truncated per call, or kept verbatim until dropped?
  3. Does a placeholder say what was masked, so the agent can re-fetch?
- **ELT relevance.** Query results, `dbt run` logs and file listings dominate ELT traces. Spider-Agent keeps up to 25-30 raw observation pairs truncated at 30-40k characters each, and its tool-call variant caps each output at 2,000 characters. Masking old observations is cheap and strongly supported by evidence.

#### C-S06-19 Context isolation and progressive disclosure
- **Definition.**
  - **Context isolation:** give sub-agents their own context windows for specific sub-tasks, and include only what the task needs. Isolation can also come from environments (a sandbox holding heavy objects as variables) or from state fields hidden from the LLM.
  - **Progressive disclosure:** do not put every tool and all context in the initial prompt; reveal them later as needed, for example skill files whose YAML frontmatter (name, description) sits in context and whose Markdown body is read on demand.
- **Sources.** L6 p69-70; LangChain blog ("Isolating Context": multi-agent, environments, state); L6 p81.
- **Key claims and evidence.** Anthropic's multi-agent researcher (cited in the LangChain blog) beat single-agent through isolated sub-agent contexts, at up to 15x the tokens of chat. HuggingFace's CodeAgent keeps token-heavy objects in sandbox variables and passes back only selected values. The slide shows a PDF skill file whose overview points to further reference files.
- **Design levers.** Sub-agent boundaries; what returns to the parent; skill granularity; state schema.
- **Diagnostic questions.**
  1. Do large artifacts stay in the sandbox (files, DataFrames, DuckDB tables), with only summaries returned?
  2. Are dbt or warehouse "how-to" instructions disclosed on demand (skills) or front-loaded in the system prompt?
  3. If sub-agents are used, what does the parent receive?
- **ELT relevance.** Warehouse-specific and dbt-specific guidance (adapters, incremental models, testing) can be skills disclosed on demand. Data stays in the warehouse or sandbox, and only profiles and diffs return to context.

#### C-S06-20 Write / select / compress / isolate taxonomy and context failure modes
- **Definition.** LangChain's four buckets.
  - **Write:** save context outside the window, as scratchpads (within a session) or memories (across sessions).
  - **Select:** pull context in from a scratchpad, memories (episodic, procedural, semantic), tools (RAG over tool descriptions), or knowledge (RAG, grep, knowledge graphs, re-ranking).
  - **Compress:** summarize or trim.
  - **Isolate:** multi-agent, environments or sandboxes, state.
  - Context failure modes (after Drew Breunig): **poisoning** (a hallucination enters context), **distraction** (context overwhelms training), **confusion** (superfluous context sways the answer), **clash** (parts of the context disagree).
- **Sources.** L6 p73-74; LangChain "Context Engineering for Agents" (all sections).
- **Key claims and evidence.** RAG over tool descriptions improved tool selection about 3-fold in cited work. Code agents use procedural memory files (CLAUDE.md, rules files). Large-codebase retrieval combines grep and file search, knowledge-graph retrieval and re-ranking, because embedding search alone grows unreliable as the codebase grows. The course flags write/select of long-term memory as the next lecture's topic and partitioning across multi-agent as the one after (L6 p74). Reproduced as F-08.
- **Design levers.** Each bucket's mechanism; guarding against each failure mode.
- **Diagnostic questions.**
  1. For each bucket, what does the agent do? (Spider-Agent: no write, sliding-window select, character truncation, no isolation.)
  2. Which failure mode is most likely: poisoning by a wrong early assumption about a schema, or clash between the task spec and a discovered schema?
  3. Is tool or knowledge selection done by retrieval or by a static prompt?
- **ELT relevance.** These buckets give a direct axis for comparing gumbo, Codex and Spider-Agent context policies. Poisoning (a wrong inferred column type persisting) is a characteristic ELT failure.

#### C-S06-21 Agent-computer interface (ACI) and prompt-engineering the tools
- **Definition.** Invest as much effort in the agent-computer interface (tool definitions, formats, documentation) as HCI invests in human interfaces. Tool definitions deserve the same prompt-engineering attention as the main prompt.
- **Sources.** Building Effective Agents (Summary principle 3; Appendix 2 "Prompt engineering your tools"). HarnessTax ref. [5] (SWE-agent, "Agent-Computer Interfaces", not read in this pass). Related course material: L5 p81, p125; tinycal (C-S05-18).
- **Key claims and evidence (Appendix 2 guidance).**
  - Equivalent formats differ in difficulty for an LLM. Diffs require knowing changed-line counts in the hunk header before writing the code; code inside JSON needs extra escaping of newlines and quotes.
  - Give the model tokens to think before it commits.
  - Keep formats close to naturally occurring text.
  - Avoid formatting overhead (line counting, string escaping).
  - Put yourself in the model's shoes: include example usage, edge cases, input formats and boundaries from similar tools; choose clear parameter names (like docstrings for a junior developer); test with many inputs and iterate.
  - **Poka-yoke** the tools: change arguments so mistakes are harder.
  - Anthropic's SWE-bench agent spent more effort optimizing tools than the overall prompt. Switching to required absolute file paths, after relative paths broke once the agent left the root directory, made the model use the tool flawlessly.
  - The three agent principles: simplicity, transparency (show planning steps), and a carefully crafted ACI.
- **Design levers.** Edit format (whole file, string replacement, diff/patch); argument design (absolute paths, enums, explicit dialect); descriptions with examples and boundaries; output formatting; error text.
- **Diagnostic questions.**
  1. Which edit format does the agent use, and does it impose line-count or escaping overhead? (Spider-Agent's `EditFile` vs. Codex's apply_patch.)
  2. Are argument errors made impossible by design (absolute paths, enum-typed materializations, required target schema), or only described?
  3. Do tool descriptions state boundaries between overlapping tools (`LOCAL_DB_SQL` vs. running SQL through `Bash`)?
  4. Has the tool set been tested on many examples, with logged model mistakes?
- **ELT relevance.** This is likely the highest-leverage area for an ELT-specific harness. Possible task-shaped tools include `describe_source`, `profile_table`, `run_dbt(select=...)` with parsed results, and `compare_to_spec`, each with ELT-specific poka-yoke (fully qualified table names, explicit warehouse dialect, idempotent load modes).

#### C-S06-22 Case study: Pi, a minimalist harness
- **Definition.** Pi is deliberately minimal: adapt Pi to the workflow, not the reverse, with extensions supplying everything else.
  - Default tools: read, bash, edit, write (plus optional grep, find, ls, PowerShell). The course says all other tools are subsets of bash.
  - Missing by design: sub-agents, permission checks, plan mode, to-do lists, background bash.
  - Loop: ReAct-style reasoning before acting, on JSON tool calls.
  - Context: built as a tree, so a run can return to an earlier branch.
  - Context management: event log → LLM input conversion, progressive disclosure through skill files, and compaction (system prompt, summary, then messages from a kept-entry cut point).
  - Safety: none built in; it runs with the process's permissions and never asks.
- **Sources.** L6 p76-83; L5 p84; HarnessTax (Pi's Pareto position).
- **Key claims and evidence.** HarnessTax: Pi reaches the cost-success Pareto frontier on SWE-bench Lite and Terminal-Bench 2.0 with about 2k first-call tokens, compared with Codex's about 11k.
- **Design levers.** Tool minimalism; extension points; tree-structured history.
- **Diagnostic questions.**
  1. Which of the agent's tools are not subsets of bash, and what does each buy?
  2. What is its first-call context relative to Pi's 4 tools and about 2k tokens?
  3. Does it support branching or rollback of the trajectory?
- **ELT relevance.** Pi is the natural ablation baseline for gumbo. Any ELT-specific tool or prompt section should beat "Pi plus the same model" on the ELT eval.

---

## 3. Cross-cutting frameworks (mapping axes)

### F-01 The action-representation tradeoff: text-parsed ReAct vs. native function calling vs. code actions

This is a synthesis of the course's position, assembled from the sources listed, for the specific comparison between Spider-Agent (regex-parsed `Thought/Action` text, one action per turn, five actions including `Bash`) and Codex (native function calling with a shell tool and apply_patch).

1. **The loop shape and the action encoding are separate axes.** ReAct is presented as a loop shape (reason, act, observe) (L6 p33-36), and the course describes a modern harness, Pi, as running a ReAct-style loop over *JSON tool calls* (L6 p80). So "ReAct vs. function calling" is not either/or: Codex is also a ReAct-shaped loop, and the real difference between the two reference agents is the encoding and validation of actions.
2. **Where validation happens.** In function calling, the model emits a tool name and arguments against a JSON schema, and the harness validates and dispatches (L4 p48, p50). In text-parsed actions, the regex parser is the only validator, and parse failures become extra turns (Spider-Agent spends a step on each parse failure and stops after the fourth). The failure taxonomy's "made-up fields, wrong types" and "hallucinated tool" cells (L4 p67) are partly caught by schema validation and by MCP's protocol-error channel for unknown tools and invalid arguments (C-S04-11).
3. **Direct evidence that native function calling beats text-ReAct.** On τ-retail pass^1, FC > ReAct > Act for each of gpt-4o, gpt-4-turbo, gpt-4-32k and gpt-3.5-turbo; for example gpt-4o is about 61 / 53 / 40 (L4 p65). This is the course's only head-to-head comparison of FC with text-ReAct. Its models are 2024-era, and the tasks are conversational customer service, not data engineering.
4. **Evidence that code actions beat both text and JSON actions.** CodeAct finds code actions more successful (12 of 17 models) and shorter (12 of 17) on multi-tool tasks, with +20.7 points for gpt-4-1106 (L6 p46; CodeAct §2.3). The gains come from control and data flow, library reuse and traceback feedback. The JSON baseline there is prompt-formatted, not native function calling, so CodeAct speaks to *payload expressiveness* (code vs. a single call) more than to envelope (function call vs. text).
5. **Bash as the universal code action.** The course stresses bash-only and bash-subset tool sets: mini-SWE-agent has bash only (L5 p82), and in Pi all other tools are subsets of bash (L6 p79). Both reference agents therefore already have a code action (Spider-Agent's `Bash`, Codex's shell). The question for gumbo is which code-action payloads (shell, SQL, Python) to expose, under which envelope, with what persistent state.
6. **Format overhead in the envelope.** Building Effective Agents warns that code inside JSON needs escaping and that diffs needing hunk line counts are hard for models; formats should stay close to natural text (C-S06-21). Native function calling wraps code payloads (shell commands, patches, SQL) in JSON strings, an escaping cost. A patch format that avoids line-count bookkeeping reduces diff overhead. These are design pressures on Codex-style shell and patch tools as much as on Spider-Agent's quoted `Bash(code="...")` strings, which Spider-Agent parses with an escape-aware regex.
7. **Parallel and planned actions.** The course notes that the plan-then-execute pattern is now realized mainly through *parallel tool calls* (L6 p54); OpenAI-style parallel function calling gives 1.61x latency speedup on HotpotQA in the LLMCompiler table (L6 p52). A one-action-per-turn text protocol (Spider-Agent) cannot issue parallel calls. Native function calling can, and code actions can compose sequentially within one turn.
8. **Reasoning placement.** ReAct's explicit thoughts helped in 2022 (HotpotQA 27.4 vs. 25.7; ALFWorld 71 vs. 45). The course now says that reflection and reasoning are mostly internal to reasoning models (L6 p41, p54). A text protocol that forces a visible `Thought:` adds tokens a reasoning model may not need, though it keeps the trace readable (ReAct's interpretability claim).
9. **The harness is not free.** HarnessTax measured Codex's first-call context at about 11.3k tokens (7.4 tools, about 18k characters of tool schemas, about 23.5k characters of instructions) versus Pi's about 2.0k, at similar success for frontier models (C-S05-11). Richer native function-calling tool sets cost context. For frontier models the action envelope is mostly a *cost* lever, and success differences appear mainly with weaker models (the Haiku spread).

The course's implied position: use native, schema-validated function calls as the envelope (τ-bench), make the payload a code action where composition matters (CodeAct, bash-subset tools), keep formats free of escaping and line-count overhead (the ACI guidance), allow parallel calls, and keep the tool set small enough that the schemas pay for their context (HarnessTax, Pi). Spider-Agent breaks the first and the parallelism points. Codex follows them but carries a larger context cost than a minimal harness.

### F-02 Agentic-system taxonomy (Building Effective Agents; L6 p13-21)

| Pattern | Structure | When to use (as stated) | Example given |
|---|---|---|---|
| Augmented LLM (building block) | LLM + retrieval + tools + memory | Always the unit; tailor augmentations and document the interface | MCP integrations |
| Prompt chaining | Fixed sequence of calls; optional programmatic gates | Task cleanly decomposes into fixed subtasks; trade latency for accuracy | Outline → check → write |
| Routing | Classify → specialized follow-up | Distinct categories handled better separately; accurate classification possible | Query types; easy → small model |
| Parallelization: sectioning | Independent subtasks in parallel, aggregated | Speed, or each consideration gets focused attention | Guardrail screen alongside response |
| Parallelization: voting | Same task several times, aggregated | Need diverse attempts or higher confidence | Multi-prompt vulnerability review |
| Orchestrator-workers | Central LLM decomposes, delegates and synthesizes dynamically | Subtasks not predictable in advance | Multi-file code changes; multi-source search |
| Evaluator-optimizer | Generator + evaluator feedback loop | Clear criteria; feedback measurably helps; LLM can give the feedback | Literary translation; iterative search |
| Autonomous agent | LLM + tools in a loop on environment feedback, stopping conditions | Open-ended, unpredictable step count; trusted environment; sandbox and guardrails | SWE-bench agent; computer use |

The three principles: simplicity, transparency (show planning steps), and a carefully crafted ACI. Add complexity only when it demonstrably improves outcomes.

### F-03 Learning-to-use-tools comparison (L4 p45, reproduced)

| | Toolformer | ToolkenGPT | ToolLLM | Gorilla |
|---|---|---|---|---|
| Tool call is | text | one new token | ReAct-style trace | text, API call code |
| What is trained | model (GPT-J 6B) | embeddings | model (LLaMA 7B) | model (LLaMA 7B) |
| Labels | self-supervised | ground-truth or synthetic calls | ChatGPT traces | GPT-4 self-instruct |
| Learns when | loss filter | embedding | fine-tuning | fine-tuning |
| Learns what | fine-tuning | in-context | fine-tuning | fine-tuning |
| Scale | 5 tools | 234 tools | 16k APIs | 1.6k APIs |

### F-04 Tool-use failure-mode taxonomy (L4 p67, reproduced)

| Single call | Multi-step chain | Conversation |
|---|---|---|
| **Selection:** wrong tool, or a tool when none was needed | **Sequencing:** skips a prerequisite call, wrong order | **Policy:** acts where the rules say not to |
| **Arguments:** made-up fields, wrong types or units | **Recovery:** retries the same failing call instead of backing off | **Interaction:** assumes instead of asking the user |
| **Hallucinated tool:** calls an API that doesn't exist | **Non-determinism:** passes once, fails on the retry (pass^k) | |

Companion evaluation map (L4 p59-66): BFCL covers single calls (AST, execution and state checks; relevance detection), ToolBench covers multi-step chains over real APIs, and τ-bench covers conversation with policy and pass^k.

### F-05 Standard-interface generations and MCP primitives (L4 p48; MCP spec 2025-06-18)

| | REST API | Function calling | MCP |
|---|---|---|---|
| Facing | Human | Model | Ecosystem |
| Contract | Endpoints + docs; per-service auth; no machine-readable contract | JSON schema per tool; model emits name + args; harness validates and dispatches | One protocol, any client; runtime discovery; write once, reuse across hosts |
| Example | `GET /v1/weather?city=SF` | `{"name":"get_weather","arguments":{"city":"SF"}}` | `tools/list` → `tools/call` |
| Stated limit | Model must know URL, params, response shape | Rewritten per API vendor | (none listed) |

MCP primitive matrix:

| Side | Primitive | Control model | Notes |
|---|---|---|---|
| Server | Tools | Model-controlled | name, title, description, inputSchema, outputSchema, annotations (untrusted unless from a trusted server); results as content array and/or structuredContent; `isError` for execution errors; `listChanged` |
| Server | Resources | Application-driven | URI-identified; list, read, templates; subscribe; `listChanged` |
| Server | Prompts | User-controlled | Templated messages, for example slash commands |
| Client | Sampling | User-approved | Server-initiated LLM calls; user controls the prompt and what the server sees |
| Client | Roots | Client-defined | Filesystem or URI boundaries the server may operate in |
| Client | Elicitation | User-facing | Server requests structured user input with JSON schema; must not request sensitive information |
| Base | JSON-RPC 2.0, stateful connections, capability negotiation; utilities for configuration, progress, cancellation, error reporting, logging | | |

### F-06 Agency spectrum and framework landscape (L5 p14-16, p124; L6 p9-12)

| Position | Control flow | Example frameworks | Example systems (L6 p9) |
|---|---|---|---|
| Model | Small part of a larger system | OpenAI API, Anthropic API, LiteLLM | Frontier chat models |
| Workflow / compound AI system | Logic and orchestration in the program | DSPy, LangGraph | Email categorizer, news-feed summarizer |
| Agent | Control flow is the model's role | SWE-agent, OpenHands | Customer-service agent, coding agent |
| Cross-cutting | Reliability: Temporal; Observability: Langfuse, MLflow (also LangSmith) | | |

Workflows vs. agents (L6 p12): workflows have control flow in code, fixed branches, routes and loops, and suit clear repeatable structure; agents have control flow in the LLM, choose the next step from observations, and suit exploration and flexible decisions. Real systems combine both.

### F-07 Harness design-space checklist (L5 p81-85; L6 p76-83; HarnessTax)

The four differentiating choices are tools, memory, context management and execution. They are balanced against task success, cost, latency and user control.

| Harness | Tools | History / memory | Context management | Execution | Safety / control |
|---|---|---|---|---|---|
| mini-SWE-agent | bash only | Linear, append-only | None beyond the linear log | Independent `subprocess.run` per action (stateless) | (not stated) |
| OpenHands | (rich; sandbox with bash, IPython, browser) | One JSON event per step on disk | Model input rebuilt from events each step | Persistent tmux session | Stuck detector after 4 identical action-result pairs |
| Pi | read, write, edit, bash (4) | Tree; branchable | Event log → input, skills (progressive disclosure), compaction | Process permissions | None (no permission checks) |
| OpenClaw | (not listed) | Markdown identity files; nightly consolidation into MEMORY.md | Identity files injected into the system prompt | One long-lived gateway; 30-minute heartbeat with NO_REPLY | (not stated) |
| Codex (HarnessTax) | 7.4 tools on average | (not in scope) | ~11.3k first-call tokens | (not in scope) | (not in scope) |
| Claude Code (HarnessTax) | 23 tools | (not in scope) | ~27.0k first-call tokens | (not in scope) | (not in scope) |

### F-08 Context-management patterns and taxonomy (L6 p59-75; LangChain blog)

Principles: **focus the context** (only what the current task needs; avoid bloat) and **preserve continuity** (keep requirements, goals, constraints and progress; keep the KV cache).

The course's five patterns, all mutually compatible (L6 p61, p71):

| Pattern | Mechanism | Example | Maps to LangChain bucket |
|---|---|---|---|
| Persistent event log | Immutable log; model input rebuilt each call | OpenHands | (enables all; a record-vs-view split) |
| Memory offloading | Store knowledge to memory or files, then prune | MemGPT | Write (+ Select on recall) |
| Compaction | LLM summary replaces history | Claude Code auto-compact; Pi | Compress (summarize) |
| Observation masking | Truncate or hide old tool outputs | arXiv 2508.21433 | Compress (trim) |
| Context isolation (+ progressive disclosure) | Sub-agents, sandbox or state isolation; skills read on demand | Multi-agent researcher; HF CodeAgent; skill files | Isolate (+ Select for skills) |

LangChain taxonomy (L6 p73):

| Write | Select | Compress | Isolate |
|---|---|---|---|
| Long-term memories (across sessions); scratchpad (within session); state (within session) | Retrieve relevant tools; retrieve from scratchpad; retrieve long-term memory; retrieve relevant knowledge | Summarize context to retain relevant tokens; trim context to remove irrelevant tokens | Partition context in state; hold in environment/sandbox; partition across multi-agent |

Context failure modes: poisoning, distraction, confusion, clash.

### F-09 Action-format comparison (CodeAct §1, reproduced in substance)

| Criterion | Code as action | JSON or text as action |
|---|---|---|
| Availability of data | Large quantity of code in pretraining | Format-specific data curation required |
| Complex operations (loops, composing tools) | Native through control and data flow | Needs careful engineering, for example new tools to mimic an if-statement |
| Availability of tools | Existing software packages usable directly | Tools curated by hand |
| Automated feedback | Tracebacks and error messages built into the language | Feedback must be engineered or re-routed |

### F-10 Archon inference-time technique taxonomy (L6 p27, reproduced)

| Technique | Definition | Input | Output | Cost | Domains |
|---|---|---|---|---|---|
| Generator | Candidate response from an instruction prompt | Instruction prompt | Candidate response(s) | 1 call per candidate | All |
| Fuser | Merges multiple candidates into one | Prompt + candidates | Fused candidate(s) | 1 call per output | All |
| Critic | Strengths and weaknesses per candidate | Prompt + candidates | Candidates + strengths/weaknesses | 1 call | All |
| Ranker | Returns top-K candidates | Prompt + candidates | Ranked candidates | 1 call | All |
| Verifier | Returns candidates with verified reasoning | Prompt + candidates | Verified candidates | 2 calls per candidate | Reasoning |
| Unit Test Generator | Generates unit tests for candidates | Instruction prompt | Prompt + unit tests | 1 call | Reasoning |
| Unit Test Evaluator | Scores candidates with generated tests | Prompt + tests + candidates | Scored candidates | 1 call per candidate | Reasoning |

### F-11 Tool and ACI design checklist (Building Effective Agents Appendix 2; MCP Tools; tinycal; L5 p125)

1. **Format:** close to natural text; no escaping or line-count overhead; tokens to think before committing.
2. **Description:** example usage, edge cases, input-format requirements, explicit boundaries from similar tools; parameter names that are obvious without explanation.
3. **Poka-yoke:** arguments that make mistakes hard (absolute paths, enums, required fields).
4. **Schemas:** input schema and, for structured results, output schema with a serialized text fallback.
5. **Errors:** execution errors returned to the model as readable results (`isError`), naming the violated constraint and the fix, and pointing to the right alternative.
6. **Testing:** run many inputs, inspect model mistakes, iterate. Tool tuning may deserve more time than the main prompt.
7. **Safety:** validate inputs, sanitize outputs, apply timeouts, log calls, confirm sensitive operations, keep credentials outside model context (inbound and outbound auth split).
8. **Size:** count tool-schema and instruction tokens; minimal sets (Pi) are Pareto-competitive.

### F-12 Agent-engineering best-practice checklist (L5 p122-130)

1. **Keep it simple:** a workflow may suffice; choose tools carefully; with enough data, consider end-to-end optimization.
2. **Make failures observable and recoverable:** trace model calls, tool calls, state changes and errors; set timeouts, retry limits and execution budgets; log outputs and diagnose failures; monitor state; raise errors back to the agent.
3. **Run evaluations:** pick metrics wisely (accuracy, cost, latency); test representative tasks, edge cases and failure scenarios; use a custom domain eval rather than climbing standard coding benchmarks.
4. **Challenges:** know what is under the abstractions; look at traces to localize failures; weigh dependency burden.
5. **Cycle:** build → run → evaluate → improve; start simple and justify complexity; design for failure and recovery; base quality, cost and latency judgments on evidence; understand the whole system.

### F-13 Three pillars (L5 p10-12)

| Data | System or model | Evaluation + metric |
|---|---|---|
| Training data, rollouts, demonstrations, human feedback | Language model, compound AI system, workflow, agentic system | Pass rate, exact match, LLM judge, cost/latency |

---

## 4. Gaps

- **Slides.** All 286 pages were read (text layer plus rendered images where needed). Pages with no text layer (L4 p51-52, L5 p21, p52, p94, L6 p53, p72) were read as images; they are title or logo slides and the MCP and observation-masking figures. Chart values marked "approx." were read off figures without data labels (τ-bench FC/ReAct/Act bars, ReWOO scatter, Archon curve, observation-masking scatter, CRITIC curve, Shepherd bars). L4 p58 (BFCL leaderboard) and L4 p62 (ToolBench construction) were viewed only at low resolution; individual leaderboard numbers were not transcribed. The S5 demo backup slides were checked as images against the notebook, and their code and outputs match it.
- **Lecture code.** The repo was read but not run, by design. Outputs quoted (GEPA 55% → 100%, agent transcripts) come from the backup-slide screenshots.
- **Readings fully covered:** Toolformer, Gorilla, DSPy, ReAct (main bodies; appendices skimmed only for structure), HarnessTax blog (full) plus its published chart JSON, Building Effective Agents (full), Context Engineering for Agents (full), LangGraph overview (full page), MCP spec 2025-06-18 (overview plus the Tools, Resources, Prompts and Elicitation pages).
- **Readings partly covered:**
  - The MCP schema reference (`schema.ts`) and the Sampling, Roots, Authorization and transport pages were not read. The specific tool-annotation hint fields are defined there and are not described in these notes.
  - The LangGraph Graph API and persistence subpages were not read beyond the overview.
  - The A readings Reflexion and CodeAct were read past abstract level (method, main results, ablations) but not their appendices.
- **Papers cited by the slides but not read directly** (only their slide figures): Meta-Harness (arXiv 2603.28052), Shepherd (2605.10913), observation masking (2508.21433), LLMCompiler (2312.04511), ReWOO (2305.18323), Archon (2409.15254), STORM (2402.14207), MemGPT (2310.08560), CRITIC and the self-correction study (2310.01798), ToolkenGPT, ToolLLM, BFCL, τ-bench, OpenHands (2407.16741), SWE-agent (the origin of the ACI term).
- **HarnessTax data caveats.** The blog's charts are images. The per-pair numbers above come from the project site's published chart JSON (generated 2026-11-19), which includes an Opus 5.5 campaign the blog text does not mention. The L5 p86 slide shows a Haiku 4.5 Codex number (31.1% on Terminal-Bench 2) with no matching pair in that JSON.
- **Untrusted-content notes.** No fetched page or repository file contained instructions that were acted on. The HarnessTax blog page includes long runs of zero-width characters in an unrelated "related articles" blurb; they were ignored.
- **Videos.** Lecture recordings were not watched. Spoken content that is not on the slides, such as live-demo commentary, is missing.
