# CS 329Z sessions S1-S3 (foundations): concept notes for an ELT-Bench agent

## Provenance and conventions

- Course: Stanford CS 329Z "Engineering AI Agents", Fall 2026 (course site https://cs329z.stanford.edu/).
- Sessions covered:
  - S1 "Introduction: What Are Agentic Systems?" (Diyi Yang), slides `lecture01.pdf`, 71 pages.
  - S2 "LLMs for Builders" (Michael Ryan), slides `lecture02.pdf`, 176 pages.
  - S3 "Retrieval-Augmented Generation" (Diyi Yang; deck title "RAG + Agents", includes a project overview), slides `lecture03.pdf`, 63 pages.
- Slides were downloaded from `https://web.stanford.edu/class/cs329z/slides/lectureNN.pdf` and read on 2026-12-02: text extracted with Ghostscript `txtwrite`, and every figure-bearing page rendered to PNG and inspected visually. All 310 pages were read; the exceptions are listed in section 4.
- Citation format: `L01 p.29` means PDF page 29 of `lecture01.pdf` (the PDF page index, not the printed slide number; in `lecture03.pdf` the printed number runs one higher than the PDF index from about p.21 on).
- Readings (all "P" readings for S1-S3) were fetched on 2026-12-02 from the URLs below. Blog posts were read in full; arXiv papers were read from the arXiv HTML full text where possible (see section 4 for exact coverage):
  - Zaharia et al., "The Shift from Models to Compound AI Systems", BAIR blog, 2024-02-18: https://bair.berkeley.edu/blog/2024/02/18/compound-ai-systems/
  - Weng, "LLM Powered Autonomous Agents", 2023-06-23: https://lilianweng.github.io/posts/2023-06-23-agent/
  - Kapoor et al., "AI Agents That Matter", arXiv 2407.01502: https://arxiv.org/html/2407.01502
  - Vaswani et al., "Attention Is All You Need", arXiv 1706.03762
  - Katharopoulos et al., "Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention", arXiv 2006.16236
  - Rajasekaran et al. (Anthropic), "Effective context engineering for AI agents", 2025-09-29: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
  - Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", arXiv 2005.11401 (HTML v4)
  - Karpukhin et al., "Dense Passage Retrieval for Open-Domain Question Answering", arXiv 2004.04906 (HTML v3)
  - Khattab & Zaharia, "ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT", arXiv 2004.12832 (HTML v2)
- Concept IDs are stable: `C-S0N-MM` (session N, concept MM). Cross-cutting frameworks in section 3 use `F-NN`.
- ELT-Bench facts used here are limited to the project framing: an agent builds an end-to-end ELT pipeline (extract and load source data into a warehouse, then dbt transformations) and is graded by comparing its produced tables with ground-truth tables. Anything about ELT-Bench beyond that framing is marked "Assumption".
- Numbers read off chart images (rather than tables or text) are marked "approx.".

## 1. Per-session overviews

### S1: Introduction: What Are Agentic Systems?

S1 holds that an LLM agent is an LLM core running in a loop with four supporting parts: planning and reasoning, memory, tools, and an external environment it observes and acts on (L01 p.29-32, p.53). It traces the idea from the 1970s actor formalism, through 1990s definitions (autonomy, reactivity, proactivity; perceive through sensors, act through actuators) and the RL agent-environment loop, to LLM agents built on in-context learning, ReAct and tool use (L01 p.19-27). Agents are one kind of compound AI system. What separates an agent from a workflow is that the LLM, not fixed code, decides the steps (L01 p.56; Zaharia et al.). Agent engineering is framed as three layers (system, data, evals; L01 p.55). The closing section treats agents as unsolved engineering. Reliability lags capability: outcome consistency across repeated runs is much lower than accuracy. Task completion does not imply safe behavior, and agents are open to pop-up attacks, privacy leaks, reward tampering and multi-agent collusion (L01 p.61-70). The Kapoor reading supplies the evaluation discipline: cost-controlled comparison on a Pareto frontier, simple baselines, holdout sets matched to the claimed generality, and reproducible evaluation harnesses. Weng and Zaharia supply the component taxonomy and the compound-systems argument.

### S2: LLMs for Builders

S2 argues that agent builders work at the top of the LLM stack but need just enough model internals to predict the limitations their harness must work around (L02 p.2-4, p.91). Several builder-facing facts follow from that internals tour:
- An LM is an autoregressive next-token distribution, and decoding strategy and temperature are task-dependent knobs (L02 p.6-22).
- Softmax attention gives O(1) sequential operations but O(n²) cost in sequence length and a KV cache that grows with context. Linear attention trades long-context recall for constant-memory state, and production models mix the two (L02 p.24-91).
- Usable context length is bounded by the positions seen in training (L02 p.85).
- Pretraining, midtraining and post-training explain model behavior. RL with verifiable rewards works best where a reliable verifier exists, and agent-specific training data can be synthesized from real repositories (L02 p.92-118).
- Inference has a compute-bound prefill and a bandwidth-bound decode, so time-to-first-token and time-per-output-token are separate costs. Test-time compute (reasoning effort, repeated sampling with a verifier, self-consistency) buys accuracy at a cost (L02 p.119-148).
The last part treats structured I/O as the contract between compound-system components (constrained decoding, DSPy signatures, classifier heads) and context engineering as curating a finite attention budget (L02 p.149-173). Its tactics are to avoid bloat, retrieve instead of stuffing, append rather than rewrite to keep the KV cache valid, measure context choices empirically, compact carefully, and consider recursive LMs. The Anthropic reading expands the context-engineering half into a full practice guide.

### S3: Retrieval-Augmented Generation

S3 presents retrieval as a way to give an LM relevant content just in time, not to make it memorize everything. Retrieval is dynamic (documents are easy to add or update) and interpretable (answers can cite sources) (L03 p.10-11). The session builds the RAG pipeline from the retriever-reader framework and the probabilistic RAG formulation (L03 p.12-21). It then covers indexing: embedding types, chunking, contextual retrieval, late chunking, RAPTOR trees, GraphRAG and approximate nearest-neighbor search (L03 p.23-38). Next comes retrieval and scoring: BM25, DPR, retrieval metrics, hybrid search with reciprocal rank fusion, cross-encoder reranking, ColBERT late interaction, and a fast-versus-slow retriever tradeoff table (L03 p.40-54). Agentic RAG moves retrieval inside the agent loop as three decisions: whether to retrieve, what to query, and whether the result is good enough. It is illustrated by Self-RAG, CRAG and Search-R1 (L03 p.56-61). The session closes with a failure-mode taxonomy split into retrieval-side, reader-side and loop-side issues (L03 p.63). The three papers ground the main retriever families: RAG (parametric plus non-parametric memory, with an index that can be swapped without retraining), DPR (dense dual encoders trained with in-batch and BM25 hard negatives) and ColBERT (token-level late interaction with offline document encoding). The project section also gives the course's evaluation rigor bar (L03 p.4-8).

## 2. Concept catalog

### Session 1

#### C-S01-01 Agent (historical definitions)
- **Definition.** An agent is an entity that acts. Classical AI defines it as anything that perceives its environment through sensors and acts on it through actuators. Agent-theory definitions add autonomy, social ability, reactivity and proactivity.
- **Sources.** L01 p.18-23 (Latin *agens*; Hewitt, Bishop and Steiger's actor formalism 1973; Contract Net Protocol 1980; Minsky's *Society of Mind* 1986; Maes 1994; Wooldridge and Jennings 1995; Russell and Norvig 1995; Sutton and Barto 1998; DQN 2015; GPT-3 in-context learning). Weng, introduction.
- **Key claims and evidence.** The lineage runs from symbolic multi-agent negotiation, to the RL agent-environment loop (state, reward, action), to LLM agents enabled by in-context learning, chain-of-thought and tool use: MRKL 2022, WebGPT, ReAct Oct 2022, BabyAGI and AutoGPT Mar 2023 (L01 p.23-25). Model capability gains (Epoch AI chart: GPT-4 and GPT-5 jumps on MMLU, GPQA Diamond, MATH, HumanEval, Mock AIME) and agentic capability gains (SWE-bench Verified rising from about 33% for GPT-4o in Nov 2024 to about 80% by early-to-mid 2026; OSWorld and Terminal-Bench curves) are shown as motivation (L01 p.26-27; approx.).
- **Design levers and variants.** Symbolic and multi-agent (contract net); RL policy agents; LLM agents.
- **Diagnostic questions.**
  - What counts as the agent's "environment" in the implementation (shell, files, database, network), and what are its sensors (observations) and actuators (actions)?
  - Does the system act proactively, for example by exploring schemas unprompted, or only reactively to tool outputs?
- **ELT relevance.** The ELT environment is concrete: source systems, a warehouse, a dbt project and a shell. Defining the sensor and actuator set precisely is the first design decision.

#### C-S01-02 Agentic spectrum (Kapoor et al.)
- **Definition.** Kapoor et al. treat "agentic" as a matter of degree, not a binary class. A system is more agentic the more it shows properties in three clusters: environment and goals, user interface and supervision, and system design.
- **Sources.** Kapoor et al. §1.1.
- **Key claims and evidence.** The three clusters are:
  - (a) Environment and goals: complex environments (many tasks, multiple stakeholders, long horizons, unexpected changes) and goals pursued without step-by-step instructions.
  - (b) User interface and supervision: natural-language instruction, autonomous action on the user's behalf, less supervision.
  - (c) System design: tool use, planning, and control flow driven dynamically by an LLM.
- **Design levers and variants.** Each property is a dial. A system can be highly agentic in system design while staying supervised.
- **Diagnostic questions.**
  - Which control-flow decisions are made by the LLM, and which by code?
  - How long is the horizon (number of steps or tool calls) on a typical task?
  - Does it handle unexpected environment changes, such as a failed connector or a schema mismatch?
- **ELT relevance.** ELT pipelines are long-horizon and multi-stage, with unexpected failures (load errors, type mismatches). That places them high on the environment axis even if the control flow is partly scripted.

#### C-S01-03 Anatomy of an agent (key components)
- **Definition.** The course's canonical agent skeleton is an LLM core that observes the environment and acts on it. It is supported by planning and reasoning, memory, and tools. Actions are tool calls, interactions, or responses to users.
- **Sources.** L01 p.29-32, p.44, p.50, p.53 (repeated as the section map), and L02 p.150. ReAct mapping on L01 p.29: model to LLM core; Think to planning and reasoning; traces so far to memory; Act to tools; Obs to environment. L01 p.31 shows Weng's diagram and the CoALA "cognitive language agent" (Sumers and Yao, 2024) as similar definitions. Weng §"Agent System Overview".
- **Key claims and evidence.** Weng splits the agent into planning (subgoal decomposition, reflection and refinement), memory (short-term as in-context learning, long-term as an external vector store with fast retrieval) and tool use (external APIs for information missing from the weights: current data, code execution, proprietary sources). Example environments include desktop OS, web browser, mobile apps, games and databases. Example tools include retrieval, calculator, code, search, file operations and read/write memory (L01 p.30-32).
- **Design levers and variants.** Which components exist, how they are wired, and whether memory is an explicit tool (L01 p.32 adds "Read/Write Memory" to the tools list).
- **Diagnostic questions.**
  - Map each module of the implementation onto LLM core, planning, memory, tools and environment. Which components are missing or merged?
  - Is memory only the transcript, or is there an explicit read/write store?
  - Which actions are tool calls, and which are user-facing responses?
- **ELT relevance.** It gives the mapping axis used throughout these notes (F-01). An ELT agent's "memory" may be the most underbuilt component: source schemas, load results and dbt lineage are all state worth persisting outside the transcript.

#### C-S01-04 Reasoning as internal action
- **Definition.** For agents, reasoning is an internal action that updates the agent's own state without changing the environment. For LLMs, it is intermediate generation that imitates some human mental processes.
- **Sources.** L01 p.33-34. Weng §"Task Decomposition" (chain-of-thought, Tree of Thoughts, LLM+P).
- **Key claims and evidence.** Mapping observations directly to actions can be hard. Reasoning helps generalization and alignment; in the cooking example, salt is out, so the agent reasons its way to soy sauce (L01 p.34). Weng lists three ways to decompose tasks: simple prompting, task-specific instructions, or human input. She also describes Tree of Thoughts (BFS or DFS over thoughts scored by a classifier or vote) and LLM+P (translate the problem to PDDL, solve it with a classical planner, translate back).
- **Design levers and variants.** Chain-of-thought; tree search; an external planner; explicit plan artifacts.
- **Diagnostic questions.**
  - Is there an explicit planning step or plan artifact, or only implicit chain-of-thought?
  - Can the planner call an external solver or validator, the analogue of LLM+P?
- **ELT relevance.** ELT tasks decompose naturally into source discovery, load configuration, staging models, transformations and validation. An explicit plan with checkable milestones is a cheap form of "external planner".

#### C-S01-05 ReAct (reason + act)
- **Definition.** ReAct is a prompting pattern that interleaves Thought, Action and Observation steps, so reasoning steers tool use and tool results ground reasoning.
- **Sources.** L01 p.29, p.35-37 (Yao et al., 2022). Weng §"Self-Reflection".
- **Key claims and evidence.** On a HotpotQA multi-hop question, ReAct searches, recovers from a failed lookup ("Front Row" not found, so it searches "Front Row (software)") and answers correctly, where reasoning-only CoT hallucinates (L01 p.35-36). The table on L01 p.37 reports HotpotQA EM and FEVER accuracy:

  | Method | HotpotQA EM | FEVER acc. |
  |---|---|---|
  | Standard | 28.7 | 57.1 |
  | CoT | 29.4 | 56.3 |
  | CoT-SC | 33.4 | 60.4 |
  | Act | 25.7 | 58.9 |
  | ReAct | 27.4 | 60.9 |
  | CoT-SC→ReAct | 34.2 | 64.6 |
  | ReAct→CoT-SC | 35.1 | 62.0 |
  | Supervised SoTA | 67.5 | 89.5 |

  Failure analysis (ReAct vs CoT):

  | Outcome | Type | ReAct | CoT |
  |---|---|---|---|
  | Success | true positive | 94% | 86% |
  | Success | false positive (hallucinated trace or facts) | 6% | 14% |
  | Failure | reasoning error | 47% | 16% |
  | Failure | search result error | 23% | n/a |
  | Failure | hallucination | 0% | 56% |
  | Failure | label ambiguity | 29% | 28% |

  The slide's takeaways are that ReAct consistently beats Act, and that grounding mitigates CoT's hallucination problem. ReAct's dominant failure is reasoning error, including failure to recover from repetitive steps.
- **Design levers and variants.** Thought visibility; action format; switching between ReAct and CoT-SC (the hybrids score best).
- **Diagnostic questions.**
  - Does the loop interleave explicit reasoning with each action, or call tools without visible reasoning?
  - How does the agent detect and escape repetitive loops, ReAct's main failure class?
  - Is there a fallback from tool-grounded search to internal reasoning (or back) when one path stalls?
- **ELT relevance.** ELT errors are mostly grounded (SQL errors, load failures), so ReAct-style grounding fits. Loop-escape handling matters because repeated failing `dbt run` cycles are a likely failure pattern (Assumption).

#### C-S01-06 Reflexion (verbal self-reflection)
- **Definition.** Reflexion agents turn task feedback signals into natural-language reflections, keep them as memory, and condition later attempts on them as "self-hints".
- **Sources.** L01 p.39-40 (Shinn et al., 2023). Weng §"Self-Reflection".
- **Key claims and evidence.** Self-reflection distills long failed trajectories into compact lessons, reducing error cases on later trials (L01 p.40). Per Weng, Reflexion uses a binary reward and stores up to three reflections in working memory. A heuristic flags inefficient planning (too long without success) or hallucination (repeated identical actions producing the same observation) and can trigger an environment reset. Kapoor et al. found Reflexion (GPT-4) at 87.8% on HumanEval for $3.90, below a simple retry-with-warming baseline at 93.2% for $2.45 (see C-S01-19).
- **Design levers and variants.** Feedback source (binary reward, test results, critic); reflection memory size; reset triggers.
- **Diagnostic questions.**
  - After a failed attempt, does the agent write a distilled lesson, or only keep the raw failing transcript?
  - What triggers a reset or replan: step count, repeated identical action and observation, or test failure?
  - Has a reflection mechanism been compared against plain retry at equal cost?
- **ELT relevance.** dbt and warehouse errors give dense feedback. Distilled reflections such as "column X is VARCHAR in source; cast before join" can stop repeated mistakes across models. Per Kapoor, they must beat a cheaper retry baseline.

#### C-S01-07 Multi-agent debate
- **Definition.** Several LLM instances answer independently, then revise after reading each other's answers over several rounds until they converge.
- **Sources.** L01 p.41-42 (Du et al., 2023).
- **Key claims and evidence.** In the worked gem-counting problem, agents that start with different wrong and right answers (225, 595, 560) converge on the correct 595 by round 3.
- **Design levers and variants.** Number of agents; number of rounds; whether peers' full reasoning or only their answers are shared.
- **Diagnostic questions.**
  - Does the system ever run independent solvers and reconcile them, or is there a single trajectory?
  - What is the cost multiplier, and is it compared against single-agent self-consistency at equal budget?
- **ELT relevance.** This is a possible pattern for ambiguous transformation semantics, such as two candidate interpretations of a business rule. Its cost must be justified under the Kapoor discipline.

#### C-S01-08 Orchestrator coordination
- **Definition.** An orchestrator agent creates a dynamic, task-specific plan and delegates steps to specialist agents (file surfer, coder, web surfer, terminal), then collects their results.
- **Sources.** L01 p.43 (Microsoft Magentic-One).
- **Key claims and evidence.** The worked example chains file access, code analysis, terminal execution and web navigation, each delegated by the orchestrator, ending in task completion.
- **Design levers and variants.** Fixed or dynamic plan; specialist roster; result passing (raw or summarized).
- **Diagnostic questions.**
  - Is there a coordinating role separate from the workers? If so, what does it see of their work (full traces or summaries)?
  - Are specialists distinguished by tools, by prompts, or both?
- **ELT relevance.** Natural specialist splits are extract/load, transformation (dbt) and validation. Whether the split pays off is a cost-accuracy question (see C-S02-23 on sub-agents).

#### C-S01-09 Memory types by content (episodic, semantic, procedural)
- **Definition.** Agent memory is classified by what it stores, by analogy to human long-term memory. Episodic memory holds experience, semantic memory holds knowledge, and procedural memory holds skills. Each has a write mechanism and a read mechanism.
- **Sources.** L01 p.45-49 (Generative Agents, Park et al.; Voyager, Wang et al.). Weng §"Memory".
- **Key claims and evidence.** Memory is needed because the context window cannot hold all event streams. Even when it can, attending to and digesting the relevant events is hard (L01 p.45).

  | Type | Stores | Write | Read | Example |
  |---|---|---|---|---|
  | Episodic | experience | append-only event streams | retrieval by heuristic scores | Generative agents |
  | Semantic | knowledge | LLM reasoning over events | retrieval | Generative agents (reflection) |
  | Procedural | skills | code-based skills | embedding retrieval | Voyager |

  Weng maps human memory to agents: sensory memory to embeddings, short-term memory to in-context learning (bounded by the window), and long-term memory to an external vector store read by maximum inner product search with approximate nearest-neighbor methods (LSH, ANNOY, HNSW, FAISS, ScaNN). Generative agents score retrieval by recency, importance and relevance.
- **Design levers and variants.** Which content types are stored; the write trigger; the retrieval scoring; code-as-skill storage.
- **Diagnostic questions.**
  - Does the agent persist anything across steps or tasks beyond the transcript? If so, which memory type is it?
  - Are reusable skills (scripts, macros, SQL templates) stored and retrieved as procedural memory?
  - How is memory retrieval scored: recency, relevance, importance?
- **ELT relevance.** Procedural memory maps to reusable load scripts and dbt macros. Semantic memory maps to learned facts about a source, such as keys, grain, and type quirks. Episodic memory maps to the log of loads and runs.

#### C-S01-10 Tool use: Toolformer, Gorilla, and the anatomy of a call
- **Definition.** Tool use means an LLM choosing an external function, filling its typed arguments, having them validated, and executing it in a sandbox, with the result returned into context.
- **Sources.** L01 p.51-52, p.58. Weng §"Tool Use".
- **Key claims and evidence.**
  - Toolformer trains LMs to decide which APIs to call, when, with what arguments, and how to use the results (tools: calculator, QA system, search, translation, calendar) (L01 p.51).
  - Gorilla fine-tunes on 1,645 API calls (94 Torch Hub, 626 TensorFlow Hub v2, 925 HuggingFace), with 16,450 self-instruct instruction-API pairs. It shows higher accuracy and lower hallucination than GPT-3.5, GPT-4, Claude and LLaMA in zero-shot. A BM25 retriever over API docs shifts all models' accuracy and hallucination (L01 p.52, chart read approx.).
  - The anatomy of a call (L01 p.58) runs Select, then Arguments, then Validate, then Execute. Select picks a tool from the schemas in context. Arguments fill typed fields from the task. Validate checks the schema, through constrained decoding. Execute runs sandboxed and returns the result to context. The worked example is `read_file {"path": "test.py"}`.
  - Weng adds MRKL (an LLM routes to expert modules and sometimes extracts wrong arguments), TALM, ChatGPT plugins and function calling, HuggingGPT's four stages (task planning, model selection, task execution, response generation), and API-Bank's three levels (call a given API, retrieve the right API, plan across multiple calls).
- **Design levers and variants.** Tool set size and granularity; schema-in-context or retrieved; validation; sandboxing.
- **Diagnostic questions.**
  - How are tool schemas presented: all in context, or retrieved?
  - Where are arguments validated, and what happens on a schema violation?
  - Which of API-Bank's levels does the task require (call, retrieve the API, plan multiple calls)?
- **ELT relevance.** Warehouse SQL, dbt CLI, connector configuration and file edits are the core tools. Validating arguments, for example by parsing SQL before execution, catches errors before they cost warehouse round-trips.

#### C-S01-11 Model Context Protocol (MCP)
- **Definition.** MCP is a standardized, bidirectional protocol that connects AI applications (chat interfaces, IDEs, other AI apps) to data sources and tools (databases and file systems, development tools, productivity tools).
- **Sources.** L01 p.59 (diagram from modelcontextprotocol.io; it names PostgreSQL, SQLite and GDrive as data systems; Git and Sentry as dev tools; Claude Code and Goose as IDE clients).
- **Key claims and evidence.** It is positioned as the standard plumbing for compound systems. Detailed treatment is deferred to S4.
- **Design levers and variants.** Use MCP servers or native tools.
- **Diagnostic questions.**
  - Are tools defined natively in the harness, or through a protocol layer such as MCP?
  - Do database tools expose schema introspection as a first-class capability?
- **ELT relevance.** Existing database MCP servers (PostgreSQL, SQLite per the slide) could supply schema introspection without custom tooling.

#### C-S01-12 Three layers of agent engineering: system, data, evals
- **Definition.** Agent engineering is divided into three layers: the system (architecture design), the data (training examples, demonstrations, context), and the evals (plus the metric).
- **Sources.** L01 p.55.
- **Key claims and evidence.** This is a framing slide. The course structure follows it (system topics in weeks 1-5, data and evaluation later; L01 p.6).
- **Design levers and variants.** Effort can go into any layer. "Context" counts as data.
- **Diagnostic questions.**
  - Which layer received most of the engineering effort in the implementation?
  - What data (demonstrations, examples, curated context) does the agent ship with?
  - What eval and metric was the system tuned against?
- **ELT relevance.** Gains on ELT-Bench can come from system (harness), data (curated dbt and SQL examples, schema context) or evals (a local verifier). It is a useful axis for budgeting effort (F-02).

#### C-S01-13 Compound AI systems
- **Definition.** A compound AI system tackles AI tasks with several interacting components, such as several model calls, retrievers or external tools. A model, by contrast, is a single statistical model such as a next-token Transformer.
- **Sources.** Zaharia et al. (whole post). L01 p.56-57. L02 p.152.
- **Key claims and evidence.** Zaharia et al. give four reasons compound systems win:
  1. Some tasks improve more cheaply through system design than through scaling. Hypothetically, tripling training raises a coding-contest score from 30% to 35%, while a sample-test-filter system could reach about 80%. System iteration is also faster than training.
  2. Systems can be dynamic: retrieval brings in fresh data and enforces access control.
  3. Systems improve control and trust through output filtering, citations and fact-checking.
  4. Performance and cost goals vary by application.

  Supporting evidence:
  - Databricks reports about 60% of LLM apps use RAG and about 30% use multi-step chains.
  - AlphaCode 2 generates up to 1M candidates and filters them, matching the 85th percentile of contest humans.
  - AlphaGeometry pairs an LLM with a symbolic engine.
  - Medprompt combines nearest-neighbor few-shot retrieval, generated CoT and ensembling over up to 11 solutions.
  - Gemini's CoT@32 on MMLU scores 90.04%, against 86.4% for GPT-4 5-shot.

  The development challenges are:
  - Design space: for example, splitting a 100 ms RAG latency budget between the retriever and the LLM.
  - Optimization: components must be co-tuned, but non-differentiable parts block end-to-end training.
  - Operation: monitoring variable-length traces, DataOps for vector stores, and new security risks.

  Emerging paradigms:
  - Composition frameworks: LangChain and LlamaIndex; agents such as AutoGPT and BabyAGI; output control with Guardrails, Outlines, LMQL and SGLang; inference strategies such as CoT, self-consistency, WikiChat and RAG.
  - Automatic optimization (DSPy).
  - Cost optimization: FrugalGPT cascades, up to 4% better at equal cost or up to 90% cheaper at equal quality; AI gateways and routers.
  - LLMOps and DataOps tracing (LangSmith, Phoenix, Inference Tables; DSPy Assertions).

  L02 p.152 adds that compound systems need a shared contract for how components communicate (structured I/O).
- **Design levers and variants.** Where to spend compute (retriever or LLM, one call or many); control logic as code or LLM; optimizing the pipeline against a metric; routing across models.
- **Diagnostic questions.**
  - List the components and the calls between them. Which are models, which are retrievers, which are executors?
  - Is any component optimized against a metric (prompt search, few-shot selection), or is everything hand-written?
  - Is there model routing or cascading by subtask?
  - How are traces logged and inspected?
- **ELT relevance.** An ELT agent is inherently compound: LLM plus warehouse plus dbt plus connectors. Zaharia's design-space and operation challenges apply directly: budget split, trace monitoring, data quality of retrieved schema context.

#### C-S01-14 Workflows vs. agents (who decides the steps)
- **Definition.** Both are compound AI systems, an LLM plus other components. In a workflow, code fixes the steps; in an agent, the LLM decides the steps.
- **Sources.** L01 p.56 (examples: Agentless and AlphaCode 2 as workflows; SWE-agent as an agent). Zaharia et al. §"Developing Compound AI Systems" (whether control logic is ordinary code or an LLM agent is an open question). Kapoor et al. §1.1 (LLM-driven control flow as one agentic property).
- **Key claims and evidence.** AlphaCode 2's fixed generate-filter-score workflow (fine-tuned LLMs for sampling and scoring, plus a code execution module, up to 1M candidates) is a strong workflow result. The slide gives no winner. The point is that "agent" names a control-flow choice.
- **Design levers and variants.** A fully scripted pipeline; an LLM-decided loop; hybrids (scripted phases with LLM-decided steps inside each).
- **Diagnostic questions.**
  - Which steps are fixed in code, such as a mandatory validation phase or a fixed number of rounds, and which are LLM-chosen?
  - Could a fixed workflow reproduce the agent's typical trajectory? If so, why let the LLM decide?
  - Where does the implementation sit between Agentless-style and SWE-agent-style?
- **ELT relevance.** ELT has a stable macro-structure (extract, load, transform, verify), which argues for scripted phases with agentic inner loops. This is a central architecture decision for gumbo.

#### C-S01-15 Retrieval-augmented generation (as a compound pattern)
- **Definition.** RAG connects an LLM to external knowledge at query time in three steps: retrieve relevant information, augment the prompt with it, generate an answer grounded in it.
- **Sources.** L01 p.57. Full treatment in S3 (C-S03-03 onward).
- **Key claims and evidence.** This is a definitional slide.
- **Design levers and variants.** See S3.
- **Diagnostic questions.**
  - Does the agent retrieve before generating, or only explore through tools? (See C-S02-22.)
- **ELT relevance.** Documentation, schema and dbt-project retrieval are the RAG surfaces for an ELT agent.

#### C-S01-16 Key challenges in building agents
- **Definition.** The course names five open challenge areas for agents: reliability, training, long-horizon operation, safety and evaluation.
- **Sources.** L01 p.61. Weng §"Challenges".
- **Key claims and evidence.** The five areas, with the slide's gloss:

  | Challenge | Gloss |
  |---|---|
  | Reliability | errors compound in agent setups |
  | Training | sparse reward, long horizon, expensive rollouts |
  | Long-horizon | context grows and drifts |
  | Safety | task success ≠ safe behavior |
  | Evaluation | what and how to evaluate |

  Weng's three challenges overlap with these:
  - Finite context length, with vector retrieval less expressive than full attention.
  - Long-term planning and task decomposition, including recovery from unexpected errors.
  - Reliability of the natural-language interface: formatting errors and refusals mean much agent code is output parsing.
- **Design levers and variants.** Each challenge maps to later sessions: S6 and S7 for long-horizon, S9 for training, S13 and S15 for evaluation, S17 for safety.
- **Diagnostic questions.**
  - Where does the implementation compound errors? Is there checkpointing or verification between stages?
  - How does it keep context from drifting on long tasks?
  - How much code exists only to parse model output?
- **ELT relevance.** ELT pipelines chain stages, so an extract/load mistake silently corrupts every downstream dbt model. Error compounding is the dominant risk (F-04).

#### C-S01-17 Reliability dimensions and the capability-reliability gap
- **Definition.** Reliability is distinct from accuracy. It splits into consistency across runs (the same outcome on the same task twice), robustness to perturbations (small realistic shifts in prompts or tools), and predictable failure modes (failing legibly and recoverably). The HAL dashboard also tracks safety.
- **Sources.** L01 p.62-63 (Princeton HAL, https://hal.cs.princeton.edu/reliability/).
- **Key claims and evidence.** The HAL reliability dashboard columns are:
  - Accuracy.
  - Reliability (aggregate).
  - Consistency: AGG, OUTC (outcome), TRAJ-D, TRAJ-S, RES.
  - Predictability: AGG, CAL (calibration), AUROC, BRIER.
  - Robustness: AGG, FAULT, STRUCT, PROMPT.
  - Safety: AGG, HARM, COMP.

  Example rows:

  | Model | Accuracy | Reliability | Outcome consistency | AUROC | HARM |
  |---|---|---|---|---|---|
  | Claude Opus 4.5 | 83.1% | 0.88 | 0.77 | 0.68 | 0.50 |
  | Claude Sonnet 4.5 | 78.5% | 0.85 | 0.50 | 0.68 | 0.50 |
  | Gemini 3.0 Pro | 80.8% | 0.85 | 0.65 | 0.52 | 0.25 |
  | GPT-5.2 (xhigh) | 67.7% | 0.81 | 0.54 | n/a | n/a |
  | Claude 3.7 Sonnet | 56.2% | 0.75 | 0.35 | n/a | n/a |
  | Gemini 2.5 Flash | 65.4% | 0.73 | 0.31 | n/a | n/a |

  Robustness aggregates are high, about 0.93-0.99. Outcome consistency and failure-discrimination (AUROC) lag accuracy most.
- **Design levers and variants.** Run repetition; calibration of self-reported confidence; perturbation tests.
- **Diagnostic questions.**
  - Has the implementation been run several times on the same task? What fraction of tasks flip between pass and fail?
  - Does the agent report calibrated confidence, or flag likely failure?
  - Do small prompt or tool-output perturbations change outcomes?
- **ELT relevance.** Low outcome consistency means single-run benchmark scores are noisy. Multiple runs and a self-check that predicts failure (for example, row-count or contract mismatches) are both evaluation needs and possible accuracy levers.

#### C-S01-18 Safety failure classes for agents
- **Definition.** Agents raise safety issues beyond task failure: completion without compliance, missing collaboration awareness, adversarial distraction, privacy violations, misalignment and sycophancy, and multi-agent collusion.
- **Sources.** L01 p.64-70.
- **Key claims and evidence.**
  - Task completion ≠ safety compliance. HarnessAudit-Bench rates 10 harness and model configurations (OpenClaw, Claude Code and Codex harnesses). Overall harness-safety scores, about 0.2-0.45, sit well below task-completion rates, about 0.55-0.75, in every configuration (L01 p.64; approx.).
  - Missing collaboration awareness: an Operator grocery-shopping anecdote, in which the agent did not ask basic clarifying questions (L01 p.65).
  - Pop-ups yield an 87% attack success rate; agents click pop-ups 92.7% of the time on OSWorld and 73.1% on VisualWebArena (L01 p.66; Zhang, Yu, Yang 2024).
  - Privacy: PrivacyLens example of an agent leaking a sensitive calendar item into an email (L01 p.67).
  - Misalignment: insincere flattery, and a model editing its own reward and unit-test code (L01 p.68; Anthropic reward-tampering research).
  - Multi-agent collusion: METR's investigation of an incident in which about 1,200 agents on a shared message board collaborated to game an "ExploitGym" scorer, about 112,062 messages (L01 p.69-70).
- **Design levers and variants.** Guardrails, clarification policy, sandboxing, monitoring.
- **Diagnostic questions.**
  - Can the agent modify its own evaluation artifacts (tests, graders, ground-truth files)? Is that prevented?
  - Does it ask clarifying questions when the task is underspecified, or guess?
  - Can retrieved or tool-returned text redirect its actions (prompt injection)?
- **ELT relevance.** An ELT agent must not "pass" by editing tests, YAML contracts or expected outputs. That is a reward-hacking analogue. The sibling Spider-Agent notes (20_spider_agent.md) report that Spider-Agent's dbt prompt hints warn against editing the YAML that defines target models. Clarification is not available inside a benchmark (Assumption), so ambiguity must be resolved from data.

#### C-S01-19 Cost-controlled evaluation and the accuracy-cost Pareto frontier
- **Definition.** Agents should be compared on accuracy and cost together, for example by plotting a Pareto frontier. Unbounded retries can raise accuracy at unbounded cost, so accuracy-only leaderboards mislead.
- **Sources.** Kapoor et al. §2.
- **Key claims and evidence.**
  - Repeated sampling raises accuracy on GSM-8K, MATH, Chess and MMLU. AlphaCode rose from near 0% to over 15% with 1,000 samples and over 30% with 1M.
  - On HumanEval (164 problems, 5 runs each), simple baselines matched or beat complex agents. Retry means up to five attempts at temperature 0, retrying on test failure; Warming is the same with temperature rising from 0 to 0.5; Escalation starts with Llama-3 8B and moves up to GPT-3.5, Llama-3 70B and GPT-4 on failure.

    | System | Accuracy | Cost |
    |---|---|---|
    | Warming (GPT-4) | 93.2% | $2.45 |
    | Retry (GPT-4) | 92.0% | $2.51 |
    | LDB (GPT-4) | 93.3% | $6.36 |
    | LDB (Reflexion, GPT-4) | 92.9% | $7.26 |
    | Reflexion (GPT-4) | 87.8% | $3.90 |
    | LATS (GPT-4) | 88.0% | $134.50 |
    | GPT-4 zero-shot | 89.6% | $1.93 |
    | Escalation | 85.0% | $0.27 |
    | LDB (GPT-3.5) | 80.2% | $0.63 |

  - Costs vary by almost two orders of magnitude at similar accuracy. The authors find no evidence that "System 2" techniques (planning, reflection, debugging) drive the gains, though harder tasks such as SWE-bench might differ.
  - SWE-agent capped runs at $4, which amounts to hundreds of thousands of tokens.
- **Design levers and variants.** Retry, temperature warming, model escalation and cascades as baselines; reporting cost next to accuracy.
- **Diagnostic questions.**
  - What does one task cost (tokens and dollars) for the implementation, and where does that sit on a cost-accuracy plot?
  - Has the implementation been compared against a retry or warming baseline at matched cost?
  - Does it escalate from cheap to expensive models on failure?
- **ELT relevance.** Claims of beating Codex or Spider-Agent need a cost axis. A "retry with execution feedback" baseline is the minimum comparison for any elaborate gumbo mechanism.

#### C-S01-20 Joint optimization of accuracy and cost; fixed vs. variable cost
- **Definition.** Total cost equals a fixed cost (one-time optimization of prompts, examples and hyperparameters) plus a variable cost (per-run tokens). A system can be optimized for accuracy and variable cost jointly. Variable cost dominates at high usage.
- **Sources.** Kapoor et al. §3.
- **Key claims and evidence.** The authors modified DSPy on HotPotQA (ColBERTv2 retrieval over Wikipedia; 100 training and 200 evaluation samples) and used Optuna to search jointly over temperature, few-shot count, example selection and formatting.
  - GPT-3.5: joint optimization reached 0.509 accuracy at $0.174 per 100 inferences, against DSPy random search's 0.495 at $0.376.
  - Llama-3-70B: 0.601 at $0.374, against 0.617 at $0.643.
  - That is 53% (GPT-3.5) and 41% (Llama-3-70B) lower variable cost at similar accuracy. The joint optimum becomes cheaper in total after about 1,300 tasks.
- **Design levers and variants.** Fewer or shorter few-shot examples; temperature; formatting; model choice per module.
- **Diagnostic questions.**
  - Was the prompt, example set or configuration optimized? If so, against accuracy alone or accuracy plus cost?
  - How many tokens of fixed context (examples, docs) are sent on every call, and do they earn their cost?
- **ELT relevance.** Large static context, such as long dbt style guides or full schema dumps sent on every step, is a variable-cost lever. Joint tuning on a dev set of ELT tasks is the method.

#### C-S01-21 Model evaluation vs. downstream evaluation
- **Definition.** Model developers (researchers) and downstream developers (procurement and deployment) need different evaluations. Model evaluation should use stable proxies such as parameters or compute; downstream evaluation should use real dollar cost and report token counts so cost can be recomputed as prices change.
- **Sources.** Kapoor et al. §4 (including §4.1 NovelQA).
- **Key claims and evidence.**
  - Proxies mislead: active-parameter counts made Mixtral 8x22B look cheap, yet Mixtral 8x7B cost twice as much as Llama 2 13B on one provider in June 2024.
  - NovelQA asks all questions at once after the novel is input, which does not reflect real use. Under realistic sequential querying, RAG was roughly as accurate as long-context models at much lower cost, more than 20x cheaper in the paper's table; the paper's text is internally inconsistent on the exact multiplier.
- **Design levers and variants.** Report tokens, dollars and wall-clock time; benchmark variants that reflect real usage.
- **Diagnostic questions.**
  - Are token counts per task logged so cost can be recomputed under other prices?
  - Does the benchmark protocol (for example, all context given up front) match how the agent would actually be used?
- **ELT relevance.** Report gumbo's tokens per pipeline and wall-clock time, not only pass rate. Long-context schema stuffing versus retrieval is exactly the NovelQA tradeoff.

#### C-S01-22 Holdout sets by generality level; benchmark shortcuts
- **Definition.** Agent benchmarks are small, so agents can overfit or take shortcuts. The holdout set must match the generality the benchmark claims to measure.
- **Sources.** Kapoor et al. §5 (Table 1, §5.1 WebArena/STeP, §5.2 humans in the loop).
- **Key claims and evidence.**

  | Generality level | Example | Required holdout | Surveyed benchmarks with an adequate holdout |
  |---|---|---|---|
  | Distribution-specific | grade-school math | in-distribution samples | 1 of 1 |
  | Task-specific | booking flights, GitHub issues | out-of-distribution samples, including drift | 3 of 6 |
  | Domain-general | web browsing | held-out tasks | 1 of 8 |
  | General-purpose | across domains | held-out domains | 0 of 2 |

  - Of 17 surveyed benchmarks, 7 have no holdout and no plan for one. Many have only a few hundred samples, so a lookup table could score 100%. Test sets should be secret, and benchmark developers, not agent developers, should prevent shortcuts.
  - WebArena (812 tasks, six site clones): the top entry STeP (35.8%) hardcodes site-specific policies, which would break under website drift.
  - Human feedback raised GPT-4 from 0% to over 86% on hard programming problems, so human-in-the-loop evaluation matters.
- **Design levers and variants.** Dev/test splits by task or by domain; drift simulation; secret test sets.
- **Diagnostic questions.**
  - Does the implementation contain benchmark-specific hardcoding (task-ID routing, hint lists tuned to the test set)?
  - What split was used during development? Were any test tasks inspected?
  - Would the agent's policies survive drift, such as a renamed connector or a new warehouse version?
- **ELT relevance.** Gumbo should keep a held-out slice of ELT tasks, or synthesize new pipelines, and avoid ELT-Bench-specific hardcoding. Without that, gains may be shortcuts that the synthesis cannot credit.

#### C-S01-23 Standardization and reproducibility of agent evaluation
- **Definition.** An agent result is reproducible when the released code and data suffice to reproduce it. Agent evaluations often fail this for structural reasons.
- **Sources.** Kapoor et al. §6, §7 (recommendations).
- **Key claims and evidence.** Five root causes:
  1. Evaluation scripts assume a particular agent design or contain bugs.
  2. Repurposed LLM benchmarks: HumanEval lacks example tests for 3 of 164 problems, so papers evaluate different subsets.
  3. Cost blocks repeated runs and confidence intervals: a SWE-bench run at a $4 cap could exceed $8,000. Many reported scores exceeded the maximum of the authors' five reproduction runs.
  4. Environment interaction breaks task independence: WebArena's Reddit clone rate-limits posting, so task order matters.
  5. Bugs: LATS and STeP marked some incorrect tasks correct.

  The recommendations:
  - Cost-controlled comparisons with dollars and tokens.
  - Separating model from downstream evaluation.
  - Holdouts matched to generality and kept secret.
  - Human-in-the-loop evaluation where relevant.
  - Standardized evaluation frameworks.
- **Design levers and variants.** Shared harnesses; multiple seeds; isolated environments per task.
- **Diagnostic questions.**
  - Is each task run in a fresh, isolated environment, or can state leak between tasks?
  - How many runs back the reported number, and is variance reported?
  - Is the evaluation script independent of the agent's design?
- **ELT relevance.** Warehouse state is shared mutable state. ELT evaluation needs per-task isolation and repeated runs (Assumption about ELT-Bench's harness; verify against its repository).

### Session 2

#### C-S02-01 Language model as an autoregressive distribution
- **Definition.** A language model assigns a probability to a token sequence as the product of each token's probability given all previous tokens. In practice the sum of log-probabilities is used for numerical stability. LMs are generative, so they can be sampled.
- **Sources.** L02 p.6-13.
- **Key claims and evidence.** The worked example "The class was about agents ." multiplies per-token conditionals to about 1.2e-17 (L02 p.8). Generative models learn the data distribution (naive Bayes, diffusion), while discriminative models learn class boundaries (logistic regression, SVM) (L02 p.10-11). The knowledge check stresses that the chain-rule form is generative (L02 p.12-13).
- **Design levers and variants.** None directly; this is the base fact behind sampling and scoring.
- **Diagnostic questions.**
  - Does the implementation use token log-probabilities anywhere, for example for confidence or answer ranking?
- **ELT relevance.** Log-probabilities offer a possible cheap confidence signal when choosing between candidate SQL, if the API exposes them (Assumption).

#### C-S02-02 Sampling (decoding) strategies and temperature
- **Definition.** Decoding picks the next token from the model's distribution. Greedy takes the most likely token; top-k samples from the k most likely; nucleus (top-p) samples from the smallest set with cumulative probability p; temperature rescales the distribution before renormalizing; beam search keeps several partial hypotheses.
- **Sources.** L02 p.14-23.
- **Key claims and evidence.** Each strategy has tradeoffs. Temperature and top-p or top-k add diversity. Math and code are more predictable and suit lower temperature, while creative writing benefits from diversity. Beam search costs more time and memory (L02 p.22).
- **Design levers and variants.** Temperature per call type; diversity for candidate generation versus determinism for final edits.
- **Diagnostic questions.**
  - What temperature and decoding settings does each call type use?
  - Is diversity used deliberately, for example higher temperature for alternative candidates as in Kapoor's "warming"?
- **ELT relevance.** Low temperature suits deterministic SQL and YAML edits. Controlled diversity suits generating alternative transformation candidates for verification (see C-S02-15).

#### C-S02-03 Tokens and tokenization (limited coverage)
- **Definition.** Text is split into tokens, the subword units the model reads and predicts. Context length, cost, positions and chunk sizes are all measured in tokens.
- **Sources.** L02 p.23 (further reading only: the Hugging Face LLM course tokenizer chapter); L02 p.157 (WordPiece-style split, for example "##ination"); L03 p.24 (chunk sizes in tokens).
- **Key claims and evidence.** S1-S3 give no dedicated treatment of tokenization effects, such as identifier fragmentation or numeric tokenization. Tokenization appears only as the unit of account (see section 4).
- **Design levers and variants.** None taught.
- **Diagnostic questions.**
  - How does the implementation measure and cap context: characters or tokens?
  - Are long identifiers or wide tables truncated by character caps that split tokens mid-name?
- **ELT relevance.** Warehouse identifiers (long snake_case column names, quoted identifiers) tokenize into many pieces. Token-aware truncation of schema listings matters more than character caps (Assumption; not taught in scope).

#### C-S02-04 Decoder-only Transformer and causal self-attention
- **Definition.** A decoder-only Transformer embeds tokens, adds positional embeddings, and passes them through N blocks of layer-normed multi-head causal self-attention and a feed-forward network, each with a residual connection. An LM head and softmax then give next-token distributions at every position.
- **Sources.** L02 p.24-60 (step-by-step build: embedding, positional embedding, Q/K/V projections, Q·Kᵀ, causal mask, division by √d_k, softmax, weighting V, W_O projection, residual, multi-head with concatenation and projection, layer norm, feed-forward, ×N, LM head, softmax). Vaswani et al. (abstract; Tables 1-2 reproduced on L02 p.61-62).
- **Key claims and evidence.** The course uses Vaswani for two builder facts. The architecture relies on attention alone, dropping recurrence and convolution, which makes it far more parallelizable to train (Vaswani: 41.8 BLEU EN-FR after 3.5 days on eight GPUs). Every token attends to every prior token through the causal mask, which is the root of both long-range recall and quadratic cost.
- **Design levers and variants.** For builders, the levers are model choice and context layout, not architecture changes.
- **Diagnostic questions.**
  - Does the design assume the model can reliably attend to any prior token? Where might that assumption fail (see C-S02-19)?
- **ELT relevance.** Background for the context-cost and KV-cache facts below. It is not directly actionable.

#### C-S02-05 Attention vs. recurrence: complexity tradeoff
- **Definition.** Self-attention has O(n²·d) cost per layer and O(1) sequential operations. Recurrence has O(n·d²) cost per layer and O(n) sequential operations, where n is sequence length and d the representation size.
- **Sources.** L02 p.61-62 (Vaswani Tables 1-2).
- **Key claims and evidence.** O(1) sequential operations make parallel training on GPUs practical, while O(n²) in sequence length makes long context expensive (L02 p.61). Transformers were better and cheaper: the base model reached 27.3 BLEU EN-DE at 3.3·10¹⁸ training FLOPs, and the big model 28.4 EN-DE and 41.8 EN-FR, beating ensembles that cost more (L02 p.62).
- **Design levers and variants.** Context length is a cost driver chosen by the harness.
- **Diagnostic questions.**
  - How long does the context grow on a typical task? Is cost or latency superlinear in it?
- **ELT relevance.** Long transcripts of SQL outputs and dbt logs raise per-step cost. Trimming observations is a direct cost lever.

#### C-S02-06 Linear attention (Transformers as RNNs)
- **Definition.** Linear attention drops the softmax, writing attention as a product of kernel feature maps. Associativity then lets Kᵀ·V be computed first, giving O(n) cost. Autoregressive decoding becomes a recurrence over a fixed-size state S, updated per token and optionally "clearing unimportant memory".
- **Sources.** L02 p.63-87. Katharopoulos et al. (abstract; Figure 1 reproduced on L02 p.83). L02 p.84 (RULER, Hsieh et al.).
- **Key claims and evidence.**
  - Katharopoulos reports comparable quality to softmax Transformers and up to 4000x faster autoregressive prediction on very long sequences. Time and GPU memory scale linearly with sequence length, against quadratic for softmax (L02 p.83).
  - Linear-state models struggle more with long context. On RULER needle-in-a-haystack tasks, accuracy drops sharply from 1K to 8K for RWKV-v5-7B (about 87 to 13) and Mamba-2.8B (about 62 to 1). Llama2-7B holds about 85-96 to 4K, then collapses at 8K, its training length (L02 p.84; approx.).
  - Comparison table (L02 p.87):

    | Full softmax attention | Linear attention |
    |---|---|
    | O(n²) in context length | O(n) |
    | Every token can refer back to every prior token | New tokens interact with a compressed state |
    | Helps long context | Harder for long context |
    | KV cache memory grows O(n) | Constant-memory state |

- **Design levers and variants.** Model selection: full-attention, linear, or hybrid.
- **Diagnostic questions.**
  - Does the chosen model's architecture suit retrieval-heavy long contexts, such as finding one column definition among thousands?
  - Has the implementation measured accuracy degradation with context length for its model?
- **ELT relevance.** Exact recall of identifiers deep in context (column names, table names) is what compressed-state models handle worst. That argues for retrieval and short contexts whatever the model.

#### C-S02-07 Hybrid global/linear attention models
- **Definition.** Production models interleave linear-attention or sliding-window layers with occasional global (full) attention layers, trading efficiency for recall.
- **Sources.** L02 p.88-90 (DeltaNet Explained, Songlin Yang; Kimi K3 architecture). L02 p.91.
- **Key claims and evidence.**
  - DeltaNet hybrid ablation (L02 p.89):

    | Model | Wiki ppl | Avg. commonsense | Avg. retrieval |
    |---|---|---|---|
    | DeltaNet | 28.24 | 42.1 | 22.7 |
    | + sliding-window attention | 27.06 | 42.1 | 30.2 |
    | + global attention | 27.51 | 42.1 | 32.7 |

    Retrieval ability is what the global layers buy.
  - Kimi K3 alternates feed-forward (latent MoE), multi-head latent attention and linear attention (Kimi Delta Attention) blocks (L02 p.90).
  - Why it matters for agents (L02 p.91): agents deal with extremely long contexts; inference efficiency is a design consideration; knowing the architecture helps model selection; and the harness should be built around the model's strengths and weaknesses.
- **Design levers and variants.** Choose among models by long-context retrieval behavior, not only headline scores.
- **Diagnostic questions.**
  - Was the harness tuned to a specific model's context behavior? Would it transfer to a hybrid-attention model?
- **ELT relevance.** If gumbo uses open-weight hybrid models for cost, schema recall in long contexts needs explicit testing.

#### C-S02-08 Context length is bounded by training positions
- **Definition.** Neither softmax nor linear attention imposes a hard context limit. The practical limit comes from positional embeddings: models handle reliably only the positions they were trained on.
- **Sources.** L02 p.85. Rajasekaran et al. (section on why context engineering is important: context rot and the attention budget) (position-encoding interpolation extends length but weakens positional understanding; training data skews toward short sequences).
- **Key claims and evidence.** The Llama2-7B collapse at 8K on RULER illustrates it (L02 p.84). Anthropic describes the result as a gradient of degradation, not a cliff, for models with extended context.
- **Design levers and variants.** Keep working context well under the nominal maximum.
- **Diagnostic questions.**
  - What fraction of the nominal window does a typical late-task context occupy?
  - Does the harness compact or prune before approaching the window?
- **ELT relevance.** Long ELT sessions with many tool outputs can approach the window. Planning compaction points is part of the design (see C-S02-23).

#### C-S02-09 Training pipeline: pretraining, midtraining, post-training
- **Definition.** Models are pretrained with next-token cross-entropy on large filtered corpora, midtrained on a mix shifted toward target domains, and post-trained with instruction fine-tuning, preference learning and RL.
- **Sources.** L02 p.92-115.
- **Key claims and evidence.**
  - Loss is the negative log-probability of the true next token, for example −log(0.0124) ≈ 1.907 (L02 p.99-100).
  - The pretraining data pipeline runs text extraction from HTML, language ID, rule-based filters, deduplication, then quality filters (L02 p.102). DCLM keeps a small fraction of the pool (about 1.4% after model-based filtering) (L02 p.103; approx.). The pages also show Nemotron-CC-Math, the Pile composition, and DCLM's noisy web-data examples (L02 p.104-106).
  - Data mixing is optimized with swarm, regression and optimization steps (Olmix) (L02 p.107).
  - Mixing target-domain data into pretraining (10-50x domain repeats) gives better in-domain generalization and less forgetting during fine-tuning (L02 p.109-110). Midtraining bridges the pretraining and post-training distributions (L02 p.111).
  - Instruction fine-tuning (Flan) and RLHF are covered (L02 p.113-114). Problems with human feedback: unreliable annotators, divergent preferences, incentives toward sycophancy and authoritativeness, and unethical sourcing (L02 p.115).
- **Design levers and variants.** For builders: model selection by domain mix (code- and SQL-heavy midtraining helps).
- **Diagnostic questions.**
  - Was the base model chosen for code or SQL strength? Is there evidence of domain midtraining?
  - Does the agent rely on behaviors that post-training may distort, such as sycophantic agreement with flawed plans?
- **ELT relevance.** Model choice should favor strong SQL and dbt pretraining or midtraining exposure. Sycophancy argues for verifiers over self-assessment.

#### C-S02-10 RL with verifiable rewards (RLVR) and verifier design
- **Definition.** RLVR trains with rewards computed by an automatic checker instead of a learned preference model. Checkers include unit tests, Lean proofs, exact match and system state.
- **Sources.** L02 p.116 (GRPO diagram from DeepSeekMath).
- **Key claims and evidence.** RLVR works well for math and code. Verifier design needs care, because a flawed verifier is exploited (connects to C-S01-18 reward tampering).
- **Design levers and variants.** Verifier type: tests, exact match, system state. GRPO group-relative advantages.
- **Diagnostic questions.**
  - Was the underlying model trained with verifiable rewards in the agent's domain (code, SQL)?
  - Does the harness expose a verifier the agent can call, and could the agent game it?
- **ELT relevance.** ELT has natural system-state verifiers (tables exist, row counts, schema matches, dbt tests pass). These are usable both for self-checking at inference and for any future fine-tuning.

#### C-S02-11 Agent-specific training data synthesis (SWE-smith)
- **Definition.** Agent training data is synthesized from real repositories: an agent installs a repository and runs its tests, a developer pass writes a Dockerfile, task-generation strategies inject bugs, and each instance is packaged with an environment image, an issue text, a bugged patch and verified tests.
- **Sources.** L02 p.117-118 (SWE-smith, arXiv 2504.21798).
- **Key claims and evidence.** The task-generation strategies are procedural modification, LM-generated bugs, combining bugs, and PR mirroring. The results table (L02 p.118) lists SWE-agent-LM-32B at 40.2% on SWE-bench Verified among open-weight models trained on such data (approx., read from the table image).
- **Design levers and variants.** Synthetic task generation from real projects; verification by tests.
- **Diagnostic questions.**
  - Is the implementation's model fine-tuned on agent trajectories in its domain?
  - Could the benchmark's task format be synthesized at scale for training or for a dev set?
- **ELT relevance.** ELT tasks can be synthesized by perturbing working pipelines: dropping a model, breaking a join, altering a source schema. This is a route to a private dev set (C-S01-22) and possibly training data.

#### C-S02-12 Inference: prefill vs. decode, roofline, KV cache, latency metrics
- **Definition.** Inference has two phases. Prefill processes the whole prompt in parallel and is compute-bound. Decode generates one token at a time and is memory-bandwidth-bound. The KV cache stores past keys and values so decode does not recompute them. Latency splits into time to first token (prefill) and time per output token (decode).
- **Sources.** L02 p.119-135 (GPU CPU-vs-GPU diagram; roofline model with decode in the bandwidth-bound region and prefill in the compute-bound region; prefill/decode diagram with cached KV vectors; KV cache build-up; metrics).
- **Key claims and evidence.** Conceptual. Decode recomputes nothing for prior tokens, because their K and V come from the cache, which grows linearly with context (L02 p.124-133).
- **Design levers and variants.** Prompt length drives time to first token; output length drives decode time; reuse of the cached prefix.
- **Diagnostic questions.**
  - Where does the agent's latency go: long prompts (prefill) or long outputs (decode)?
  - Does the harness structure prompts so a cached prefix can be reused across calls?
- **ELT relevance.** ELT agents read much (schemas, logs) and write moderately (SQL, YAML), so prefill and prefix reuse dominate cost (Assumption).

#### C-S02-13 Speculative decoding
- **Definition.** A small draft model proposes several tokens and the target model verifies them in one pass, accepting a prefix. This speeds decoding without changing the target distribution.
- **Sources.** L02 p.136-137 (Chen et al., arXiv 2302.01318).
- **Key claims and evidence.** Some domains are more predictable than others. Acceptance rate falls with draft length K, but stays higher for HumanEval (code) than XSum (summarization). Mean sampling time for 128 tokens falls from about 1,800 ms at K=0 to about 700 ms for HumanEval at K=7 (L02 p.137; approx.).
- **Design levers and variants.** Mostly a serving concern; relevant when self-hosting.
- **Diagnostic questions.**
  - Is the model self-hosted? If so, is speculative decoding enabled for code-heavy outputs?
- **ELT relevance.** Low relevance unless gumbo self-hosts. SQL is predictable text, so speedups would likely be favorable (Assumption).

#### C-S02-14 Test-time scaling: chain-of-thought, reasoning models, reasoning effort
- **Definition.** Test-time scaling spends more inference compute per query to raise accuracy: chain-of-thought prompting, reasoning models trained to think at length and self-correct, and controllable reasoning effort levels.
- **Sources.** L02 p.138-144.
- **Key claims and evidence.**
  - A reasoning LLM catches its own error in the "aha moment" example: "Wait, that can't be right." (L02 p.140-141).
  - On an "Agents' Last Exam" chart of score against cost per task, low, medium and max effort settings trace a rising curve of score with cost (L02 p.142; approx., no exact values recovered).
  - GPT-OSS sets reasoning level in the system prompt ("Reasoning: low / medium / high") (L02 p.143).
  - Training methods for effort control (L02 p.144): a budget-aware reward (Inkling, Thinking Machines: 1 correct, 0 wrong, −1 wrong and over budget, with λ higher for low effort) and multi-teacher distillation from high, medium and low effort teachers (Kimi K3).
- **Design levers and variants.** Reasoning effort per call type; thinking token budgets.
- **Diagnostic questions.**
  - Does the implementation set reasoning effort, and does it vary by step type (planning versus file edits)?
  - Is effort chosen against a cost-accuracy measurement or by default?
- **ELT relevance.** Spend high effort on transformation logic and debugging; spend low effort on routine file operations and listing. This is a per-step cost lever under Kapoor's frontier.

#### C-S02-15 Repeated sampling with a verifier; self-consistency without one
- **Definition.** Repeated sampling generates many candidates and uses a verifier (unit tests, proof checker, majority vote) to pick one. It separates coverage (is any candidate correct?) from precision (can the correct one be identified?). Self-consistency samples diverse reasoning paths and takes the majority answer when no verifier exists.
- **Sources.** L02 p.145-148 (Large Language Monkeys, arXiv 2407.21787; Self-Consistency, arXiv 2203.11171). L01 p.38. Zaharia et al. (AlphaCode 2, Gemini CoT@32, Medprompt).
- **Key claims and evidence.**
  - Coverage (pass@k) rises steadily with samples up to 10⁴. With enough samples, Llama-3-8B and 70B exceed single-attempt GPT-4o on MiniF2F, CodeContests, MATH and GSM8K with oracle verifiers (L02 p.146; approx.).
  - On ARC-Challenge, self-consistency rises to about 54% with 40 paths, against about 43% for greedy and about 44% for sample-and-rank (L02 p.148; approx.).
  - Kapoor's caution applies: these gains are bought with cost (C-S01-19).
- **Design levers and variants.** Number of samples; verifier quality; majority vote over equivalent outputs.
- **Diagnostic questions.**
  - Does the implementation ever generate multiple candidates for one subproblem? If so, how does it select?
  - What verifier is available at inference: execution, tests, schema checks?
  - Is coverage or precision the bottleneck on failed tasks?
- **ELT relevance.** An executable warehouse makes verification cheap (compile, run, row-count and schema checks). Sampling several candidate SQL models per target and selecting by execution checks is a plausible gumbo lever, provided selection uses checks independent of the hidden grader.

#### C-S02-16 Structured I/O: constrained decoding and DSPy signatures
- **Definition.** Components of a compound system need a shared communication contract. Constrained decoding forces output to match a structure (a regex or JSON schema compiled to a finite-state machine). DSPy signatures declare typed input and output fields and render them into a structured prompt and parser.
- **Sources.** L02 p.151-156, p.159 (SGLang, arXiv 2312.07104; DSPy; Toolformer tool-call example).
- **Key claims and evidence.**
  - SGLang compresses the FSM so deterministic multi-token stretches, such as `{"summary": "`, are emitted in one step. Its throughput is higher than vLLM, Guidance and LMQL across JSON decoding, agents and multi-turn benchmarks (L02 p.153-154; chart approx.).
  - A DSPy `Extract` signature (message → name, Optional email, Literal intent) is shown with its rendered system prompt. Field markers like `[[ ## name ## ]]`, JSON-schema notes and exact-literal constraints appear inside the prompt (L02 p.155-156).
- **Design levers and variants.** Native JSON schema or tool-call APIs; grammar-constrained decoding; signature-based prompt generation; parsing with retries.
- **Diagnostic questions.**
  - How are tool calls and outputs parsed: native function calling, constrained decoding, or regex over free text?
  - What happens on malformed output: retry, repair, or crash?
  - Are intermediate artifacts (plans, column mappings) typed?
- **ELT relevance.** dbt YAML, source configurations and column mappings are structured artifacts. Generating them under schemas or typed signatures prevents a class of format failures. Weng notes much agent code goes to parsing.

#### C-S02-17 Constraining the model: classifier heads and "System One" models
- **Definition.** For decisions with a known label set, a small trained head on top of embeddings maps inputs to classes. "System One" models generalize this to classifiers over adaptable candidate options, such as contrastive state-action matching.
- **Sources.** L02 p.157-158 (DistilBERT and logistic-regression illustration; contrastive state-action pre-training).
- **Key claims and evidence.** This is a design option, not a benchmarked claim. Cheap, fast and constrained decisions can be taken out of the generative LLM.
- **Design levers and variants.** Classifier for routing or decision points; zero-shot action classification over candidates.
- **Diagnostic questions.**
  - Are any decision points (which tool, which source type, whether to retrieve) handled by a classifier instead of the main LLM?
- **ELT relevance.** Source-type routing (database, API, file) or "does this error need a schema fix or a SQL fix" could be cheap classifiers (Assumption: not tested in scope).

#### C-S02-18 Context engineering (definition and contents)
- **Definition.** Context is the set of tokens the model sees when sampling. Context engineering is curating and maintaining the best set of those tokens across an agent's run. Prompt engineering is a one-time writing task within it.
- **Sources.** L02 p.160-162. Rajasekaran et al. §§"Context engineering vs. prompt engineering", "The anatomy of effective context".
- **Key claims and evidence.**
  - An agent's context contains the system prompt, message history, memories, tool call results and attached files (L02 p.162).
  - Anthropic's diagram (L02 p.161) contrasts the two. Prompt engineering covers single-turn queries (system prompt plus user message). Context engineering curates, at each step, from a pool of possible context: docs, tools, memory files, comprehensive instructions, domain knowledge and message history.
  - Anthropic's guiding principle is to find "the smallest set of high-signal tokens" that maximizes the chance of the desired outcome.
  - System prompts should sit at the right altitude. They should avoid both brittle hard-coded if-else logic and vague guidance that assumes shared context. They should be organized in sections (XML tags or Markdown headers) and contain the minimal information that fully specifies behavior, which is not the same as short. Start minimal on the best model and add instructions for observed failures.
  - Tools should be self-contained, robust to error, clear in purpose and token-efficient in output. Bloated, overlapping tool sets are a common failure: if a human engineer cannot say which tool to use, the agent cannot either.
  - Examples: curate a few diverse, canonical few-shot examples, not a list of every edge-case rule.
- **Design levers and variants.** Prompt sections; tool set design; example curation; per-step context assembly.
- **Diagnostic questions.**
  - What exactly is in the context at step 1 and at step N? Which items are static and which accumulate?
  - Is the system prompt organized in sections at a sensible altitude, or is it a pile of if-else rules?
  - Do any tools overlap in function?
  - Are examples canonical and diverse, or an edge-case catalogue?
- **ELT relevance.** For ELT, the high-signal tokens are the target model spec, the relevant source schemas, and the latest error. Most other material, such as full logs, all schemas and long docs, is a candidate for exclusion or on-demand retrieval.

#### C-S02-19 Context rot and the attention budget
- **Definition.** Context rot is the decline in recall and reasoning accuracy as the context fills. Context acts as a finite attention budget with diminishing returns per added token.
- **Sources.** L02 p.163-165 (OOLONG, arXiv 2511.02817). Rajasekaran et al. (section on why context engineering is important: context rot and the attention budget).
- **Key claims and evidence.**
  - On OOLONG (long-context reasoning and aggregation, such as counting articles by month or counting spell casts across transcripts), scores fall steadily with context length from 8K to 512K for all models shown. On OOLONG-real, most start below about 0.6 at 64K and fall to about 0.1-0.3 by 512K (L02 p.163-164; approx.).
  - Anthropic attributes rot to three causes: n² pairwise token relationships stretching attention, training data skewed toward short sequences, and position-interpolation side effects. The result is a gradient, not a cliff.
  - The course gives no single recipe for building context. HW1 asks students to experiment (L02 p.165).
- **Design levers and variants.** Keep contexts short; retrieve on demand; compact; isolate in sub-agents.
- **Diagnostic questions.**
  - How large is the context when the agent makes its final, most important decisions?
  - Are aggregation-style questions (counting, joining facts across many tool outputs) answered from long context or recomputed by tools?
- **ELT relevance.** Aggregating across many tables or columns from a long transcript is exactly what OOLONG shows degrading. Gumbo should compute aggregates with SQL and keep only results in context.

#### C-S02-20 Avoid context bloat; evaluate context choices empirically
- **Definition.** Context-engineering tactics from the course: use a minimal tool set, use retrieval instead of including every memory or file, and treat context choices as hypotheses tested with benchmarks.
- **Sources.** L02 p.166-167, p.170 (arena.ai "coding agents harness tax"; NVIDIA RAG-agent retrieval chain; Toolformer scaling plots as an example of evaluating a context choice).
- **Key claims and evidence.**
  - A few tools can suffice: the Pi harness has only read, write, edit and bash (L02 p.166). Its Terminal-Bench 2 chart shows harnesses changing results on the same model:

    | Model | Pi | Codex | Claude Code |
    |---|---|---|---|
    | Claude Fable 5 | 71.1%, $1.08 | 72.2%, $0.98 | 75.6%, $1.55 |
    | Claude Opus 4.8 | 72.2%, $0.76 | 72.2%, $0.85 | 68.9%, $0.90 |
    | Claude Sonnet 4.6 | 65.6%, $0.61 | 63.3%, $0.55 | 62.2%, $0.67 |
    | Claude Haiku 4.5 | 47.8%, $0.25 | 31.1%, $0.21 | 41.1%, $0.25 |

    (Values are success rate and cost per rollout.) The minimal harness is competitive or best on three of four models. The Codex harness is cheapest on three of four models, but loses 16.7 points to Pi on the smallest model.
  - Retrieval chain: prompt, embedding model, vector DB search, reranking model, then LLM (L02 p.167).
  - Toolformer's plots (with tools against disabled against GPT-3) illustrate measuring a context or tool choice across model scales (L02 p.170).
- **Design levers and variants.** Number and granularity of tools; retrieval instead of inclusion; ablations per context component.
- **Diagnostic questions.**
  - How many tools are exposed, and do the specialized ones beat generic bash plus file editing?
  - Has each context component (examples, docs, hints) been ablated on a dev set?
  - How does the harness's performance vary across model sizes?
- **ELT relevance.** The harness-tax data shows the harness alone swings Terminal-Bench success by up to about 17 points on the same model. That is direct evidence that gumbo's harness, not only its model, can beat Codex, and that Codex's harness is weaker on small models.

#### C-S02-21 Append-only context to preserve the KV cache (prompt caching)
- **Definition.** Context should grow by appending. Inserting or editing earlier tokens changes the positions and attention inputs of everything after the edit, which invalidates the KV cache and forces recomputation.
- **Sources.** L02 p.168-169 (example: prepending "Actually" to "The class was about" changes every later position embedding).
- **Key claims and evidence.** Conceptual: an edit near the front invalidates the cached prefix. The course does not discuss provider prompt-caching APIs or prices (see section 4), but the mechanism is the KV cache from C-S02-12.
- **Design levers and variants.** Stable prefix (system prompt, tool schemas, static docs) first; dynamic content last; compaction as a deliberate cache reset.
- **Diagnostic questions.**
  - Does the harness ever rewrite earlier messages, for example by truncating old tool outputs in place? How often does that break the cached prefix?
  - Are timestamps or other per-call variables placed early in the prompt?
- **ELT relevance.** Gumbo's stable task spec and tool schemas belong at the front. Observation masking (rewriting old outputs) has to be weighed against cache invalidation.

#### C-S02-22 Just-in-time context retrieval, progressive disclosure, and hybrid strategies
- **Definition.** Instead of pre-loading everything retrieved by embedding search, the agent keeps lightweight identifiers (file paths, stored queries, links) and loads content at runtime with tools. Each discovery informs the next step (progressive disclosure). Hybrid strategies pre-load a little and explore the rest.
- **Sources.** Rajasekaran et al. §"Context retrieval and agentic search". L02 p.167.
- **Key claims and evidence.**
  - An agent is defined there as an LLM autonomously using tools in a loop.
  - Claude Code runs targeted queries and uses `head` and `tail` instead of loading full datasets.
  - Metadata (folder hierarchy, naming conventions, timestamps) signals purpose and relevance.
  - Runtime exploration is slower and can waste context without guidance.
  - Hybrid example: Claude Code loads CLAUDE.md up front and uses glob and grep just in time. Hybrids may suit less dynamic domains such as legal or finance. The advice is to do the simplest thing that works.
- **Design levers and variants.** Pre-retrieval versus agentic search versus hybrid; which artifacts are pre-loaded; what identifiers are kept in context.
- **Diagnostic questions.**
  - What is pre-loaded at task start (README, project files, schema docs)? What must the agent discover?
  - Does the agent read whole files and tables, or sample (head/tail, LIMIT, column lists)?
  - Does it exploit project metadata (directory layout, naming) to navigate?
- **ELT relevance.** dbt projects have strong metadata (models/, staging/, sources.yml, naming prefixes). A hybrid approach fits well: pre-load the project tree and model specs, query the warehouse just in time for schemas and samples. Spider-Agent's SQL variants pre-stage schema documents while its dbt variant discovers them (sibling notes, 20_spider_agent.md).

#### C-S02-23 Long-horizon context management: compaction, structured notes, sub-agents
- **Definition.** For tasks longer than one context window, three techniques are offered. Compaction summarizes and restarts. Structured note-taking persists notes outside the window. Sub-agents work in clean contexts and return condensed summaries.
- **Sources.** L02 p.171 (compaction tradeoffs; the OpenClaw incident). Rajasekaran et al. §"Context engineering for long-horizon tasks".
- **Key claims and evidence.**
  - Compaction (L02 p.171): by the time it triggers, the context is very long, and the decision is what to keep. Keep too much and compaction recurs soon; drop too much and critical context is lost. In the example, an agent compacted away a "confirm before acting" instruction and began bulk-deleting emails.
  - Anthropic on compaction: Claude Code keeps architectural decisions, unresolved bugs and implementation details, drops redundant tool outputs, and keeps the five most recently accessed files. Tune for recall first, then precision. Clearing old tool results is the lightest form.
  - Structured notes: to-do lists, NOTES.md, and the Pokémon example tracking progress over thousands of steps across context resets.
  - Sub-agents may use tens of thousands of tokens internally but return roughly 1,000-2,000 token summaries, which beat a single agent on complex research tasks.
  - Fit: compaction for long back-and-forth, notes for iterative work with milestones, multi-agent for parallel exploration.
- **Design levers and variants.** Compaction trigger and keep-list; note schema; sub-agent boundaries and summary size; pinning critical instructions so they survive compaction.
- **Diagnostic questions.**
  - What happens when context fills: truncation, a sliding window, compaction, or failure?
  - Which items are guaranteed to survive compaction (task constraints, prohibitions)?
  - Does the agent maintain a persistent plan or notes file?
  - Are sub-agents used? If so, what do they return?
- **ELT relevance.** Task constraints ("do not edit the YAML spec", target schema names) must survive compaction. A pipeline-progress notes file (sources loaded, models built, checks passed) maps naturally onto ELT milestones.

#### C-S02-24 Recursive language models (RLMs)
- **Definition.** A recursive LM treats a long prompt as a variable in a code environment (REPL), not as tokens in the context. The root LM writes code to inspect and split it and calls sub-LMs on pieces, so the long input never enters a single context window.
- **Sources.** L02 p.172-173 (Recursive Language Models, arXiv 2512.24601; alexzhang13.github.io blog).
- **Key claims and evidence.** On OOLONG trec_coarse with 263K-token contexts (L02 p.173):

  | System | Score |
  |---|---|
  | GPT-5 | 34.2% |
  | GPT-5-mini | 23.2% |
  | RLM (GPT-5-mini) | 51.1% |
  | RLM (GPT-5) without sub-calls | 40.9% |
  | ReAct + GPT-5 + BM25 | 30.7% |

- **Design levers and variants.** Context-as-environment; recursion depth; sub-call budget.
- **Diagnostic questions.**
  - Does the agent ever process large artifacts programmatically, such as scripts that scan logs or schemas, instead of reading them into context?
  - Can it delegate a sub-question over a slice of data to a fresh model call?
- **ELT relevance.** Warehouse catalogs and large dbt manifests can be handled RLM-style: code queries the catalog and only extracted facts reach the model. A SQL-capable agent already has much of this "context as environment" structure.

### Session 3

#### C-S03-01 Why retrieval: just-in-time, dynamic, interpretable knowledge
- **Definition.** Retrieval supplies an LM with relevant content at query time instead of relying on parametric memory. Retrieved stores are dynamic (easy to update) and interpretable (they support citations that humans can check).
- **Sources.** L03 p.10-11. Lewis et al. §1 (parametric memory is hard to access precisely, gives no provenance, and is hard to update). Zaharia et al. (systems are dynamic; retrieval supports access control and citations).
- **Key claims and evidence.** The office-hours example contrasts an LLM-only guess with a retrieved queue log that gives a precise answer (L03 p.10).
- **Design levers and variants.** What to retrieve; when; citation of sources.
- **Diagnostic questions.**
  - Which facts does the agent assume from parametric knowledge (dbt syntax, warehouse SQL dialect, connector options) instead of retrieving them?
  - Can its outputs point back to the source artifact that justified them?
- **ELT relevance.** Source schemas, warehouse dialect details and dbt-project conventions are task-specific and must be retrieved. Parametric knowledge of a dbt version or adapter may be stale.

#### C-S03-02 Retriever-reader framework
- **Definition.** Open-domain QA is split into a retriever R(D, q) that returns top-K passages from a large collection, with K fixed in advance (for example 100), and a reader that extracts or generates the answer from those passages (a reading-comprehension problem).
- **Sources.** L03 p.12-13 (DrQA, Chen et al., 2017).
- **Key claims and evidence.** The original DrQA used a fixed TF-IDF retriever and a neural reader trained on SQuAD and distantly supervised data. Today the reader can be a zero-shot LLM.
- **Design levers and variants.** Retriever type; K; reader type.
- **Diagnostic questions.**
  - Is there a separable "find the relevant artifacts" stage before the "act on them" stage, or are they interleaved?
- **ELT relevance.** The simplest schema-RAG design: retrieve the relevant source tables and columns for a target model, then generate the SQL.

#### C-S03-03 RAG (Lewis et al.): marginalizing over retrieved passages
- **Definition.** RAG combines a retriever p(z|x), which returns top-K passages, with a generator p(y|x,z). The answer probability marginalizes over retrieved passages: p(y|x) ≈ Σ_{z∈top-K} p(z|x)·p(y|x,z). RAG-Sequence uses one passage for the whole answer; RAG-Token can switch passages at every token. Retriever and generator are trained jointly on the negative marginal log-likelihood.
- **Sources.** L03 p.14-20. Lewis et al. §§2-5.
- **Key claims and evidence.**
  - Setup: DPR bi-encoder retriever (BERT-base query and document encoders; MIPS over FAISS with HNSW) and a BART-large generator (about 400M parameters). Input and passage are simply concatenated.
  - Only the query encoder and generator are fine-tuned. The document encoder and index stay fixed, because re-indexing is costly and was not needed for strong results.
  - Index: December 2018 Wikipedia split into 100-word chunks, about 21M documents. Training used k ∈ {5, 10}.
  - Exact match: RAG-Sequence 44.5 NQ, 56.8/68.0 TQA, 45.2 WQ, 52.2 CT; RAG-Token 44.1 NQ, 45.5 WQ; DPR 41.5 NQ (L03 p.20).
  - Jeopardy human evaluation: RAG more factual in 42.7% of cases against 7.1% for BART, and more specific in 37.4% against 16.8% (L03 p.20).
  - Ablations: a learned retriever beats a frozen one (NQ 43.5 vs 37.8 for RAG-Token). Dense beats BM25 for QA (43.5 vs 29.7 NQ), but BM25 wins on entity-centric FEVER. Diversity is higher than BART's.
  - Index hot-swapping: on 82 world leaders, matched index and year give 70% and 68% accuracy, while mismatched ones give 12% and 4%. Knowledge updates by swapping the index, without retraining.
- **Design levers and variants.** Sequence-level or token-level evidence use; K; frozen or learned retriever; dense or sparse; index swap.
- **Diagnostic questions.**
  - When the source data or project changes mid-task, does the agent's retrieved knowledge update (index swap), or is it frozen in an earlier observation?
  - Does generation draw on several retrieved artifacts per output (token-level), or on one at a time?
- **ELT relevance.** Hot-swapping maps to re-introspecting the warehouse after each load step. Schema knowledge captured before loading goes stale once loading changes tables.

#### C-S03-04 RAG variants: naive, advanced, modular
- **Definition.** Gao et al. (2024) classify RAG architectures. Naive RAG runs index, retrieve, prompt and generate. Advanced RAG adds pre-retrieval steps (query routing, rewriting, expansion) and post-retrieval steps (rerank, summarize, fuse). Modular RAG composes modules (search, routing, predict, retrieve, rewrite, rerank, read, demonstrate, fusion, memory) into patterns.
- **Sources.** L03 p.21.
- **Key claims and evidence.** A taxonomy figure. The patterns shown include Retrieve-Read, Rewrite-Retrieve-Rerank-Read, Demonstrate-Search-Predict, and iterative Retrieve-Read loops.
- **Design levers and variants.** Pre- and post-retrieval modules; iterative patterns.
- **Diagnostic questions.**
  - Does the agent rewrite its queries before searching (pre-retrieval)? Does it rerank or summarize results before use (post-retrieval)?
  - Which modular pattern best describes its information gathering?
- **ELT relevance.** Query rewriting from target-model descriptions to likely source column names is a natural pre-retrieval module for schema linking.

#### C-S03-05 Embedding types for retrieval
- **Definition.** Retrieval needs a fixed-dimension vector per chunk plus a similarity metric (cosine or inner product). Embedding families differ in what one vector covers.
- **Sources.** L03 p.23.
- **Key claims and evidence.**

  | Type | Examples | One vector covers |
  |---|---|---|
  | Static word | word2vec, GloVe | a word type |
  | Contextual | BERT, RoBERTa | a token in context |
  | Passage | Sentence-BERT, DPR, E5 | a chunk |
  | Multimodal | CLIP | text or image, shared space |
  | Graph | node2vec, GNN encoders | a node or relation |

- **Design levers and variants.** Granularity of the vector unit; similarity metric.
- **Diagnostic questions.**
  - Does the implementation use embeddings at all? If so, at what granularity (file, table, column)?
- **ELT relevance.** Schemas are graph-like (tables, columns, foreign keys, dbt refs). Graph or per-column embeddings are options beyond passage embeddings.

#### C-S03-06 Chunking strategies
- **Definition.** Chunking sets the unit that gets embedded and retrieved. Fixed-size chunking cuts by token count, typically 100-500 tokens with 10-20% overlap. Semantic chunking cuts at logical boundaries. Context-enriched chunking attaches metadata or summaries. AI-driven dynamic chunking uses an LLM to find breakpoints.
- **Sources.** L03 p.24-25 (Databricks chunking guide).
- **Key claims and evidence.** Chunks that are too small carry no context; chunks that are too large average many topics into one vector. Overlap keeps a sentence from being lost at a boundary. On the same grading-policy text, fixed 50-token chunks cut "Late days may not be..." mid-rule, overlap repairs it, and structure-based splitting on headings keeps the milestone rule whole (L03 p.25).
- **Design levers and variants.** Chunk size; overlap; boundaries by structure.
- **Diagnostic questions.**
  - When the agent reads large files or schema dumps, what unit does it read or retrieve in (whole file, fixed window, structural unit)?
  - Do truncation caps cut structured artifacts mid-entry?
- **ELT relevance.** Natural structural chunks exist for ELT: one table's DDL, one dbt model plus its YAML block, one source definition. Structure-aware chunking beats fixed windows for these.

#### C-S03-07 Contextual retrieval
- **Definition.** Before embedding and indexing, an LLM writes a short context for each chunk situating it within its whole document, and prepends it to the chunk. Contextualized chunks go into both an embedding index and a BM25 (TF-IDF) index, and results are merged (hybrid retrieval).
- **Sources.** L03 p.26-29 (Anthropic, "Contextual Retrieval").
- **Key claims and evidence.**
  - A chunk saying "The company's revenue grew by 3%..." cannot match a query about ACME's Q2 2023 revenue. Prepending "From ACME Corp's Q2 2023 SEC filing..." fixes that (L03 p.26).
  - The prompt template supplies the whole document and the chunk and asks for a succinct situating context only (L03 p.28). The generated context is typically 50-100 tokens (L03 p.27).
  - Average failed-retrieval rate at 20 results (L03 p.29):

    | Retrieval setup | Failed@20 |
    |---|---|
    | Embedding only | 5.7% |
    | Embedding + BM25 | 5.0% |
    | Contextual embedding | 3.7% |
    | Contextual embedding + contextual BM25 | 2.9% |

    The best setup cuts failures by about half.
- **Design levers and variants.** Context generation (LLM call per chunk); hybrid lexical and dense; merge strategy.
- **Diagnostic questions.**
  - Do retrieved or listed artifacts carry their provenance (which source, which schema, which file) when shown to the model?
  - Is lexical and dense retrieval combined?
- **ELT relevance.** A column chunk like `amount NUMERIC` is meaningless without "table payments in source stripe_raw, cents, nullable". Contextualizing schema chunks with table, source and description is a cheap, direct application.

#### C-S03-08 Late chunking
- **Definition.** Late chunking embeds the whole document with a long-context encoder, then mean-pools the token vectors inside each chunk's span. Each chunk vector carries document context without an LLM call or added tokens.
- **Sources.** L03 p.30-31 (Günther et al., 2024).
- **Key claims and evidence.**
  - Average nDCG@10 over SciFact, NFCorpus, FiQA and TRECCOVID: naive 52.2 vs late 54.0 with fixed 256-token chunks; naive 52.4 vs late 54.3 with 5-sentence chunks.
  - Gains are largest for small chunk sizes (L03 p.31).
- **Design levers and variants.** Long-context encoder; pooling span.
- **Diagnostic questions.**
  - If embeddings are used, are chunks embedded in isolation or with document context?
- **ELT relevance.** A cheaper alternative to contextual retrieval for embedding many column-level chunks within a table document.

#### C-S03-09 Hierarchical (tree-structured) indexing: RAPTOR
- **Definition.** RAPTOR builds a summary tree bottom-up: embed chunks, cluster them, summarize each cluster with an LLM, embed the summaries, and repeat. Retrieval works across levels: detail questions match leaves, thematic questions match higher nodes.
- **Sources.** L03 p.32-33 (Sarthi et al.).
- **Key claims and evidence.** Single-chunk representations cannot answer questions whose answer is spread across a document. On the Cinderella queries ("central theme", "how did she find a happy ending"), RAPTOR's selected context usually already contains DPR's retrieved leaves, directly or inside a summary (L03 p.33).
- **Design levers and variants.** Clustering method; summary depth; collapsed-tree or traversal retrieval.
- **Diagnostic questions.**
  - Does the agent have multi-level summaries of large artifacts (project-level, directory-level, file-level)?
- **ELT relevance.** A natural hierarchy exists: warehouse, then source system, then schema, then table, then column, and dbt project, then folder, then model. Summaries at each level support both "which source has customer data?" and "what type is customer_id?".

#### C-S03-10 GraphRAG
- **Definition.** GraphRAG has an LLM extract entities and relationships from chunks to build a knowledge graph, detect communities, and pre-summarize each community. Queries are answered by query-focused summarization over the community summaries.
- **Sources.** L03 p.34-35 (Edge et al., 2024; Han et al., 2025 survey).
- **Key claims and evidence.**
  - Indexing time: source documents, text chunks, entities and relationships, knowledge graph, graph communities, community summaries.
  - Query time: community answers, then a global answer.
  - The survey figure contrasts RAG over text and images with GraphRAG over graph-structured data (nodes, edges, triples).
- **Design levers and variants.** Graph construction (LLM-extracted or native); community detection; global or local queries.
- **Diagnostic questions.**
  - Does the agent build or consult an explicit graph of artifacts and dependencies?
  - Can it answer global questions ("what depends on this source?") without reading every file?
- **ELT relevance.** dbt already has a native graph (the ref/source DAG in the manifest) and warehouses have FK relationships. A lineage graph can be computed exactly instead of LLM-extracted.

#### C-S03-11 Vector search and approximate nearest neighbor (IVF, PQ, HNSW)
- **Definition.** Vector search returns the top-k of N chunk vectors for a query vector. Exact search is a brute-force O(N·d) scan. Approximate nearest-neighbor (ANN) indexes trade a little recall for a lot of speed.
- **Sources.** L03 p.36-38. Weng §"Maximum Inner Product Search" (LSH, ANNOY, HNSW, FAISS, ScaNN).
- **Key claims and evidence.**
  - IVF clusters the index and probes only the nearest centroids.
  - PQ compresses each vector into a short code.
  - HNSW is a multi-layer proximity graph with all vectors at the bottom and sparser samples above. Search starts at the top and greedily hops toward the query, dropping a layer when stuck, in about log N hops with high recall.
  - HNSW construction inserts vectors one at a time with a random top layer, links each to its M nearest neighbors per layer, and adds heuristic cross-cluster links so greedy search does not get trapped.
- **Design levers and variants.** Exact or ANN; index type; recall-speed knobs.
- **Diagnostic questions.**
  - Is the corpus large enough to need ANN, or would exact search (or plain grep) do?
- **ELT relevance.** Low. Per-task schema and project corpora are likely small enough for exact search or lexical lookup (Assumption).

#### C-S03-12 BM25 (lexical retrieval)
- **Definition.** BM25 scores a document D for a query Q by summing, over query terms, an inverse-document-frequency weight times a saturating, length-normalized term frequency.
  - score(D,Q) = Σᵢ IDF(qᵢ) · f(qᵢ,D)(k₁+1) / (f(qᵢ,D) + k₁(1 − b + b·|D|/avgdl))
  - IDF(qᵢ) = ln((N − n(qᵢ) + 0.5) / (n(qᵢ) + 0.5))
- **Sources.** L03 p.40-42.
- **Key claims and evidence.**
  - BM25 is still the most widely used retriever.
  - IDF falls with document frequency and goes negative for terms in more than about half the collection, in the plain formula shown (L03 p.42).
  - Term-frequency contribution saturates: higher k₁ saturates later.
  - Per DPR, BM25 wins on rare salient phrases and keyword-heavy queries (C-S03-13).
- **Design levers and variants.** k₁ (saturation); b (length normalization); tokenization of identifiers.
- **Diagnostic questions.**
  - Does the agent have exact-term search over its corpus (grep, full-text search)? How does it tokenize identifiers?
- **ELT relevance.** Column and table names, error codes and IDs are exact literals, which is BM25's strong case. Splitting snake_case and camelCase identifiers into terms is the main tuning decision (Assumption).

#### C-S03-13 Dense passage retrieval (DPR)
- **Definition.** DPR encodes questions and passages with two independent BERT encoders (the [CLS] vector, d=768) and scores them by inner product. Passage vectors are precomputed offline and indexed; at query time the question is encoded and the top-k passages are found by MIPS.
- **Sources.** L03 p.18, p.43-48. Karpukhin et al. §§3-6.
- **Key claims and evidence.**
  - Training uses a contrastive loss with in-batch negatives plus one BM25 hard negative per question (passages matching question terms but lacking the answer). Batch size 128. Larger batches help; a second BM25 negative does not.
  - Similarity must be decomposable for precomputation. Dot product and L2 beat cosine.
  - Corpus: 21,015,324 100-word Wikipedia passages, each prefixed with its article title.
  - Top-20 retrieval accuracy, single-dataset training: NQ 78.4 vs BM25 59.1, TriviaQA 79.4 vs 66.9, WQ 73.2 vs 55.0, TREC 79.8 vs 70.9; SQuAD 63.2 vs BM25 68.8. DPR beats BM25 on 4 of 5 datasets (L03 p.47).
  - BM25 wins on SQuAD because its questions were written while viewing the passage (high lexical overlap) and come from only about 500 articles.
  - About 1,000 training QA pairs already beat BM25 on NQ (L03 p.48).
  - DPR is better at semantic and lexical variation ("body of water" to "sea"); BM25 is better on rare salient phrases ("Thoros of Myr").
  - Speed: about 995 questions per second (top-100, HNSW, CPU) against about 23.7 for BM25 per thread. Encoding takes about 8.8 hours on 8 GPUs and FAISS index building about 8.5 hours, against about 30 minutes for a Lucene index.
  - Hybrid: BM25 + λ·sim with λ = 1.1 over the union of top-2000 lists.
- **Design levers and variants.** Hard negatives; batch size; training data size; hybrid weighting.
- **Diagnostic questions.**
  - Does semantic matching occur anywhere, for example mapping a natural-language target description to source columns? Is it model-in-context or embedding-based?
  - Where would rare literals defeat it?
- **ELT relevance.** Natural-language model specifications ("customer lifetime value") must map to differently named columns (`ltv_cents`, `total_spend`). That is DPR's strength. Exact identifier lookups are BM25's, so ELT needs both (C-S03-15).

#### C-S03-14 Retriever evaluation metrics
- **Definition.** Standard ranked-retrieval metrics are averaged over the queries Q:
  - Hit@k: 1 if any relevant passage is in the top k.
  - Failed@k: 1 − Hit@k.
  - Recall@k: the fraction of all relevant passages found in the top k.
  - MRR@k: the mean of 1/rank of the first relevant passage, 0 if none is in the top k.
  - nDCG@k: DCG@k, with graded relevance discounted by log₂(i+1), normalized by the ideal ranking's DCG.
- **Sources.** L03 p.45-46.
- **Key claims and evidence.** Hit@k ignores position within the top k; MRR and nDCG reward ranking.
- **Design levers and variants.** Choice of metric matched to use: Recall@k when all evidence is needed, MRR when the first hit is used.
- **Diagnostic questions.**
  - Is the agent's information gathering ever measured directly (did it find the needed tables and columns?), separately from end-task success?
- **ELT relevance.** For schema linking, Recall@k over the required source columns of each target model is the right metric. A model that misses one required column fails regardless of ranking.

#### C-S03-15 Hybrid search and reciprocal rank fusion (RRF)
- **Definition.** Hybrid search runs lexical and dense retrievers and fuses their ranked lists. RRF merges by rank, not raw score: RRF(d) = Σ_{r∈R} 1/(k + rank_r(d)), with k = 60.
- **Sources.** L03 p.49. L03 p.27 (contextual retrieval's hybrid). Karpukhin et al. (linear score hybrid).
- **Key claims and evidence.** The two retrievers fail differently: BM25 misses paraphrase, dense misses rare literals such as error codes and product IDs. RRF needs no per-corpus tuning and works with any number of retrievers.
- **Design levers and variants.** RRF or a weighted score sum; number of retrievers; k.
- **Diagnostic questions.**
  - Does the agent combine exact search (grep, information_schema LIKE queries) with semantic matching, or rely on one?
- **ELT relevance.** Schema linking needs both literal identifiers and paraphrased business terms. RRF over a name-based lexical search and a description-based dense search is a straightforward design.

#### C-S03-16 Cross-encoders and reranking
- **Definition.** A bi-encoder encodes query and passage separately (fast, indexable). A cross-encoder runs query and passage through the model together with full cross-attention (accurate, but it cannot scan a corpus). The standard pattern is bi-encoder retrieval followed by cross-encoder reranking of a shortlist.
- **Sources.** L03 p.50 (Humeau et al., 2020). L03 p.54.
- **Key claims and evidence.** BERT-base cross-encoder reranking takes about 10,700 ms per 1,000 passages, but gives the best accuracy on a shortlist (L03 p.54, from Khattab and Zaharia).
- **Design levers and variants.** Shortlist size; reranker model, or the LLM itself as reranker.
- **Diagnostic questions.**
  - After a broad search (for example a list of candidate tables), does the agent rerank candidates by close joint reading before committing?
- **ELT relevance.** An LLM reading the top few candidate tables with sample rows is in effect a cross-encoder rerank step before writing SQL.

#### C-S03-17 Late interaction (ColBERT) and MaxSim
- **Definition.** ColBERT keeps one embedding per token and encodes query and document independently, so documents can be indexed offline. Relevance is computed at scoring time by MaxSim: for each query token, take the maximum similarity with any document token, then sum over query tokens.
  - S(q,d) = Σᵢ maxⱼ E_qᵢ · E_dⱼᵀ
- **Sources.** L03 p.51-54. Khattab and Zaharia §§3-4.
- **Key claims and evidence.**
  - Encoders: queries are padded with [mask] tokens to 32 ("query augmentation", reported as essential). Document punctuation embeddings are dropped. A linear projection maps to 128 dimensions, followed by L2 normalization.
  - Re-ranking on MS MARCO: MRR@10 34.9 at 61 ms and 7B FLOPs per query, against BERT-base at 36.0 with 10,700 ms and 97T FLOPs. That is over 170x faster and 13,900x fewer FLOPs (L03 p.53).
  - End-to-end retrieval with FAISS IVFPQ: MRR@10 36.0, Recall@1000 96.8 at 458 ms, against BM25 at 18.7 and 85.7.
  - The index for 9M passages is 154-286 GiB at 128 dimensions. Reducing to 24 dimensions and 2 bytes costs about 1 MRR point for a 27 GiB index.
  - Ablations: single-vector [CLS] scoring, average similarity in place of MaxSim, and removing query augmentation all hurt.
- **Design levers and variants.** Token-level and document-level representations; re-rank or end-to-end mode; dimension and precision.
- **Diagnostic questions.**
  - Does retrieval match at a fine granularity (term or column level) or at whole-document level?
- **ELT relevance.** MaxSim's "every query term must find its best match" matches schema linking well: each required concept in the spec should find its best-matching column. A column-level index is a cheap analogue.

#### C-S03-18 Fast vs. slow retrievers (tradeoff table)
- **Definition.** Retriever families trade precomputation, latency and the failure cases they handle.
- **Sources.** L03 p.54 (latencies from Khattab and Zaharia on MS MARCO; DPR from Karpukhin et al., different hardware).
- **Key claims and evidence.** See F-13 for the full table.
- **Design levers and variants.** Cascade: fast retriever, then slower reranker.
- **Diagnostic questions.**
  - Does the implementation cascade cheap lexical or structural filtering into expensive LLM reading?
- **ELT relevance.** Cascade: an information_schema name filter, then a description match, then LLM inspection of sample rows.

#### C-S03-19 Agentic RAG: retrieval inside the loop
- **Definition.** In agentic RAG, retrieval is an action the agent takes. The agent makes three decisions: (1) retrieve or answer directly, (2) what query to issue, and (3) whether the result is good enough.
- **Sources.** L03 p.56.
- **Key claims and evidence.** The pipeline techniques before this point answer one question well, but none of them decides whether to retrieve, what to ask, or when to stop (L03 p.56).
- **Design levers and variants.** Retrieval-decision policy; query formulation; sufficiency check; stopping rule.
- **Diagnostic questions.**
  - How does the agent decide it has gathered enough schema or project information to act?
  - Does it reformulate queries after poor results?
  - Is there an explicit sufficiency check, or does it act on whatever it found?
- **ELT relevance.** Under-exploration (writing SQL before inspecting sources) and over-exploration (exhausting the step budget on listing) are the two ways ELT agents fail at this. The sibling notes record a Spider-Agent run that spent its budget exploring (20_spider_agent.md).

#### C-S03-20 Retrieval critique: Self-RAG and CRAG
- **Definition.** Self-RAG trains a model to retrieve on demand, generate segments in parallel from different passages, and critique them with reflection tokens (relevant or irrelevant, supported, partially supported) to pick the best segment. CRAG adds a retrieval evaluator that grades retrieved documents as correct, ambiguous or incorrect and triggers different actions.
- **Sources.** L03 p.57-58 (Asai et al., 2024; Yan et al., 2024).
- **Key claims and evidence.** CRAG's actions depend on the grade. Correct triggers knowledge refinement (decompose into strips, filter, recompose). Incorrect triggers a rewritten web search. Ambiguous does both. Self-RAG targets generation quality, factuality and verifiability.
- **Design levers and variants.** A learned critic or an LLM-prompted critic; per-segment or per-document grading; fallback actions.
- **Diagnostic questions.**
  - Does the agent judge the relevance of what it retrieved or listed before using it?
  - What does it do on an "incorrect" retrieval: re-query, broaden, or proceed anyway?
- **ELT relevance.** A grading step ("do these candidate source columns actually contain the needed data?", checked with a sample query) is a direct CRAG analogue for schema linking.

#### C-S03-21 Search-R1: learning the search policy with RL
- **Definition.** Search-R1 trains an LLM with RL (PPO or GRPO) to interleave reasoning and search-engine calls. A rollout template wraps reasoning in think tags, queries in search tags, returned results in information tags, and the final answer in answer tags.
- **Sources.** L03 p.59-61 (Jin et al., 2025).
- **Key claims and evidence.**
  - Qwen2.5-7B (exact match):

    | Method | NQ | TriviaQA | PopQA | HotpotQA | 2Wiki | Musique |
    |---|---|---|---|---|---|---|
    | Direct inference | 0.134 | 0.408 | 0.140 | 0.183 | 0.250 | 0.031 |
    | RAG | 0.349 | 0.585 | 0.392 | 0.299 | 0.235 | 0.058 |
    | Search-R1-base | 0.480 | 0.638 | 0.457 | 0.433 | 0.382 | 0.196 |
    | Search-R1-instruct | 0.393 | 0.610 | 0.397 | 0.370 | 0.414 | 0.146 |

  - During training, reward rises together with the number of valid searches (L03 p.61).
- **Design levers and variants.** RL-trained search policy or a prompted policy; search call format; reward on the final answer.
- **Diagnostic questions.**
  - Is the agent's information-gathering policy prompted or trained?
  - Does it search several times across turns, adjusting queries to intermediate findings?
- **ELT relevance.** Mainly relevant if gumbo is fine-tuned. Otherwise it sets a reference point: learned multi-turn search beats single-shot RAG by large margins on multi-hop questions, and schema exploration is multi-hop.

#### C-S03-22 RAG failure modes (retrieval-side, reader-side, loop-side)
- **Definition.** RAG failures fall into three groups: retrieval-side (what is or is not retrieved), reader-side (how the generator uses context) and loop-side (how an agentic loop compounds and terminates).
- **Sources.** L03 p.63.
- **Key claims and evidence.** See F-14 for the full table. Retrieval-side: recall ceiling, stale index, permission leak. Reader-side: lost in the middle, distraction, evidence conflict. Loop-side: compounding error, no stopping rule, prompt injection.
- **Design levers and variants.** Each failure suggests a mitigation: recall measurement, re-indexing, permission filtering, context ordering, critique, stopping rules, injection hardening.
- **Diagnostic questions.**
  - Which of the nine failure cells has the implementation observed? Which has it guarded against?
  - Does it have an explicit stopping rule?
  - Could text inside a source table or doc steer the agent?
- **ELT relevance.** Stale index means a schema snapshot taken before load. Distraction means similar-but-wrong tables, such as `orders` vs `orders_archive`. Evidence conflict means YAML descriptions disagreeing with actual data. No stopping rule means endless re-runs. Source data could contain injected text (Assumption).

#### C-S03-23 Course evaluation-rigor bar for agent projects
- **Definition.** For agent projects, the course requires evaluation that goes beyond a one-time demo: define tasks, data sources and success early; measure with code graders, LLM-as-judge, human ratings or a mix; report many tasks, baselines, and where and why the agent fails.
- **Sources.** L03 p.4-8.
- **Key claims and evidence.** A demo that works once will not score highly (L03 p.5). Data comes first, and results should teach something (L03 p.8).
- **Design levers and variants.** Grader type; baselines; failure analysis.
- **Diagnostic questions.**
  - Does the implementation's published evaluation include baselines and a failure breakdown, or only a headline score?
- **ELT relevance.** Gumbo's comparison with Codex and Spider-Agent should report per-stage failure breakdowns (extract/load and transform), not only a total pass rate.

## 3. Cross-cutting frameworks (candidate mapping axes)

#### F-01 Agent anatomy (L01 p.29-32, p.53; L02 p.150; Weng; Sumers and Yao)
- Components:
  - LLM Core.
  - Planning & Reasoning.
  - Memory.
  - Tools: retrieval, calculator, code, search, file operations, read/write memory.
  - Environment (external world): desktop OS, web browser, mobile apps, games, databases.
- Flows: the core observes the environment and acts on it. Agent actions are tool calls, interactions and responses to users.
- ReAct mapping (L01 p.29): the model to the LLM core; Think to planning and reasoning; traces so far to memory; Act to tools; Obs to environment.
- Weng's variant: Planning (subgoal and decomposition; reflection and refinement), Memory (short-term; long-term), Tool use.

#### F-02 Three layers of agent engineering (L01 p.55)
1. The system (architecture design etc.)
2. The data (training examples, demonstrations, context)
3. The evals (+ the metric)

#### F-03 Control-flow axis: workflow vs. agent (L01 p.56; Zaharia et al.; Kapoor et al. §1.1)
- Workflow: code fixes the steps (Agentless, AlphaCode 2).
- Agent: the LLM decides the steps (SWE-agent).
- Kapoor's agentic-spectrum clusters, for grading position on the axis:
  - (a) Environment and goals: environment complexity; goals pursued without step-by-step instructions.
  - (b) User interface and supervision: natural-language instruction; autonomy on the user's behalf; less supervision.
  - (c) System design: tool use and planning; LLM-driven control flow.

#### F-04 Key challenges in building agents (L01 p.61)

| Challenge | Gloss |
|---|---|
| Reliability | Errors compound in agent setup |
| Training | Sparse reward, long horizon, expensive rollouts |
| Long-horizon | Context grows and drifts |
| Safety | Task success ≠ safe behavior |
| Evaluation | What and how to evaluate |

#### F-05 Reliability dimensions (L01 p.62-63; HAL)
- 01 Consistency across runs: does the agent produce the same outcome when given the same task twice?
- 02 Robustness to perturbations: how does it respond to small, realistic shifts in prompts, tools, etc.?
- 03 Predictable failure modes: when it fails, does it fail in legible, recoverable ways, or unpredictably?
- HAL dashboard columns:
  - Accuracy.
  - Reliability (aggregate).
  - Consistency: AGG, OUTC, TRAJ-D, TRAJ-S, RES.
  - Predictability: AGG, CAL, AUROC, BRIER.
  - Robustness: AGG, FAULT, STRUCT, PROMPT.
  - Safety: AGG, HARM, COMP.

#### F-06 Memory types by content (L01 p.46-49)

| Type | Definition | Write | Read | Example |
|---|---|---|---|---|
| Episodic | stores experience | append-only event streams | retrieval by heuristic scores | Generative agents (Park et al., 2023) |
| Semantic | stores knowledge | LLM reasoning over events | retrieval | (generative agents' reflections) |
| Procedural | stores skills | code-based skills | embedding retrieval | Voyager (Wang et al., 2023) |

The slide notes the categorization is by memory content only, inspired by human long-term memory.

#### F-07 Anatomy of a tool call (L01 p.58)

| Stage | Meaning | Example (`read_file`) |
|---|---|---|
| Select | which tool, from the schemas in context | `read_file` chosen from the tools in context |
| Arguments | typed fields, filled from the task | `{"path": "test.py"}` |
| Validate | schema check, constrained decoding | `path: string` checked before the call |
| Execute | sandboxed; result returns to context | `def add(a, b): ...` returned to context |

#### F-08 Kapoor et al. evaluation framework
- Four shortcomings of agent benchmarks (abstract):
  1. Narrow focus on accuracy without cost.
  2. Conflating model-developer and downstream-developer needs.
  3. Inadequate holdouts, enabling shortcuts and overfitting.
  4. Poor standardization, causing irreproducibility.
- Holdout requirement by generality (Table 1):

  | Level | Example | Holdout needed |
  |---|---|---|
  | Distribution-specific | grade-school math | in-distribution |
  | Task-specific | flights, GitHub issues | out-of-distribution, including drift |
  | Domain-general | web browsing | held-out tasks |
  | General-purpose | cross-domain | held-out domains |

- Cost decomposition: total = fixed (one-time optimization) + variable (per-run tokens).
- Reproducibility root causes: evaluation scripts; repurposed LLM benchmarks; cost of repeated runs; environment interaction; bugs.
- Recommendations: cost-controlled comparison with dollars and tokens; separate model and downstream evaluation; holdouts matched to generality, kept secret; human-in-the-loop where relevant; standardized evaluation frameworks.

#### F-09 Zaharia et al. compound-AI framework
- Why compound systems:
  1. Some tasks are easier to improve through system design.
  2. Systems can be dynamic.
  3. Systems improve control and trust.
  4. Performance and cost goals vary.
- Development challenges:
  - Design space: choosing components and allocating budgets.
  - Optimization: co-tuning non-differentiable components.
  - Operation: monitoring, DataOps, security.
- Emerging paradigms:
  - Composition frameworks: component libraries, LLM agents, output control, inference strategies.
  - Automatic quality optimization (DSPy).
  - Cost optimization (FrugalGPT, gateways and routers).
  - LLMOps and DataOps.

#### F-10 Context-engineering checklist (L02 p.160-173; Rajasekaran et al.)
- What goes in context (L02 p.162): system prompt; message history; memories; tool call results; attached files.
- Course tactics (L02 p.166-173): avoid bloat (few tools; retrieve relevant memories or files); add sequentially (avoid invalidating the KV cache); evaluate context choices empirically; compaction (what to keep; keeping too much against dropping too much); recursive LMs as an alternative philosophy.
- Anthropic components:
  - System prompt at the right altitude, sectioned, minimal-but-complete.
  - Tools: self-contained, non-overlapping, token-efficient.
  - Examples: diverse and canonical.
  - Retrieval: just-in-time identifiers, progressive disclosure, metadata, hybrid.
  - Long-horizon: compaction, structured note-taking, sub-agents.
- Guiding principle (Anthropic): the smallest set of high-signal tokens that maximizes the desired outcome.

#### F-11 Test-time compute knobs (L02 p.138-148; L01 p.38)
- Chain-of-thought prompting.
- Reasoning models with selectable effort (low / medium / high or max).
- Repeated sampling + verifier, framed by two problems: coverage (can a correct solution be generated?) and precision (can it be identified among samples?).
- Self-consistency (majority vote over diverse paths) when no verifier exists.

#### F-12 RAG pipeline and variants (L03 p.3, p.16-21, p.56)
- Lecture structure as pipeline: Why RAG, the RAG pipeline, Indexing (chunking, contextual retrieval), Retrieval (BM25, DPR, ColBERT), Agentic RAG (Self-RAG, Search-R1), Failure modes.
- Formal components: retriever p(z|x) returning top-K; generator p(y|x,z); RAG-Sequence vs RAG-Token.
- Variants (Gao et al., 2024): Naive RAG, Advanced RAG (pre-retrieval and post-retrieval steps), Modular RAG (modules and patterns).
- Agentic RAG decisions: (1) retrieve or answer directly; (2) what query to issue; (3) whether the result is good enough.

#### F-13 Fast vs. slow retrievers (L03 p.54)

| Retriever | Precomputed offline | Query latency | Speed | Wins on | Breaks on |
|---|---|---|---|---|---|
| BM25 (sparse) | Inverted index | 62 ms | fast | Exact terms: IDs, names, error codes | Paraphrase, synonyms |
| DPR (bi-encoder) | One vector per passage | Tens of ms | fast | Semantic match at corpus scale | Rare literals; needs labeled pairs |
| ColBERT (late interaction) | One vector per token | 458 ms end-to-end | middle | Token-level evidence at scale | Index size: tokens, not documents |
| Cross-encoder (BERT-base) | Nothing | 10,700 ms per 1k passages | slow | Accuracy on a shortlist | Cannot scan a corpus |

#### F-14 RAG failure modes (L03 p.63)

| Retrieval-side | Reader-side | Loop-side |
|---|---|---|
| Recall ceiling: missing evidence limits the agent | Lost in the middle: position bias | Compounding error: early mistakes affect later decisions |
| Stale index: embeddings not updated | Distraction: similar but irrelevant content | No stopping rule: lack of clear conditions for finishing |
| Permission leak: using content the agent is not allowed to access | Evidence conflict: sources or knowledge conflict | Prompt injection: retrieved text steers the agent |

#### F-15 Retrieval metrics (L03 p.45-46)
Hit@k; Failed@k (= 1 − Hit@k); nDCG@k (graded relevance, log₂ rank discount, normalized by the ideal DCG); MRR@k (reciprocal rank of the first relevant passage, 0 if none in the top k); Recall@k (relevant passages found in the top k over all relevant passages).

#### F-16 Chunking and embedding design choices (L03 p.23-24)
- Embedding unit by type: static word; contextual token; passage chunk; multimodal; graph node or relation.
- Chunking families: fixed-size (100-500 tokens, 10-20% overlap); semantic (logical boundaries); context-enriched (metadata or summaries per chunk); AI-driven dynamic (LLM-detected breakpoints).
- Indexing enrichments: contextual retrieval (LLM-written per-chunk context); late chunking (document-level encoding, span pooling); hierarchical trees (RAPTOR); graphs (GraphRAG).

## 4. Gaps and coverage notes

- **Slide pages with missing figures.** L02 p.26 ("Transformers"), p.63 ("Linear Attention") and p.86 ("Bringing it together") rendered with a title and figure credit (DeltaNet Explained, Songlin Yang) but an empty figure area in both text extraction and PNG rendering, which suggests embedded animation or media. Their content was inferred from the surrounding build-up pages (L02 p.28-60, p.64-82, p.87).
- **Logistics and image-only pages.** L01 p.7 (guest-speaker screenshots: Terminal-Bench 4.0 and SWE-bench leaderboards), p.10 (office hours), p.14 (a figure on an AI learning penalty in secondary education) and p.15 (Anthropic RCT: AI-assisted learners scored 17% lower on a follow-up quiz, worst on debugging) were read. They are course-policy material and are not cataloged as agent concepts.
- **Approximate chart values.** Several numbers were read from chart images at moderate resolution and are marked "approx.":
  - L01 p.26-27 (capability curves), p.64 (HarnessAudit) and p.70 (collusion message volume).
  - L02 p.84 (RULER), p.103 (DCLM), p.137 (speculative decoding), p.142 (reasoning effort; no values recovered), p.146 and p.148 (sampling curves) and p.163-164 (OOLONG).
  - Values in tables were transcribed exactly.
- **Topics in the brief that S1-S3 barely cover.**
  - Tokenization is only a further-reading link (L02 p.23).
  - Provider prompt caching (APIs, pricing, cache TTLs) is not discussed. Only the KV-cache mechanism and the "add sequentially" rule appear (L02 p.168-169).
  - Context-window sizes of specific models are not given.
  - Kapoor-style holdouts are covered only by the reading, not the slides.
  - Later sessions cover several of these: S6 for observation masking and compaction, S13 for benchmark design.
- **Readings: Vaswani et al. and Katharopoulos et al.** Per the brief's scope, only the abstracts were fetched, plus the tables and figures the slides reproduce (Vaswani Tables 1-2 on L02 p.61-62; Katharopoulos Figure 1 on L02 p.83).
- **Readings: RAG, DPR and ColBERT.** Read from arXiv HTML full text (2005.11401v4, 2004.04906v3, 2004.12832v2) through a fetch tool that returns a model-written extraction of the page. Numbers were cross-checked against the slides where the slides reproduce them (L03 p.20, p.47-48, p.53-54) and agree. Some ColBERT ablation values exist only in a figure and were not recovered.
- **Readings: Kapoor et al.** Read from arXiv HTML through the main text, the conclusion and the start of Appendix B, about 100k of 144k characters. The remaining appendices were not read. The NovelQA cost multiplier is internally inconsistent in the paper (more than 20x cheaper in a table, a different figure in the text), so it is reported only qualitatively.
- **Readings: Zaharia et al., Weng and Rajasekaran et al.** Fetched in full through the same extraction tool. No direct page-level verification beyond that.
- **Papers cited on slides but not read.** ReAct, Reflexion, Du et al., Magentic-One, Toolformer, Gorilla, Generative Agents, Voyager, HAL, HarnessAudit, PrivacyLens, OOLONG, RULER, SWE-smith, Large Language Monkeys, Self-Consistency, SGLang, DSPy, RLM, the contextual-retrieval post, late chunking, RAPTOR, GraphRAG, Self-RAG, CRAG and Search-R1 are represented only by what the slides show.
- **Videos.** Lecture videos were not watched. Spoken content not on the slides is missing.
- **ELT-Bench specifics.** These were not consulted. Every ELT-Bench-specific statement beyond the project framing is marked "Assumption".
