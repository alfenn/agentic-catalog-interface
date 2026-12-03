# CS329Z course index (for splitting the reading work)

Source: https://cs329z.stanford.edu/ and every course page it links, retrieved 2026-12-02.
The site is static HTML (no JavaScript needed except the HW2 gallery pages), so plain `curl` works.
The site's source, including the machine-readable schedule, is public at
https://github.com/cs329z/cs329z.github.io (`data/schedule.json`, `data/deadlines.json`, `pages/*.md`).
Every arXiv link below was checked and resolves to the stated title; every other reading link returned HTTP 200 (redirects noted).

## 1. Course

- **Title:** CS 329Z: Engineering AI Agents, Stanford, Fall 2026 (Autumn 2026-27), 3 units, class number 27855.
- **Meets:** Mon/Wed 1:30-2:50 p.m., Skilling Auditorium. Final demo day Wed Dec 9, 3:30-6:30 p.m.
- **Instructors:** Diyi Yang, Michael Ryan, John Yang. **TAs:** Owen Queen, Anusheh Chaudry, Shreyas Sharma, Houjun Liu.
- **Prerequisites:** CS224N, CS224U, CS224V, CS336, or equivalent NLP background.
- **Sponsors listed:** Google, Laude Institute, Thinking Machines.

**Description (paraphrased from the home page).**
The course treats the move from single language models to compound AI systems (LLMs plus retrievers, tools, and optimizers) as a basic change in how AI applications get built.
It covers the full range from simple LLM pipelines through compound systems to autonomous agents.
Students learn to choose problems, decompose them, select components, collect and curate data, build evaluations, and reason about design tradeoffs in practice.
Core components (RAG, tool use, agent loops) are built from scratch first, and frameworks such as DSPy come afterwards as abstractions over those patterns.
Coursework is two applied homeworks plus a quarter-long project.

**Stated themes** (the schedule's theme tags, in order): Foundations & Landscape; Building Blocks; Frameworks & Agent Design; Memory & Multi-Agent Systems; Optimization; Data for Agentic Systems; Evaluation for Agentic Systems; Safety; Coding Agents & Personal Agents; Open Problems & Final Demos.
The project page groups the central topics as: building agents (retrieval, tool use, memory, multi-agent systems, optimization), the data agents need, and evaluating agents and making them safe.

**Stated learning goals** (from the description): pick problems worth solving with agents; decompose problems; select components; collect and curate data; build evaluations; reason about design tradeoffs; build RAG, tool use, and agent loops from scratch before using frameworks.

## 2. Session list

Numbering: "S#" is the order of class sessions on the schedule.
"Deck" is the slide filename number, which counts every session including guest sessions, so guest sessions without slides leave gaps (no `lecture14.pdf`, `lecture16.pdf`, or `lecture19.pdf`; all three return 404).
The YouTube titles use a third numbering that skips guest sessions (for example, S11 is "Lecture 10" on YouTube).
Presenters come from the YouTube video titles and the slide title pages; most instructor decks list all three instructors on the title slide.

All slide decks are PDFs under `https://web.stanford.edu/class/cs329z/slides/`, publicly downloadable with no login.
All videos are public YouTube uploads (embedding is disabled, but they play on youtube.com).

| S# | Date | Theme | Title | Presenter | Slides (PDF) | Pages / MB | Video | Text readable? |
|---|---|---|---|---|---|---|---|---|
| 1 | Wed Sep 23 | Foundations & Landscape | Introduction: What Are Agentic Systems? | Diyi Yang | [lecture01.pdf](https://web.stanford.edu/class/cs329z/slides/lecture01.pdf) | 71 / 7.8 | https://youtu.be/DGI4vucR71w | Yes |
| 2 | Mon Sep 28 | Foundations & Landscape | LLMs for Builders | Michael Ryan | [lecture02.pdf](https://web.stanford.edu/class/cs329z/slides/lecture02.pdf) | 176 / 17.3 | https://youtu.be/Vr1NzH8bT44 | Yes |
| 3 | Wed Sep 30 | Building Blocks | Retrieval-Augmented Generation (RAG) (+ project overview) | Diyi Yang | [lecture03.pdf](https://web.stanford.edu/class/cs329z/slides/lecture03.pdf) | 63 / 3.7 | https://youtu.be/psLc-46GqY0 | Yes (fully tested) |
| 4 | Mon Oct 5 | Building Blocks | Tool Use & Function Calling | Diyi Yang | [lecture04.pdf](https://web.stanford.edu/class/cs329z/slides/lecture04.pdf) | 68 / 6.0 | https://youtu.be/s0S38lz6O7M | Yes |
| 5 | Wed Oct 7 | Frameworks & Agent Design | Frameworks & Orchestration | Michael Ryan | [lecture05.pdf](https://web.stanford.edu/class/cs329z/slides/lecture05.pdf) | 132 / 14.4 | https://youtu.be/q0Q-Hy8TTps | Yes; code: https://github.com/cs329z/lecture5-frameworks |
| 6 | Mon Oct 12 | Frameworks & Agent Design | Agent Design Patterns & Scaffolds | Michael Ryan | [lecture06.pdf](https://web.stanford.edu/class/cs329z/slides/lecture06.pdf) | 86 / 10.9 | https://youtu.be/JC_pLC5EX_w | Yes (fully tested) |
| 7 | Wed Oct 14 | Memory & Multi-Agent Systems | Agent Memory Architectures | Michael Ryan | [lecture07.pdf](https://web.stanford.edu/class/cs329z/slides/lecture07.pdf) | 103 / 21.8 | https://youtu.be/qh5tP6PBZ6U | Yes |
| 8 | Mon Oct 19 | Memory & Multi-Agent Systems | Multi-Agent Systems | Michael Ryan | [lecture08.pdf](https://web.stanford.edu/class/cs329z/slides/lecture08.pdf) | 92 / 25.8 | https://youtu.be/TlX_ft_PQIM | Yes |
| 9 | Wed Oct 21 | Optimization | Optimization | Michael Ryan | [lecture09.pdf](https://web.stanford.edu/class/cs329z/slides/lecture09.pdf) | 125 / 22.8 | https://youtu.be/e_m99aR7_3Q | Yes |
| 10 | Mon Oct 26 | (guest) | Guest Lecture: Terminal-Bench (deck title: "Evaluating Agents / Terminal-Bench and Harbor") | Ryan Marten, Alex Shaw (Laude Institute) | [lecture10.pdf](https://web.stanford.edu/class/cs329z/slides/lecture10.pdf) | 64 / 5.1 | https://youtu.be/7GW-9ug2nvw | Partly: 14 of 64 pages have no text layer (OCR needed) |
| 11 | Wed Oct 28 | Data for Agentic Systems | What Data Do Agents Need? | John Yang | [lecture11.pdf](https://web.stanford.edu/class/cs329z/slides/lecture11.pdf) | 75 / 10.6 | https://youtu.be/HbgZFwWj4vY | Yes |
| 12 | Mon Nov 2 | Data for Agentic Systems | Data Selection & Quality | John Yang | [lecture12.pdf](https://web.stanford.edu/class/cs329z/slides/lecture12.pdf) | 70 / 5.7 | https://youtu.be/y2cwbmOy12U | Yes |
| 13 | Wed Nov 4 | Evaluation for Agentic Systems | Evaluation Fundamentals & Benchmark Design | John Yang | [lecture13.pdf](https://web.stanford.edu/class/cs329z/slides/lecture13.pdf) | 71 / 13.2 | https://youtu.be/_iVIugwpiUI | Yes |
| 14 | Mon Nov 9 | (guest) | Fireside Chat with Andrew Ng | Andrew Ng, hosted by Diyi Yang | none | - | https://youtu.be/aDHf1r6ZZRA | Video only |
| 15 | Wed Nov 11 | Evaluation for Agentic Systems | LLM-as-Judge & Evaluation Infrastructure | John Yang | [lecture15.pdf](https://web.stanford.edu/class/cs329z/slides/lecture15.pdf) | 88 / 14.1 | https://youtu.be/J61-q-mk9y0 | Yes |
| 16 | Mon Nov 16 | (guest) | Guest Lecture: SWE-bench | Carlos Jimenez, Alexander Wettig (Anthropic); video title adds John Yang | none | - | https://youtu.be/heiGKFgvJvk | Video only |
| 17 | Wed Nov 18 | Safety | Agent Safety & Guardrails (deck title: "Safety and Risks") | Diyi Yang | [lecture17.pdf](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf) | 64 / 6.2 | https://youtu.be/svGRZtwuUs4 | Yes (page 3 has no text layer) |
| - | Mon Nov 23 | - | No class (Thanksgiving) | - | - | - | - | - |
| - | Wed Nov 25 | - | No class (Thanksgiving) | - | - | - | - | - |
| 18 | Mon Nov 30 | Coding Agents & Personal Agents | Coding & Software Agents | Not stated (title slide lists all three instructors) | [lecture18.pdf](https://web.stanford.edu/class/cs329z/slides/lecture18.pdf) | 84 / 13.1 | not posted yet | Yes (fully tested) |
| 19 | Wed Dec 2 | Coding Agents & Personal Agents | Personal Agents | Not stated | not posted yet | - | not posted yet | Nothing to read yet (readings only) |
| 20 | Wed Dec 9 | Open Problems & Final Demos | Final Project Demo Day | students | - | - | - | - |

Totals: 16 slide decks, 1,432 pages, about 200 MB. 17 videos posted (S18 and S19 have none yet).
"Readable" means the PDF downloaded without login and has a text layer. Decks 03, 06, 10, and 18 were checked on every page; the others were checked on pages 1-10 only, so a few image-only slides may still turn up in them.

### One-line session scope (from the schedule blurbs)

- **S1 Intro:** history and anatomy of an agent (LLM core, reasoning, memory, tools, environment); compound AI systems; workflows vs. agents; reliability, training, safety, evaluation challenges.
- **S2 LLMs for Builders:** decoding, attention (linear/hybrid) and context length, pretraining to post-training, inference and test-time scaling, structured I/O and constrained decoding, context engineering.
- **S3 RAG:** indexing (chunking, contextual retrieval, RAPTOR, HNSW), BM25/DPR/hybrid retrievers, reranking, ColBERT, agentic RAG (Self-RAG, Search-R1), failure modes; course project overview.
- **S4 Tool Use:** Toolformer, Gorilla and ToolLLM, REST to function calling to MCP, evaluating tool use (BFCL, ToolBench, tau-bench), failure modes.
- **S5 Frameworks & Orchestration:** data/system/evals pillars; DSPy and LangGraph demos; tour of open-source harnesses (mini-SWE-agent, OpenHands, Pi); Temporal durable orchestration; observability; best practices.
- **S6 Design Patterns & Scaffolds:** five composable workflow patterns; ReAct, Reflexion, CodeAct, ReWOO; context management (event logs, compaction, observation masking, context isolation); Pi harness case study.
- **S7 Memory:** working/episodic/semantic/procedural memory; skill libraries, MemGPT-style tiers, reflective consolidation, maintenance; memory benchmarks; forgetting, privacy, over-personalization.
- **S8 Multi-Agent:** single vs. multi-agent; orchestrator/swarm/hybrid; handoffs, message boards, A2A; task ledgers, shared memory, worktree isolation; why multi-agent systems fail.
- **S9 Optimization:** context optimization (bootstrapped few-shot, MIPROv2, OPRO, TextGrad, GEPA); weight optimization (SFT on rollouts, PPO/GRPO RL, on-policy distillation); agents as optimizers (Darwin Godel Machine, autoresearch); prompts vs. weights.
- **S10 Terminal-Bench (guest):** benchmarking agents on real terminal tasks; Terminal-Bench and the Harbor harness.
- **S11 Data Needs:** traces, demonstrations, feedback; data for optimization vs. evaluation; data flywheels; synthetic data; data from human-agent interaction.
- **S12 Data Selection & Quality:** informative-data selection, filtering, tiny targeted benchmarks, annotation, quality assessment, datasets from agent traces.
- **S13 Eval Fundamentals:** why evals are hard; the 4-tuple framework (request, environment, stopping criteria, scorer); good-benchmark properties; realistic scaffolding; reliability dimensions.
- **S14 Andrew Ng fireside:** conversation, no slides.
- **S15 LLM-as-Judge & Eval Infrastructure:** three grader types, judge prompts, judge biases, pairwise vs. pointwise, pass@k vs. pass^k, harness design, Anthropic's 8-step eval roadmap.
- **S16 SWE-bench (guest):** evolution and future of coding evaluations.
- **S17 Safety:** privacy risks of tool access, direct and indirect prompt injection, red-teaming, sandboxing and permission models, output guardrails, liability, responsible deployment, human-in-the-loop.
- **S18 Coding & Software Agents:** SWE-agent, Claude Code, and OpenHands architectures; scaffolds as design decisions; SWE-bench and the 4-tuple framework in practice; future of software development.
- **S19 Personal Agents:** reactive to proactive agents; General User Models (GUM); next-action prediction; open-source proactive agents; privacy and trust; mixed initiative.

## 3. Readings

The site lists a "Readings" block per session and, for some sessions, a collapsed "Additional readings" block.
The site never uses the words required or optional; below, **P** = listed under "Readings" (primary, treat as required) and **A** = listed under "Additional readings" (treat as optional).
57 readings in total: 43 primary, 14 additional.

| S# | P/A | Reading | URL |
|---|---|---|---|
| 1 | P | Zaharia et al. "The Shift from Models to Compound AI Systems." BAIR Blog (2024) | https://bair.berkeley.edu/blog/2024/02/18/compound-ai-systems/ |
| 1 | P | Weng. "LLM Powered Autonomous Agents." Lil'Log (2023) | https://lilianweng.github.io/posts/2023-06-23-agent/ |
| 1 | P | Kapoor et al. "AI Agents That Matter." TMLR (2025) | https://arxiv.org/abs/2407.01502 |
| 2 | P | Vaswani et al. "Attention Is All You Need." NeurIPS (2017) | https://arxiv.org/abs/1706.03762 |
| 2 | P | Katharopoulos et al. "Transformers are RNNs: Fast Autoregressive Transformers with Linear Attention." ICML (2020) | https://arxiv.org/abs/2006.16236 |
| 2 | P | Rajasekaran et al. "Effective Context Engineering for AI Agents." Anthropic (2025) | https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents (redirects to /research/...) |
| 3 | P | Lewis et al. "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks." NeurIPS (2020) | https://arxiv.org/abs/2005.11401 |
| 3 | P | Karpukhin et al. "Dense Passage Retrieval for Open-Domain Question Answering." EMNLP (2020) | https://arxiv.org/abs/2004.04906 |
| 3 | P | Khattab & Zaharia. "ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT." SIGIR (2020) | https://arxiv.org/abs/2004.12832 |
| 4 | P | Schick et al. "Toolformer: Language Models Can Teach Themselves to Use Tools." NeurIPS (2023) | https://arxiv.org/abs/2302.04761 |
| 4 | P | Patil et al. "Gorilla: Large Language Model Connected with Massive APIs." NeurIPS (2024) | https://arxiv.org/abs/2305.15334 |
| 4 | P | Model Context Protocol Specification, revision 2025-06-18 | https://modelcontextprotocol.io/specification/2025-06-18 |
| 5 | P | Khattab et al. "DSPy: Compiling Declarative Language Model Calls into Self-Improving Pipelines." ICLR (2024) | https://arxiv.org/abs/2310.03714 |
| 5 | P | LangChain. "LangGraph Overview." LangChain Docs | https://docs.langchain.com/oss/python/langgraph/overview |
| 5 | P | Arena.ai. "HarnessTax: How Much Does the Harness Matter for Coding Agents?" Arena Blog (2026) | https://arena.ai/blog/coding-agents-harness-tax |
| 6 | P | Yao et al. "ReAct: Synergizing Reasoning and Acting in Language Models." ICLR (2023) | https://arxiv.org/abs/2210.03629 |
| 6 | P | Schluntz & Zhang. "Building Effective AI Agents." Anthropic (2024) | https://www.anthropic.com/engineering/building-effective-agents (redirects to /research/...) |
| 6 | P | LangChain. "Context Engineering." LangChain Blog (2025) | https://www.langchain.com/blog/context-engineering-for-agents |
| 6 | A | Shinn et al. "Reflexion: Language Agents with Verbal Reinforcement Learning." NeurIPS (2023) | https://arxiv.org/abs/2303.11366 |
| 6 | A | Wang et al. "Executable Code Actions Elicit Better LLM Agents" (CodeAct). ICML (2024) | https://arxiv.org/abs/2402.01030 |
| 7 | P | Sumers et al. "Cognitive Architectures for Language Agents" (CoALA). TMLR (2024) | https://arxiv.org/abs/2309.02427 |
| 7 | P | Packer et al. "MemGPT: Towards LLMs as Operating Systems." arXiv (2023) | https://arxiv.org/abs/2310.08560 |
| 7 | P | Park et al. "Generative Agents: Interactive Simulacra of Human Behavior." UIST (2023) | https://arxiv.org/abs/2304.03442 |
| 8 | P | Wu et al. "AutoGen: Enabling Next-Gen LLM Applications via Multi-Agent Conversation." COLM (2024) | https://arxiv.org/abs/2308.08155 |
| 8 | P | Cemri et al. "Why Do Multi-Agent LLM Systems Fail?" NeurIPS D&B (2025) | https://arxiv.org/abs/2503.13657 |
| 8 | P | Kim et al. "Towards a Science of Scaling Agent Systems." arXiv (2025) | https://arxiv.org/abs/2512.08296 |
| 9 | P | Agrawal et al. "GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning." ICLR (2026) | https://arxiv.org/abs/2507.19457 |
| 9 | P | Opsahl-Ong et al. "Optimizing Instructions and Demonstrations for Multi-Stage Language Model Programs" (MIPROv2). EMNLP (2024) | https://arxiv.org/abs/2406.11695 |
| 9 | P | Shao et al. "DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models" (GRPO). arXiv (2024) | https://arxiv.org/abs/2402.03300 |
| 10 | P | Terminal-Bench project site (leaderboard, tasks, harness) | https://www.tbench.ai/ |
| 10 | P | Merrill et al. "Terminal-Bench: Benchmarking Agents on Hard, Realistic Tasks in Command Line Interfaces." ICLR (2026) | https://arxiv.org/abs/2601.11868 |
| 11 | P | Shankar. "Data Flywheels for LLM Applications." (2024) | https://www.sh-reya.com/blog/ai-engineering-flywheel/ |
| 11 | A | Tan et al. "Large Language Models for Data Annotation and Synthesis: A Survey." EMNLP (2024) | https://arxiv.org/abs/2402.13446 (site links https://aclanthology.org/2024.emnlp-main.54/) |
| 12 | P | Yang et al. "SWE-smith: Scaling Data for Software Engineering Agents." NeurIPS D&B (2025) | https://arxiv.org/abs/2504.21798 |
| 12 | P | Shankar et al. "Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences." UIST (2024) | https://arxiv.org/abs/2404.12272 |
| 12 | A | Zhou et al. "LIMA: Less Is More for Alignment." NeurIPS (2023) | https://arxiv.org/abs/2305.11206 |
| 13 | P | Zhu et al. "Establishing Best Practices for Building Rigorous Agentic Benchmarks." (2025) | https://arxiv.org/abs/2507.02825 |
| 13 | A | Press. "How to Build Good Language Modeling Benchmarks." (2024) | https://ofir.io/How-to-Build-Good-Language-Modeling-Benchmarks/ |
| 13 | A | Polo et al. "tinyBenchmarks: Evaluating LLMs with Fewer Examples." ICML (2024) | https://arxiv.org/abs/2402.14992 |
| 14 | - | (no readings) | - |
| 15 | P | Grace et al. "Demystifying Evals for AI Agents." Anthropic (2026) | https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents (redirects to /research/...) |
| 15 | P | Zheng et al. "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena." NeurIPS (2023) | https://arxiv.org/abs/2306.05685 |
| 15 | P | Ryan et al. "AutoMetrics: Approximate Human Judgements with Automatically Generated Evaluators." ICLR (2026) | https://arxiv.org/abs/2512.17267 |
| 15 | A | Zhu et al. "AutoLibra: Agent Metric Induction from Open-Ended Human Feedback." ICLR (2026) | https://arxiv.org/abs/2505.02820 (site links https://openreview.net/forum?id=4BjGVZ7Bxn, which serves a bot challenge to scripts) |
| 16 | P | Jimenez et al. "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?" ICLR (2024) | https://arxiv.org/abs/2310.06770 |
| 17 | P | Shao et al. "PrivacyLens: Evaluating Privacy Norm Awareness of LMs in Action." NeurIPS D&B (2024) | https://arxiv.org/abs/2409.00138 |
| 17 | P | Zhang & Yang. "Searching for Privacy Risks in LLM Agents via Simulation." arXiv (2025) | https://arxiv.org/abs/2508.10880 |
| 17 | P | Li. "Agentic LLMs as Powerful Deanonymizers." arXiv (2026) | https://arxiv.org/abs/2601.05918 |
| 17 | A | Wen et al. "Contextualized Privacy Defense for LLM Agents." arXiv (2026) | https://arxiv.org/abs/2603.02983 |
| 17 | A | OpenAI. "Understanding Prompt Injections: A Frontier Security Challenge." (2025) | https://openai.com/index/prompt-injections/ |
| 17 | A | Anthropic. "Anthropic's Responsible Scaling Policy." (2023) | https://www.anthropic.com/news/anthropics-responsible-scaling-policy |
| 18 | P | Yang et al. "SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering." NeurIPS (2024) | https://arxiv.org/abs/2405.15793 |
| 18 | P | Wang et al. "OpenHands: An Open Platform for AI Software Developers." ICLR (2025) | https://arxiv.org/abs/2407.16741 |
| 18 | A | Anthropic. "Claude Code: Best Practices for Agentic Coding." (2025) | https://www.anthropic.com/engineering/claude-code-best-practices (redirects to https://code.claude.com/docs/en/best-practices) |
| 18 | A | Young. "Effective Harnesses for Long-Running Agents." Anthropic (2025) | https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents (redirects to /research/...) |
| 19 | P | Shaikh et al. "Creating General User Models from Computer Use." UIST (2025) | https://arxiv.org/abs/2505.10831 |
| 19 | A | Shaikh et al. "Learning Next Action Predictors from Human-Computer Interaction." arXiv (2026) | https://arxiv.org/abs/2603.05923 |
| 19 | A | Steinberger. "OpenClaw: Open-source proactive AI agent." (2025) | https://github.com/openclaw/openclaw |

## 4. Slide text extraction method (confirmed)

Tested end to end on decks 03, 06, and 18 (all pages), plus pages 1-10 of every other deck and all of deck 10.

1. Download (no login): `curl -sL -o <dir>/lectureNN.pdf https://web.stanford.edu/class/cs329z/slides/lectureNN.pdf`.
2. Extract text, one file per slide, with Ghostscript (`/opt/homebrew/bin/gs`, 10.07.1; poppler's `pdftotext` is not installed on this machine):
   `gs -q -dSAFER -dNOPAUSE -dBATCH -sDEVICE=txtwrite -sOutputFile=<dir>/lectureNN-%03d.txt <dir>/lectureNN.pdf`
3. Page count without extracting:
   `gs -q -dNODISPLAY -dSAFER --permit-file-read=<dir>/ -c "(<dir>/lectureNN.pdf) (r) file runpdfbegin pdfpagecount = quit"`
4. Slides with no text layer (mainly deck 10, guest Terminal-Bench: pages 4, 6, 9, 13, 14, 16, 21, 22, 24, 25, 28, 32, 52, 54): render the page and OCR it, or view the PNG directly as an image:
   `gs -q -dSAFER -dNOPAUSE -dBATCH -sDEVICE=png16m -r110 -dFirstPage=N -dLastPage=N -sOutputFile=pN.png lectureNN.pdf` then `tesseract pN.png pN`.
   This OCR path worked on deck 10 page 4.

Known quirks:
- The slide font's "ti", "tt", and "ff" ligatures map to wrong characters, and the substitute differs by deck: "Orchestra0on" (05), "Mul$-Agent" (08), "Op#miza#on" (09), "Pa,erns" (06), "reﬂecFon" and "h4ps" (06). The text stays readable but needs light mental repair; exact-string search for words containing "ti" or "tt" will miss.
- Diagrams and figure content are lost in text extraction; figure-heavy slides need the render-and-view path.
- The built-in PDF page renderer in the agent's Read tool fails on this machine (it needs poppler's `pdftoppm`), so the Ghostscript path is the reliable one.
- Each slide's footer repeats "CS329Z: Engineering AI Agents". Page 2 of most instructor decks is course announcements or a roadmap, so the substantive content starts around page 3.

Videos: the YouTube watch pages report status OK with embedding disabled. Transcript extraction was not tested.

## 5. Assignments and project

| Item | Window / due | Public material | One line |
|---|---|---|---|
| HW1: Build an Agentic Harness | Released Mon Oct 5, due Fri Oct 30 | https://github.com/cs329z/assignment1-harness (handout `cs329z_assignment1_harness.pdf`, 26 pp) | Build an internal assistant for a fictional company with no agent frameworks, only a chat-completion call that returns a string. Part 1 is LLM pipelines over a real email archive (prioritizer, digest, from-scratch BM25, multi-hop RAG). Part 2 is a hand-written tool-calling harness: tool registry and text tool-call format, document retrieval, a sandboxed terminal, context-budget compaction, cross-session memory, approve/deny/redirect by the user, and guardrails. It is graded by deterministic tests, live tests, simulated-user (persona plus judge) evaluation, a field-notes write-up, and a design memo defending each "design decision". Most directly relevant to harness design. |
| HW2: Evaluate an Agent / Building an Evaluation Task | Released Sun Nov 1; task due Mon Nov 23; peer reviews due Sat Dec 5 (site) / Wed Dec 2 (handout) | https://github.com/cs329z/assignment2-evals (site link `assignment2-harness` redirects here; handout `cs329z_assignment2_evaluation.pdf`, 17 pp) | Author one Harbor-format benchmark task (problem statement, Docker environment, verifier tests, oracle solution) using the 4-tuple framework, run mini-SWE-agent with Gemini 3.8 Flash five times on it, analyze validity, realism, reproducibility, and difficulty, then peer-review three classmates' tasks. Earlier sections walk through Harbor and running SWE-bench Verified and Terminal-Bench 2.1 tasks. The logistics page also describes HW2 as building code-based graders, an LLM-as-judge eval, and error analysis. |
| HW2 submissions gallery | Posted late Nov | https://github.com/cs329z/hw2-submissions (104 anonymized Harbor tasks with reports and five agent trajectories each) | Includes data-pipeline-like tasks that may serve as ELT-adjacent examples, for example `ledger-db-migration`, `demand-feature-pipeline-5`, `spark-temporal-join-optimization`, `stream-reconcile`, and several `*-reconciliation` tasks. |
| Lecture 5 code | Oct 7 | https://github.com/cs329z/lecture5-frameworks | Notebook with DSPy, LangGraph, GEPA, and Temporal demos against a small calendar app ("tinycal") whose SDK functions are the agent tools. |
| Paper Video | Due Fri Nov 13; peer reviews of 2 videos due Mon Nov 30 | https://web.stanford.edu/class/cs329z/assignments/paper_video.pdf (6 pp) | A 10-15 minute video on a recent agent paper: explanation, critique and connection to CS329Z, plus added value (running code or a small experiment). |
| Quizzes 1 and 2 | After each HW | none | 10-minute individual oral quizzes on the student's own design decisions. |
| Course project (teams of 1-3) | Proposal Fri Oct 9; midpoint demo video and midway report Fri Nov 6; final demo Wed Dec 9; final report Fri Dec 11 | https://cs329z.stanford.edu/project.html | Design, build, and evaluate an agentic system tied to a course topic. The page stresses defining the evaluation early: task set, data provenance, success criteria, graders (code, LLM judge, human), baselines, and error analysis. Reports use the ICLR format (proposal 1-2 pp, midway 3-4 pp, final 8 pp). The final is scored 20 for the report (Methods 5, Results 10) plus 5 for README-driven reproducibility. Example ideas include "a rigorous evaluation of an existing agent that surfaces its failure modes" and a codebase-specialized coding agent. |

Grading weights: project 40%, homework 15% (7.5% each), quizzes 15%, paper video 10%, peer review 20% (four activities at 5% each).

## 6. Access

Public (no login): the whole course site (home/schedule, logistics, project, hw2-submissions index); all 16 slide PDFs; all 17 posted lecture videos on YouTube; both homework handouts and starter repos; the HW2 submissions repo; the lecture 5 code; the paper video handout; the site source repo; the Google Calendar embed (HTTP 200). A site announcement states that all course materials on the site are publicly available.

Gated:
- Ed Discussion (https://edstem.org/us/courses/106723/discussion): login required.
- Canvas (https://canvas.stanford.edu/courses/233286): redirects to Stanford login. The logistics page says the official lecture recordings are on Canvas; the YouTube uploads cover the same sessions publicly.
- Gradescope (submissions): login required.
- HW2 peer-review assignment page (https://cs329z.stanford.edu/hw2-peer-review/) and the gallery's task metadata: password-gated, with data AES-encrypted in `static/hw2/data.enc`. The task contents themselves are public in the hw2-submissions repo.
- The audit request form was Stanford-account-only and closed Oct 2.
- OpenReview (AutoLibra link) serves a bot challenge to scripts; the arXiv copy (2505.02820) is the readable alternative.

Not yet available on 2026-12-02: the S18 video, the S19 slides and video, and anything for demo day.

## 7. Notes for splitting the work

- No session covers data engineering, ELT, SQL, or data pipelines directly. The closest material is harness and scaffold design (S5, S6, S18, HW1), tool interfaces (S4), context and memory management (S2, S6, S7), multi-agent coordination (S8), optimization (S9), and benchmark and eval design (S10, S13, S15, S16, HW2).
- Page load per theme group: Foundations S1-S2 (247 pp); Building Blocks S3-S4 (131 pp); Frameworks & Design S5-S6 (218 pp); Memory & Multi-Agent S7-S8 (195 pp); Optimization S9 (125 pp); Data S11-S12 (145 pp); Eval S10, S13, S15 (223 pp, plus S16 video); Safety S17 (64 pp); Coding S18 (84 pp).
- S14 and S16 exist only as videos, and S19 so far only as readings.
