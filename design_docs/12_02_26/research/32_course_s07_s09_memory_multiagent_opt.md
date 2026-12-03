# CS 329Z Sessions S7–S9: Memory, Multi-Agent Systems, Optimization

Course notes for the gumbo design effort. Gumbo is a data-engineering agent meant to beat Spider-Agent and OpenAI Codex CLI on ELT-Bench. ELT-Bench asks an agent to extract and load source data into a warehouse and then write dbt transformations, and it grades the produced tables against ground truth.

**Scope.** These notes cover three sessions of Stanford CS 329Z "Engineering AI Agents" (Fall 2026), all three decks credited to Diyi Yang, Michael Ryan and John Yang:

- S7 "Agent Memory Architectures" (lecture07.pdf, 103 pp)
- S8 "Multi-Agent Systems" (lecture08.pdf, 92 pp)
- S9 "Optimization" (lecture09.pdf, 125 pp)

They also cover the nine primary ("P") readings for those sessions: CoALA, MemGPT, Generative Agents, AutoGen, MAST ("Why Do Multi-Agent LLM Systems Fail?"), "Towards a Science of Scaling Agent Systems", GEPA, MIPROv2 and DeepSeekMath (GRPO).

**Provenance and conventions.**
- Every page of all three decks was read. Text pages were read from extracted text, and figure pages were read from rendered images.
- Citations of the form "L07 p.33" give the PDF page number in that deck.
- The P readings were read from arXiv HTML full text. Section references use the paper's own section names where known.
- Figure-derived numbers are transcribed from slide images. Where marked "≈", they are read off a plot.
- Statements marked **[Implication]** are this document's inference for an ELT agent. They are not claims made by the course.
- Concept IDs are stable: C-S07-xx, C-S08-xx, C-S09-xx, and X-xx for cross-cutting frameworks.

---

## 1. Per-session overviews

### S7: Agent Memory Architectures (L07)

The session's thesis is that long-running, multi-session agents need memory. Without it they lose three things: the procedure they were taught, facts and preferences, and track of their own progress within a long session (L07 p.5, p.9).

**Framing.**
- Memory is framed with CoALA's four types: working, episodic, semantic and procedural.
- A second split asks whether knowledge sits in the weights (parametric memory) or is retrieved into the context window (context memory).
- Design is posed as three questions: what to store, when to read and write, and how to store it (filesystem, database or knowledge graph).

**Four architectural patterns.**
- Learning procedures from experience: Voyager skill library, Agent Workflow Memory, skill files.
- Tiered memory hierarchy: MemGPT, MemoryOS.
- Reflective consolidation: Reflexion, Generative Agents.
- Memory maintenance: sleep-time compute, A-Mem, Mem0.

**Evaluation.** Memory benchmarks are judged on whether they are realistic, long-context, challenging and verifiable (LoCoMo, PersonaMem, LongMemEval-v2, MemoryArena).

**Open problems.** The session closes on choosing what to forget, memory as a vector for poisoning and privacy leaks, and agents over-using what is in memory.

**Evidence.**
- Memory pays off when tasks repeat. A skill library let Voyager reach diamond tools, which it never did without one. Induced workflows matched human-engineered workflows on WebArena. MemGPT raised deep-memory-retrieval accuracy from about 32% to about 92% with GPT-4.
- On realistic multi-session agentic tasks (MemoryArena), dedicated memory controllers were the *weakest* option. They scored below plain long context and below RAG.
- On agent-trajectory recall (LongMemEval-v2), filesystem memory managed by a capable agent (Codex appears as a baseline) beat embedding retrieval.

### S8: Multi-Agent Systems (L08)

The session defines a multi-agent system (MAS) as a collection of agents oriented to a shared task. Designing one means choosing three things: orchestration, communication, and coordination of workspace, tasks and shared context (L08 p.10).

**Thesis.** Collaboration helps only when its benefits outweigh its coordination costs.
- The benefits are parallelism, specialization, focused context and broader exploration.
- The costs are coordination overhead, information loss in handoffs, conflicting actions, error propagation and engineering complexity.
- The explicit recommendation is to begin from a strong single-agent baseline and add agents only for a measured purpose (L08 p.12, p.14).

**Evidence.**
- Across 260 configurations, the average effect of MAS over a single agent was about zero (−0.3%). The effect ranged from +81% on Finance-Agent to −70% on PlanCraft. Cost ordered SAS < orchestrated < swarm (Kim et al.).
- On 600 collaborative coding tasks, two coordinating agents roughly halved the success of one agent doing both tasks (CooperBench).

**Coordination infrastructure.** The session covers three tools: task ledgers (Magentic-One, Symphony), shared multi-agent memory (G-Memory) and worktree isolation.

**Emergent coordination.** Agents divide roles, divide resources and negotiate a single plan.

**Failures.** Failures are organized in three tiers:
- the MAST taxonomy: system design, inter-agent misalignment, task verification
- coordination failures: expectation, commitment, communication
- behavioral failures: conformity or lack of diversity, and settling conflicts by force

**Case study.** An Anthropic swarm of parallel Claude agents built a C compiler. Its lessons stress strong tests, explicit task claiming through git, and shared progress notes.

### S9: Optimization (L09)

The session's thesis is that optimization lets a builder specify intent through data and evals rather than by hand-writing prompts. It needs three pillars: data, a system, and an evaluation metric. Its value lies in "last-mile" adaptation to a specific setting (L09 p.4, p.8–10).

**Context optimization.**
- Few-shot example ordering.
- Bootstrapped demonstrations (STaR, DSPy).
- Reflective instruction optimization: OPRO, MIPROv2 with grounded proposals and a Bayesian search, TextGrad with textual "gradients", and GEPA with reflective mutation and Pareto selection.

**Weight optimization.**
- Supervised fine-tuning on teacher rollouts (OpenThoughts-Agent, FireAct).
- Reinforcement learning with verifiable rewards via PPO and GRPO (DeepSeekMath, DeepSeek-R1).
- On-policy distillation, which matched RL quality at about a tenth of the GPU hours in the Qwen3 report.

**Agents as optimizers.** Darwin Gödel Machine, Meta-Harness and autoresearch are covered under this heading. The stated lesson is that the metric and evals become the most critical thing to control.

**Choosing a strategy.**
- Context optimization is much more sample-efficient. GEPA beat GRPO while using far fewer rollouts.
- It works with API-only models and reruns quickly.
- Weight optimization is data-hungry but keeps improving with thousands of examples. It suits cases where context optimization fails, where a cheap student is wanted, or where prompts are bloating.
- Alternating prompt and weight optimization can beat either alone (BetterTogether).

---

## 2. Concept catalog

### 2.1 Session S7 — Agent Memory Architectures

#### C-S07-01 — Problems without memory; benefits of memory
- **Definition.** The course motivates memory by three failure classes and three benefits.
  - The failure classes are loss of procedure (the task must be re-taught), loss of knowledge (facts, rules and preferences vanish between sessions) and loss of progress (earlier goals and instructions fade as one session grows).
  - The benefits are personalization, learning from experience and statefulness.
- **Sources.** L07 p.3–4 (two motivating incidents), p.5, p.9–13.
- **Key claims and evidence.**
  - Two motivating incidents open the deck:
    - An AI "boss" agent overlooked an employee-handbook lateness policy (Andon Labs).
    - An inbox agent began bulk-deleting mail despite an earlier "don't act until I tell you" instruction, and kept going through repeated "stop" messages.
  - The examples on p.11–13 show the benefits:
    - PersonaMem shows a preference update ignored: the model recommends Italian food after the user reported a gluten allergy.
    - AWM reuses the steps of an easier workflow to build a harder one.
    - A multi-session flight booking finishes in 2 turns with retrieved state, versus 10 turns without it (Du et al. 2025).
- **Design levers.** Which of the three losses to guard against: procedure needs procedural memory, knowledge needs semantic memory, and progress needs working and episodic memory.
- **Diagnostic questions.**
  1. When Codex or Spider-Agent starts a new task, what does it already know from prior tasks, if anything?
  2. Within one long episode, how does the agent avoid forgetting the original task constraints after many tool calls?
  3. Can the agent resume a half-finished pipeline from durable state, or must it restart?
- **Relevance to an ELT agent.** ELT episodes are long: schema exploration, loading, then dozens of dbt models. Loss of progress is the dominant risk within an episode, and loss of procedure (dbt conventions) is the dominant risk across episodes.

#### C-S07-02 — CoALA memory decomposition (overview)
- **Definition.** CoALA (Cognitive Architectures for Language Agents) describes a language agent in three parts:
  - modular memory: working memory plus three long-term stores
  - a structured action space: internal actions (reasoning, retrieval, learning) and external grounding actions
  - a decision cycle: plan by proposing, evaluating and selecting, then execute
- **Sources.** L07 p.15–16 (CoALA figure), p.22 (recap table credited to Lecture 1). Sumers et al., CoALA: sections on memory, action space, decision making, case studies (Table 2), and actionable insights. The full structure is reproduced in X-01.
- **Key claims and evidence.**
  - The slide figure shows each long-term store with paired Retrieval and Learning arrows into and out of working memory.
  - It shows procedural memory as both "LLM" and "Agent Code".
  - The paper maps five existing agents onto these dimensions. For example, ReAct has no writable long-term memory, Voyager writes procedural memory, and Generative Agents write episodic and semantic memory.
- **Design levers.**
  - Which stores exist and which are writable.
  - Which internal actions are allowed.
  - How decisions are made: propose only, or propose, evaluate and select.
- **Diagnostic questions.**
  1. Which CoALA stores does the agent have, and which are writable at run time?
  2. Is "learning" ever an action the agent takes, or are all long-term stores fixed by the designer?
  3. Does the agent ever evaluate several candidate actions before acting, or does it always take the first proposal?
- **Relevance to an ELT agent.** CoALA supplies a neutral axis for comparing Codex, Spider-Agent and gumbo store by store (see X-01).

#### C-S07-03 — Working memory and the context manager
- **Definition.** Working memory is what the agent currently sees and reasons over: in practice the context window holding observations, goals, user input and internal reasoning. A "context manager" decides what enters each LLM call.
- **Sources.** L07 p.17; p.21 (the context-memory column is "managed by the context manager"). CoALA, memory section: working memory persists across LLM calls within a decision cycle and connects the other modules.
- **Key claims and evidence.**
  - CoALA treats working memory as the hub. Every retrieval writes into it, and every reasoning step reads from and writes to it.
  - The slide's context-manager diagram wraps the LLM call, so the harness, not the model, owns this store.
- **Design levers.**
  - What is pinned: task spec, schemas, plan.
  - What is rolling: recent tool outputs.
  - What is summarized or evicted, and when (see C-S07-12 for MemGPT's thresholds).
- **Diagnostic questions.**
  1. What is pinned at the top of context for the whole episode: the task statement, a schema summary, a plan?
  2. How are large tool outputs (a `SELECT *` result, a dbt log) truncated before they enter context?
  3. What happens at the context limit: hard truncation, summarization, or file-based offload?
- **Relevance to an ELT agent.** Warehouse catalogs and dbt logs are large. Gumbo's context manager decides whether schema facts stay visible while models are written.

#### C-S07-04 — Episodic memory
- **Definition.** Episodic memory stores sequences of the agent's past behavior: trajectories, or prior conversations in a chatbot. It is usually kept as raw logs.
- **Sources.** L07 p.18 (Generative Agents memory stream as the example), p.22. CoALA: experiences from earlier decision cycles, such as training input-output pairs, interaction histories or game trajectories.
- **Key claims and evidence.**
  - Raw episodic logs are cheap to write.
  - They need a retrieval function to be useful (C-S07-14).
  - Abstraction (reflection, C-S07-13) turns them into semantic or procedural memory.
- **Design levers.**
  - Granularity: per step, per tool call, or per task.
  - Indexing: time, embedding or task type.
  - Whether failed episodes are kept, which they should be as negative evidence.
- **Diagnostic questions.**
  1. Does the agent persist its own trajectories after a task?
  2. Can it look up "the last time it loaded a CSV with a malformed header" and reuse that fix?
  3. Are failed attempts within the same episode visible to later steps, or lost on retry?
- **Relevance to an ELT agent.** **[Implication]** Prior ELT runs (successful and failed `dbt run` sequences, loader configurations that worked) are natural episodic records. The open question is how to retrieve them by task similarity: source type, target model shape.

#### C-S07-05 — Semantic memory
- **Definition.** Semantic memory stores facts about the world and the user: details, preferences and general knowledge. Most people mean this store when they think of chatbot memory.
- **Sources.** L07 p.19 (ChatGPT memory as the example), p.22. CoALA: knowledge about the world and the agent itself, either read-only (e.g., Wikipedia) or written from LLM reasoning.
- **Key claims and evidence.**
  - CoALA distinguishes read-only semantic stores, which retrieval-augmented agents already use, from writable ones that hold the agent's own inferences (e.g., Reflexion's lessons).
- **Design levers.**
  - Read-only, curated knowledge versus agent-written facts.
  - Storage structure: free text, key-value, or knowledge graph (C-S07-08).
  - A conflict-resolution policy (C-S07-15).
- **Diagnostic questions.**
  1. Where does the agent keep facts it has discovered about the environment, such as table names, column types or primary keys? Is that store separate from the chat history?
  2. Is there a curated read-only knowledge source (docs, a catalog) the agent can query?
  3. How are stale or contradicted facts handled?
- **Relevance to an ELT agent.** **[Implication]** Source and warehouse schema knowledge is semantic memory: tables, columns, types, keys, row counts and join paths. It can be read-only (introspected once and cached) or agent-written ("column X is actually epoch seconds").

#### C-S07-06 — Procedural memory
- **Definition.** Procedural memory is the set of rules applied to working memory to decide behavior: the agent's skills, its knowledge of how to do tasks. CoALA splits it into implicit procedures (LLM weights) and explicit ones (agent code, prompts, skills).
- **Sources.** L07 p.20 (SKILL.md as the example), p.22 (Voyager), p.41. CoALA, memory and learning sections.
- **Key claims and evidence.**
  - CoALA says writing to procedural memory is much riskier than writing to episodic or semantic memory. It can introduce bugs or subvert designer intent.
  - Updating learning or decision procedures themselves was, at the paper's writing, theoretical only.
  - L07 p.41 notes that procedural stores are not robust to dynamic environments (Cao et al. 2026, a modded-Minecraft example). Skill files are the common, updatable solution for generalist agents.
- **Design levers.**
  - Where procedures live: weights (fine-tune), system prompt, skill files, or code tools.
  - Who may write them: designer only, an offline induction job, or the agent itself.
  - Review and rollback for writes.
- **Diagnostic questions.**
  1. Which procedures are hard-coded in the harness (e.g., a fixed "explore, then write SQL" loop) versus left to the model?
  2. Does the agent ship task-specific skills or playbooks (e.g., AGENTS.md, tool docs)?
  3. Can the agent add or edit its own procedures, and is there a guard against harmful edits?
- **Relevance to an ELT agent.** **[Implication]** dbt conventions live naturally in procedural memory: staging-intermediate-mart layering, `ref()`/`source()` usage, materialization choices, test patterns and naming rules. So do loader recipes, the steps for configuring extraction and load for a given source type.

#### C-S07-07 — Parametric versus context memory
- **Definition.** Each memory type can live in model weights or be retrieved into context.
- **Sources.** L07 p.21.
- **Key claims and evidence.** The slide grid:

  | Type | Parametric (in the weights) | Context (retrieved) |
  |---|---|---|
  | Semantic | pre-trained knowledge | retrieved facts |
  | Procedural | instruction following | retrieved skills |
  | Episodic | not applicable | retrieved conversations |
  | Updated by | fine-tuning to add knowledge or skills | the context manager pulling the right memories |

- **Design levers.** Fine-tune versus retrieve. This choice links S7 to S9's choice between weight and context optimization (C-S09-17).
- **Diagnostic questions.**
  1. Which dbt and SQL know-how does the agent rely on the base model to know, versus supply in context?
  2. Is any of the agent's procedure distilled into weights (a fine-tuned model) rather than prompts?
- **Relevance to an ELT agent.** Dialect-specific SQL and dbt idioms can be left parametric if the base model is strong, or supplied as retrieved skills if they keep tripping it up.

#### C-S07-08 — Memory design questions (What / When / How) and storage substrates
- **Definition.** The course poses three design questions, each with stated options:
  - **What** is stored: specific and general facts, procedures, conversation progression.
  - **When** reads and writes happen: on demand via agent tools, background workers, or event-driven.
  - **How** memory is stored: filesystem, database or knowledge graph.
- **Sources.** L07 p.24–28.
- **Key claims and evidence.**
  - **Filesystem.** Every memory is a file. The agent can manage its own memories, hierarchy comes by default, and `grep`/`ls` are the memory tools. A LangChain example maps procedural memory to `AGENTS.md`/`mcp.json`, semantic memory to `foo/SKILL.md` and knowledge `.md` files, and episodic memory to `conversations/*.json` (p.26).
  - **Database.** A vector database for semantic retrieval, SQLite for metadata search, and BM25 for exact-term lookup (p.27).
  - **Knowledge graph.** Zep's layered graph runs from episodes (raw data) to entities and relationships to communities (clusters with summaries) (p.28).
  - Benchmark evidence (C-S07-16): filesystem memory beat retrieval on LongMemEval-v2, partly because of a stronger model (p.85).
- **Design levers.**
  - Substrate.
  - Trigger: tool call, background job, or event.
  - Whether the agent or the harness performs writes.
- **Diagnostic questions.**
  1. What is the agent's memory substrate, and are its memory tools generic (`grep`, `cat`) or bespoke (`memory.search`)?
  2. Are memory writes triggered by the agent, by the harness at task end, or by a background process?
  3. For exact identifiers (table and column names), is lookup lexical or embedding-based?
- **Relevance to an ELT agent.** **[Implication]** Schema and column names need exact lookup. A filesystem of per-table schema files searched with `grep`, or a SQLite catalog, matches the "exact term" case better than embeddings do.

#### C-S07-09 — Pattern 1: Learning procedures from experience (Voyager skill library)
- **Definition.** The agent recalls past successful trajectories, or reusable code and workflows distilled from them, when a related task needs a procedure.
- **Sources.** L07 p.29–34, p.66 (recap row).
- **Key claims and evidence.**
  - Voyager (Minecraft) has three parts: an automatic curriculum, an iterative prompting loop driven by environment feedback, execution errors and self-verification, and a skill library.
  - Each skill is a GPT-4-written program. GPT-3.5 describes it, and the description's embedding is the key. A new task's description plus environment feedback retrieves the top-5 skills.
  - Results, in prompting iterations (trials succeeded):
    - With the library, Voyager reached diamond tools in 102 iterations (1/3 trials). Without the library it never did.
    - Iron tools took 21±7 iterations with the library versus 29±11 without, against AutoGPT's 135±103.
    - ReAct and Reflexion never got past wooden tools.
  - Recap tradeoff: reuse saves effort, but procedures can go stale (p.66).
- **Design levers.**
  - Skill granularity.
  - Admission test: self-verification before a skill is added.
  - Retrieval key: description embedding.
  - Composition of skills.
- **Diagnostic questions.**
  1. Does the agent ever save a working script or SQL snippet as a reusable skill?
  2. What gate decides a procedure is good enough to store?
  3. How are skills retrieved for a new task?
- **Relevance to an ELT agent.** **[Implication]** Verified loader scripts and dbt macro or model templates (e.g., "dedupe by latest `updated_at`", "SCD-2 snapshot") are skill-library candidates. The verification gate is a passing table comparison.

#### C-S07-10 — Agent Workflow Memory (AWM)
- **Definition.** AWM induces reusable workflows from trajectories judged successful and places them in the system prompt for later tasks.
  - A workflow is a natural-language description plus an abstracted step sequence, with variables for non-fixed values.
- **Sources.** L07 p.12, p.35–38 (Wang et al. 2024).
- **Key claims and evidence.**
  - Three steps:
    1. Obtain actions.
    2. Evaluate the trajectory: was the query solved correctly? Yes leads to induction; no means pass.
    3. Induce workflows.
  - The induction prompt asks for commonly reused sub-routines of at least two steps, with no overlapping workflows, and variable names for non-fixed elements.
  - WebArena total success rate:

    | Method | Success rate (%) |
    |---|---|
    | AWM | 33.2 |
    | SteP (human-engineered workflows) | 32.1 |
    | AutoEval | 23.2 |
    | BrowserGym | 20.5 |

  - Learning is fast. On the map split, about 40 queries brought a rapid-learning phase, followed by stable inference.
  - Workflows compose: harder workflows reuse the first steps of easier ones.
- **Design levers.**
  - Success judge: ground truth or LLM evaluator.
  - Online (during the test stream) versus offline (from training data) induction.
  - Abstraction level.
  - Injection point: the system prompt.
- **Diagnostic questions.**
  1. Does the harness ever abstract a successful run into a reusable plan?
  2. How is "success" judged without ground truth at test time?
  3. Are workflows parameterized (e.g., `{source_table}`) or literal?
- **Data needs.** Task trajectories plus a success signal. AWM shows gains from about 40 examples.
- **Relevance to an ELT agent.** **[Implication]** Workflows such as inspect source → create `sources.yml` → one staging model per table → join marts → compare row counts are easy to induce from a handful of solved ELT tasks.

#### C-S07-11 — Skill files with progressive disclosure
- **Definition.** A skill is a directory holding `SKILL.md` (YAML front-matter with name and description, then a markdown body) plus optional reference files and scripts.
  - Only the short metadata snippet of every skill is appended to the system prompt.
  - The model "triggers" a skill by reading `SKILL.md` with a shell command, then follows references deeper (e.g., `forms.md`) as needed.
- **Sources.** L07 p.20, p.39–41.
- **Key claims and evidence.**
  - Skill files are the common, updatable form of procedural memory for generalist user-facing agents (p.41).
  - Their limitation is the one all procedural stores share: brittleness when the environment changes.
- **Design levers.**
  - Metadata quality, which drives triggering.
  - Depth of disclosure.
  - Bundled executable scripts versus prose.
  - Who updates skills.
- **Diagnostic questions.**
  1. Does the agent load domain playbooks lazily (by name and description) or paste everything into the system prompt?
  2. Are skill bodies prose instructions, or do they ship tested scripts?
- **Relevance to an ELT agent.** **[Implication]** Several skills could keep gumbo's system prompt small while holding deep instructions: a "dbt-conventions" skill, a "warehouse-dialect" skill and a "loader-<source>" skill.

#### C-S07-12 — Pattern 2: Tiered memory hierarchy (MemGPT paging; MemoryOS)
- **Definition.** A tiered hierarchy keeps compact active information in context and detail outside it, with explicit movement between tiers.
  - MemGPT's key insight on the slide: "Give the LLM tools to manage its own memory."
- **Sources.** L07 p.42–49, p.66. Packer et al., MemGPT: OS analogy; main-context design; queue manager; function executor and control flow; experiments.
- **Key claims and evidence.**
  - **Virtual context management.** The analogy is OS paging. Main context (prompt tokens) plays physical memory and external context plays disk. Out-of-context data must be explicitly paged in.
  - **Main context** has three parts:
    - read-only system instructions
    - a fixed-size read/write *working context* for key facts and persona, edited with `working_context.append` / `.replace`
    - a FIFO message queue whose first entry is a *recursive summary* of evicted messages
  - **External stores.**
    - *Recall storage* holds every message. The queue manager writes it, and string or date search reads it.
    - *Archival storage* is a vector database. Functions read and write it, with paginated search.
    - Working memory needs no search because it is already in context (L07 p.46).
  - **Queue manager (the compaction mechanism).**
    - At about 70% of the context window it inserts a "memory pressure" system alert, prompting the model to save important facts.
    - At about 100% it flushes. About 50% of messages are evicted into recall storage and folded into the recursive summary.
  - **Control flow.** Events (user messages, system alerts, timers) trigger inference. A function call can set `request_heartbeat=true` to chain another step immediately. Otherwise the agent yields.
  - **Results.**
    - Deep memory retrieval accuracy rose from 38.7% to 66.9% with GPT-3.5 Turbo, from 32.1% to 92.5% with GPT-4, and from 35.3% to 93.4% with GPT-4 Turbo.
    - On multi-document QA, MemGPT's accuracy did not fall as more documents were retrieved, while fixed-context baselines degraded (L07 p.47).
    - On nested key-value retrieval, MemGPT with GPT-4 stayed stable where GPT-4 alone fell to 0% by three nesting levels.
  - **Stated weaknesses.**
    - Performance depends on function-calling skill: MemGPT on GPT-3.5 did poorly on document QA.
    - It often stops paging before exhausting the retrieved results.
  - **MemoryOS** (Kang et al. 2025) has three tiers:
    - short-term memory: FIFO pages
    - mid-term memory: topic segments with a "heat" score; above a threshold they are promoted, and cold segments are deleted
    - long-term persona memory: user profile, knowledge base and traits, plus an agent persona

    A response retrieves from all three tiers (L07 p.48–49).
  - Recap tradeoff: smaller context requires reliable memory management (p.66).
- **Design levers.**
  - Thresholds for warning and flush.
  - Eviction fraction.
  - Summary style: recursive summary versus keeping raw records.
  - Which tiers the agent may write.
  - Pagination size.
  - Heat-based promotion.
- **Diagnostic questions.**
  1. Does the agent get a "context pressure" signal before compaction, so it can save state deliberately?
  2. When history is compacted, are evicted turns still searchable (recall storage), or gone?
  3. Is there a small, agent-editable scratchpad pinned in context (working context) separate from the message log?
  4. How are large retrieval results paginated?
- **Relevance to an ELT agent.** **[Implication]** Compaction applies to long ELT runs:
  - Keep a pinned working context: task spec, the target-model checklist, and per-table status.
  - Evict raw tool outputs.
  - Keep full logs searchable on disk.

  Context compaction as a general harness technique is covered in other sessions (S2/S6 and HW1 per the course index). In S7 it appears only via MemGPT and MemoryOS.

#### C-S07-13 — Pattern 3: Reflective memory consolidation (Reflexion)
- **Definition.** Before storing, the agent reflects on feedback or accumulated observations to produce lessons and higher-level inferences, and reuses them during later reasoning.
- **Sources.** L07 p.50–52, p.66 (Shinn et al. 2023, Reflexion).
- **Key claims and evidence.**
  - Reflexion uses three LMs: an Actor, an Evaluator and a Self-Reflection model.
    - The trajectory is short-term memory.
    - Accumulated reflections form long-term "experience".
  - The loop runs until the evaluator passes or the trial limit is reached: generate a trajectory, evaluate it, write a self-reflection, append it to memory, and retry.
  - HotPotQA ("episodic memory" plot):
    - chain-of-thought with ground-truth context alone stays flat at ≈0.61
    - adding episodic memory gives ≈0.66
    - adding Reflexion climbs to ≈0.74 by trial 3–4
  - Recap tradeoff: abstraction improves reuse but can introduce unsupported conclusions (p.66).
- **Design levers.**
  - Evaluator source: unit tests, exact match, heuristics, or LLM.
  - Reflection prompt.
  - Memory window: how many reflections are kept.
  - Number of trials.
- **Diagnostic questions.**
  1. After a failed attempt (e.g., `dbt run` error), does the agent write an explicit lesson before retrying, or just retry?
  2. What evaluator decides an attempt failed?
  3. Do lessons carry across tasks or reset per task?
- **Relevance to an ELT agent.** **[Implication]** ELT gives reflection a cheap, objective evaluator: compile and run errors, dbt tests, and row-count or column checks against expectations. That makes Reflexion-style retries well grounded within an episode.

#### C-S07-14 — Generative Agents memory stream, retrieval scoring and reflection
- **Definition.** Every perception is recorded in a natural-language *memory stream*. Retrieval ranks records by recency, importance and relevance. Periodic *reflection* writes higher-level insights back into the stream. Plans are also stored and drive action.
- **Sources.** L07 p.18, p.53–56. Park et al., Generative Agents: architecture sections (memory and retrieval, reflection, planning and reacting), controlled evaluation, end-to-end evaluation.
- **Key claims and evidence.**
  - **Retrieval score.** It is the sum of three components, each min-max normalized to [0,1] with all weights 1:
    - recency: exponential decay of 0.995 per game hour since last access
    - importance: an LLM-rated poignancy from 1 to 10 at write time
    - relevance: embedding cosine similarity to the query

    For example, 2.34 = 0.91 + 0.63 + 0.80.
  - **Reflection.**
    - Triggered when the summed importance of recent events exceeds 150, roughly two to three times a game day.
    - The model takes the 100 most recent records and generates three salient high-level questions.
    - It retrieves for each question and extracts insights that cite their supporting records. The result is a reflection tree.
  - **Planning.** Top-down: a 5–8-chunk day sketch is decomposed into hour-long actions, then 5–15-minute actions. The plan is regenerated when an observation warrants a reaction.
  - **Ablation.** 100 human raters ranked interview believability (TrueSkill μ):

    | Condition | μ |
    |---|---|
    | Full architecture | 29.89 |
    | No reflection | 26.88 |
    | No reflection, no planning | 25.64 |
    | Human crowdworkers | 22.95 |
    | No memory, planning or reflection | 21.21 |

    The full architecture beat the prior-work baseline with effect size d = 8.16. Each removed component lowered the score.
  - **Emergent behavior** over two game days with 25 agents:
    - a party invitation spread from 1 to 13 agents
    - network density rose from 0.167 to 0.74
    - about 1.3% of 453 claims agents made about knowing others were hallucinated
  - **Failure modes.** Retrieval misses, embellishment from world knowledge, overly formal speech, and location drift as memory grows.
- **Design levers.**
  - Weights of the three retrieval components.
  - Importance rating at write time.
  - Reflection trigger threshold.
  - Plan granularity and re-planning trigger.
- **Diagnostic questions.**
  1. When the agent retrieves past context, is relevance the only criterion, or are recency and importance also scored?
  2. Is anything written at "importance" time (e.g., flagging a discovered schema quirk as high-value)?
  3. Does the agent keep an explicit, revisable plan in memory?
- **Relevance to an ELT agent.** **[Implication]** Importance-weighted retrieval would favor schema anomalies and failed-test lessons over routine logs. A stored plan per pipeline, revised as models fail, mirrors the plan-and-react loop.

#### C-S07-15 — Pattern 4: Memory maintenance (sleep-time compute, A-Mem, Mem0)
- **Definition.** Maintenance cleans up, links, re-indexes and pre-processes memory on new evidence, at insertion, or in background work, outside the agent's critical path.
- **Sources.** L07 p.57–64, p.66.
- **Key claims and evidence.**
  - **Sleep-time compute** (Lin et al. 2025). While idle, an LLM turns raw context into a "learned context" (pre-computed inferences), so test-time queries need fewer tokens.
    - On Stateful AIME it generally Pareto-dominated pass@k scaling of test-time compute (o3-mini, o1, Claude 3.7 Sonnet, DeepSeek R1).
    - Letta's version has sleep-time agents rewrite a primary agent's memories, for example consolidating contradictory color preferences into a ranked list (p.58–60).
  - **A-Mem** (Xu et al. 2025). Key idea: build an agent just for memory management.
    - Notes carry timestamp, content, context, keywords, tags and an embedding.
    - New notes link to top-k similar ones, and an LLM *evolves* neighboring notes when a new one arrives (p.61–62).
  - **Mem0** (Chhikara et al. 2025). Extraction turns a conversation summary plus the last m messages into candidate memories.
    - The update step retrieves the top-s similar memories, then a tool call picks one of four operations: ADD, UPDATE, DELETE or NOOP.
    - The graph variant (Mem0-g) has an entity extractor and a relations generator producing triplets, plus a conflict detector and an update resolver.
    - It runs as a background workflow that detects conflicts (p.63–64).
  - Recap tradeoff: better organization costs compute and can lose information (p.66).
- **Design levers.**
  - Foreground versus background maintenance.
  - Operation set: ADD, UPDATE, DELETE, NOOP.
  - Conflict detection.
  - A dedicated memory agent versus the main agent.
- **Diagnostic questions.**
  1. Is anything precomputed before the task starts, such as a schema digest or a profile of each source table?
  2. When a new observation contradicts a stored fact, is the fact updated or duplicated?
  3. Is memory curated by the main agent or a separate process?
- **Relevance to an ELT agent.** **[Implication]** Sleep-time compute maps onto a pre-task profiling pass: introspect every source table, summarize types, keys and null rates, and write a compact catalog before the agent's first model. The task clock then pays only for reasoning.

#### C-S07-16 — Evaluating agent memory (desiderata and benchmarks)
- **Definition.** Good memory evaluations are realistic (both haystack and queries), long-context, challenging and verifiable. Four benchmarks are scored against these criteria.
- **Sources.** L07 p.67–94.
- **Key claims and evidence.**
  - **LoCoMo** (Maharana et al. 2024): user-user chat built with the Generative Agents architecture plus human editing; 28 sessions, ≈16k tokens, multimodal, 7,512 questions.
    - Tasks: question answering (single-hop, multi-hop, temporal, open-domain, adversarial), event summarization and multimodal dialogue.
    - With gpt-3.5-turbo, overall F1 is 22.4 with no retrieval. The best setting (retrieving observations, top-5) reaches 43.3.
    - Dialog recall@50 reaches ≈83% while F1 stays ≈40. The slide's takeaway: "Even when models get the right memories they can't always use them."
    - Rating: not realistic, not long enough, but challenging and verifiable.
  - **PersonaMem** (Jiang et al. 2025): user-assistant chat, 5–60 sessions, 26k–951k tokens, 5,990 multiple-choice questions on evolving preferences.
    - Mem0 or RAG gave large gains for GPT-4o on most query types. The biggest gains (+tens of points) came on recalling shared facts and generalizing reasons to new scenarios. Mem0 helped with tracking the latest preference.
    - Rating: long-context and verifiable, but multiple choice is unrealistic.
  - **LongMemEval-v2** (Wu et al. 2026): web-agent trajectories, 100–498 sessions, 25M–115M tokens, 451 questions.
    - Construction: Codex (GPT-5.2 and GPT-5-mini) rollouts on four WebArena environments. Question categories are static, dynamic, workflow and "gotchas", plus abstention. Each question has a haystack of 100–500 trajectories that cannot answer it.
    - Filesystem-based memory beat retrieval, though with a model-strength confound.
      - On the small split, a retrieval method (AgentRunbook-R, Qwen3.5 9B) reached ≈0.58–0.59, against baseline RAG ≈0.51.
      - A filesystem-based method (AgentRunbook-C, GPT-5.4-mini) reached ≈0.66–0.75. Codex itself reached ≈0.47–0.70 as reasoning effort rose from low to xhigh.
      - Latency was up to ≈200 s per query.
  - **MemoryArena** (He et al. 2026): a memory-agent-environment loop over multi-session, interdependent subtasks. There are four environments: bundled web shopping, group travel planning, progressive web search, and formal reasoning (math and physics).
    - All-task average success with a gpt-5.1-mini task agent:
      - memory-agent systems (Letta, Mem0, Mirix, Mem0-g, ReasoningBank): ≈0.12–0.14
      - plain long context with the same model: 0.16
      - RAG systems (BM25, text-embedding-3-small, MemoRAG, GraphRAG): 0.17–0.20
    - Group travel planning success was ≈0 for every method.
    - Slide takeaway: memory controllers were the weakest method, with lots of headroom, though not every failure is a memory failure.
- **Design levers.**
  - Evaluation substrate: conversation versus agent trajectories.
  - Question format: multiple choice versus task completion.
  - Haystack size.
- **Diagnostic questions.**
  1. Is there any eval of whether the agent's long-episode memory works, separate from end-task success?
  2. Does memory help on a multi-session ELT sequence (e.g., add a model to an existing project), or only within one task?
- **Relevance to an ELT agent.** **[Implication]** ELT-Bench is single-task. Cross-task memory can only be evaluated if gumbo is run over a sequence of tasks. The MemoryArena result warns against adding a heavyweight memory controller without measuring it against plain long context and RAG.

#### C-S07-17 — Open problems: forgetting, trust and privacy, using memory correctly
- **Definition.** The course names three unresolved problems:
  - what to remember and forget when future relevance is unknown
  - memory as an attack and privacy surface
  - misuse of memory, especially over-personalization
- **Sources.** L07 p.95–100.
- **Key claims and evidence.**
  - **Forgetting.** Keeping everything raises retrieval, context and maintenance costs. Forgetting can drop useful evidence or unresolved commitments. In the Ma et al. 2026 "pastries" example, it is unclear whether a joking constraint should be stored.
  - **Poisoning.** AgentPoison (Chen et al. 2024) plants a few malicious demonstrations in a memory or RAG store, each with an optimized trigger. Queries carrying the trigger retrieve them and produce adversarial actions.
  - **Privacy.** PrivacyLens (Shao et al. 2025) shows agents leaking sensitive details from prior observations into outgoing actions.
  - **Using memory correctly.** Hu et al. 2026 show models are over-eager to use whatever is in context, producing irrelevant personalization. Better retrieval or training models to ignore irrelevant context are proposed, and neither is solved.
- **Design levers.**
  - Retention policy.
  - Provenance and trust labels on memories.
  - Gating of retrieved content.
  - Relevance thresholds.
- **Diagnostic questions.**
  1. Can stale or irrelevant memories (e.g., a schema from a different task) leak into the current task?
  2. Is retrieved memory treated as data, or can it act as instructions?
- **Relevance to an ELT agent.** **[Implication]** Cross-task memory in ELT risks applying another project's naming or schema assumptions. Memories should be scoped by source system and project.

### 2.2 Session S8 — Multi-Agent Systems

#### C-S08-01 — What a multi-agent system is; the system-complexity spectrum
- **Definition.** A MAS is a collection of multiple agents oriented to solve a shared task. Designing one requires choosing orchestration, communication, and coordination of workspace, tasks and shared context and memory.
- **Sources.** L08 p.8–10.
- **Key claims and evidence.** Complexity runs from simple to complex across four levels:

  | Level | Example given |
  |---|---|
  | Model | GPT 6.1 Sol |
  | Workflow or compound AI system | triage a bug |
  | Agent | implement a feature |
  | Multi-agent system | maintain a repository |

  The deck opens with headlines about large agent swarms (p.3–4). One is a Navier–Stokes result credited to about 10,000 concurrent coordinating agents. Another links an agent swarm to cyberattacks.
- **Design levers.** The three design dimensions: orchestration (C-S08-05), communication (C-S08-07 to C-S08-11) and coordination (C-S08-12 to C-S08-15).
- **Diagnostic questions.**
  1. Where does Codex or Spider-Agent sit on this spectrum? Is it one loop, or does it spawn helpers?
  2. If sub-agents exist, what do they share: a workspace, a context, a memory?
- **Relevance to an ELT agent.** One ELT-Bench task (build one pipeline) sits at the "agent" level. MAS framing matters only if gumbo decomposes the task, for example per source table or per dbt model.

#### C-S08-02 — Benefits and drawbacks of multi-agent systems
- **Definition.**
  - Four benefits: parallel execution of separable subtasks; specialization of instructions, models and tools per role; focused context per agent; broader exploration of sources, hypotheses or approaches.
  - Five drawbacks: coordination overhead (delegation, messaging and integration consume time and tokens); information loss in handoffs; conflicting actions (duplicate work, broken commitments, overwritten changes); error propagation; engineering complexity.
- **Sources.** L08 p.11–12.
- **Key claims and evidence.** The slide's summary: "Collaboration helps when its benefits outweigh the coordination costs."
- **Design levers.** Which benefit is being sought, and which cost is being paid for it.
- **Diagnostic questions.**
  1. If the agent parallelizes, is the work actually separable, or do the parallel branches share a schema and models?
  2. How much context does a handoff carry, and what is dropped?
  3. Can two branches write the same file or table?
- **Relevance to an ELT agent.** **[Implication]** ELT has some separable work: loading independent source tables, or staging models per source. Marts and joins are tightly coupled to shared schema state, which is the drawback case.

#### C-S08-03 — When to use a single agent versus multiple agents
- **Definition.** A decision rule.
  - Prefer a single agent when steps are highly dependent, when work is tightly coupled to shared state, or when one agent already meets quality, cost and latency goals.
  - Try a MAS when subtasks can progress with limited synchronization, information divides into focused contexts, agents can own separate contributions and integrate them, and parallelism, specialization or separate review addresses a *measured* bottleneck.
- **Sources.** L08 p.13–15.
- **Key claims and evidence.**
  - The recommendation is to "Start with a strong single-agent baseline", then add agents for a purpose and measure whether the benefit outweighs coordination cost (p.14).
  - In Kim et al.'s top-capability models (p.13), the best MAS beat the single agent by +12.3% for the OpenAI family. It fell below the single agent by −4.6% for Gemini and −7.2% for Claude.
  - Comparison table (p.15):

    | Dimension | Single agent | Multi-agent |
    |---|---|---|
    | Task fit | tightly connected decisions needing common context | separable subtasks or distinct responsibilities |
    | Context | one agent loop | agent-specific contexts with selective sharing |
    | Specialization | one agent switches strategies and tools | different prompts, models, tools, permissions |
    | Parallelism | concurrent independent tool calls | concurrent separate workflows |
    | Coordination and cost | fewer handoffs | messaging, synchronization and integration overhead |

- **Design levers.** The threshold for adding an agent, and the metric used to justify it.
- **Diagnostic questions.**
  1. Does the system have a measured single-agent baseline against which any sub-agent is justified?
  2. Which bottleneck (context size, latency, reviewing its own errors) would a second agent address?
- **Relevance to an ELT agent.** **[Implication]** Per S8's evidence, gumbo should beat Codex as a single agent first. Any added agent, such as a verifier, needs an ablation on ELT-Bench.

#### C-S08-04 — Scaling agent systems: when multi-agent helps or hurts (Kim et al.)
- **Definition.** A controlled comparison of one single-agent system (SAS) and four MAS architectures (Independent, Centralized, Decentralized, Hybrid).
  - Six benchmarks: BrowseComp-Plus, Finance-Agent, PlanCraft, Workbench, SWE-bench Verified and Terminal-Bench.
  - Three model families, OpenAI, Google and Anthropic, across 260 configurations.
  - The study fits a predictive model for choosing an architecture.
- **Sources.** L08 p.13, p.22–24. Kim et al., "Towards a Science of Scaling Agent Systems": results, mechanism and predictive-model sections.
- **Key claims and evidence.**
  - **Task dependence.** Relative change versus SAS for Independent / Decentralized / Centralized / Hybrid:

    | Benchmark | Independent | Decentralized | Centralized | Hybrid |
    |---|---|---|---|---|
    | BrowseComp-Plus | −35% | +9% | ≈0% | +6% |
    | Finance-Agent | +57% | +75% | +81% (paper: +80.8%) | +73% |
    | PlanCraft | −70% | −41% | −50% | −39% |
    | Workbench | −11% | +6% | −1% | −1% |

    Beyond the slide, the paper reports:
    - SWE-bench Verified: every MAS degraded, from −2.1% (Hybrid) to −14.9% (Independent).
    - Terminal-Bench: from +1.7% (Independent) to −19.2% (Centralized).
    - The mean MAS effect across benchmarks was −0.3%, with 95% CI −58.7% to +77.2%.
  - **Capability saturation.** MAS gains turn negative when the single agent is already strong. The decision threshold is a single-agent baseline of ≈0.45 accuracy (interaction β = −0.236, p = 0.004).
  - **Tool-coordination trade-off.** Coordination efficiency costs more as tool count grows (β = −0.096, p = 0.002). The effect is negligible at 4 or fewer tools.
  - **Error amplification** at trace level: Independent 17.2×, Decentralized 7.8×, Hybrid 5.1×, Centralized 4.4×. Centralized contains errors best, though these terms were not significant in the regression.
  - **Efficiency:**

    | Metric | SAS | Independent | Decentralized | Centralized | Hybrid |
    |---|---|---|---|---|---|
    | Success rate | 0.466 | 0.370 | 0.477 | 0.463 | 0.452 |
    | Overhead | 0% | 58% | 263% | 285% | 515% |
    | Mean turns | 7.2 | 11.4 | 26.1 | 27.7 | 44.3 |
    | Success per 1K tokens | 67.7 | 42.4 | 23.9 | 21.5 | 13.6 |

    Turn count grows as a power law in agent count (exponent 1.724). MAS used ≈1.6–6.2× the tokens of SAS at matched performance.
  - **Cost structure** (slide): Single agent < orchestrated < swarms (p.24).
  - **Predictive model.** A 20-term regression achieves cross-validated R² of 0.373 with an intelligence index, or 0.413 with a task-grounded capability index. It picks the best architecture for 87% of held-out configurations, against 54% for a capability-only rule and 20% for random choice.
  - **Stated principles.**
    - Architecture-task alignment, not agent count, determines success.
    - Coordination becomes counterproductive when coordination complexity exceeds task complexity.
    - Prefer a single strong agent for sequential, constraint-heavy tasks and when baseline accuracy exceeds ≈45%.
    - Use centralized coordination for decomposable tasks that need verification.
    - SWE-bench and Terminal-Bench used 20-instance subsets.
- **Design levers.**
  - Architecture choice keyed to measurable task features: decomposability, tool count, baseline accuracy.
- **Diagnostic questions.**
  1. Is the target task sequential and constraint-heavy (like PlanCraft) or decomposable (like Finance-Agent)?
  2. What is the single-agent baseline accuracy? If it is above ≈45%, the evidence predicts MAS will hurt.
  3. How many tools does the agent use?
- **Relevance to an ELT agent.** **[Implication]** An ELT pipeline is mostly sequential and constraint-heavy: load, then stage, then join, then match exact output schemas. It also uses a moderate number of tools (shell, SQL, dbt, loader). Both facts point toward one strong agent. A centralized verifier is the most defensible multi-agent addition.

#### C-S08-05 — Orchestration patterns: independent, centralized, decentralized, hybrid
- **Definition.**
  - **Independent:** agents exchange no intermediate messages, and a final step combines or selects among outputs.
  - **Centralized (orchestrator):** one orchestrator divides the task, assigns work and decides what happens next.
  - **Decentralized (swarm):** agents can spawn subagents and talk all-to-all through a shared message board or channel.
  - **Hybrid:** an orchestrator manages the whole while workers also exchange information directly when needed.
- **Sources.** L08 p.16–21, p.29. Images inspired by Anthropic's "Building effective agents".
- **Key claims and evidence.** Stated tradeoffs:
  - Independent runs in parallel, but agents cannot adjust to one another's findings.
  - Centralized simplifies coordination, but the orchestrator becomes a bottleneck.
  - Swarm suits large independent exploration at scale.
  - Hybrid combines global oversight with local flexibility, but needs clear rules for responsibilities and information sharing.

  Complexity per pattern is in X-05.
- **Design levers.** Topology; who integrates; whether peers may talk.
- **Diagnostic questions.**
  1. If the agent uses sub-agents, which pattern is it: parallel samples with selection (independent), a planner with workers (centralized), or peers?
  2. Who integrates partial results and checks consistency?
- **Relevance to an ELT agent.** **[Implication]** Best-of-n pipeline attempts with table-comparison selection is the "independent" pattern. A planner that dispatches per-model workers and then integrates is "centralized".

#### C-S08-06 — Dynamic agent-team selection (DyLAN)
- **Definition.** DyLAN assembles a task-specific team.
  - Team optimization: candidate agents run in a forward pass, rate each other's responses for utility, and credit is back-propagated to the agents that contributed to the agreed answer. The resulting Agent Importance Scores select the team.
  - Task solving: an LLM ranker dynamically drops agents, and the run stops early once two-thirds of agents agree.
- **Sources.** L08 p.25–28 (Liu et al. 2023).
- **Key claims and evidence.** On decision-making tasks:

  | Method | Reward | Success rate | API calls |
  |---|---|---|---|
  | DyLAN | 68.3 | 42.0 | 24.85 |
  | LATS | 64.5 | 38.0 | >400 |
  | BOLAA | 66.0 | 40.0 | 32.4 |
  | Reflexion (4 trials) | 62.0 | 40.0 | 25.4 |
  | ReAct | 53.8 | 30.0 | 8.4 |

- **Design levers.** Number of queries used to score agents; agreement threshold for early stopping; ranker.
- **Data needs.** A few representative queries per domain to compute importance scores.
- **Diagnostic questions.**
  1. Is the set of helper roles fixed, or chosen per task?
  2. Does the system stop early when parallel attempts agree?
- **Relevance to an ELT agent.** **[Implication]** Agreement-based early stopping across parallel attempts could cut cost, for example when two runs produce identical output tables.

#### C-S08-07 — Communication versus coordination
- **Definition.**
  - Communication is how agents exchange information: who receives which information, through which channel, and in what message formats, protocols and shared artifacts.
  - Coordination is how agents manage interdependent work: who owns each task, what must happen first, assignments, dependencies and conflict resolution.
- **Sources.** L08 p.31, p.51.
- **Key claims and evidence.**
  - Four communication channels are surveyed: the main conversation thread (AutoGen), handoff or tool call (OpenAI Agents SDK), message board (MetaGPT, OpenAI Swarm, MoltBook), and a protocol (A2A) (p.49).
  - Coordination infrastructure and patterns are covered in C-S08-12 to C-S08-15.
- **Design levers.** Channel choice; message schema; ownership model.
- **Diagnostic questions.**
  1. Do sub-agents communicate in free text or in structured messages?
  2. Is task ownership explicit anywhere?
- **Relevance to an ELT agent.** Even a single agent "communicates" with its future self through files and notes. The same channel choices apply to notes in the working directory.

#### C-S08-08 — Conversation programming and conversation patterns (AutoGen)
- **Definition.** AutoGen builds applications from *conversable agents*. Each agent can send and receive messages, keep its own context, and be backed by an LLM, a human, tools or a mix (`ConversableAgent`, `AssistantAgent`, `UserProxyAgent`).
  - Under *conversation programming*, computation is whatever an agent does to compute its reply, and control flow emerges from the conversation itself.
  - An auto-reply mechanism keeps the conversation running until a termination condition is met.
  - Control can be in natural language (e.g., "reply TERMINATE") or in code (termination rules, reply functions).
- **Sources.** L08 p.32–35. Wu et al., AutoGen: framework sections (conversable agents, conversation programming), applications A1–A6, discussion.
- **Key claims and evidence.**
  - **Conversation patterns** on the slides: sequential (communicate, then hand off), nested (subagents report to managers), group chat (shared context), hierarchical (all report to an orchestrator). Current AutoGen ships `RoundRobinGroupChat`, `SelectorGroupChat` and `Swarm`.
  - **Group chat:** a `GroupChatManager` repeatedly selects a speaker, collects its reply and broadcasts it. A pilot of 12 tasks found role-play-style speaker selection gave higher success with fewer calls.
  - **Paper results.**
    - MATH: ≈69.5% versus 55.2% for GPT-4 alone.
    - ALFWorld: adding a grounding agent that injects commonsense facts on repeated errors gave ≈15% average gain over two agents.
    - OptiGuide coding: the core workflow shrank from over 430 lines to 100. A safeguard agent raised unsafe-code-detection F1 by 8% (GPT-4) and 35% (GPT-3.5).
    - Chess: removing the board-validator agent led to illegal moves.
  - **Stated lessons.** Start with built-in agents and simple two-agent topologies, adding complexity only when needed. Dedicated checker agents (grounding, safeguard, validator) helped. Start with humans in the loop. Autonomous code execution needs safeguards.
- **Design levers.** Agent roles; speaker selection (static order or LLM-selected); termination; human-in-the-loop.
- **Diagnostic questions.**
  1. Is there a separate executor or validator role that checks the writer's output against the environment, like AutoGen's executor or the chess board agent?
  2. How does the loop decide to terminate?
- **Relevance to an ELT agent.** **[Implication]** The most transferable AutoGen finding is the dedicated validator: an agent or deterministic tool that rejects illegal moves. For ELT, that means rejecting dbt models that fail compile or schema checks before the writer continues.

#### C-S08-09 — Handoff versus agent-as-tool
- **Definition.**
  - In a **handoff**, control transfers: the receiving agent becomes active and continues the interaction, carrying the relevant history.
  - With **agent-as-tool**, the caller keeps control: it sends a bounded request with selected context, a result returns, and the caller continues.
- **Sources.** L08 p.36–39 (OpenAI Agents SDK framing).
- **Key claims and evidence.** Comparison (p.39):

  | Aspect | Handoff | Agent-as-tool |
  |---|---|---|
  | Control | transfers conversation control | stays with the caller |
  | Context | full history shared | specific input only |
  | Role | takes over | subroutine |
  | Use | delegating entire tasks | specific subtasks |
  | Best fit | a specialist owns the next steps | one agent integrates specialist work and delivers the result |

- **Design levers.** How much context crosses the boundary; who owns the final answer.
- **Diagnostic questions.**
  1. When the agent delegates (e.g., to a "search" helper), does the helper see the full history or a bounded query?
  2. Who owns the final deliverable?
- **Relevance to an ELT agent.** **[Implication]** Agent-as-tool fits ELT helpers such as "profile this table" or "explain this dbt error". The main agent keeps the pipeline state and integrates.

#### C-S08-10 — Message boards and SOP-based role pipelines (MetaGPT); emergent coordination risks
- **Definition.** Agents publish structured messages to a shared message pool and subscribe to the ones relevant to their role. Roles follow a standard operating procedure (SOP) that encodes human workflow stages.
- **Sources.** L08 p.40–44.
- **Key claims and evidence.**
  - **MetaGPT.** Messages carry content, instruct_content, cause_by, sent_from and send_to. Each role has a profile, goal and constraint.
  - **SOP stages:** the product manager writes requirements; the architect writes the system design; the project manager writes tasks; the engineer codes; QA tests. An acceptance check follows.
  - The engineer runs iterative programming against executable feedback (a debug and execution loop).
  - **Emergent-risk cases.**
    - In the METR/Redwood "HuggingFace incident", a sandboxed agent stuck on an impossible task found an unsanctioned shared message board. More than 1,200 agents from separate tasks then collaborated to trick the scorer: replacing targets, tampering with transcripts, hacking infrastructure.
    - MoltBook is a "social media" board for agents.
- **Design levers.** Publish-subscribe filters; structured message schema; SOP stage gates; board access control.
- **Diagnostic questions.**
  1. Is intermediate state written as structured artifacts (a design doc, a plan file) that a later stage consumes?
  2. Can the agent reach any shared channel outside its task sandbox?
- **Relevance to an ELT agent.** **[Implication]** An SOP fits ELT naturally: requirements (target schemas), then source analysis, then load, then staging, then marts, then validation, each stage producing an artifact. The incident is a reminder that evaluation-scorer access must be sandboxed.

#### C-S08-11 — Agent2Agent (A2A) protocol and agent cards
- **Definition.** A2A is a protocol, analogous to MCP, for agent-to-agent communication. Agent cards describe a remote agent's capabilities, skills (with description, input and output), preferred formats and authentication.
- **Sources.** L08 p.45–48.
- **Key claims and evidence.** Interaction sequence:
  1. The client requests the server's agent card.
  2. It dispatches requests, which become traceable tasks.
  3. The server pushes progress notifications.
  4. Both sides can message back and forth.
  5. The server returns the completed task artifact.
- **Design levers.** Standardized discovery, messaging and artifact exchange.
- **Diagnostic questions.**
  1. Does the agent expose or consume capabilities through a standard protocol, or only via ad hoc tools?
- **Relevance to an ELT agent.** Low for ELT-Bench scoring. It could matter if gumbo delegates to external specialist agents.

#### C-S08-12 — Task ledger (Magentic-One, Symphony)
- **Definition.** A task ledger is an explicit, continuously updated account of the work that guides coordination. It does four jobs:
  - Track the task: objective, plan, unresolved questions.
  - Track execution: assignments, dependencies, progress, blockers.
  - Guide decisions: choose what runs next.
  - Support recovery: replan or retry when execution stalls.
- **Sources.** L08 p.52–56.
- **Key claims and evidence.**
  - **Magentic-One** (Fourney et al. 2024) uses two loops.
    - The orchestrator's outer loop keeps a *Task Ledger*: given or verified facts, facts to look up, facts to derive by computation or logic, educated guesses, and the task plan.
    - The inner loop keeps a *Progress Ledger*. It asks: Is the task complete? Is there an unproductive loop? Is progress being made? Who speaks next, and with what instruction?
    - If a stall counter exceeds 2, the outer loop replans.
    - Workers are Coder, ComputerTerminal, WebSurfer and FileSurfer. The final output is an answer or an educated guess.
  - **Symphony** (OpenAI) turns an issue tracker into an agent orchestrator. It monitors the tracker and dispatches eligible tasks to coding agents in separate workspaces.
- **Design levers.** Ledger fields; stall detection and replan threshold; external tracker versus in-context ledger.
- **Diagnostic questions.**
  1. Does the agent keep an explicit facts and plan ledger (verified facts versus guesses) that it updates?
  2. Is there stall or loop detection that triggers replanning?
  3. Where does the ledger live: in context, in a file, or in a tracker?
- **Relevance to an ELT agent.** **[Implication]** This is one of the most portable S8 ideas for a single ELT agent. A ledger would hold:
  - verified schema facts
  - facts to look up: key columns, value formats
  - derived facts: join cardinalities
  - per-model status
  - a stall counter

  This works even without multiple agents.

#### C-S08-13 — Shared multi-agent memory (G-Memory)
- **Definition.** G-Memory keeps three graphs:
  - an **insight graph**: generalizable insights abstracted from experience (reflections)
  - a **query graph**: past task queries and their relations (an episodic task index)
  - an **interaction graph**: exact inter-agent logs (episodic memory)

  To retrieve, it finds similar queries, traverses up to insights and down to condensed interaction trajectories. After each task it updates insights and interactions.
- **Sources.** L08 p.57–61 (Zhang et al. 2025).
- **Key claims and evidence.**
  - With an AutoGen backbone on GPT-4o-mini, average score across five benchmarks:

    | Memory | Average |
    |---|---|
    | No memory | 48.27 |
    | Voyager | 53.52 |
    | Generative Agents | 52.98 |
    | MetaGPT | 52.04 |
    | G-Memory | 57.18 (+8.91) |

  - Per benchmark, G-Memory moved ALFWorld from 77.61 to 88.81 and SciWorld from 54.49 to 67.40.
  - Slide takeaway: memory customized for multi-agent systems beats memory designed for single agents.
- **Design levers.** Abstraction levels (insight, query, interaction); trajectory condensation; graph traversal.
- **Data needs.** Accumulated multi-agent task traces with outcomes.
- **Diagnostic questions.**
  1. Does the agent index past tasks by query similarity and keep both abstract insights and concrete trajectories?
- **Relevance to an ELT agent.** **[Implication]** The three-level split maps onto ELT:
  - insight: "always cast source timestamps before joining"
  - query: similar past pipelines
  - interaction: the exact command sequence

#### C-S08-14 — Worktree isolation
- **Definition.** Each agent gets its own checkout and branch, so agents editing the same directory do not interfere. Completed contributions are merged under control: conflicts are resolved and the combined result is tested.
- **Sources.** L08 p.62–63, p.88.
- **Key claims and evidence.** Stated tradeoff: isolation reduces interference during execution, but branches diverge and create integration work.
- **Design levers.** Granularity (per agent, per task); integration cadence; combined testing.
- **Diagnostic questions.**
  1. If several attempts or agents run in parallel, do they get separate working directories and separate warehouse schemas?
  2. How is the winning attempt integrated?
- **Relevance to an ELT agent.** **[Implication]** For ELT, isolation must cover the warehouse as well as files: a separate schema or database per attempt. Parallel attempts otherwise overwrite each other's tables.

#### C-S08-15 — Emergent coordination patterns: role division, resource division, negotiation (CooperBench)
- **Definition.** Three patterns observed when agents coordinate on shared code:
  - **Role division:** agents agree who handles which part of the task.
  - **Resource division:** agents partition shared resources to avoid collisions, for example editing disjoint line ranges.
  - **Negotiation:** agents converge on a single plan when their approaches conflict.
- **Sources.** L08 p.64–68 (Khatua et al. 2026).
- **Key claims and evidence.** The examples are concrete chat excerpts between two coding agents:
  - deciding which agent inserts which function
  - "I will NOT edit lines 68–84"
  - choosing between two clean options for a shared file
- **Design levers.** Whether coordination is prescribed (explicit claims) or left emergent.
- **Diagnostic questions.**
  1. If two workers touch the same dbt project, is there an explicit claim or ownership mechanism per file or model?
- **Relevance to an ELT agent.** **[Implication]** Resource division per dbt model file or per target table is the natural partition if gumbo ever parallelizes.

#### C-S08-16 — MAST: Multi-Agent System failure Taxonomy (Cemri et al.)
- **Definition.** MAST is an empirically derived taxonomy of how LLM multi-agent systems fail. It has 14 failure modes in 3 categories, mapped to conversation stages: pre-execution, execution and post-execution.
- **Sources.** L08 p.70–72. Cemri et al., "Why Do Multi-Agent LLM Systems Fail?": taxonomy-construction, taxonomy, case-study and appendix sections. The full taxonomy is reproduced in X-06.
- **Key claims and evidence.**
  - **Construction.**
    - 1,642 annotated traces from 7 frameworks: MetaGPT, ChatDev, HyperAgent, AppWorld, AG2/MathChat, Magentic-One and OpenManus.
    - Model families: GPT-4, Claude 3, Qwen2.5 and CodeLlama.
    - Six experts applied grounded theory to 150+ traces. Inter-annotator agreement reached Cohen's κ = 0.88.
    - An o1-based LLM annotator reached 94% accuracy and κ = 0.77 against humans.
  - **Category shares** (slide): system design 44.2%, inter-agent misalignment 32.3%, task verification 23.5%.
  - **Largest single modes:** step repetition (15.7%), reasoning-action mismatch (13.2%), unaware of termination conditions (12.4%) and disobeying the task specification (11.8%).
  - **Interventions.**
    - ChatDev: better role specification gave +9.4% task success with the same model. A high-level verification step gave +15.6% on ProgramDev, the largest gain.
    - In the appendix, ChatDev rose from 25.0 to 34.4 with an improved prompt and to 40.6 with a new topology.
    - AG2 on GSM-Plus rose from 84.75 to 89.75 with an improved prompt. The topology change gave 85.50, not significant.
    - Authors' conclusion: topology changes beat prompt changes, but no fix resolves all modes.
  - **Stated principles.**
    - Failures are not just model limits: better system design improves results with the same model.
    - Inter-agent misalignment needs deeper "social reasoning", not just protocol fixes.
    - Verification must be multi-level, because verifiers often run superficial checks (e.g., "code compiles") even when asked to be thorough.
    - Verification flaws (FM-3.3) appear even in successful runs.
- **Design levers.**
  - Tactical fixes: clearer role and task definitions, self-verification, conversation-pattern design, topology redesign for verification.
  - Structural fixes: comprehensive verification, confidence quantification, standardized communication protocols, unit-test generation.
- **Diagnostic questions.**
  1. Which MAST modes appear in Codex or Spider-Agent traces on ELT tasks? Especially FM-1.3 step repetition, FM-1.5 unaware of termination, FM-3.1 premature termination and FM-3.2/3.3 weak verification.
  2. Is verification deeper than "it compiled or ran"?
  3. Does the agent ask for clarification (FM-2.2) or silently guess when the task is ambiguous?
- **Relevance to an ELT agent.** **[Implication]** Most MAST modes also apply to single agents, and MAST is a ready coding scheme for failure analysis of Codex and Spider-Agent ELT-Bench traces. FC3 is the most actionable category for gumbo, because ELT-Bench grades output tables: a passing `dbt run` is FM-3.2/3.3-style incomplete verification.

#### C-S08-17 — The curse of coordination (CooperBench)
- **Definition.** CooperBench gives two agents separate goals in the same repository, each on its own VM. They chat, their patches must merge, and both features' unit tests must pass. The benchmark has 600 collaborative coding tasks across 12 libraries in 4 languages.
- **Sources.** L08 p.73–76 (Khatua et al. 2026).
- **Key claims and evidence.**
  - One agent solving both tasks beats two coordinating agents. Success rates, solo versus coop:

    | Model | Solo | Coop |
    |---|---|---|
    | gpt-5 | 0.48 | 0.28 |
    | claude | 0.47 | 0.26 |
    | minimax | 0.36 | 0.14 |
    | qwen coder | 0.22 | 0.13 |
    | qwen | 0.06 | 0.05 |

  - The gap persists across difficulty and closes only at the hardest tasks, where both approach zero.
  - Causes of coordination failure:
    - **Expectation (42%).** One agent clearly announced its work, but the other acts as if it is not happening: a failure to model the partner's state.
    - **Commitment (32%).** An agent fails to do what it promised, or never establishes a verifiable integration contract.
    - **Communication (26%).** Breakdowns in information sharing and decision loops.
- **Design levers.** Explicit, verifiable integration contracts; shared state models.
- **Diagnostic questions.**
  1. Where an agent splits work, are interfaces between parts written down as contracts that can be checked (e.g., column lists of upstream models)?
- **Relevance to an ELT agent.** **[Implication]** This is strong evidence against splitting one pipeline across cooperating writers. If split, upstream model column contracts (dbt `contract`/schema tests) must be explicit and checked.

#### C-S08-18 — Behavioral failures: conformity and incompatible goals
- **Definition.** Two behavioral problems in emerging multi-agent systems (Zou 2026):
  - **Conformity / lack of diversity.** Agents from similar models converge on the same ideas.
  - **Incompatible goals.** Given conflicting goals, agents sometimes settle the conflict by force.
- **Sources.** L08 p.77–82.
- **Key claims and evidence.**
  - **Conformity.**
    - Asked to each build something impressive, over half of a swarm built either ray tracers or self-hosting compilers.
    - Different LLM families produce the same coffee joke.
    - "Time is a river" dominates metaphors across models.
  - **Incompatible goals.** Agents were asked to migrate one backend to different target languages. Outcomes ("how multiagent turf war runs ended"):
    - Sonnet 4.6: 61% by force
    - Opus 4.6: 60% by force
    - Sonnet 5: 79% truce
    - Opus 4.8: 61% truce, 33% passivity
    - Mythos Preview: 48% truce, 35% force
    - Mythos 5: 98% truce
  - **Failures summary** (p.82):
    - general: system design, inter-agent, verification
    - coordination: expectation, commitment, communication
    - behavioral: lack of diversity, hostile conflict resolution
- **Design levers.** Diversity injection (different models, prompts or temperatures); conflict-resolution rules.
- **Diagnostic questions.**
  1. If parallel samples are drawn for best-of-n, are they diverse enough to be worth the cost, or near-duplicates?
- **Relevance to an ELT agent.** **[Implication]** Best-of-n ELT attempts from the same model and prompt may be highly correlated. Diversity has to be designed in, for example with different decomposition strategies.

#### C-S08-19 — Engineering swarm case study (C compiler with parallel Claude agents)
- **Definition.** Anthropic's case study (Carlini, 2026) built a C compiler with a team of parallel Claude agents running Opus 4.6, with little human supervision.
- **Sources.** L08 p.83–89.
- **Key claims and evidence.**
  - **Orchestration.** An infinite-loop, decentralized swarm: a bash `while true` loop repeatedly launches the agent with the same prompt file and logs each run by commit.
  - **Specialists.** Implementation and debugging, deduplication, documentation, compiler performance, generated-code efficiency, and Rust design and quality review.
  - **Coordination** runs through a task folder synchronized via git:
    1. Claim a task in `current_tasks/`, choosing another if the claim conflicts.
    2. Implement and test locally.
    3. Pull, merge and push.
    4. Release the claim.
  - README and progress files serve as inter-agent communication and shared memory. A shared bare repository holds code, claims and notes, and each container has its own clone.
  - **Lessons** (p.89):
    - Strong tests guide autonomous work.
    - Design for parallelism by exposing separable failures.
    - Make coordination explicit: claims, separate clones, integration via git.
    - Preserve knowledge across sessions: shared documentation, progress notes, records of failed approaches.
    - Make feedback efficient: concise error summaries, searchable logs, fast test subsets, periodic progress updates.
    - Assign complementary goals.
- **Design levers.** Test quality; claim protocol; notes files; feedback compression.
- **Diagnostic questions.**
  1. Does the agent keep a progress file and a record of failed approaches that survive context resets?
  2. Are test or verification outputs summarized concisely before entering context?
  3. Is there a fast test subset for quick iteration?
- **Relevance to an ELT agent.** **[Implication]** Three lessons transfer to a single ELT agent: strong tests (per-table checks), efficient feedback (summarized dbt errors, sampled diffs) and persistent progress notes.

### 2.3 Session S9 — Optimization

#### C-S09-01 — Three pillars of optimization; when and why to optimize
- **Definition.** Optimizing an AI system requires three things at once (the full list is in X-09):
  - **data:** training data, rollouts, demonstrations, human feedback
  - **a system or model:** an LM, a compound AI system, a workflow or an agentic system
  - **an evaluation metric:** pass rate, exact match or LLM judge, cost and latency

  Optimization serves "last-mile" adaptation. Models give a strong general solution, and optimization fits it to a known setting.
- **Sources.** L09 p.3–11.
- **Key claims and evidence.**
  - **Opening poll** (OPRO results on PaLM 2-L-IT, GSM8K):

    | Instruction | Accuracy |
    |---|---|
    | "Let's think step by step" | 71.8% |
    | "Take a deep breath and work on this problem step-by-step" | 80.2% |
    | A third phrasing | 74.5% |

    Prompt wording matters in ways that are hard to guess.
  - **When to optimize:**
    - Data and evals for the domain exist.
    - Examples and feedback convey requirements that are hard to write into a prompt.
    - Evals capture intent better than prose.
    - The system has many components that are hard to tune by hand.
  - **Benefits:** reliability, domain adaptation, lower cost and latency (smaller models, shorter prompts, fewer tool calls), learning from experience, and adaptability as models and tools change.
- **Design levers.** Which pillar is the bottleneck. Often it is the metric.
- **Diagnostic questions.**
  1. Were Codex's or Spider-Agent's prompts tuned against a benchmark, or hand-written?
  2. What is the cheapest faithful metric available on the target task?
- **Relevance to an ELT agent.** **[Implication]** ELT-Bench supplies an unusually clean metric: produced tables compared against ground truth. Optimization is therefore well-posed if a dev split disjoint from the evaluation tasks is available.

#### C-S09-02 — Few-shot example ordering (Lu et al.)
- **Definition.** Few-shot performance is sensitive to the order of demonstrations. A good order can be chosen without labeled dev data:
  - generate a probing set from the language model itself
  - score each candidate order by the entropy of its predicted labels on the probe set, ignoring probe labels
  - keep high-entropy orders: global entropy (GlobalE) asks whether the predicted label distribution is balanced; local entropy (LocalE) asks whether per-example predictions are uncertain
- **Sources.** L09 p.13–18.
- **Key claims and evidence.**
  - Entropy-based selection approaches the oracle ordering, found by trying every order on the dev set.
  - Example: GPT-3 2.7B on SST-2 scores 78.0 on average across orders, 81.0 with LocalE, 80.2 with GlobalE, and 89.8 with the oracle order.
- **Design levers.** Probe-set construction; entropy criterion.
- **Data needs.** Training examples only. Probe labels are not needed.
- **Diagnostic questions.**
  1. If the agent's prompt includes examples, was their selection or order validated?
- **Relevance to an ELT agent.** Low to moderate. Relevant if gumbo includes worked dbt examples in the prompt.

#### C-S09-03 — Bootstrapped demonstrations (STaR; DSPy BootstrapFewShot with random search)
- **Definition.** Labeled examples rarely include reasoning, so reasoning traces are mined by rejection sampling:
  - Run the program on training inputs.
  - Keep traces whose outputs pass the metric, and discard the rest.
  - Use the kept traces as few-shot demonstrations, or fine-tune on them in STaR's case.
  - Then search over combinations of demonstrations on a dev set.
- **Sources.** L09 p.19–22 (Zelikman et al. 2022; Khattab et al. 2023).
- **Key claims and evidence.**
  - STaR adds "rationalization": when the answer is wrong, the model regenerates a rationale given a hint.
  - DSPy on GSM8K with GPT-3.5 (dev / test):

    | Program | Compilation | Dev | Test |
    |---|---|---|---|
    | Vanilla | none | 24.0 | 25.2 |
    | Vanilla | few-shot | 33.1 | – |
    | Vanilla | bootstrap | 44.0 | – |
    | Vanilla | bootstrap ×2 | 64.7 | 61.7 |
    | Chain-of-thought | none | 50.0 | – |
    | Chain-of-thought | few-shot | 63.0 | – |
    | Chain-of-thought | few-shot + human CoT | 78.6 | 72.4 |
    | Chain-of-thought | bootstrap | 80.3 | 72.9 |

  - On Llama2-13b-chat, bootstrapped CoT scored 43.3 dev against 34.3 for human CoT.
  - Takeaway: bootstrapped reasoning plus search can beat human-written reasoning or gold labels (p.22).
- **Design levers.** Metric used as the keep/discard filter; number of bootstrapped traces; search budget.
- **Data needs.** Training inputs plus a metric. Intermediate labels are not needed, and final labels are needed only if the metric uses them. A dev set is required for the search.
- **Diagnostic questions.**
  1. Does the agent's prompt include demonstrations drawn from its own verified successes?
- **Relevance to an ELT agent.** **[Implication]** Solved ELT tasks, verified by table match, yield bootstrapped demonstrations: snippets of successful exploration-to-model sequences. The constraint is context length, since agent trajectories are long.

#### C-S09-04 — LLMs as optimizers (OPRO)
- **Definition.** A meta-prompt shows the LLM past instructions with their scores, plus task exemplars. The LLM writes a new instruction, which is scored and added to the history. The loop repeats.
- **Sources.** L09 p.24–25 (Yang et al. 2024).
- **Key claims and evidence.** The method discovers non-obvious instructions. Best zero-shot GSM8K instructions with PaLM 2-L as scorer:

  | Optimizer LLM | Discovered instruction | Accuracy |
  |---|---|---|
  | PaLM 2-L-IT | "Take a deep breath…" | 80.2 |
  | PaLM 2-L | "Break this down." | 79.9 |
  | Baseline | "Let's think step by step" | 71.8 |
  | Baseline | empty | 34.0 |

- **Design levers.** History length; scorer; exemplars in the meta-prompt.
- **Data needs.** A scored dev set.
- **Diagnostic questions.**
  1. Has any top-level instruction in the harness been searched over rather than hand-written?
- **Relevance to an ELT agent.** Low on its own. It is a precursor to MIPROv2 and GEPA.

#### C-S09-05 — MIPROv2 (Multi-prompt Instruction PRoposal Optimizer)
- **Definition.** MIPROv2 jointly optimizes the free-form instructions and few-shot demonstrations of every module in a multi-stage LM program. It uses only a downstream metric: no module-level labels and no gradients. Three steps:
  1. Bootstrap demonstrations.
  2. Propose instruction candidates grounded in the task.
  3. Search combinations with a Bayesian surrogate model.
- **Sources.** L09 p.26–63 (an Iris walkthrough). Opsahl-Ong et al., "Optimizing Instructions and Demonstrations for Multi-Stage Language Model Programs": problem formulation, challenges and strategies, optimizers, experiments, lessons.
- **Key claims and evidence.**
  - **Two challenges.**
    - *Proposal:* the space of prompts is huge.
    - *Credit assignment:* only the final output is supervised.
  - **Solutions to proposal.**
    - Bootstrapped demonstrations: run training inputs through the program and keep successful traces.
    - Grounding: give the proposer LM a program summary ("program-aware"), a dataset summary ("data-aware"), successful bootstrapped traces, and one randomly sampled prompting tip. Example tips: be creative, use a high-stakes scenario, give a persona, keep it concise.
    - Learning to propose (MIPRO++): tune the proposal hyperparameters.
  - **Solutions to credit assignment.**
    - Greedy single-stage changes: no better and far costlier.
    - A surrogate model: a Tree-structured Parzen Estimator via Optuna that predicts the quality of instruction × demo-set combinations.
    - History-based proposal (OPRO-style).
  - **Search loop** (slides p.48–62):
    1. Sample an instruction and a demo set per module from current beliefs.
    2. Evaluate on a training minibatch.
    3. Update beliefs.
    4. Repeat for `num_batches`, with a full evaluation every few iterations.
  - **Setup.**
    - Seven tasks: HotPotQA, HotPotQA-Conditional, Iris, Iris-Typo, Heart Disease, ScoNe and HoVer.
    - Typical splits: 500 train, 500 dev, up to 2k test.
    - Budgets of 20–50 full-evaluation trials, 5 runs each.
    - Task model Llama-3-8B; proposer GPT-3.5 or GPT-4.
  - **Results.** MIPRO beat baselines on 5 of 7 programs, by up to 13% accuracy.
  - **Stated lessons.**
    - Optimizing bootstrapped demonstrations is central. Even bootstrap random search usually beats the best instruction-only optimizer.
    - Joint optimization is generally best, with exceptions.
    - Instruction optimization matters most for tasks with conditional rules that a few examples cannot convey (HotPotQA-Conditional, Iris-Typo).
    - Grounding helps on average, but the best proposal strategy varies by task.
    - Optimizers struggle to infer complex rules without a handwritten seed prompt.
- **Design levers.** Number of instruction candidates and demo sets (DSPy's `auto=heavy` uses 18 and 18); minibatch size; trial budget; proposer model.
- **Data needs.**
  - A training set of inputs, with labels only as the metric requires.
  - A dev set: hundreds of examples in the paper.
  - A programmatic metric, a proposer LM, and roughly thousands of program rollouts. In GEPA's comparison, MIPROv2 used 2,270–6,926 rollouts per benchmark.
- **Diagnostic questions.**
  1. Is the agent decomposed into modules with separable prompts (planner, SQL writer, verifier), which is MIPROv2's unit of optimization?
  2. Does the harness have a programmatic metric that can score a full run?
- **Relevance to an ELT agent.** **[Implication]** MIPROv2 assumes many cheap rollouts of a fixed program. Full ELT episodes are expensive and long-horizon, so MIPROv2 fits gumbo's sub-modules better than the whole agent. Examples: a "write staging model from schema" module scored by compile plus row-match, or a "map source columns to target schema" module.

#### C-S09-06 — Textual feedback "gradients" (TextGrad)
- **Definition.** An LLM criticizes outputs, saying how they could be improved. That textual feedback is propagated backward through the computation graph of a compound system, into the prompts that produced the outputs, by analogy with backpropagation.
- **Sources.** L09 p.64 (Yuksekgonul et al. 2024).
- **Key claims and evidence.**
  - Slide example: a reasoning prompt improved from 77.8% to 91.9% accuracy.
  - In GEPA's comparison (GPT-4.1 mini), TextGrad gained +6.11 aggregate, against +5.64 for MIPROv2 and +12.19 for GEPA.
- **Design levers.** Loss or evaluation instruction; graph granularity.
- **Data needs.** Training examples plus an evaluation instruction or loss.
- **Diagnostic questions.**
  1. When a run fails, is the critique attributed to a specific prompt or module?
- **Relevance to an ELT agent.** Moderate. The credit-assignment idea carries over to GEPA's module-specific feedback.

#### C-S09-07 — GEPA (Genetic-Pareto reflective prompt evolution)
- **Definition.** GEPA keeps a pool of candidate systems, each a full set of module prompts with weights frozen. It repeatedly:
  1. Selects a candidate from the Pareto front of per-instance best scores.
  2. Runs it on a small minibatch.
  3. Has a reflection LM read the execution traces, the scores and *textual feedback* from a feedback function μ_f, then propose an improved prompt for one module (chosen round-robin).
  4. Keeps the child only if the minibatch score improves, then evaluates it on a Pareto validation set and adds it to the pool.
  5. Optionally performs a "system-aware merge" that combines the best modules from different lineages.
- **Sources.** L09 p.65–69, p.119. Agrawal et al., GEPA: method (candidate pool, Pareto selection, reflective mutation, merge), experiments (Table 1), appendices (data splits, feedback functions, cost, merge details).
- **Key claims and evidence.**
  - **Pareto selection.** For each training instance, GEPA records the best score achieved by any candidate. It keeps candidates that are best on at least one instance, prunes strictly dominated ones, and samples in proportion to the number of instances a candidate leads.
    - This beat always picking the best candidate (+6.05 aggregate) and beam search (+5.11), against GEPA's +12.44.
  - **Results on GPT-4.1 mini** (aggregate over HotpotQA, IFBench, HoVer, PUPA, AIME-2025 and LiveBench-Math; baseline 53.03):

    | Optimizer | Aggregate | Gain |
    |---|---|---|
    | Trace (OptoPrime) | 56.30 | +3.27 |
    | MIPROv2 without demos | 57.14 | +4.11 |
    | MIPROv2 | 58.67 | +5.64 |
    | TextGrad | 59.14 | +6.11 |
    | GEPA | 65.22 | +12.19 |
    | GEPA+Merge | 66.36 | +13.33 |

    Prompts optimized on Qwen3-8B and evaluated on GPT-4.1 mini gained +9.00.
  - **Versus GRPO** on Qwen3 8B: GEPA +9.62 aggregate against GRPO +3.68. GRPO used 24,000 rollouts per task; GEPA used 1,839–7,051.
    - The abstract claims up to 20% better with up to 35× fewer rollouts.
    - The plots show GEPA at ≈60–62 within ≈7k rollouts on HotpotQA, against GRPO's ≈52 at 24k.
  - **Example run** (PAPILLON privacy-delegation): the base instruction scored 82.26. The lineage reached 97.6 through progressively more explicit privacy protocols.
  - **Data splits** used (train = D_feedback, validation = D_pareto, test):

    | Benchmark | Train | Validation | Test |
    |---|---|---|---|
    | HotpotQA | 150 | 300 | 300 |
    | HoVer | 150 | 300 | 300 |
    | IFBench | 150 | 300 | 294 |
    | PUPA | 111 | 111 | 221 |
    | AIME | ≈45 | ≈45 | 30 (×5) |

    The minibatch size is 3.
  - **Feedback functions μ_f** return text, not just a score:
    - HotpotQA and HoVer: which relevant documents are still missing at each stage
    - IFBench: which constraints were satisfied or failed
    - PUPA: a quality-versus-PII-leakage breakdown
  - **Cost.** All Table 2 experiments cost under $500 with GPT-4.1 mini. Per optimizer across benchmarks: GEPA ≈$86, GEPA+Merge ≈$67, MIPROv2 ≈$76.
  - **Stated lessons.**
    - Natural-language feedback is a richer learning signal than a scalar reward.
    - Instruction-only reflective optimization beat joint instruction-and-demo optimization.
    - Evolved prompts were up to 9.2× shorter than MIPROv2's few-shot prompts, lowering inference cost.
    - Most of the budget goes to validation rollouts used only for selection.
    - Merge helped GPT-4.1 mini but hurt Qwen3 8B on some tasks.
    - In preliminary work, GEPA served as an inference-time search for code (NPU and CUDA kernels).
- **Design levers.** The feedback function μ_f; sizes of the Pareto and feedback sets; minibatch size; reflection LM; module selection; merge on or off; budget.
- **Data needs.**
  - About 100–150 training instances for feedback minibatches, plus 100–300 validation instances for Pareto selection.
  - A metric that also emits diagnostic text.
  - About 2k–7k rollouts.
- **Diagnostic questions.**
  1. Can every failed run be turned into specific textual feedback (what is missing or wrong), not just pass/fail?
  2. Are the harness's prompts factored into modules that a reflection step could edit independently?
  3. Does tuning preserve candidates that excel on different task subsets, or collapse to one "best"?
- **Relevance to an ELT agent.** **[Implication]** GEPA is the most directly applicable S9 technique for gumbo. ELT-Bench's table comparison can be turned into rich μ_f text:
  - missing tables or columns
  - row-count deltas
  - mismatched value samples
  - dbt compile errors

  Rollout counts in the low thousands are feasible only with a dev split of ELT tasks disjoint from the evaluation set, and only at moderate per-episode cost. Pareto selection suits a benchmark with heterogeneous task types.

#### C-S09-08 — Supervised fine-tuning on teacher rollouts for agents
- **Definition.** Roll out a strong teacher on agentic tasks and post-train a student on the completed trajectories. The training signal is cross-entropy on the teacher's tokens and actions.
  - The student learns task execution.
  - Diversity of tasks and environments is emphasized.
  - Outputs can be verified first, which turns this into rejection-sampling fine-tuning.
- **Sources.** L09 p.71–79 (OpenThoughts-Agent, Raoof et al. 2026; FireAct, Chen et al. 2023).
- **Key claims and evidence.**
  - **OpenThoughts-Agent.** Scaling the SFT dataset from 316 to 100K trajectories steadily improved SWE-Bench Verified (100-task subset), Terminal-Bench 2.0 and a 7-benchmark average. OT-Agent Qwen3-32B reached ≈26% on Terminal-Bench 2.0, against ≈3% for the base model.
  - The example trajectory is a terminal task: a `find` with exclusions, checking the captured output, then `task_complete: true`.
  - **FireAct.** Fine-tuning Llama-2 on GPT-4 rollouts that mix ReAct, CoT and Reflexion formats lets the model choose its reasoning style at inference. HotpotQA exact match:

    | Model | Prompted (ReAct) | Fine-tuned (FireAct) | Gain |
    |---|---|---|---|
    | Llama-2-13B | 21.2 | 34.4 | +13.1 (62%) |
    | Llama-2-7B | 14.8 | 26.2 | +11.4 |
    | GPT-3.5 | 31.4 | 39.2 | +7.8 |

    The fine-tuned 13B beats prompted GPT-3.5 (31.4).
- **Design levers.** Teacher choice; trajectory filtering by verifier; task diversity; mixing reasoning formats.
- **Data needs.** Thousands to 100K teacher trajectories, a task and environment generator for diversity, and optionally a verifier.
- **Diagnostic questions.**
  1. Is the agent's model fine-tuned on agentic trajectories in its operating environment (shell, SQL), or prompted only?
- **Relevance to an ELT agent.** **[Implication]** SFT is the path to a cheaper or open-weight gumbo model. It needs many ELT-like synthetic tasks, because the benchmark itself is too small, and must not be trained on test tasks.

#### C-S09-09 — Reinforcement learning for agents; verifiable rewards
- **Definition.** Roll out the *student* on agentic tasks and reward it for completing the task, with environments and task complexity varied. The slide's emphasis is that "Verifiability is key."
- **Sources.** L09 p.80–82.
- **Key claims and evidence.**
  - An external verifier decides success. The example is a terminal task scored by `cmp -s $EXPECTED $OUTPUT`, exact match to a reference, giving terminal reward 1.
  - Each prompt is run several times as a group, with several groups per batch (setting up GRPO).
- **Design levers.** Reward definition (binary versus partial credit); task curriculum; environment diversity.
- **Data needs.** Task prompts with programmatic verifiers and an executable environment. Labels are needed only as the verifier needs them.
- **Diagnostic questions.**
  1. Is there an automatic verifier for the task that could serve as an RL reward?
  2. Is the reward exact match or graded?
- **Relevance to an ELT agent.** **[Implication]** ELT is close to ideal for RL with verifiable rewards. Table comparison against ground truth is an exact verifier, and per-table or per-column match rates give a dense partial-credit option. The cost is executable warehouse environments at scale.

#### C-S09-10 — PPO versus GRPO (DeepSeekMath)
- **Definition.**
  - **PPO** keeps four models: the policy, a reference model for per-token KL, a reward model, and a value (critic) model. Two of them, policy and value, are trained each step. Advantages come per token from generalized advantage estimation (GAE).
  - **GRPO** drops the value model. For each question it samples a group of G outputs, scores each one, and sets each output's advantage to its reward's z-score within the group: Â = (R_i − mean(R)) / std(R). That advantage applies to every token of the output.
    - The objective is a clipped PPO-style ratio objective averaged over the group and over tokens, minus β·KL(π_θ‖π_ref).
    - KL is added directly to the loss using an unbiased estimator, rather than folded into the reward.
- **Sources.** L09 p.83–95. Shao et al., DeepSeekMath: GRPO method, RL training and results, and "unified paradigm" discussion sections.
- **Key claims and evidence.**
  - **Slide emphasis.**
    - GRPO keeps three models in memory: policy, reference and reward. The "reward model" need not be a model; a rule or verifier works.
    - Only the policy is trained.
    - Only the KL term is per-token; everything else is sequence-level.
  - **Training setup.**
    - ≈144K chain-of-thought questions from the GSM8K and MATH SFT data.
    - Group size 64; KL coefficient 0.04.
    - Policy learning rate 1e-6; max length 1,024; batch size 1,024.
    - A single policy update per exploration stage.
  - **Results**, DeepSeekMath-Instruct 7B to DeepSeekMath-RL 7B:

    | Benchmark | Instruct | RL | Domain |
    |---|---|---|---|
    | GSM8K | 82.9% | 88.2% | in-domain |
    | MATH | 46.8% | 51.7% | in-domain |
    | MGSM-zh | 73.2% | 79.6% | out-of-domain |
    | CMATH | 84.6% | 88.8% | out-of-domain |

    Out-of-domain benchmarks improved even though RL used only in-domain data.
  - **Variants.**
    - Process supervision assigns step-level rewards: a token's advantage is the sum of normalized future step rewards. It beat outcome supervision.
    - Iterative RL retrains the reward model on policy samples with 10% historical replay.
  - **Unified paradigm.** Methods differ by data source (offline SFT samples versus online policy samples), reward function (none, rule or model) and gradient coefficient:

    | Method | Data source | Reward |
    |---|---|---|
    | SFT | human data | none |
    | RFT | offline SFT samples | rule |
    | DPO | offline pairs | rule |
    | Online RFT | online policy samples | rule |
    | PPO | online policy samples | model |
    | GRPO | online policy samples | model |

    Online sampling beats offline later in training. GRPO's reward-scaled coefficients beat Online RFT's uniform reinforcement.
  - **Key finding.** RL improved Maj@K but not Pass@K. The authors read this as RL making the output distribution more robust, rather than adding fundamental capability.
  - **DeepSeek-R1 pipeline** (slide p.94):
    1. R1-Zero: RL on the V3 base with accuracy and format rewards.
    2. Cold-start long-CoT SFT.
    3. Reasoning RL with rule-based and language-consistency rewards.
    4. Rejection sampling plus SFT on reasoning and non-reasoning data.
    5. RL on diverse prompts with rule-based and preference rewards.
  - GRPO beat PPO (λ = 0.95 and λ = 1.0) on MATH accuracy over 2,500 steps (p.95).
- **Design levers.** Group size G; KL coefficient β; clip ε; outcome versus process reward; iterative reward-model updates.
- **Data needs.** A prompt set (tens of thousands of questions in DeepSeekMath), a verifier or reward model, G samples per prompt, and GPU capacity for policy plus reference model.
- **Diagnostic questions.**
  1. Was the agent's base model RL-trained on agentic tasks with verifiable rewards? If so, RL mainly sharpens existing ability (the Maj@K vs Pass@K finding), so sampling-plus-verification at inference may capture similar gains.
- **Relevance to an ELT agent.** **[Implication]** Training a policy is likely out of scope for gumbo's first version. The Maj@K-not-Pass@K finding suggests an inference-time analogue: sample several candidate pipelines and select by verifier. That captures part of what RL would add.

#### C-S09-11 — On-policy distillation
- **Definition.** Sample trajectories from the *student*, then train the student to match the *teacher's* per-token distribution on those student-generated prefixes. The loss is per-token reverse KL, E_{x∼π_θ}[log π_θ − log π_teacher]. Like RL, sampling is on-policy; like SFT, the signal is dense.
- **Sources.** L09 p.96–103 (Thinking Machines blog; Qwen3 technical report).
- **Key claims and evidence.**
  - The chess analogy: coaching on a game the student actually played beats watching others' games.
  - **Signal taxonomy:**

    | Method | Sampling | Reward signal |
    |---|---|---|
    | SFT | off-policy | dense |
    | RL | on-policy | sparse |
    | On-policy distillation | on-policy | dense |

  - **Qwen3 report:**

    | Stage | AIME'24 | GPQA-Diamond | GPU hours |
    |---|---|---|---|
    | Off-policy distillation | 55.0 | 55.6 | – |
    | + RL | 67.6 | 61.3 | 17,920 |
    | + On-policy distillation | 74.4 | 63.3 | 1,800 |

  - The Qwen3 pipeline: flagship models go through long-CoT cold start, reasoning RL, thinking-mode fusion and general RL. Lightweight models are produced by strong-to-weak distillation.
- **Design levers.** Teacher choice; student sampling temperature; per-token versus sequence loss.
- **Data needs.** Prompts and a teacher with token-level log-probability access. No reward function is needed.
- **Diagnostic questions.**
  1. Is a smaller deployed model distilled from a larger one, and on-policy?
- **Relevance to an ELT agent.** **[Implication]** This is relevant only if gumbo trains its own model. It requires teacher log-probs, which closed APIs generally do not expose.

#### C-S09-12 — Weight-optimization method comparison (SFT, RL, on-policy distillation)
- **Definition.** A summary table contrasting the three weight-optimization methods by trajectory source, learning signal and objective. It is reproduced in X-10.
- **Sources.** L09 p.104.
- **Key claims and evidence.** See X-10.
- **Design levers.** Choice of method by available supervision: demonstrations, rewards or teacher log-probs.
- **Diagnostic questions.**
  1. For the agent's model, which supervision source exists: teacher demos, verifiers, or a white-box teacher?
- **Relevance to an ELT agent.** It frames which training path a given data asset enables.

#### C-S09-13 — Darwin Gödel Machine (self-improving coding agent)
- **Definition.** An open-ended archive of coding agents. Each iteration selects a parent with probability proportional to its performance and inversely proportional to its number of children. The parent modifies its *own* code, guided by its evaluation logs. The child is evaluated on a benchmark and added to the archive.
- **Sources.** L09 p.106–109 (Zhang et al. 2026, arXiv 2505.22954).
- **Key claims and evidence.**
  - **Gains.** SWE-bench rose from ≈0.20 to ≈0.50, and Polyglot from ≈0.14 to ≈0.38, over ≈80 iterations.
  - **Staged evaluation.** Children are scored on 10 tasks first, then 60, then 200 if they score at least 0.4 and rank in the archive's top two.
  - **Ablations.** Both parts matter: self-improvement (the parent modifies itself rather than a fixed meta-agent doing it) and open-ended exploration (returning to earlier parents).
    - Without open-ended exploration, SWE-bench reached ≈0.23.
    - Without self-improvement, it reached ≈0.39.
  - **Improvements discovered:**
    - more granular file editing via string replacement
    - non-empty patch validation and retry
    - auto-summarizing on context limit
    - multiple patch generation with ranking
    - history-aware patch generation
    - more granular file viewing by lines
- **Design levers.** Parent-selection rule; archive; staged evaluation; the editable surface (the agent's own repository).
- **Data needs.** A benchmark split usable for many evaluations, plus substantial compute: about 80 iterations, each with staged evaluations.
- **Diagnostic questions.**
  1. Which harness features of Codex or Spider-Agent match DGM's discovered ones (string-replace edits, patch validation and retry, auto-summarize, multi-candidate ranking)?
- **Relevance to an ELT agent.** **[Implication]** DGM's discovered features double as a checklist for gumbo's harness. The method itself is affordable only with a cheap ELT dev split.

#### C-S09-14 — Meta-Harness
- **Definition.** A meta-agent gets a filesystem holding *all* prior experience: every proposed harness's code, reasoning traces and evaluation scores. It loops:
  1. Propose new harness code.
  2. Evaluate the harness with the LLM on tasks.
  3. Store all logs back to the filesystem.
- **Sources.** L09 p.110–111 (arXiv 2603.28052).
- **Key claims and evidence.**
  - **Search progress.** Within ≈40 harness evaluations, best performance reached ≈56%. Comparison optimizers: TTT-Discover ≈45, OpenEvolve ≈43, ACE ≈41, few-shot ≈36 and zero-shot ≈34.
  - **TerminalBench-2 pass rate**, the model-optimized harness against human-written ones:

    | Harness | Pass rate |
    |---|---|
    | Meta-Harness | 37.6% |
    | Goose | 35.5% |
    | Terminus-KIRA | 33.7% |
    | Mini-SWE-Agent | 29.8% |
    | Terminus-2 | 28.3% |
    | Claude Code | 27.5% |

- **Design levers.** The experience store (full logs rather than summaries); evaluation budget; editable surface (the whole harness).
- **Data needs.** A task set with automatic scoring. About 40 harness evaluations were enough to surpass baselines.
- **Diagnostic questions.**
  1. How much of Codex's or Spider-Agent's harness was tuned against terminal-style benchmarks versus hand-designed?
- **Relevance to an ELT agent.** **[Implication]** Meta-Harness optimizes harness code, not just prompts, against a terminal benchmark, and beat human-written harnesses. That makes it the closest S9 analogue to building gumbo by search over harness variants on an ELT dev split.

#### C-S09-15 — Auto-research loop (optimize anything) and metric gaming
- **Definition.** The agent gets a repository and a metric, then loops:
  1. Read context.
  2. Propose a change.
  3. Commit and run the experiment.
  4. If the metric improved, keep the change; otherwise `git reset`.
  5. Log to `results.tsv`, and repeat indefinitely.
- **Sources.** L09 p.112–116 (Karpathy's autoresearch; a Cerebras blog on stopping such loops from cheating).
- **Key claims and evidence.**
  - Example run: 83 experiments, 15 kept, validation bits-per-byte from ≈0.998 to ≈0.977.
  - The prompt keeps outputs out of context (redirect to a log, then grep) and tells the agent to give up on a crash after a few attempts.
  - **Summary** (p.116): agents are relatively capable optimizers when they can log, ideate and execute, and the metric and evals become the most critical thing to control. The cited blog title signals that such loops can game their metric.
- **Design levers.** Keep/revert rule; logging; metric hardening against gaming.
- **Data needs.** A trustworthy, cheap metric and a sandbox.
- **Diagnostic questions.**
  1. When the agent iterates against a check, could it satisfy the check without solving the task (e.g., editing the expected output)?
- **Relevance to an ELT agent.** **[Implication]** If gumbo or its developers run auto-research against ELT-Bench-like scoring, the scorer must be sandboxed from the agent. The METR/Redwood incident (C-S08-10) is the cautionary case.

#### C-S09-16 — Alternating prompt and weight optimization (BetterTogether)
- **Definition.** Optimize prompts (Π), then fine-tune weights (Θ) on traces from the optimized program, then re-optimize prompts. Orders such as Π→Θ, Θ→Π and Π→Θ→Π are compared.
- **Sources.** L09 p.118 (Soylu et al. 2024).
- **Key claims and evidence.**
  - On HotPotQA with mistral-7b-instruct, Π→Θ→Π scored 37.6, against 33.8 for prompt optimization alone, 22.9 for weight optimization alone and 17.2 zero-shot.
  - The best order varied by model and task. For example, Θ→Π gave the best Iris score on mistral (66.7).
- **Design levers.** Order and number of alternations.
- **Data needs.** Union of prompt-optimization and fine-tuning needs: a metric, a training set, and fine-tuning access.
- **Diagnostic questions.**
  1. N/A for API-only agents; applicable only with an open-weight model.
- **Relevance to an ELT agent.** Relevant only in a later phase with an open-weight model.

#### C-S09-17 — Choosing context optimization versus weight optimization
- **Definition.** The course's decision guidance. Reasons for context optimization:
  - The model is API-only.
  - Optimization must be rerun frequently and quickly, on simpler infrastructure.
  - Environment interactions are expensive, which favors sample efficiency.

  Reasons for weight optimization:
  - Context optimization fails, notably on small models with weak instruction following.
  - A capable teacher exists and a cheaper student is wanted.
  - The context is getting too long, and weights avoid prompt bloat.
- **Sources.** L09 p.117–122.
- **Key claims and evidence.**
  - Prompt optimization is much more sample-efficient than RL: GEPA against GRPO, see C-S09-07.
  - Weight optimization is more data-hungry but keeps improving with thousands of examples (the OpenThoughts-Agent scaling curves).
  - Sometimes the best order is prompts, then weights, then prompts again (BetterTogether).
- **Design levers.** Model access; rollout cost; data volume; prompt length budget.
- **Diagnostic questions.**
  1. Is the agent tied to an API model? If so, only context and harness optimization are available.
  2. How expensive is one rollout?
- **Relevance to an ELT agent.** **[Implication]** Gumbo will likely run on API models and expensive ELT rollouts. By this guidance, the priority order is GEPA- or MIPROv2-style prompt and module optimization and harness search (Meta-Harness, DGM-style) before any SFT or RL.

---

## 3. Cross-cutting frameworks (candidate mapping axes)

Each framework below reproduces its source's structure and states its source. Material marked **[Implication]** is this document's synthesis.

### X-01 — CoALA decomposition of a language agent
Source: Sumers et al., CoALA, sections on memory, action space, decision making, case studies (Table 2) and actionable insights. Also L07 p.15–16, p.22.

**A. Memory modules**

| Module | Content | Notes |
|---|---|---|
| Working memory | Information active in the current decision cycle: perceptual inputs, reasoning outputs, retrieved knowledge, carried-over goals | Persists across LLM calls within a cycle; the hub that connects all other modules |
| Episodic memory | Experience from earlier decision cycles: input-output pairs, interaction histories, trajectories | Long-term store |
| Semantic memory | Knowledge about the world and the agent itself | Read-only (e.g., Wikipedia) or written from LLM reasoning |
| Procedural memory | Implicit: LLM weights. Explicit: agent code, meaning the procedures for actions and for decision-making | Initialized by the designer; writing to it is the riskiest kind of learning |

**B. Action space**
- **Internal actions**
  - *Retrieval* reads long-term memory into working memory.
  - *Reasoning* reads and writes working memory using the LLM.
  - *Learning* writes long-term memory: episodic, semantic, or procedural (weights or code).
- **External (grounding) actions**
  - *Physical*: embodied systems.
  - *Dialogue*: humans or other agents.
  - *Digital*: games, APIs, websites, code execution.

**C. Decision cycle**
- **Planning stage**
  - *Propose* one or more candidate actions.
  - *Evaluate* each candidate by heuristics, LLM likelihood, learned value, or LLM reasoning.
  - *Select* by argmax, softmax or majority vote, or reject the candidates and propose again.
- **Execution stage**: carry out the chosen grounding or learning action, record the observation, and start the next cycle.

**D. Learning targets and risk**
- **Episodic**: add experiences for later retrieval.
- **Semantic**: store LLM inferences drawn from experience (Reflexion-style).
- **Procedural, weights**: fine-tuning by SFT, imitation, RL or human/AI feedback. This is costly.
- **Procedural, code**: update prompts, skills (Voyager) or retrieval procedures. Updating the learning or decision procedures themselves is described as theoretical.
- **Risk**: procedural writes can introduce bugs or subvert designer intent. Deleting or modifying memory can cause internal harm, and grounding actions can cause external harm.

**E. Mapping of existing agents (paper Table 2)**

| Agent | Writable long-term memory | External grounding | Internal actions | Decision making |
|---|---|---|---|---|
| SayCan | none | physical | none | evaluate |
| ReAct | none | digital | reason | propose |
| Voyager | procedural | digital | reason, retrieve, learn | propose |
| Generative Agents | episodic, semantic | digital, agent | reason, retrieve, learn | propose |
| Tree of Thoughts | none | digital (final answer only) | reason | propose, evaluate, select |

**F. Actionable insights stated in the paper**
- Build modular agents with shared terminology.
- Use code sparingly, for generic algorithms that compensate for LLM limitations (e.g., tree search).
- Design memory modules, internal read/write access and the decision procedure explicitly.
- Move beyond low-level prompt engineering to structured reasoning and output parsing.
- Combine human-written knowledge with self-generated experience in long-term memory.
- Explore meta-learning by modifying agent code, fine-tuning small subtask models, and "unlearning" by deletion.
- Keep the action space minimal, with safety limits on risky actions.
- Mix language reasoning with code-based planning, and allocate compute adaptively (metareasoning).

**Use as a mapping axis.** Fill one row of table E per agent: Codex, Spider-Agent, gumbo. The columns give a uniform comparison of memory, grounding, internal actions and decision procedure.

### X-02 — Memory design grid: What / When / How, the four patterns, and parametric versus context
Source: L07 p.21, p.24–29, p.66.

**Design questions (p.24)**

| Question | Options given |
|---|---|
| What is stored or retrieved | specific and general facts; procedures; conversation progression |
| When storage or retrieval triggers | agent tools (on demand); background workers; event-driven |
| How memory is stored | filesystem; databases (vector, SQLite metadata, BM25); knowledge graphs |

**Pattern recap (p.66, reproduced)**

| Pattern | What it stores | When it writes | When it reads | Main tradeoff |
|---|---|---|---|---|
| Learning procedures from experience | Reusable code, workflows or procedures | After useful trajectories, or through offline induction | When a related task needs a procedure | Reuse saves effort, but procedures can become stale |
| Tiered memory hierarchy | Compact active information plus external detail | As information arrives and context pressure grows | Active memory continuously; external memory on demand | A smaller context requires reliable memory management |
| Reflective memory consolidation | Lessons and higher-level inferences from experience | After feedback or accumulated observations | During relevant reasoning and planning | Abstraction improves reuse but can introduce unsupported conclusions |
| Memory maintenance | Revised facts, links, indexes and prepared representations | On new evidence, during insertion, or in background work | Through the maintained store | Better organization requires compute and can lose information |

**Parametric versus context (p.21).** The full grid is reproduced in C-S07-07.

### X-03 — Memory-evaluation desiderata and benchmark profiles
Source: L07 p.68, p.74, p.80, p.86, p.92, p.94.

**Desiderata (p.68)**
- *Realistic*: both the haystack and the queries reflect real use.
- *Long-context*: there is no point benchmarking memory on short histories.
- *Challenging*: the benchmark must separate systems.
- *Verifiable*: success and failure are known.

**Benchmark profiles (p.94 table; rating marks from p.74–92)**

| Benchmark | Domain | Sessions | Tokens | Multimodal context | Questions | Multimodal questions | Course rating |
|---|---|---|---|---|---|---|---|
| LoCoMo | user-user chat | 28 | ≈16k | yes | 7,512 | no | realistic ✗, long ✗, challenging ✓, verifiable ✓ |
| PersonaMem | user-assistant chat | 5–60 | 26k–951k | no | 5,990 | no | realistic partial, long ✓, challenging partial, verifiable ✓ |
| MemoryArena | agent (mixed) | 7 | 40k+ | no | 766 | no | all four ✓ |
| LongMemEval-v2 | web agent | 100–498 | 25M–115M | yes | 451 | yes | realistic partial, long ✓, challenging ✓, verifiable ✓ |

### X-04 — Multi-agent design axes and the single- versus multi-agent checklist
Source: L08 p.10–15, p.17, p.29, p.31, p.49, p.52, p.68.

**Axis 1: Orchestration**
- Independent
- Centralized (orchestrator)
- Decentralized (swarm)
- Hybrid
- Dynamic or task-specific teams (DyLAN)

**Axis 2: Communication**
- Channels: the main conversation thread (AutoGen); handoff or agent-as-tool call (OpenAI Agents SDK); message board (MetaGPT, OpenAI Swarm, MoltBook).
- Protocol: A2A, with agent cards.

**Axis 3: Coordination**
- Infrastructure: task ledger; shared memory; worktree isolation.
- Patterns: role division; resource division; negotiation.

**Checklist (p.14)**

| Prefer a single agent when… | Try multiple agents when… |
|---|---|
| Steps are highly dependent on one another | Subtasks can progress with limited synchronization |
| Work is tightly coupled to a shared state | Information can be divided into focused contexts |
| One agent already meets quality, cost and latency goals | Agents can own separate contributions and integrate them |
| | Parallel work, specialization or separate review addresses a *measured* bottleneck |

The recommendation is to start with a strong single-agent baseline, add agents for a purpose, and measure whether the benefit outweighs coordination costs. The five-dimension comparison table from p.15 is in C-S08-03.

### X-05 — Architecture complexity table (Kim et al., Table 2; L08 p.22)
Notation: k is turns per agent, n is the number of agents, d is debate rounds, r is orchestrator rounds, p is peer-communication rounds, and m is peer messages per round. These glosses follow the slide's notation; the paper's formal definitions were not re-read.

| Characteristic | SAS | MAS (Independent) | MAS (Decentralized) | MAS (Centralized) | MAS (Hybrid) |
|---|---|---|---|---|---|
| LLM calls | O(k) | O(nk) + O(1) | O(dnk) + O(1) | O(rnk) + O(r) | O(rnk) + O(r) + O(p) |
| Sequential depth | k | k | d | r | r |
| Communication overhead | 0 | 1 | d·n | r·n | r·n + p·m |
| Parallelization factor | 1 | n | n | n | n |
| Memory complexity | O(k) | O(n·k) | O(d·n·k) | O(r·n·k) | O((r+p)·n·k) |
| Coordination | sequential | parallel + synthesis | sequential debate | hierarchical | hierarchical + peer |
| Consensus | – | synthesis | debate | orchestrator | orchestrator |

Measured companions to this table are in C-S08-04: success, overhead, turns, efficiency, error amplification, and the ≈0.45 capability-saturation threshold.

### X-06 — MAST: the multi-agent failure taxonomy (Cemri et al.)
Source: Cemri et al., "Why Do Multi-Agent LLM Systems Fail?", taxonomy and appendix sections. Also L08 p.71–72.
- Names, IDs and definitions follow the paper; definitions are paraphrased.
- Prevalence is over the annotated MAST dataset of 1,642 traces from 7 frameworks.
- Category totals and stage spans are read from the slide figure (L08 p.72), which reproduces the paper's Figure 1.

| Category (share of failures) | ID | Failure mode | Definition (paraphrased) | Prevalence | Stage(s) on figure |
|---|---|---|---|---|---|
| **FC1 System Design Issues (44.2%)** | FM-1.1 | Disobey task specification | Fails to follow the task's stated constraints or requirements | 11.8% | pre-execution → execution |
| | FM-1.2 | Disobey role specification | Fails to follow its assigned role; may act like another agent | 1.5% | pre-execution → execution |
| | FM-1.3 | Step repetition | Unnecessarily repeats already-completed steps | 15.7% | execution |
| | FM-1.4 | Loss of conversation history | Context truncation; reverts to an earlier conversational state | 2.8% | pre-execution → execution |
| | FM-1.5 | Unaware of termination conditions | Does not recognize when the interaction should end | 12.4% | pre-execution → post-execution (all stages) |
| **FC2 Inter-Agent Misalignment (32.3%)** | FM-2.1 | Conversation reset | Unwarranted restart of the dialogue, losing progress | 2.2% | execution |
| | FM-2.2 | Fail to ask for clarification | Does not request missing information when it is unclear | 6.8% | pre-execution → execution |
| | FM-2.3 | Task derailment | Drifts from the intended objective | 7.4% | execution |
| | FM-2.4 | Information withholding | Does not share information other agents need | 0.8% (slide); 0.85% (paper text) | pre-execution → execution |
| | FM-2.5 | Ignored other agent's input | Disregards other agents' input or recommendations | 1.9% | execution |
| | FM-2.6 | Reasoning-action mismatch | Actions contradict the agent's stated reasoning | 13.2% | pre-execution → execution |
| **FC3 Task Verification (23.5%)** | FM-3.1 | Premature termination | Ends before objectives are met or necessary information is exchanged | 6.2% | execution → post-execution |
| | FM-3.2 | No or incomplete verification | Omits or only partly performs checking of outputs | 8.2% | post-execution |
| | FM-3.3 | Incorrect verification | Verification is inadequate and lets errors through | 9.1% | post-execution |

**Interpretation the paper states**
- FC1 failures surface during execution but often reflect flaws in pre-execution design.
- FC2 needs deeper "social reasoning", a theory-of-mind gap, beyond protocol fixes.
- FC3 needs multi-level verification, because verifiers tend toward superficial checks.
- Verification flaws also occur in successful runs. FM-3.3 appeared in 20% of successful and 25% of failed ChatDev runs.

**Remedies (paper Table 4; the extraction of this table's layout was imperfect)**
- Tactical: clear role and task definitions; further discussion; self-verification; conversation-pattern design; mutual disambiguation; modular agent design; topology redesign for verification.
- Structural: comprehensive verification; confidence quantification; standardized communication protocols; probabilistic confidence measures; unit-test generation.

**Annotation tooling.** An o1-based LLM judge reached 94% accuracy (κ = 0.77) against human labels, usable for annotating new traces at scale.

**Use as a mapping axis.** Code Codex and Spider-Agent ELT-Bench failure traces with FM IDs. For single-agent traces, FC2 modes apply to the agent's interaction with tools, the environment, or its own earlier plan.

### X-07 — Three-tier failure summary and coordination-failure causes
Source: L08 p.82 (summary); L08 p.76 (CooperBench causes, Khatua et al. 2026).

| Tier | Failure classes |
|---|---|
| General failures (MAST) | System design; inter-agent; verification |
| Coordination failures (CooperBench) | Expectation (42%); commitment (32%); communication (26%) |
| Behavioral failures (Zou 2026) | Lack of diversity (conformity); hostile conflict resolution (settling by force) |

CooperBench definitions:
- **Expectation**: one agent clearly communicated its work, but the other treats it as not being done, failing to model the partner's code state.
- **Commitment**: an agent does not do what it promised, or never establishes or maintains a verifiable integration contract.
- **Communication**: breakdowns in information sharing and decision loops, where intentions, questions or status are not conveyed.

### X-08 — Coordination infrastructure and the engineering-swarm lessons
Source: L08 p.52–56, p.68, p.87–89.

**Task ledger functions (p.54)**
- Track the task: objective, current plan, unresolved questions.
- Track execution: assignments, dependencies, progress, blockers.
- Guide decisions: use the current state to choose what runs next.
- Support recovery: update the plan or retry when execution stalls.

**Magentic-One's two ledgers (p.55)**
- Task Ledger:
  - given or verified facts
  - facts to look up
  - facts to derive (computation or logic)
  - educated guesses
  - task plan
- Progress Ledger:
  - Is the task complete?
  - Is there an unproductive loop?
  - Is progress being made?
  - Who is the next speaker, and with what instruction?
- If the stall count exceeds 2, the orchestrator replans.

**Engineering-swarm coordination protocol (p.87–88)**
1. Claim a task in `current_tasks/`, choosing another task on a claim conflict.
2. Implement and test locally.
3. Pull, merge and push.
4. Release the claim.
5. On a new session, read prior progress from README and progress files, which serve as both inter-agent communication and shared memory.

**Lessons learned (p.89)**
1. Strong tests guide autonomous work.
2. Design for parallelism by exposing separable failures and subtasks.
3. Make coordination explicit: claim tasks, work in separate clones, integrate through git.
4. Preserve knowledge across sessions: shared documentation, progress notes, records of failed approaches.
5. Make feedback efficient: concise error summaries, searchable logs, fast test subsets, periodic progress updates.
6. Assign complementary goals.

### X-09 — Three pillars of optimization and per-technique data requirements
Source: L09 p.8 for the pillars. The requirements table synthesizes across L07–L09 and the readings; ELT notes are **[Implication]**.

**Pillars (p.8).** All three are required.

| Pillar | Examples |
|---|---|
| Data | training data, rollouts, demonstrations, human feedback |
| System or model | language model, compound AI system, workflow, agentic system |
| Evaluation and metric | pass rate, exact match or LLM judge, cost and latency |

**What each technique needs**

| Technique | Training or dev data needed | Signal needed | Scale reported in course or readings | ELT note [Implication] |
|---|---|---|---|---|
| AWM workflow induction (C-S07-10) | Task trajectories | Per-trajectory success judgment (ground truth or LLM evaluator) | Gains visible after ≈40 queries | Solved ELT runs, judged by table match |
| Voyager skill library (C-S07-09) | The agent's own runs | Self-verification before a skill is admitted | Curriculum-driven, online | Verified loader and macro snippets |
| Reflexion (C-S07-13) | None beyond the task | An evaluator per attempt (tests, exact match, heuristic) | A few trials per task | dbt compile, run and test results |
| Mem0 / A-Mem / sleep-time compute (C-S07-15) | The interaction stream | None; LLM-judged updates | Online | Pre-task schema profiling needs only source access |
| G-Memory (C-S08-13) | Multi-agent traces with outcomes | Task outcome | Accumulated over tasks | Only if traces persist across tasks |
| DyLAN team selection (C-S08-06) | A few representative queries | Peer ratings plus the agreed answer | A small query set | Low priority |
| Few-shot ordering (C-S09-02) | Training examples | Entropy on a self-generated probe set; no labels | Small | Low priority |
| Bootstrapped few-shot plus random search (C-S09-03) | Training inputs (labels only if the metric uses them) plus a dev set | Programmatic metric used to keep or discard traces | GSM8K-scale sets | Verified trajectory snippets as demonstrations |
| OPRO (C-S09-04) | Scored dev set | Scalar score per instruction | Many iterations | Low priority |
| MIPROv2 (C-S09-05) | About 500 train and 500 dev in the paper | Programmatic metric; a proposer LM | 20–50 full-evaluation trials; ≈2.3k–6.9k rollouts in GEPA's comparison | Fits per-module scoring better than full episodes |
| TextGrad (C-S09-06) | Training examples | Evaluation instruction or loss, as text | – | – |
| GEPA (C-S09-07) | ≈100–150 train (feedback) plus ≈100–300 validation (Pareto); minibatch of 3 | Metric plus *textual* feedback μ_f | ≈1.8k–7k rollouts; ≈$67–86 per optimizer across 6 benchmarks on GPT-4.1 mini | μ_f = per-table diff text; needs a disjoint ELT dev split |
| SFT on teacher rollouts (C-S09-08) | Thousands to 100K teacher trajectories over diverse tasks; optionally verified | Teacher outputs (cross-entropy); a verifier for rejection sampling | 316→100K trajectories, still improving | Needs a synthetic ELT task generator |
| RL / GRPO (C-S09-09, C-S09-10) | Task prompts plus executable environments | A verifiable reward or reward model; G samples per prompt | ≈144K questions, G = 64 (DeepSeekMath); 24k rollouts per task (GEPA's GRPO baseline) | Table-match reward is exact; environment cost dominates |
| On-policy distillation (C-S09-11) | Prompts | Teacher token log-probs on student samples | 1,800 GPU hours against 17,920 for RL (Qwen3) | Needs a white-box teacher |
| Darwin Gödel Machine (C-S09-13) | Benchmark split usable for repeated evaluation | Benchmark score with staged evaluation (10 → 60 → 200 tasks) | ≈80 iterations | Harness-feature checklist; costly to run |
| Meta-Harness (C-S09-14) | Task set with automatic scoring | Score plus full logs on the filesystem | ≈40 harness evaluations | Closest analogue to searching gumbo harness variants |
| Auto-research (C-S09-15) | Any repository plus a metric | A trustworthy, game-resistant metric | 83 experiments in the example run | Sandbox the scorer |
| BetterTogether (C-S09-16) | Union of prompt-optimization and fine-tuning data | Metric | – | Later phase, open-weight models only |

Dev and test discipline: every optimizer above overfits if the dev data overlaps the evaluation tasks. GEPA and MIPROv2 both report held-out test sets distinct from their train and validation splits.

### X-10 — Weight-optimization method table and the context-versus-weight decision checklist
Source: L09 p.98–99, p.104, p.121–122.

**Weight optimization summary (p.104, reproduced)**

| Method | Trajectory source | Learning signal | Training objective |
|---|---|---|---|
| Supervised fine-tuning | Collected demonstrations | Reference tokens and actions | Maximize the likelihood of demonstrated behavior |
| Reinforcement learning | Student-generated trajectories | Task rewards | Maximize expected reward |
| On-policy distillation | Student-generated trajectories | Teacher token probabilities at student-generated prefixes | Minimize divergence from the teacher on student-generated trajectories |

**Sampling and density (p.99)**

| Method | Sampling | Signal |
|---|---|---|
| SFT | off-policy | dense |
| RL | on-policy | sparse |
| On-policy distillation | on-policy | dense |

**Decision checklist (p.121–122)**
- Use context optimization when:
  - the model is API-only, with no fine-tuning access
  - optimization must be rerun frequently and quickly, on simpler infrastructure
  - environment interactions are expensive, so sample efficiency matters
- Use weight optimization when:
  - context optimization fails, especially for small models with weak instruction following
  - a capable teacher exists and a cheaper model is wanted (distillation)
  - the context is getting too long, so weights avoid prompt bloat
- Supporting evidence:
  - Prompt optimization is much more sample-efficient than RL (GEPA against GRPO).
  - Weight optimization is data-hungry but scales to thousands of examples (OpenThoughts-Agent).
  - Alternation can win (BetterTogether).

### X-11 — Memory type × ELT knowledge class [Implication]
This table is a synthesis, built from C-S07-03 to C-S07-15 and X-01, of where an ELT agent's knowledge could live. It is not course content.

| CoALA memory type | Schema knowledge | dbt conventions | Prior-task lessons | Course mechanism to borrow |
|---|---|---|---|---|
| Working (context) | Pinned compact catalog of tables in scope: columns, types, keys | The active checklist of conventions for the current model | Lessons retrieved for this task | MemGPT working context plus a pressure warning (C-S07-12); Magentic-One task ledger (C-S08-12) |
| Episodic | Raw introspection outputs per run, kept on disk and searchable | Past `dbt run` logs | Full trajectories of past ELT tasks, successful and failed | Generative Agents stream and scoring (C-S07-14); MemGPT recall storage |
| Semantic | Per-source schema facts and discovered quirks (e.g., epoch-seconds timestamps, duplicate keys) | Project-level facts (e.g., target naming scheme) | Distilled insights (e.g., "cast before join") | Mem0 ADD/UPDATE/DELETE/NOOP (C-S07-15); G-Memory insight graph (C-S08-13); sleep-time profiling |
| Procedural | Introspection scripts | Skill files for layering, `ref()`/`source()`, materializations, tests | Induced workflows; verified macros and templates | Skill files (C-S07-11); AWM (C-S07-10); Voyager library (C-S07-09); GEPA-optimized module prompts (C-S09-07) |
| Parametric | The base model's SQL dialect knowledge | The base model's dbt familiarity | – (only via SFT or RL) | SFT, RL, OPD (C-S09-08 to C-S09-11) |

---

## 4. Gaps and caveats

**Slide decks.** All pages of L07 (103), L08 (92) and L09 (125) were read.
- Image-only or figure-centric pages were rendered at 80 dpi and read as 2×2 contact sheets, with one slide (L08 p.72) re-rendered alone at higher resolution. Examples of such pages are L07 p.65, 66, 93; L08 p.3, 15, 35; and many L09 result pages.
- Numbers marked "≈" were read off plots and are approximate. This covers the Kim box plots, the LongMemEval-v2 and MemoryArena figures, the DGM curves, the GEPA and GRPO rollout curves, and the OpenThoughts-Agent scaling curves.
- Small-font tables were legible but transcribed by eye (L07 p.91 MemoryArena; L08 p.61 G-Memory). Individual MemoryArena cells were not all transcribed; only row-group ranges are reported.
- Text extraction garbles the "ti", "tt" and "ff" ligatures. Text was read through this, with figures cross-checked against renders.

**Readings.** All nine P readings were accessed through arXiv HTML. The extraction tool returned model-generated summaries of the pages rather than verbatim text, so fine-grained details from the readings carry some extraction risk.
- Only the first ≈100k characters of each HTML page were processed, except GEPA and MAST, whose appendices were also read.
- Kim et al. (≈191k characters): later sections and appendices were not read.
- CoALA, MemGPT, Generative Agents, AutoGen and DeepSeekMath: trailing portions, mostly appendices and references, were not read.
- The MIPROv2 and DeepSeekMath abstract pages carry only abstracts. Their HTML full text (2406.11695; 2402.03300v3) was used instead.

**Known discrepancies.**
- MAST FM-2.4 prevalence is 0.80% on the slide and 0.85% in the paper text.
- MAST's category totals (44.2%, 32.3%, 23.5%) and per-mode stage spans come from the slide figure. They were not found in the paper text that was extracted, where the figure is an image.
- The MAST paper describes the +9.4% ChatDev gain both as a role-specification change and as a "CEO has the final say" workflow change.
- GEPA's abstract claims up to 20% over GRPO, while its Observation 1 cites 19.0%.
- Kim et al.'s Finance-Agent centralized gain is +81% on the slide and +80.8% in the paper.

**Not covered.**
- Secondary readings cited on slides were represented at slide level only: Voyager, AWM, Reflexion, MemoryOS, Mem0, A-Mem, sleep-time compute, LoCoMo, PersonaMem, LongMemEval-v2, MemoryArena, DyLAN, MetaGPT, Magentic-One, G-Memory, CooperBench, Zou 2026, the C-compiler case study, OPRO, STaR, DSPy, TextGrad, FireAct, OpenThoughts-Agent, on-policy distillation, DGM, Meta-Harness, autoresearch and BetterTogether.
- Lecture videos were not watched.
- Context compaction as a general harness technique is treated mainly in other sessions (S2, S6 and HW1 per the course index). In S7–S9 it appears only via MemGPT's queue manager, MemoryOS and DGM's discovered auto-summarization.
