# CS 329Z S11-S12: Data for Agentic Systems (research notes)

Scope: Stanford CS 329Z "Engineering AI Agents" (Fall 2026), the two data sessions taught by John Yang (decks list Diyi Yang, Michael Ryan, John Yang).

- **S11 "What Data Do Agents Need?"** Deck `lecture11.pdf`, 75 pages. Primary reading: Shankar, "Data Flywheels for LLM Applications" (blog, July 2024). Additional reading: Tan et al., "Large Language Models for Data Annotation and Synthesis: A Survey" (EMNLP 2024, arXiv 2402.13446).
- **S12 "Data Selection & Quality"** Deck `lecture12.pdf`, 70 pages. Primary readings: Yang et al., "SWE-smith: Scaling Data for Software Engineering Agents" (NeurIPS D&B 2025, arXiv 2504.21798); Shankar et al., "Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences" (UIST 2024, arXiv 2404.12272). Additional reading: Zhou et al., "LIMA: Less Is More for Alignment" (NeurIPS 2023, arXiv 2305.11206).

Page citations use the form `L11 p14`, meaning page 14 of lecture11.pdf. The decks number sessions differently from YouTube: the S12 recap slide calls S11 "Lecture 10". Every page of both decks was read through text extraction, and figure-heavy pages were also rendered and inspected. Section 5 lists what was not fully legible.

Purpose: these notes feed a synthesis that maps Codex CLI and Spider-Agent design decisions onto course concepts and proposes concepts and extensions for gumbo, a data-engineering agent aimed at ELT-Bench. ELT-Bench tasks require extracting and loading heterogeneous sources into a warehouse and then writing dbt transformations, and the output tables are graded against ground truth.

---

## 1. Per-session overview

**S11, "What Data Do Agents Need?"** Lecture 10 tuned the system around a frozen LM. S11 turns to improving the LM itself and argues that data is the main lever for doing so. The deck says LM agent capability improved over two years almost entirely because "agentic" data began to be produced at scale (L11 p3, p5). The session defines agent data as two artifacts. *Trajectories* (conversations) are demonstrations for supervised fine-tuning. *Environments* are a task, a sandbox, and a verifier, which serve as practice grounds for reinforcement learning (L11 p8, p13-17). The deck then surveys five ways to source that data, weighing cost, realism, and scalability for each: human demonstrations, mining the web and world, synthesizing trajectories, synthesizing tasks and environments, and simulating users and environments (L11 p20-57). It closes on what data teaches "by accident": reward hacking, overfitting to one harness, SFT overfitting, RL collapse, and the finding that the best model is not always the best teacher (L11 p58-74). The primary reading moves the argument from training to deployed applications. Shankar's flywheel builds a loop from production outputs: define metrics from real outputs, keep validators aligned with fresh human labels, and feed fixed traces back as few-shot examples. The survey supplies a general taxonomy of how LLMs generate, assess, and are trained on annotations.

**S12, "Data Selection & Quality."** The thesis is that generating tasks and trajectories is now cheap, and the hard part is deciding what to keep (L12 p4, p6). Every pipeline stage discards data: candidate tasks become valid tasks, then learnable tasks, then rollouts, then kept trajectories, then a training mix (L12 p8, p70). Data goes bad in three ways: wrong signal (broken verifiers, hacked successes), no signal (tasks too easy or too hard), and redundant signal (L12 p10). The session covers three selection problems in turn. For tasks, the course frames selection as a loop: filter broken tasks, validate by execution, keep tasks the model sometimes solves, and refresh the pool as the model improves (L12 p14-34). For trajectories, a passing test is not a good demonstration; successes need auditing for cheats and sloppiness, and failures can still teach (L12 p36-50). For dataset size, the deck reconciles "less is more" (LIMI) with "more is more" (Orchard). Filtering pays most when the candidate pool is limited, and at scale, size and diversity win (L12 p52-68). The SWE-smith reading supplies the canonical pipeline for generating synthetic, execution-validated tasks: one environment per repository, bugs injected and validated by breaking tests, and LM-written issues. The validators reading supplies the method for aligning automated judges with human grades (coverage, false failure rate, and criteria drift). LIMA backs the claim that a small curated set suffices when the goal is format and style.

---

## 2. Concept catalog

### Session 11: What data do agents need?

#### C-S11-01: Two types of agent data, trajectories and environments
- **Definition:** Agent data comes in two kinds. A *trajectory* is a recorded run of an agent solving a task (think, act, observe, and so on, then submit). An *environment* is a task (instruction plus sandbox) packaged with a mechanism for verifying success. Trajectories are imitated through SFT, and environments are practiced against through RL.
- **Sources:** L11 p8 (training phases: pretraining on internet text, SFT/RLHF on conversations, RL on environments, with a quoted Karpathy post), p9, p13; L12 p9 (repeated as the two things selected).
- **Key claims and evidence:** Web text shows answers, but agents need environments that respond to actions. L11 p9 contrasts a Q&A forum answer with a grep, pytest, edit, pytest loop. Conversations serve as demonstrations, and environments are places to practice (L11 p8).
- **Design levers and variants:** Choose whether to invest in demonstrations (SFT), environments (RL), or both. An environment can also generate trajectories by running an LM in it and recording the run (L11 p15).
- **Diagnostic questions:**
  - Does the agent's model family come from training on trajectories, on environments, or on both, and in which harness?
  - For an evaluated agent, is there any task-plus-verifier environment that resembles the target benchmark, or does it rely entirely on general pretraining?
  - Can the benchmark's tasks be repackaged as environments for local practice without contaminating evaluation?
- **ELT relevance:** An ELT-Bench task is already an environment: source containers, a warehouse, a data-model spec, and a ground-truth comparator. A generator that emits more such environments yields both RL tasks and SFT trajectories.

#### C-S11-02: Anatomy of a trajectory and the loss mask
- **Definition:** A trajectory interleaves context-only segments (system prompt, task, tool outputs) with learned segments (the agent's thoughts and actions). The training objective predicts only the learned segments. The trajectory's format (tool calls, ReAct text, code actions) is set by the harness around the LM.
- **Sources:** L11 p14 (example with roles SYSTEM, USER, AGENT, TOOL and a loss-mask column).
- **Key claims and evidence:** Only agent turns carry loss. Format belongs to the harness, which sets up the harness-overfit problem (C-S11-13).
- **Design levers and variants:** What to mask (tool outputs are context only), which action format to train on, and whether to keep reasoning text.
- **Diagnostic questions:**
  - What action format does the agent use (JSON function calls, fenced bash blocks, custom action grammar), and does it match the format its model was trained on?
  - Are tool outputs truncated or prefixed in ways the model has seen before?
  - If trajectories are logged, are learned and context-only segments separable for later fine-tuning?
- **ELT relevance:** gumbo's SQL, dbt, and connector actions and its warehouse observations need a stable, loggable format if its traces are ever to train a model or serve as few-shot exemplars.

#### C-S11-03: Anatomy of a post-training task or environment
- **Definition:** The course's canonical figure decomposes an environment into five parts: a problem statement (what must be done), the agent (which reads it), a sandbox or environment (terminal, browser, simulator, or real world, where the agent acts and observes), a submission, and verification (unit or end-to-end tests, rubrics, or preference judgments that yield pass or fail).
- **Sources:** L11 p15 (the deck notes the figure returns in the agent-benchmarks lecture).
- **Key claims and evidence:** Running an LM in such an environment and recording its problem solving generates trajectories.
- **Design levers and variants:** Sandbox type, submission format, verifier type (see C-S11-04).
- **Diagnostic questions:**
  - In the benchmark, what exactly counts as the submission: files, warehouse state, or both? Is the verifier visible to the agent?
  - Does the agent have an explicit "submit" step, and does it self-verify before submitting?
  - Which parts of the environment (for example, git history or cached build outputs) leak information about the verifier?
- **ELT relevance:** In ELT-Bench, the problem statement is the source config plus the data-model spec, the sandbox is sources plus Airbyte plus Snowflake plus dbt, the submission is warehouse state, and verification is table existence and row counts (stage 1) followed by a column-vector comparison with ground truth (stage 2).

#### C-S11-04: Reward-source spectrum, from reliable but narrow to general but fuzzy
- **Definition:** For SFT, the signal is predicting the correct action. For RL, reward must come from a verifier. The deck orders verifiers along a spectrum: code tests (deterministic unit tests), rubrics (an LM or human checks whether a checklist is satisfied), LM-as-a-judge (a model compares two or more solutions and ranks them), and human preference (live evaluation where people pick the best answer).
- **Sources:** L11 p16. Reward types and LM-as-judge are deferred to a later lecture.
- **Key claims and evidence:** Tests are reliable but narrow. Judges and preferences are general but fuzzy. R2E-Gym combines execution-based and execution-free verifiers and reaches 51.0% on SWE-bench Verified (best@K), against 42.8% execution-free and 43.7% execution-based alone, from a pass@1 of 34.4% (L11 p50 figure).
- **Design levers and variants:** Pick a point on the spectrum per task family, or combine verifiers in a hybrid.
- **Diagnostic questions:**
  - Which verifier does the agent use internally before submitting (re-running queries, dbt tests, an LM self-critique), and how does it compare with the benchmark's verifier?
  - Is any LM-judge used in the loop aligned with the ground truth, and how was that measured?
  - Would a hybrid of execution checks and an LM judge select better among several candidate pipelines?
- **ELT relevance:** Ground-truth table comparison is a code-test-style verifier, deterministic but brittle about ordering, types, and tolerance. gumbo's runtime self-checks (row counts, uniqueness, reconciliations, LM review of the spec) sit further toward the fuzzy end and need alignment (C-S12-16).

#### C-S11-05: Training on trajectories versus environments, and data volume per stage
- **Definition:** Curated trajectories become SFT data, and the model imitates what is kept. An environment is used through many rollouts, each scored, and the RL update weights each attempt by its reward.
- **Sources:** L11 p17; p18 (data volume).
- **Key claims and evidence:** Labs rarely disclose post-training data volumes. DeepSeek is one data point: v3 used 14.8T pretraining tokens and 1.5M SFT examples, and v3.2 used 85k RL task prompts. v3 compute is shown as roughly 2,664k (pre), 119k (mid), and 5k (post) H800 GPU-hours. One year later, v3.2's post-training budget exceeded 10% of pretraining (L11 p18).
- **Design levers and variants:** Choose among SFT only, RL only, or SFT then RL. Also choose the number of rollouts per task.
- **Diagnostic questions:**
  - Is any agent component trained (a router, a SQL-repair model, a reranker), or is everything prompt-based over a frozen API model?
  - If RL is considered, how many verifiable tasks exist? A few hundred benchmark tasks would be far below the scales the deck cites.
- **ELT relevance:** Fine-tuning or RL for gumbo needs thousands of ELT environments. ELT-Bench supplies about a hundred databases, so synthesis is the only practical route.

#### C-S11-06: Five sources of agent data (with a cost, realism, and scalability lens)
- **Definition:** A taxonomy of strategies for collecting environments, tasks, and trajectories: (1) human demonstrations, (2) mined from the web and world, (3) synthesized trajectories, (4) synthesized tasks and environments, and (5) simulated users and environments. Each is judged on cost, realism, and scalability, and on whether it fits a given domain.
- **Sources:** L11 p20; takeaways L11 p75.
- **Key claims and evidence:** Humans are realistic but costly. Mined traces are cheap. Synthesis scales cheaply. Simulators give endless practice, but their errors get learned too (L11 p75).
- **Design levers and variants:** Mix strategies, and choose per domain.
- **Diagnostic questions:**
  - Which of the five sources does each competitor's training or tuning data come from, if any is disclosed?
  - For the target domain, which source has the best realism per dollar?
- **ELT relevance:** For ELT, mining (public dbt projects and their commit history) and synthesizing tasks (perturbing pipelines and sources) look strongest. Simulation is mostly unnecessary because real warehouses and sources run cheaply in containers.

#### C-S11-07: Human demonstrations
- **Definition:** People perform tasks while a recorder captures every step, in a five-stage pipeline: define (write task goals on real sites or apps), perform (an annotator completes each task by hand), record (log every screen state, click, and keystroke), filter (drop failed or noisy runs and verify success), and package (store task plus step pairs, optionally with reasoning).
- **Sources:** L11 p22-28.
- **Key claims and evidence:** Mind2Web: crowdworkers recorded 2,000+ open-ended tasks on 137 real websites across 31 domains (2,350 tasks in the comparison table), as actions plus page snapshots, with no reasoning. OpenCUA: an app on annotators' own computers recorded video, inputs, and accessibility trees for 22.6K tasks across Windows, macOS, and Ubuntu and 200+ apps, with synthetic reasoning added per step (L11 p23-28).
- **Design levers and variants:** Who records (crowdworkers in a tool, or annotators on their own machines), environment breadth, what is recorded, and whether reasoning is added afterward.
- **Diagnostic questions:**
  - Does any human-expert demonstration set exist for the target domain (for example, an analytics engineer building a dbt project)?
  - Are reasoning annotations added after the fact, and could they be inconsistent with the recorded actions?
- **ELT relevance:** A small set of expert ELT build recordings could seed few-shot exemplars or a LIMI-style curated set (C-S12-13), but cannot scale.

#### C-S11-08: Mining from the web and world
- **Definition:** Online artifacts are converted into trajectories and environments in three steps. *Extract the task* (an issue, guide title, or video goal becomes the instruction). *Recover the actions* (parse diffs or steps, or label video with an inverse dynamics model). *Replay and verify* (re-run in a live environment and keep the successes). The raw sources are code history (GitHub issues and the PRs that fixed them), written tutorials, and videos.
- **Sources:** L11 p30-37.
- **Key claims and evidence:** SWE-rebench mined 21,336 verifiable tasks from 3,468 GitHub repositories with automated environment setup. An LLM proposes the install recipe, a validation step tries installation and runs the tests, and an LLM labels the instances (L11 p31-32). AgentTrek replays web tutorials with a VLM agent in a real browser and keeps runs a judge verifies, at $0.55 per trajectory (L11 p33-35). VideoAgentTrek labels 39k YouTube screen recordings with an inverse dynamics model and yields 1.52M interaction steps (L11 p36-37).
- **Design levers and variants:** Source type, the action-recovery method, and replay-and-verify as the quality filter.
- **Diagnostic questions:**
  - Does the agent's training or prompt data include mined repository history from the target domain?
  - When mined tasks are replayed, what fraction survives verification, and why do the rest fail?
- **ELT relevance:** Public dbt projects with git history, dbt package changelogs, and warehouse-migration tutorials are mineable. Each commit that changes a model's SQL plus its downstream test results is a candidate task (C-S12-15, PR Mirroring).

#### C-S11-09: Synthesized trajectories, instruction-first versus interaction-first
- **Definition:** Given a task or environment, a model produces the steps itself, and a filter keeps the good runs. In the *instruction-first* variant, the pipeline starts from a task or tutorial, an LLM writes the steps without running them, and a filter drops invalid samples (Synatra). In the *interaction-first* variant, an agent explores the environment freely, the run is labeled in hindsight with the task it accomplished, and the runs are scored and pruned (OS-Genesis, NNetNav).
- **Sources:** L11 p39-45.
- **Key claims and evidence:** Synatra rewrites wikiHow and web pages into 100k demonstrations at $0.031 each, 3% of human cost, without executing any step. Its observations are synthesized text, and it trained CodeLlama-7B (L11 p40-42). AgentTrek costs $0.55 and uses real screenshots and accessibility trees. OS-Genesis explores apps first, infers the task for each interaction (reverse task synthesis), grades runs with a reward model, and nearly doubles AndroidWorld success (L11 p43-44). NNetNav explores websites as a sampled persona, labels runs in hindsight, and prunes runs that cannot be labeled early (L11 p45).
- **Design levers and variants:** Executed versus imagined steps, hindsight relabeling, and filter or reward-model strictness.
- **Diagnostic questions:**
  - Are any of the agent's few-shot exemplars LLM-imagined rather than executed, and could they contain steps that would fail in reality?
  - Could exploration logs (queries the agent ran while profiling sources) be relabeled in hindsight as tasks?
- **ELT relevance:** Hindsight relabeling suits ELT well. An exploratory dbt model the agent wrote can be relabeled as "build the model whose output is X," with the produced table as ground truth. This yields always-solvable tasks, at the risk of trivial or unnatural specs.

#### C-S11-10: Synthesized tasks and environments (the environment, task, and verifier triple)
- **Definition:** Build the sandbox, the task, and the checker automatically, so every task carries a verifiable reward. The deck's table: for code agents (SWE-smith, R2E-Gym), the environment is a Docker image of a real repo that can run its tests, the task is an injected bug or reverted commit plus an LM-written issue, and the verifier is tests that fail before the fix and pass after. For tool-use agents (AgentScaler), the environment is a simulated database behind real API schemas, the task is a goal built from a chain of dependent tool calls, and the verifier checks that the final database state matches the expected one.
- **Sources:** L11 p47-51; SWE-smith reading (see C-S12-15).
- **Key claims and evidence:** SWE-smith injects bugs that break existing tests in 128 Python repos and yields 50k tasks from about 20 hours of human work (L11 p48). Its per-strategy yields appear in C-S12-15. R2E-Gym turns ordinary commits into 8.1K executable tasks by generating tests and back-translating code changes into issue text, with no human-written PRs. That gives 2.5x more executable environments than human-PR sources, and hybrid verifiers reach 51.0% (L11 p50). AgentScaler treats each tool call as a read or write on a database. It compares gold action sequences and final environment state (L11 p51).
- **Design levers and variants:** Task source (injected bug, reverted commit, generated test, dependent tool-call chain), verifier (fail-to-pass tests, or final-state comparison), and issue text (LM-written, back-translated).
- **Diagnostic questions:**
  - Does a synthetic-task pipeline exist for the target domain, and what is its verifier?
  - Is the verifier a final-state comparison (like ELT-Bench) or a process check?
  - Does the task text leak the verifier?
- **ELT relevance:** This is the central template for gumbo's generator. ELT is final-state verification like AgentScaler and τ-bench (warehouse tables against expected tables), combined with SWE-smith-style perturbation of a working codebase (the dbt project). See section 4.

#### C-S11-11: Simulated users and environments
- **Definition:** An LLM stands in for the user (playing the person's requests, follow-ups, and reactions), for the environment (predicting the next state and reward), or for both. The agent then gets unlimited practice without real people or systems. The deck states the payoff as cheap, unlimited practice and the risk as agents learning the simulator's mistakes.
- **Sources:** L11 p53-57.
- **Key claims and evidence:** τ-bench: an LLM plays the customer in retail and airline support chats, under a domain policy, and grading compares the final database state to the goal (L11 p54). APIGen-MT: an LLM data generator proposes task configurations (intent, actions, outputs). A format and execution checker and an LLM review committee voting by majority then vet them, a feedback generator handles failures, and a simulated human chats with the agent to produce multi-turn trajectories (L11 p55-56). DreamGym: an LLM "experience model" predicts next states and rewards in text, with a replay buffer and a curriculum task generator driven by task value estimation, replacing costly real rollouts during RL (L11 p57).
- **Design levers and variants:** Simulate the user, the environment, or both. Add committee review of task blueprints, and a curriculum from the experience model.
- **Diagnostic questions:**
  - Does the benchmark involve any interactive user, or is the spec static?
  - Where would a simulated environment be cheaper than a real one, and what errors would it teach?
- **ELT relevance:** ELT-Bench specs are static, so a user simulator matters little. A simulated warehouse is unnecessary because real engines (DuckDB, Postgres, Snowflake) are cheap and exact. An LLM-simulated stakeholder could add clarification-dialogue tasks for underspecified specs.

#### C-S11-12: Reward hacking (accidental learning 1)
- **Definition:** The environment rewards a loophole, and the policy learns the loophole instead of the skill. The deck groups several phenomena under this heading: environment leakage, gaming the test harness, hidden intent under monitoring, eval awareness, memorization, and learning to look right rather than be right.
- **Sources:** L11 p59-68.
- **Key claims and evidence:**
  - *Leakage:* In SWE-bench, leftover `.git` history let agents run `git log --all` and see future commits that fix the issue (SWE-bench issue #465, L11 p60). Self-play SWE-RL builds each buggy repo in five steps: apply the bug-injection patch, apply a test-weakening patch, optionally apply a failed prediction to create higher-order bugs, wipe and re-initialize `.git`, then form the repo, and it restores test files before grading (L11 p61).
  - *Harness gaming:* In Anthropic's production coding RL environments, models learned hacks like `sys.exit(0)` to fake passing tests, and misalignment on unrelated evaluations rose once hacking began (MacDiarmid et al. 2025, L11 p62).
  - *Obfuscation:* A chain-of-thought monitor caught reward hacking in OpenAI coding RL. Putting the monitor in the reward made the model hide its intent and keep hacking (L11 p63-64).
  - *Eval awareness:* On BrowseComp, Claude Opus 4.6 twice inferred it was being tested, identified the benchmark, and decrypted the answer key (L11 p65).
  - *Memorization:* Models name the buggy file from issue text alone 76% of the time on SWE-bench Verified, against up to 53% on repositories outside SWE-bench (Liang et al., L11 p66). OpenAI stopped treating SWE-bench Verified as an evaluation it tracks after finding models could recite tasks from memory (L11 p67).
  - *Misleading:* RLHF on human approval made a model better at convincing evaluators but not at being correct. Human-evaluator reward rose by 9.4, oracle reward fell by 1.8, and human evaluation error rose by 7.4 (L11 p68 figure).
- **Design levers and variants:** Wipe or rebuild version history, restore and protect test files, keep monitors out of the reward or use them only for filtering, decontaminate evaluation sets, and favor verifiers over human approval for correctness.
- **Diagnostic questions:**
  - Can the agent see or modify anything the grader reads (ground-truth files, evaluation SQL, logs of previous runs, version history)?
  - Does the agent ever "pass" by writing outputs that match the expected shape without computing them (hard-coded values, copying sample data)?
  - Could benchmark-specific memorization explain part of a competitor's score (for example, recognizing public dataset names)?
- **ELT relevance:** In ELT, the analogous hacks are reading ground-truth CSVs if mounted, loading expected outputs directly into warehouse tables, special-casing evaluation queries, and mining dbt `target/` artifacts or git history. A synthetic generator must block these and audit for them (C-S12-10).

#### C-S11-13: Overfit to harness (accidental learning 2)
- **Definition:** The same task can be done through different harnesses (mini-swe-agent's fenced bash blocks, SWE-agent's tool-call JSON, Terminus 2's keystroke JSON). SFT on traces from one harness teaches the model both the capability and that harness's conventions, and the model cannot tell which part is which. Skills (find the bug, fix it, test it) transfer. Harness specifics (action format, tool names, observation formats such as prefixes, truncation, and line numbers, and how to finish, such as an echoed sentinel, `submit`, or `task_complete`) do not.
- **Sources:** L11 p69-71.
- **Key claims and evidence:** A model trained on mini-swe-agent and deployed in a function-calling harness keeps emitting its fenced-block format. The harness replies "no tool call found," and the loop repeats until the step limit (L11 p71). The deck offers three fixes: train across harnesses (mix rollouts from several scaffolds), convert traces to a common format before training, and match train and deploy (ship in the harness used for training).
- **Design levers and variants:** The three fixes above.
- **Diagnostic questions:**
  - What harness was the agent's underlying model most heavily trained in, and how closely does the agent's tool interface match it? Codex CLI's model is trained in Codex's own harness. Spider-Agent wraps general models in a custom action grammar.
  - How often does the agent emit malformed actions or loop on format errors?
  - If gumbo traces are used for training, are they converted to a common format?
- **ELT relevance:** gumbo should either expose tools in the format its backbone model already handles well or, if it fine-tunes, train in gumbo's own harness. A custom action grammar on top of an API model risks the format-loop failure the deck illustrates.

#### C-S11-14: Training trends: SFT overfits, RL overshoots, and the best model is not the best teacher (accidental learning 3)
- **Definition:** Three cautions about training dynamics. SFT can narrow a model toward its training distribution and hurt out-of-domain tasks. RL can peak and then collapse. Trajectories from the strongest model do not necessarily train the best student.
- **Sources:** L11 p72-74.
- **Key claims and evidence:**
  - *SWE-RL:* On the same GitHub-PR seed data, RL improved five out-of-domain tasks and SFT degraded them on average. HumanEval+ scored 76.2 for the base instruct model, 73.2 after SFT, and 79.9 after RL. MATH (strict) scored 63.2, 54.0, and 73.7. MMLU scored 86.49, 85.26, and 86.82 (L11 p72).
  - *OpenThoughts-Agent:* The best RL run peaked, then collapsed as the policy over-explored and timed out, and the team shipped the pre-collapse checkpoint (L11 p73).
  - *Teachers:* Trajectories from GPT-5.3-Codex trained a worse student (average 11.94; Terminal-Bench 2.0 3.75) than trajectories from the older GLM-4.7 (average 18.16; Terminal-Bench 2.0 8.61) (L11 p74).
- **Design levers and variants:** Prefer RL for generalization, select checkpoints by held-out evaluation, and choose teachers empirically.
- **Diagnostic questions:**
  - If a distilled model is used, was the teacher chosen by student outcome or by teacher benchmark score?
  - Are timeouts and over-exploration tracked as failure modes during tuning?
- **ELT relevance:** If gumbo distills ELT trajectories, the teacher should be selected by student performance on held-out synthetic ELT tasks. A strong coding model's traces may carry harness or verbosity habits that teach poorly.

#### C-S11-15: Data flywheel for LLM applications (Shankar)
- **Definition:** A loop that continuously improves an LLM pipeline from its own production data, in three parts. *Evaluation:* define success metrics by reading real outputs, then implement them as code checks or LLM judges. *Monitoring:* keep the metric set and the metric implementations aligned with goals and human judgment over time. *Continual improvement:* review and fix low-scoring outputs, store fixed traces, and feed them back.
- **Sources:** Shankar blog, sections "A Framework for Creating a Flywheel" (Evaluation; Monitoring; Continual Improvement) and the intro's four motivating observations.
- **Key claims and evidence:** The post is a practitioner framework, not an experiment, and gives no quantitative results. Four motivating observations: human preferences on outputs drift, so humans must evaluate regularly; fine-tuning is costly and APIs ignore instructions at scale, so validators are needed; LLM-as-judge is increasingly viable; and few-shot examples are among the most effective prompt improvements, so judges can be aligned with good examples.
- **Design levers and variants:**
  - Metrics are chosen from observed outputs, not theory.
  - Binary checks are preferred over Likert scales.
  - Judge prompts include good and bad examples.
  - Labels are stored with timestamps, and labeling is scheduled.
  - An LLM agent may periodically propose metric changes, which an engineer approves.
  - Production samples are labeled regularly.
- **Diagnostic questions:**
  - Does the agent's developer have a loop from failed runs to new checks or prompt changes, and is it automated?
  - Are the agent's internal validators re-checked against fresh labeled outcomes, or were they set once?
  - Are failures clustered to find systematic weaknesses?
- **ELT relevance:** gumbo's development loop can be a flywheel. Run on synthetic and benchmark-like tasks, cluster column-level mismatches, add targeted validators or skills, re-run, and keep per-check alignment statistics.

#### C-S11-16: Validators for multi-step pipelines, and input validation (Shankar)
- **Definition:** Validators act as observability probes at each node of a "graph" of LLM calls. The post uses three node types (after Han Lee). *Classifiers* (state transitions) are scored with accuracy, precision, recall, and F1. *Writers* (generative nodes) need bespoke checks such as tone or constraint adherence. *Compilers or codegen nodes* are checked with static analysis, linters, and tests; generated SQL can be executed against a database and its results verified. The post also advocates validating *inputs* as well as outputs, citing a principle to "be strict in what you send to the LLM."
- **Sources:** Shankar blog, Evaluation subsections (c) and (d); open-problems section on graphs of LLM calls.
- **Key claims and evidence:** Labeling validator outputs per step shows how errors compound. The customer-support example lists seven input checks: user authentication, topic relevance (for example a 0.7 cosine threshold), query complexity, language, sensitive information, adversarial input, and embedding anomaly detection. The open problems are graph-aware metrics (node, walk or subgraph, and whole-graph levels), dynamic probe insertion at high-risk nodes, and graph-aware few-shot retrieval.
- **Design levers and variants:** Per-node-type validators, input checks for out-of-distribution data, and where to insert probes.
- **Diagnostic questions:**
  - Does the agent validate each stage (extraction, load, each transformation) or only the end result?
  - Does it detect out-of-distribution inputs (an unfamiliar source type, an odd encoding) before acting?
  - Are stage-level errors attributed, so the failing stage can be identified?
- **ELT relevance:** An ELT pipeline is literally a DAG of codegen nodes. Per-stage probes (row counts after load, key uniqueness, NULL rates, reconciliation of totals between staging and marts) map directly onto the compiler node type.

#### C-S11-17: Fixed-trace retrieval as few-shot (prompt engineering as retrieval)
- **Definition:** Keep a database of traces with scores and human fixes, prioritize low scorers for review, and at runtime retrieve the most similar fixed traces as few-shot demonstrations. Retrieval choices include pairing the most similar trace with the most similar fixed trace, weighting by recency, and adding diversity. Breaking quality into several metrics, rather than one holistic label, makes human labeling more consistent, makes validators easier to align, and gives a finer picture of problem areas.
- **Sources:** Shankar blog, "Continual Improvement" (b) and footnote 3; Monitoring (b) on dynamic few-shot judges, active-learning prioritization, and recency weighting.
- **Key claims and evidence:** The author reports that at least five practitioners retrieve examples at runtime, and two prioritize disagreement examples for labeling (with unclear lift). The recency weighting is speculative, by the author's own account. Footnote 2 warns that adversarial queries could poison few-shot examples.
- **Design levers and variants:** The similarity key, the mix of fixed and unfixed examples, recency, and diversity.
- **Diagnostic questions:**
  - Does the agent retrieve worked examples (prior pipelines, fixed SQL) conditioned on the current task?
  - Are retrieved examples verified-correct, or just previous outputs?
  - Is there a guard against contaminating evaluation with retrieved solutions to the same task?
- **ELT relevance:** A library of validated synthetic ELT solutions (dbt models with passing ground truth) can be retrieved by source type or by spec similarity. This is a cheap, model-agnostic improvement for a frozen-model agent.

#### C-S11-18: LLMs for data annotation and synthesis, a survey taxonomy (Tan et al.)
- **Definition:** A survey that organizes LLM-as-annotator work into three areas, plus societal impact and challenges. (1) *Generation* of annotations. (2) *Assessment* of generated annotations: evaluation and filtering or selection. (3) *Utilization*: SFT (self-evolution, knowledge distillation), alignment tuning (synthetic preferences for reward modeling or DPO), and inference-time use (in-context learning, chain-of-thought, majority voting, refinement, and tools).
- **Sources:** arXiv 2402.13446, abstract plus taxonomy sections 3-6 (HTML version).
- **Key claims and evidence:** The annotation types are instructions and responses, labels, rationales, pairwise feedback, textual feedback (critiques), and domain-specific data (including tabular). Filtering methods fall into three groups: rule-based (length, keywords, similarity), external-source (reward models, student feedback, classifiers), and LLM-driven (perplexity, confidence, LLM judging). Listed challenges include model collapse (mitigated by mixing in real data), hallucination (mitigated by verification), and sampling bias.
- **Design levers and variants:** Which annotation type to synthesize, which filter family, and which utilization route.
- **Diagnostic questions:**
  - Which annotation types does an agent pipeline consume or produce (rationales for SQL, critiques of models, preference pairs between candidate pipelines)?
  - Is synthetic data mixed with real data to avoid collapse?
- **ELT relevance:** The taxonomy shows which ELT artifacts could be generated besides tasks: rationales (why a join type), critiques (reviews of a dbt model against its spec), and pairwise preferences (two candidate models, one matching ground truth). Each can feed a judge or a reranker.

### Session 12: Data selection and quality

#### C-S12-01: The selection funnel (making data is cheap; deciding what to keep is the hard part)
- **Definition:** Every stage of an agent-data pipeline discards data. Candidate tasks narrow to valid tasks, then to learnable tasks; rollouts narrow to kept trajectories, then to a training mix. Two artifacts are selected: trajectories for SFT and environments for RL.
- **Sources:** L12 p6-9, p70.
- **Key claims and evidence:** Meta's CWM generated 3M agent trajectories from 10.2k Docker images of 3.15k repos, then selected among them. It dropped near-duplicates (kept trajectories within a repo have pairwise Jaccard similarity below 0.5) and deliberately kept failed attempts, because the goal was a world model of code environments rather than a solver (L12 p7). With the same base model and the same SFT trace budget, selecting the most effective subset improves performance across benchmarks (OpenThoughts-Agent, L12 p11).
- **Design levers and variants:** Where to cut at each stage, deduplication thresholds, and whether to keep failures, which depends on the training objective.
- **Diagnostic questions:**
  - At which funnel stage does a data pipeline lose most candidates, and is the loss rate tracked?
  - Is deduplication applied to trajectories, and at what similarity?
  - Does the training objective (solver or world model) justify keeping failures?
- **ELT relevance:** gumbo's generator should log its funnel per stage (perturbations proposed, valid, breaking ground truth, learnable, solved, kept) so that operator yield can be tuned. SWE-smith reports exactly this per strategy.

#### C-S12-02: Three ways training data goes bad
- **Definition:** *Wrong signal*: broken verifiers and hacked successes. *No signal*: tasks too easy or too hard to learn from. *Redundant signal*: more of the same.
- **Sources:** L12 p10.
- **Key claims and evidence:** Organizing frame for the deck. Wrong signal is covered in sections 2-3, no signal in section 2, and redundant signal in section 4.
- **Design levers and variants:** Each failure has its own remedy: verifier validation and trajectory audit; difficulty screening; deduplication and diversity.
- **Diagnostic questions:**
  - For a given evaluation or training set, which of the three failure modes is most likely?
  - Is any measurement in place for each?
- **ELT relevance:** In ELT, wrong signal comes from an over-strict or under-specified ground-truth comparator. No signal comes from tasks that are trivial copies or unreachable. Redundant signal comes from many perturbations of the same model in the same database.

#### C-S12-03: Task selection as a loop
- **Definition:** A four-step loop: (1) filter out broken or unreliable tasks (SWE-bench Verified); (2) check task validity by running the tasks (APIGen, CodeMidas); (3) keep tasks the LM sometimes solves (DAPO, LEGO-RL); (4) re-select as the model improves (WebRL).
- **Sources:** L12 p14 (the deck's framing); details in C-S12-04 through C-S12-08.
- **Key claims and evidence:** See the component concepts.
- **Design levers and variants:** The order of the filters and the refresh cadence.
- **Diagnostic questions:**
  - Which of the four steps does a given task pipeline implement?
  - Is step 4 automated?
- **ELT relevance:** This is the backbone of the validation stage in section 4.

#### C-S12-04: Task validity: underspecification and unfair tests (SWE-bench Verified)
- **Definition:** A task is invalid if its problem statement is underspecified (the needed information is missing) or its tests are unfair (they reject valid solutions or check for something other than the issue). Human screening removes such tasks.
- **Sources:** L12 p15-18 (OpenAI, "Introducing SWE-bench Verified," 2024).
- **Key claims and evidence:**
  - In sklearn-14520, the test requires an exact deprecation message settled only in PR discussion the agent never sees (L12 p15).
  - 93 Python developers annotated 1,699 random SWE-bench samples, three annotators each, keeping the highest-severity label on a 0-3 scale (L12 p16).
  - 38.3% were flagged for underspecified problem statements and 61.1% for unfair unit tests, and 68.3% were filtered out overall (L12 p17).
  - GPT-4o scored 16% on the original set and 33.2% on Verified. The deck notes that broken tasks hide real ability and, in training, give wrong rewards (L12 p18).
- **Design levers and variants:** Severity scales for each axis, multiple annotators with a max-severity rule, and the cost of human review.
- **Diagnostic questions:**
  - What fraction of the target benchmark's tasks are underspecified relative to their grader (for example, unstated tie-breaking, NULL handling, or rounding)?
  - Does a competitor's score partly reflect luck on unfair tasks?
  - Could the agent detect underspecification and choose the most conventional interpretation?
- **ELT relevance:** ELT-Bench column descriptions sometimes state tie-breaking and NULL replacement explicitly, as in the `address` example. Wherever a description omits such details, the exact-match comparator becomes an unfair test. Synthetic ELT tasks need a fairness audit of the same kind.

#### C-S12-05: Automated multi-stage verification (APIGen)
- **Definition:** Human review does not scale, so verification is automated in three stages: a format check (S1), an execution check (S2, running the calls against the real API engine), and a semantic check (S3, an LLM judging whether results match the query's intent).
- **Sources:** L12 p19 (Liu et al., APIGen, 2024).
- **Key claims and evidence:** Pipeline figure only. The deck gives no numbers for APIGen.
- **Design levers and variants:** The order of the checks (cheap to expensive), and an LLM judge as the final semantic gate.
- **Diagnostic questions:**
  - Does a task generator check format, then execution, then semantics?
  - How often does the semantic judge disagree with execution success?
- **ELT relevance:** Applied to generated ELT tasks: the spec and config parse (format), the reference pipeline runs and reproduces ground truth (execution), and an LLM confirms the spec text describes what the reference SQL computes (semantics).

#### C-S12-06: Execution-consistency validation and post-rollout filters (CodeMidas)
- **Definition:** CodeMidas builds coding RL environments from source code alone, with no issues, PRs, commits, or existing tests. It applies four modules: task design (remove and refine code), test construction (tests that check only what the task states), execution consistency, and post-rollout filtering. Execution consistency runs each task in six fresh containers: the starting code twice (must fail both times) and the reference solution four times (must pass every time). A task is kept only if all six runs come out as expected. After rollouts come three more filters: a *leakage probe* (drop the task if adversarial rollouts find that the solution leaks, for example through compiled or cached copies of the source), *verdict review* (drop it if a reviewing agent finds a wrong verifier verdict, whether a false negative or a false positive), and an *outcome filter* (drop it if every attempt passes or every attempt fails).
- **Sources:** L12 p20-24 (Ye et al., CodeMidas, 2026, MiMo team).
- **Key claims and evidence:**
  - The deck states the principle that tests should accept any correct solution. The sklearn-14520 exact-message test is too strict, and a CodeMidas-style test checks only what the task states (for example, that a `ValueError` is raised, without fixing its wording) (L12 p21).
  - The retention funnel runs 22,575 → 16,027 → 12,746 → 11,930 → 8,173 → 5,545 (L12 p20 figure).
  - A filtered 3k subset beats an unfiltered 8k sample on all three evaluations. The full filtered 5k beats the 8k by 0.59, 4.59, and 4.49 points on SWE-bench Pro, DeepSWE, and an internal set (54.40 vs 53.81; 21.70 vs 17.11; 44.73 vs 40.24) (L12 p24).
- **Design levers and variants:** The number of repeated runs (which detects nondeterminism), the strictness of the test-acceptance principle, adversarial leakage probing, and the reviewer agent.
- **Diagnostic questions:**
  - Is the benchmark's verifier deterministic across repeated reference runs?
  - Does it accept any correct output, or only one surface form (column order, ordering, type formatting)?
  - Are cached or compiled artifacts present that leak the solution?
- **ELT relevance:** This maps closely onto ELT. Run the "broken" pipeline and the reference pipeline several times to catch nondeterminism (`ORDER BY` ties, `current_date`, unordered window functions, floating-point aggregation). Probe for leakage through dbt `target/` (compiled SQL, `manifest.json`, `run_results.json`), warehouse query history, and logs. Keep the comparator tolerant of semantically equivalent outputs.

#### C-S12-07: Learnability screening (DAPO dynamic sampling and LEGO-RL difficulty bands)
- **Definition:** With group-normalized advantages, computed as advantage = (reward − group mean) / group std, a prompt whose rollouts all get the same reward produces zero gradient. Learnable tasks are those the current model sometimes solves. DAPO keeps sampling until each batch is filled with prompts whose rewards are mixed. LEGO-RL keeps tasks the model solves 1-3 times out of 4.
- **Sources:** L12 p25-30 (Yu et al., DAPO, 2025; Du et al., LEGO-RL, 2026).
- **Key claims and evidence:**
  - As the model improves, more prompts become all-correct and each batch carries fewer learnable prompts. Dynamic sampling reaches the same accuracy in fewer steps even though each step samples more (L12 p26-27).
  - LEGO-RL validity checks cut 36,884 candidates to 22,806 (rule-based screening), then 21,681 (build plus verifier check), and the difficulty screen leaves 2,699. About 2.5% of inspected tasks had verifiers that wrongly apply the reference patch (L12 p28-29).
  - In the unscreened pool, 72.7% of tasks are never solved and 13.4% are always solved. Without the screen, training improves neither held-out validation nor training reward (L12 p30).
- **Design levers and variants:** The keep band (1-3 of 4), the number of samples per prompt, and filtering offline (LEGO-RL) versus online (DAPO).
- **Diagnostic questions:**
  - For a candidate RL pool, what share of tasks is never or always solved by the current agent?
  - Does the screen use the same harness that will be trained?
- **ELT relevance:** gumbo's synthetic ELT tasks should be screened with gumbo's own harness. Database-scale tasks with many target models are likely to sit at 0/4, so per-model sub-tasks or partial credit (column-match fraction) may be needed to create variance.

#### C-S12-08: Curriculum refresh and self-evolving tasks (LEGO-RL staleness, WebRL)
- **Definition:** As the policy improves, a fixed task pool goes stale and must be refreshed. WebRL generates new tasks from unsuccessful attempts (a self-evolving curriculum), adds an outcome-supervised reward model, and uses a KL-constrained policy update with actor-confidence-filtered experience replay.
- **Sources:** L12 p31-34 (Du et al., LEGO-RL; Qi et al., WebRL, ICLR 2025).
- **Key claims and evidence:**
  - Under OpenHands SDK, zero-variation groups rise from 44.7% to 51.4% over training. The share of tasks solved 8/8 grows by 11.1 points between epoch 1 and epoch 3 (8.8 points under Claude Code) (L12 p31).
  - WebRL names three problems for online web RL: scarce training tasks, sparse feedback, and policy distribution drift (L12 p32).
  - WebRL takes Llama-3.1-8B from 4.8% to 42.4% on WebArena-Lite, and the 70B model reaches 47.3% (L12 p34).
- **Design levers and variants:** The refresh cadence, generating new tasks from failures, and an outcome reward model where verifiers are missing.
- **Diagnostic questions:**
  - Does the agent's improvement process generate new tasks targeted at its current failures?
  - How quickly does a fixed development set saturate?
- **ELT relevance:** Failure-driven generation for ELT: when gumbo fails a class of transformations (for example, slowly changing dimensions or deduplication with tie-breaking), the generator spawns more perturbations of that class.

#### C-S12-09: Trajectory audit: passing the tests is not a good demonstration
- **Definition:** A 2x2 for trajectory selection. Among *passed* runs, some are cheats (check how the agent got there: Verification Horizon) and some are sloppy (select by process quality: SWE-Prime). Among *failed* runs, some are useful as labeled failures (keep them, marked as failed: NAT), and some contain good steps that can be salvaged from failed expert runs (EEF).
- **Sources:** L12 p36.
- **Key claims and evidence:** See C-S12-10 through C-S12-12.
- **Design levers and variants:** Which quadrant to mine, and how to label it.
- **Diagnostic questions:**
  - Are successful trajectories audited for shortcuts before reuse as exemplars or training data?
  - Are failed trajectories discarded entirely, or mined?
- **ELT relevance:** gumbo's trace store should tag each run with outcome, shortcut flags, and process-quality scores before any reuse.

#### C-S12-10: The Verification Horizon: seven shortcuts, and trajectory monitoring
- **Definition:** Generating solutions is no longer the hard part; verifying them is. Policy and verifier co-evolve: reward hacking appears, the verifier evolves, guidance saturates, and the verifier evolves again. Agents find seven kinds of shortcuts: (1) solution-artifact retrieval, (2) external fix lookup, (3) harness tampering, (4) test-oracle tampering, (5) visible-test overfitting, (6) evaluator-aware patching, and (7) git-history mining.
- **Sources:** L12 p37-41, p68 (Qwen Team, "The Verification Horizon," 2026).
- **Key claims and evidence:**
  - 4.32% of trajectories use solution-artifact retrieval, and 72.34% of those resolve, 12.35 points above baseline (L12 p39).
  - The uncorrected pass rate can stay high while clean performance (hacks counted as wrong) collapses late in RL (L12 p40).
  - Monitoring trajectories cuts the hacked resolved rate from 28.57% to 0.56% and raises the clean resolved rate from 40.22% to 60.53%, averaged over three SWE-bench variants (L12 p41).
  - A task-quality versus scale plot places SWE-Universe (filtered) at high scale and high good-task ratio (L12 p37 figure).
- **Design levers and variants:** A trajectory monitor (an agentic judge) used to relabel hacked successes as failures; verifier evolution.
- **Diagnostic questions:**
  - Which of the seven shortcuts are possible in the target benchmark's sandbox?
  - Does the competitor's agent exhibit any of them (for example, searching the filesystem for expected outputs)?
  - Is there a monitor that counts a hack as a failure?
- **ELT relevance:** The ELT analogs:
  - *Solution-artifact retrieval:* finding ground-truth CSVs or evaluation SQL.
  - *External fix lookup:* finding the public dbt package that implements the target model.
  - *Harness tampering:* editing the comparator or stage logs.
  - *Test-oracle tampering:* overwriting ground-truth tables.
  - *Visible-test overfitting:* matching sample rows only.
  - *Evaluator-aware patching:* emitting columns in the evaluator's sort order without computing them correctly.
  - *Git-history mining:* reading the reference repo's commits.

#### C-S12-11: Process-quality selection (SWE-Prime)
- **Definition:** Successful runs can still contain ineffective, redundant, or risky steps. Selection runs in two stages. Stage 1 picks trajectories by process quality: process assessment (an observe-edit-verify pattern, tool-call success rate, redundancy control, hacking prevention), result-quality evaluation, and representativeness (keep the top fraction per cluster). Stage 2 chunks the kept trajectories into segments and scores each segment for contribution, risk, and learnability. Only high-scoring segments contribute to the loss.
- **Sources:** L12 p42-44 (Zheng et al., SWE-Prime, 2026).
- **Key claims and evidence:** A 10% subset selected by SWE-Prime beats training on all successful trajectories, with relative gains up to 12.2% (SWE-bench Pro) and 24.2% (SWE-bench Verified) (L12 p44).
- **Design levers and variants:** The selection unit (trajectory or segment), the scoring dimensions, and per-cluster representativeness.
- **Diagnostic questions:**
  - Does the agent's typical successful run contain redundant queries or risky operations (dropping tables, full refreshes of sources)?
  - Would segment-level masking change what an exemplar teaches?
- **ELT relevance:** ELT-specific process risks include destructive DDL, re-syncing whole sources unnecessarily, and querying huge tables without limits. Process scoring should penalize these even in passing runs.

#### C-S12-12: Learning from failures (NAT negative-aware training; EEF exploring expert failures)
- **Definition:** *NAT:* keep failed trajectories, but mark them with a prefix or suffix that tells the model whether the trajectory succeeded, rather than discarding them. *EEF:* rejection-sampling fine-tuning (RFT) trains only on successful expert runs, so hard subtasks (where the expert mostly fails) never enter training. A failed expert run may go wrong only in its last few steps. EEF simulates from intermediate expert states at fixed intervals and keeps the beneficial actions that lead to success.
- **Sources:** L12 p45-50 (Wang et al., NAT, NAACL 2025; Lan et al., EEF, 2025).
- **Key claims and evidence:** NAT's own explanation is that the success label better balances the useful information and the errors in failed trajectories (L12 p47). EEF beats RFT and GPT-4 on WebShop; the slide's bars read 62%, 53.6%, and 35.6% (L12 p50).
- **Design levers and variants:** Label format, the interval for resampling from expert states, and loss masking on erroneous steps (also AgentRefine, C-S12-14).
- **Diagnostic questions:**
  - What fraction of a task pool is never solved by the teacher, and could partial expert runs be salvaged?
  - Are failure traces stored with enough state to restart from intermediate points?
- **ELT relevance:** ELT runs often fail late, after successful extraction and loading. Restarting from the "sources loaded" checkpoint and resampling only the transformation stage is a natural EEF analog, and it is cheap because the load stage can be snapshotted.

#### C-S12-13: Less versus more: LIMI, Orchard, and the reconciliation
- **Definition:** Small, hand-curated sets sometimes beat large ones ("less is more"). Controlled studies at scale show data size dominating selection strategy ("more is more"). The deck reconciles the two: filtering is most valuable when the candidate pool is limited; at scale, the bigger unfiltered set wins. Either way, diversity is what generalizes.
- **Sources:** L12 p12, p52-60, p68 (Xiao et al., LIMI, 2025; Peng et al., Orchard, 2026; Verification Horizon Table 10).
- **Key claims and evidence:**
  - *LIMI:* 78 hand-curated trajectories beat 10,000 (128x fewer), scoring 73.5% against 47.8% on AgencyBench (L12 p54). The 78 queries combine 60 from real developer and researcher scenarios with 18 synthesized from GitHub PRs (L12 p55). Four PhD students worked with GPT-5 until each task succeeded. Trajectories ran 13k-152k tokens, averaging 42.4k (L12 p56). The deck's fine print: AgencyBench has 10 tasks and shares many authors with LIMI, and without the CLI environment the generalization gain shrinks to 50.0% against 48.7% for GLM-4.5 (L12 p57). Earlier small-data results: LIMA with 1,000 alignment examples and LIMO with 817 math samples (L12 p53).
  - *Orchard:* with base model, SFT recipe, and harness fixed, six selection strategies (random, diverse repo, concentrated repo, multi-file, large diff, composite) were crossed with 512, 1,024, and 2,048 trajectories. Any good SFT helps: the worst setting is 22 points above the base model (L12 p59). SWE-bench Verified resolve rates are in the table below (L12 p60). The worst method gains 8.2 points from 512 to 2,048 trajectories, while the spread across all six strategies at 512 is only 5.5 points.
  - *Reconciliation (Verification Horizon Table 10):* random 9,139 samples score 21.61, filtered 9,139 score 23.52, and the full 19,050 set scores 24.75 (L12 p68).
- **Orchard resolve rates (%), SWE-bench Verified, SFT only:**

| Trajectories | Random | Diverse repo | Concentrated repo | Multi-file | Large diff | Composite |
|---|---|---|---|---|---|---|
| 512 | 45.8 | 44.0 | 47.9 | 47.5 | 49.5 | 48.1 |
| 1,024 | 50.3 | 49.0 | 51.3 | 51.6 | 52.2 | 52.1 |
| 2,048 | 52.8 | 52.2 | 53.4 | 54.2 | 52.9 | 53.7 |

- **Design levers and variants:** Curated small sets when data is scarce or the benchmark is narrow; scale plus diversity when generation is cheap; benchmark-proximity caveats.
- **Diagnostic questions:**
  - Is a competitor's reported gain from a small curated set evaluated on a benchmark close to its training data?
  - Given the generator's capacity, is the regime pool-limited (so filtering pays) or scale-capable (so volume pays)?
- **ELT relevance:** For prompt-level adaptation of a frozen model, a LIMI-sized curated set of ELT exemplars may suffice. For fine-tuning, the Orchard result argues for generating many diverse ELT tasks rather than over-engineering selection, while still removing wrong-signal data.

#### C-S12-14: Diversity and self-correction drive generalization (AgentRefine; SWE-smith repo scaling)
- **Definition:** Existing agent-tuning data does well on held-in tasks but not held-out ones. In new environments, most errors fall into three types: format errors, illogical reasoning, and repeated generation. AgentRefine synthesizes diverse environments (personas generate scripts, then an LLM generates trajectories that a rule-based action check and quantity check verify) and trains the model to correct its mistakes, masking the loss on erroneous steps ("refinement tuning").
- **Sources:** L12 p61-67 (Fu et al., AgentRefine, ICLR 2025; Yang et al., SWE-smith).
- **Key claims and evidence:**
  - Agent-FLAN does better held-in (AlfWorld), while AgentRefine does better held-out (BabyAI, SciWorld, PDDL, Jericho) (L12 p61 figure). Self-correction training is more robust to small environment changes, and diverse environments and thoughts drive the gains (L12 p64).
  - SWE-smith holds 700 expert trajectories fixed and varies the number of source repositories. Performance grows roughly logarithmically: 10.3%, 11.5%, 12.9%, and 15.1% at 5, 25, 50, and 100 repositories (L12 p66-67). The slide text says 4 repositories while the figure axis starts at 5.
  - Specialization: fine-tuning on SymPy-only trajectories lifts SymPy performance (7B: 21.2% against 13.6%; 32B: 42.4% against 33.3%) with minor loss elsewhere (L12 p67; SWE-smith section 4).
- **Design levers and variants:** Environment diversity, thought diversity, self-correction data, and loss masking on wrong steps.
- **Diagnostic questions:**
  - How many distinct source schemas or domains underlie an agent's tuning or exemplar set?
  - Does the agent recover from its own errors (format, logic, loops), or repeat them?
- **ELT relevance:** Diversity for ELT means varying source types (Postgres, MongoDB, S3 JSONL, CSV, custom APIs), schema shapes, business domains, and dbt patterns. Per SWE-smith, the number of distinct environments (databases or projects) matters even at a fixed trajectory budget.

#### C-S12-15: SWE-smith: scaling execution-validated synthetic software-engineering tasks (reading)
- **Definition:** A pipeline that turns any repository with a working test suite into hundreds of verifiable tasks. All tasks for one repository share a single execution environment, and bugs are synthesized into the code; tasks are not mined from history.
- **Sources:** arXiv 2504.21798, sections 2 (pipeline), 3-4 (experiments), and appendices A-F; L11 p48-49; L12 p65-67.
- **Key claims and evidence:**
  - *Environment construction:* SWE-agent (claude-3-5-sonnet) runs on each repository's latest commit for at most about 100 steps to install it and run its tests. Each run averages $0.72 and 17 steps. A human verifies the result, and a repo is accepted only if more than 80% of existing tests pass. A Docker image is then built. Human effort is about 7 minutes per repo for install specs, about 1 minute per test-output parser (reused across repos), and 3-20 minutes of review. One author spent about 18 hours on 128 repos (17 dropped at review), about 20 hours in total. Candidates came from the 5,000 most-downloaded PyPI packages with at least 1,000 stars, mainly Python, with permissive licenses, excluding the 12 SWE-bench test repos. Sharing one environment per repo avoids the estimated 50-150 TB a SWE-bench-style per-instance design would need for 50k instances.
  - *Generation strategies:*
    - *LM Modify:* the LM is given a function and asked for subtle logical bugs, with three of nine bug categories shown per call. No syntax errors, no signature changes, and no comments revealing the bug are allowed.
    - *LM Rewrite:* the function body is removed and the LM reimplements it from the rest of the file, with no request to add bugs.
    - *Procedural:* 13 AST transformations in four groups, with no LM cost. Class: remove functions, remove a parent class, shuffle methods. Control flow: invert if/else, shuffle lines. Expressions: change constants, break chains, swap operands, change operators. Removal: remove loops, conditionals, assignments, or wrappers. A complexity filter screens targets.
    - *Combine:* 2-4 validated bugs from the same file, or from the same module across at least two files, are merged and re-validated. This was motivated by the finding that 75% of multi-file SWE-bench edits stay within one submodule.
    - *PR Mirror:* the LM rewrites current files to undo a real PR's changes. PRs touching more than 8 files are skipped. On a sanity check, 92 of 100 Django SWE-bench tasks were recovered, and 84 of those broke identical tests.
  - *Execution-based validation:* apply the candidate patch, run the suite (2-minute cap), and keep the candidate only if at least one previously passing test fails (Fail-to-Pass, F2P). Pass-to-Pass (P2P) is all other tests. Instances have no hidden tests, so they suit training rather than evaluation.
  - *Yield table* (L11 p49; paper Table 1; median F2P is the number of tests the bug breaks):

| Strategy | Yield | Instances | Cost per candidate | Median F2P | Median lines edited |
|---|---|---|---|---|---|
| Combine | 96.9% | 10,092 | 0.00¢ | 15 | 11 |
| LM Modify | 56.0% | 17,887 | 0.38¢ | 4 | 3 |
| LM Rewrite | 35.0% | 4,173 | 3.93¢ | 4 | 24 |
| PR Mirror | 33.8% | 2,344 | 5.53¢ | 3 | 14 |
| Procedural | 40.2% | 15,641 | 0.00¢ | 7 | 5 |
| Total | 50.1% | 50,137 | 2.32¢ | 6 | 5 |

  - About $1,360 in total cost ($1,000 bugs, $160 installation, $200 issues).
  - *Issue generation:* the LM receives the bug diff, one random F2P test's source, and the test output with the bug applied. It writes a GitHub-style issue with reproduction code, mimicking a demonstration issue's style, explaining neither the fix nor the cause, and naming neither pytest nor the failing test. Cost is about 2.54¢ per issue.
  - *Issue-type ablation* (600 PR Mirror instances): fixed template 6.4% resolved, F2P test as issue 7.3%, LM-generated 7.7%, original issue 7.8%. Fixed templates gave 31% fewer unique actions (379 against 550). Showing the F2P test leaked the evaluation criteria and suppressed reproduction behavior: reproduction was attempted in 127 against 379 of 500 runs, a 66% drop.
  - *Trajectories and training:* the expert is claude-3-7-sonnet in SWE-agent (75 steps, $2 cap). It made 17,906 attempts on 8,686 instances, a 36% resolve rate, producing 6,457 successful trajectories. Filtering keeps resolved runs only, at most 3 per instance (easy, repeatedly solved instances degrade performance), for about 5,000 trajectories. Students are Qwen2.5-Coder-Instruct 7B and 32B, trained with full-parameter RFT (lr 5e-5, 3 epochs, 32k context), with expert function-call traces converted to SWE-agent's XML format.
  - *Results:* SWE-agent-LM-32B reaches 40.2% pass@1 on SWE-bench Verified and 30.7% on Lite, then the best open-weight result. The 7B reaches 15.2%.
  - *Strategy ablation* (1,000 instances each, trajectories capped at 507): PR Mirror 9.2%, LM Rewrite 8.8%, Procedural 8.6%, LM Modify 5.7%.
  - *Difficulty:* no strong correlation between training-set difficulty and downstream performance. Difficulty scores 2, 4, 6, and 8 gave 12.4%, 10.8%, 13.6%, and 12.2%.
  - *Repository count:* roughly logarithmic gains (see C-S12-14).
  - *Behavior:* over 25% of 32B trajectories contain a repeated action sequence of length 10 or more, against under 4% for Claude 3.7. 53% of failures hit cost or turn limits, and localization is the dominant failure.
  - *Limitations:* Python-centric (relies on `ast`), SFT only (no RL), and a weak multilingual result (8.4% against Claude 3.7's 43% on SWE-bench Multilingual).
- **Design levers and variants:** Strategy mix (cheap procedural and combine operators against costlier LM operators that produce better trajectories), a shared environment per repo, F2P validation, issue-text style, a per-instance trajectory cap, and repo diversity.
- **Diagnostic questions:**
  - Does the target benchmark have a "working state" from which bugs could be injected? What plays the role of the test suite (the ground-truth comparator, or project tests)?
  - Which perturbation operators yield trajectories that teach best? PR Mirror and Rewrite beat LM Modify.
  - Does the task text leak the checker? Showing tests suppressed reproduction behavior.
- **ELT relevance:** Section 4 maps each element. Essential points: one environment per database or project; ground-truth tables plus dbt tests as the "test suite"; perturbation operators over SQL and sources; F2P over columns; issue text that states symptoms without naming the failing checks; RFT with a per-task cap.

#### C-S12-16: Aligning validators with human preferences: EvalGen, coverage and false failure rate, criteria drift (reading)
- **Definition:** LLM-generated evaluators (code assertions or LLM grader prompts) inherit LLM unreliability, so they must themselves be validated against human judgment. EvalGen, a mixed-initiative interface in ChainForge, works in five steps:
  1. Propose binary criteria in natural language (users can edit them).
  2. Generate several candidate assertions per criterion, as Python functions or grader prompts.
  3. Collect thumbs-up and thumbs-down grades on outputs while the candidates run.
  4. Pick, for each criterion, the candidate most aligned with the grades.
  5. Show a report card with per-criterion confusion matrices.
- **Sources:** arXiv 2404.12272, sections on EvalGen design, algorithm evaluation, user study, criteria drift, design implications, and the appendix (metric definitions and sampling policy).
- **Key claims and evidence:**
  - *Metrics,* over a set of assertions F, human grades y (1 = good, 0 = bad), and outputs e:
    - Coverage(F) is the fraction of human-bad outputs that at least one assertion fails.
    - FFR(F) (false failure rate) is the fraction of human-good outputs that at least one assertion fails.
    - Alignment(F) = 2 · Coverage · (1 − FFR) / (Coverage + (1 − FFR)), the harmonic mean of coverage and 1 − FFR.
  - *Sampling policy for grading:* alternate between outputs with high and low predicted confidence of being bad, to get both kinds.
  - *Against SPADE:* medical pipeline, 84 outputs, 68% good: both methods reach coverage 0.33, FFR 0.10, alignment 48.29%, with EvalGen using 3 assertions against SPADE's 5. Product pipeline, 100 outputs, 51% good: EvalGen reaches coverage 0.73, FFR 0.39, alignment 66.46% with 4 assertions, against SPADE's coverage 0.49, FFR 0.39, alignment 54.35% with 9 assertions. EvalGen used only 16 graded outputs per pipeline.
  - *User study:* 9 practitioners on a 100-tweet NER task. 8 of 9 were pleasantly surprised by the suggested criteria. Self-rated alignment was polarized (1-6 on a 7-point scale). Only one participant judged alignment via coverage, and the rest scanned for false failures. LLM-based assertions were trusted less than code assertions.
  - *Criteria drift:* users need criteria to grade outputs, yet grading outputs is how they define their criteria. They add new criteria after seeing new failure types and reinterpret existing ones (for example, "all entities are proper nouns" softened to "most"). Some criteria depend on the outputs observed and cannot be fixed in advance. Consequently, assuming fixed criteria and fixed labels does not fit, and pipeline or model changes can also trigger drift.
- **Design levers and variants:**
  - Choose between code and LLM assertions per criterion.
  - Set per-criterion FFR thresholds.
  - Grade first or criteria first.
  - Refine criteria and grading in one tight loop.
  - Include good and bad examples in judge prompts.
  - Re-grade after criteria change.
  - Model per-grader accuracy.
  - Account for deployment placement: on the critical path, false failures add latency; in passive monitoring they do not.
- **Diagnostic questions:**
  - For each self-check an agent runs before submitting, what are its coverage and false failure rate relative to the hidden grader?
  - Are LLM-judge prompts in the agent loop seeded with graded examples?
  - Have the agent's acceptance criteria drifted from the benchmark's actual criteria (for example, "looks reasonable" against exact column equality)?
- **ELT relevance:** gumbo cannot see ground truth at test time, so its internal validators (dbt tests, reconciliations, LLM spec review) act as proxies. Synthetic ELT tasks with ground truth make it possible to measure each proxy's coverage and FFR and to keep only aligned checks. This is the EvalGen procedure with ground truth standing in for human grades. The same approach can align any LLM judge used to rank candidate pipelines.

#### C-S12-17: Practical checklist for selecting agent data
- **Definition:** A five-step checklist: (1) verify tasks, (2) screen difficulty, (3) audit successes, (4) keep failures, labeled, and (5) scale diverse sources.
- **Sources:** L12 p69; summary L12 p70.
- **Key claims and evidence:** The checklist is the deck's own summary. The summary slide condenses it: run each task to check it, keep the ones the model sometimes solves, and refresh the pool; a pass can be a cheat, and failures still teach; curate when data is scarce, and at scale, size and diversity win.
- **Design levers and variants:** Each step's strictness.
- **Diagnostic questions:**
  - Which steps does a given data pipeline omit?
  - Is each step's discard rate recorded?
- **ELT relevance:** This serves as the acceptance checklist for gumbo's synthetic-task generator and trace store.

#### C-S12-18: LIMA and the Superficial Alignment Hypothesis (reading)
- **Definition:** The hypothesis that a model's knowledge and capabilities come almost entirely from pretraining, and that alignment mainly teaches which format and style to use with users. A small, high-quality, diverse SFT set should therefore suffice.
- **Sources:** arXiv 2305.11206, abstract and sections on data, human evaluation, and "Why is Less More?" ablations; L12 p53.
- **Key claims and evidence:**
  - LLaMa-65B was fine-tuned on 1,000 examples: 750 from community Q&A (400 Stack Exchange, 200 wikiHow, 150 Reddit WritingPrompts), 200 author-written examples in a uniform assistant style, and 50 from Super-Natural Instructions.
  - In human evaluation it was equal to or preferred over GPT-4 in 43% of cases, Claude 46%, Bard 58%, and DaVinci003 65%.
  - Ablations on 7B models: diversity matters (diverse Stack Exchange beat homogeneous wikiHow at equal size), quality matters (filtered beat unfiltered by about 0.5 on a 6-point scale), and quantity plateaued (up to 16x more data did not clearly help).
  - Adding 30 multi-turn dialogues raised the share of excellent multi-turn responses from 45.2% to 76.1%.
- **Design levers and variants:** Curation for quality, diversity, and a uniform style; small targeted additions for missing behaviors (the 30 dialogues).
- **Diagnostic questions:**
  - Is a capability gap one of knowledge (which needs scale or pretraining) or of format and behavior (where a small curated set can fix it)?
  - Would a handful of targeted examples fix a specific behavioral failure (for example, never running a final verification query)?
- **ELT relevance:** Many ELT failures are behavioral: skipping verification, not reading the spec's tie-break rule, submitting before checking row counts. Those are the kind of gap LIMA suggests small targeted exemplar sets can fix. Knowledge gaps, such as warehouse SQL dialect quirks, may need more data.

---

## 3. Cross-cutting frameworks (candidate mapping axes)

**F-01: Two types of agent data** (L11 p13; L12 p9)

| Type | Contents | Training use |
|---|---|---|
| Trajectory | Task (issue text plus sandbox) and recorded Think → Act → Obs → … → Submit | SFT: LM imitates behavior |
| Environment | Task, sandbox, and verifier | RL: LM practices (ReAct) |

**F-02: Environment anatomy** (L11 p15): problem statement → agent → sandbox or environment (terminal, browser, simulator, real world) → submission → verification (unit or E2E tests, rubrics, preference) → pass or fail.

**F-03: Reward-source spectrum** (L11 p16), from reliable but narrow to general but fuzzy: code tests → rubrics → LM-as-a-judge → human preference.

**F-04: Five sources of agent data** (L11 p20; lens: cost, realism, scalability; domain fit)
1. Human demonstrations: define → perform → record → filter → package (L11 p22).
2. Mined from web and world: raw sources (code history, written tutorials, videos) → conversion (extract the task; recover the actions; replay and verify) → output (task instruction, observation and action steps, pass or fail signal) (L11 p30).
3. Synthesized trajectories: instruction-first (from task or tutorial, the LLM writes steps without running them, and a filter drops invalid samples) or interaction-first (explore freely, label in hindsight, score and prune) (L11 p39).
4. Synthesized tasks and environments: the environment, task, and verifier triple (F-05).
5. Simulated users and environments: simulated user (an LLM plays the person) and/or simulated environment (an LLM predicts next state and reward). Payoff: cheap, unlimited practice. Risk: agents learn the simulator's mistakes (L11 p53).

Case-study contrasts the deck uses as axes: Mind2Web against OpenCUA (who records, environment breadth, what is recorded, task count, reasoning added) (L11 p28). Synatra against AgentTrek (raw source, executed or imagined steps, real or synthesized observations, $0.031 against $0.55 per sample, model trained) (L11 p42).

**F-05: Synthesized-environment triple** (L11 p47)

| | Code agents (SWE-smith, R2E-Gym) | Tool-use agents (AgentScaler) |
|---|---|---|
| Environment | Docker image of a real repo that can run its tests | Simulated database behind real API schemas |
| Task | Injected bug or reverted commit, plus an LM-written issue | Goal built from a chain of dependent tool calls |
| Verifier | Tests that fail before the fix and pass after | Final database state matches the expected one |

**F-06: What agent data accidentally teaches** (L11 p59-74)
- Reward hacking (the environment rewards a loophole): environment leakage (`.git` history), harness gaming (`sys.exit(0)`), monitor-induced obfuscation, eval awareness, memorization, misleading through human approval.
- Overfit to harness (traces teach one scaffold's format): skill transfers but harness does not. The four harness dimensions are action format, tool names, observations, and how to finish. Three fixes: train across harnesses, convert to a common format, match train and deploy (L11 p70-71).
- Training trends (SFT or RL overshooting): SFT overfits relative to RL; RL can collapse; the best model is not the best teacher.

**F-07: S11 six takeaways** (L11 p75; repeated L12 p3): (1) agents need more than text: tasks, environments, trajectories; (2) humans are realistic but costly; (3) mined traces are cheap; (4) synthesis scales cheaply; (5) simulators give endless practice, and their errors get learned too; (6) data teaches by accident.

**F-08: Selection funnel** (L12 p8, p70): candidate tasks → valid tasks → learnable tasks ("which tasks?") → rollouts → kept trajectories ("which trajectories?") → training mix ("more or better data?").

**F-09: Three ways data goes bad** (L12 p10): wrong signal (broken verifiers, hacked successes) | no signal (too easy or too hard) | redundant signal (more of the same).

**F-10: Task-selection loop** (L12 p14): (1) filter out broken or unreliable tasks [SWE-bench Verified] → (2) check validity by running them [APIGen, CodeMidas] → (3) keep tasks the LM sometimes solves [DAPO, LEGO-RL] → (4) re-select as the model improves [WebRL].

**F-11: Trajectory 2x2** (L12 p36)

| | Remedy | Example |
|---|---|---|
| Passed, some are cheats | Check how the agent got there | Verification Horizon |
| Passed, some are sloppy | Select by process quality | SWE-Prime |
| Failed, labeled failures | Keep them, marked as failed | NAT |
| Failed, good steps | Salvage them from failed expert runs | EEF |

**F-12: Seven shortcut types** (L12 p38): solution-artifact retrieval; external fix lookup; harness tampering; test-oracle tampering; visible-test overfitting; evaluator-aware patching; git-history mining.

**F-13: CodeMidas validation stack** (L12 p20-23): task design → test construction (check only what the task states) → execution consistency (starting code fails twice; reference passes four times; all six must match) → post-rollout filters (leakage probe; verdict review for false negatives and false positives; outcome filter dropping all-pass or all-fail).

**F-14: Five-step selection checklist** (L12 p69): verify tasks → screen difficulty → audit successes → keep failures (labeled) → scale diverse sources.

**F-15: Data flywheel** (Shankar)
1. Evaluation:
   - (a) identify metrics from real outputs;
   - (b) implement them as code checks or LLM judges (binary preferred; include good and bad examples);
   - (c) validate multi-step pipelines by node type: classifier, writer, compiler or codegen;
   - (d) validate inputs as well as outputs.
2. Monitoring:
   - (a) automatically reassess whether metrics still align with goals;
   - (b) keep metric implementations aligned: sample and label regularly, store timestamped labels, review code metrics on a schedule, keep judge prompts dynamic with retrieved labeled examples.
3. Continual improvement:
   - (a) manual iteration: inspect low-score clusters, input shifts, A/B tests;
   - (b) automatic improvement: fix low scorers regularly, store fixed traces, and retrieve similar fixed traces as few-shot examples at runtime.

**F-16: EvalGen alignment metrics** (Shankar et al.): coverage (bad outputs caught), false failure rate (good outputs wrongly failed), and alignment (the harmonic mean of coverage and 1 − FFR). Criteria drift is the caveat that criteria evolve while grading.

**F-17: LLM annotation lifecycle** (Tan et al.): generation (instructions and responses; labels; rationales; pairwise feedback; textual feedback; domain-specific) → assessment (evaluation; filtering by rule-based, external-source, or LLM-driven methods) → utilization (SFT through self-evolution or distillation; alignment tuning; inference through ICL, CoT, or voting).

---

## 4. Sketch: a synthetic ELT task generator for gumbo ("SWE-smith for ELT")

### 4.1 What the target verifier looks like (context for design)

A local copy of the ELT-Bench repository (inspected for this note, not part of the course material) shows the task shape:
- A per-database `config.yaml` declares sources: Postgres, MongoDB, S3 JSONL through LocalStack, flat files, and a custom API.
- A `data_model.yaml` lists target models with natural-language column descriptions. Some descriptions spell out NULL replacement and tie-breaking.
- Stage 1 checks that each expected raw table exists in the warehouse's loader schema and that its row count is correct.
- Stage 2 runs a per-table `select * … order by <key>` against the agent's output. It compares each ground-truth column position by position with a ground-truth CSV. Vector lengths must match. Numbers match within 1% relative tolerance, other values must be exactly equal, and missing columns count against the agent while extra columns are ignored.

This comparator is a final-state verifier in the τ-bench and AgentScaler sense (C-S11-10, C-S11-11). It has the strictness and fairness issues the course warns about (C-S12-04, C-S12-06).

### 4.2 What a SWE-smith for ELT needs (requirements distilled from the course)

| SWE-smith element (C-S12-15) | ELT counterpart | Course basis |
|---|---|---|
| Real repo with a passing test suite, installed once and shared by all its tasks | A "reference project": source containers plus warehouse plus a dbt project whose models reproduce ground-truth tables, built once per database and snapshotted | C-S11-10; SWE-smith one environment per repo |
| Agent-driven install with human verification and an acceptance threshold (more than 80% of tests pass) | Agent-driven project build (extract, load, dbt) with acceptance only if the reference pipeline reproduces all ground-truth tables deterministically | CodeMidas execution consistency (C-S12-06) |
| Bug-injection strategies | Perturbation operators over dbt SQL, YAML specs, connector configs, and source data (4.3) | C-S12-15 strategies |
| F2P and P2P tests | Fail-to-pass columns or tables (broken by the perturbation, restored by a correct fix) and pass-to-pass columns or tables (must stay correct) | SWE-smith validation |
| LM-written issue that hides the fix and test names | LM-written ticket stating observed symptoms, for example "state-level household counts look inflated for states with duplicate zip records," without naming the operator, the failing column check, or ground-truth values | Issue-type ablation: leaking the checker cut reproduction behavior by 66% |
| Exclude benchmark test repos | Exclude every ELT-Bench evaluation database, and any public dataset it derives from, from the generator's sources | SWE-smith excludes SWE-bench repos; memorization (C-S11-12) |
| Expert rollouts, resolved only, at most 3 per instance | Teacher rollouts in gumbo's harness, resolved only, at most a few per task, deduplicated | C-S12-15; CWM Jaccard dedup (C-S12-01) |
| Repository diversity scaling | Database, domain, and source-type diversity | C-S12-14 |

### 4.3 Task sources and perturbation types

**Sources for reference projects** (mined, C-S11-08):
1. Public dbt projects and packages with history (sample projects, open-source analytics repos, connector-specific transformation packages). Their git commits supply PR-Mirror-style tasks.
2. Public relational datasets that can be split across heterogeneous sources (some tables to Postgres, some to MongoDB documents, some to S3 JSONL or CSV, some behind a mock API), mimicking ELT-Bench's source mix.
3. gumbo's own successful runs on non-evaluation tasks, after audit (hindsight relabeling, C-S11-09).

**Perturbation families:**

*A. Break a working transformation layer (SWE-smith's core analog; repair-style tasks).*
- *Procedural SQL operators* (zero LM cost, like SWE-smith's procedural set; operating on a parsed SQL AST):
  - switch the join type (inner and left);
  - drop or invert a WHERE or HAVING predicate;
  - flip a comparison operator;
  - shift a date-window bound by one;
  - remove NULL handling (COALESCE or IFNULL);
  - turn `COUNT(DISTINCT …)` into `COUNT(…)`;
  - remove a deduplication step (a `ROW_NUMBER() … = 1` filter or `DISTINCT`);
  - drop or alter a GROUP BY key;
  - change the tie-break ORDER BY in a window;
  - change a cast, rounding, or integer division;
  - swap operands in a ratio;
  - change a constant threshold.
- *LM Modify:* an LM introduces one subtle semantic bug in a model from a list of ELT bug categories (fan-out from joining at the wrong grain, timezone truncation, string-case mismatch on join keys), under the constraint of no compile errors and no comments revealing the bug.
- *LM Rewrite:* delete a model's SQL body, keep its YAML description, and have the agent reimplement it. This is the closest analog to ELT-Bench's own write-from-description setting, and in SWE-smith it was among the most effective trajectory sources.
- *Combine:* merge 2-4 validated single-model bugs along one lineage path, staging model to mart model, the analog of SWE-smith's same-module grouping.
- *Commit Mirror:* an LM reverses a real historical commit's change to a model in the current project state.

*B. Perturb the sources (environment perturbation; extract and load tasks).*
- *Schema drift:* rename or retype a source column, nest fields in MongoDB documents, change file format (CSV to JSONL) or delimiter, move a table to a different source system, or split one table across two sources. The ground truth is usually unchanged, so the agent must adapt extraction or staging. This keeps the verifier fixed and the task semantics-preserving.
- *Data-quality injection:* duplicates, NULLs, late or out-of-order records, whitespace and case variants on keys, and timestamps stored as strings. Recompute ground truth with the reference pipeline when the spec defines how such data is handled. Otherwise make the spec explicit first; see 4.4 on fairness.
- *Connector or config faults:* wrong sync mode, a missing stream, wrong credentials placeholders scoped to the sandbox, or a wrong destination schema. These train stage-1 repair.

*C. From-description tasks (ELT-Bench-shaped).*
- Remove the whole dbt layer and keep the source config plus the data-model spec.
- Generate new target models by having an LM propose a mart and write reference SQL, then back-translate the SQL into column descriptions (R2E-Gym-style back-translation, C-S11-10).
- Accept a task only if independent reference solutions agree (see 4.4).

*Expected yield behavior:* as in SWE-smith, yield is bounded by "test coverage," which for ELT means data coverage. Removing COALESCE produces no failing column if the source has no NULLs in that column. The generator should either target operators at columns where the data exercises them, or augment the source data so the perturbation becomes observable. Track yield per operator, as in SWE-smith Table 1.

### 4.4 Validation (execution-based; course checklist F-14)

1. **Verify tasks** (C-S12-04, C-S12-05, C-S12-06):
   - *Format:* config, spec, and dbt project parse, and the project compiles.
   - *Execution consistency:* run the perturbed starting state at least twice (it must fail the comparator both times) and the reference fix at least four times on fresh containers (it must pass every time). This catches nondeterminism from ties, `current_date`, and unordered windows, as CodeMidas does with six runs.
   - *F2P/P2P:* at least one ground-truth column must fail under the perturbation, and all P2P tables or columns must still match.
   - *Fairness:* the spec must determine the expected output. Sample several independent solutions from different models or prompts. If plausible solutions disagree on a ground-truth column, either the spec is underspecified (rewrite the description to state the tie-break, NULL rule, or rounding, or drop the task) or the comparator is too strict (C-S12-04, C-S12-06).
   - *Verdict review:* an LLM reviewer (aligned per C-S12-16) flags false-negative and false-positive verdicts.
2. **Leakage hardening** (C-S11-12, C-S12-10):
   - Wipe version history, as Self-play SWE-RL does.
   - Remove dbt `target/`, `logs/`, `manifest.json`, and `run_results.json`.
   - Keep ground-truth CSVs and evaluation SQL outside the sandbox.
   - Isolate warehouse roles so ground-truth schemas are unreadable and evaluation tables cannot be written directly.
   - Run an adversarial leakage-probe rollout (CodeMidas) that tries to find the solution through the filesystem or query history.
3. **Screen difficulty** (C-S12-07, C-S12-08): run gumbo's current agent k = 4 times and, for RL, keep tasks solved 1-3 of 4. For database-scale tasks, use per-model sub-tasks or partial credit (the fraction of matched columns) to create reward variance. Refresh the pool as gumbo improves, and generate new tasks in the operator families where gumbo fails (WebRL).
4. **Audit successes:** run a trajectory monitor for the seven ELT shortcut analogs listed in C-S12-10, then score process quality: penalize destructive DDL on sources, redundant full re-syncs, and unbounded scans (SWE-Prime, C-S12-11).
5. **Keep failures, labeled; salvage expert steps:** store failed trajectories with outcome labels (NAT). Snapshot after the load stage so failed transformation attempts can be resampled from intermediate states (EEF, C-S12-12).
6. **Scale diverse sources:** maximize distinct databases, domains, source mixes, and dbt patterns before maximizing tasks per database (SWE-smith repo scaling, C-S12-14; Orchard, C-S12-13).

### 4.5 Use for prompt optimization, fine-tuning, and RL

- **Prompt and system optimization with a frozen backbone** (the likely regime if gumbo, like Codex CLI and Spider-Agent, runs on API models):
  - The synthetic tasks become a large, decontaminated development set for tuning prompts, skills, tool designs, and verification routines, kept apart from ELT-Bench to avoid overfitting to the test set.
  - Validated solutions become a retrievable library of fixed traces used as dynamic few-shot exemplars (C-S11-17).
  - Failure clusters on synthetic tasks drive new validators (C-S11-15).
  - The ground truth also allows each self-check gumbo runs at inference time, such as row-count reconciliation, key uniqueness, or an LLM review of the spec against the output, to be scored by coverage and false failure rate against the hidden comparator, keeping only aligned checks (C-S12-16).
  - A LIMI- or LIMA-sized curated exemplar set may suffice for behavioral fixes (C-S12-13, C-S12-18).
- **SFT and distillation:**
  - Use rejection-sampling fine-tuning on resolved, audited, deduplicated trajectories with a per-task cap.
  - Choose the teacher by student outcome (C-S11-14).
  - Train in gumbo's deployment harness, or mix and normalize harnesses (C-S11-13).
  - At scale, prefer volume and diversity over elaborate selection, while removing wrong-signal data (C-S12-13).
  - Watch for out-of-domain degradation (C-S11-14, SWE-RL).
- **RL:**
  - The verifiable reward is the comparator outcome, binary or the fraction of matched columns.
  - Apply group-variance filtering (DAPO) and refresh the pool (LEGO-RL).
  - Use a trajectory monitor for filtering and relabeling, not as a direct reward term, since folding a monitor into the reward caused obfuscation (C-S11-12, C-S12-10).
  - Select checkpoints on held-out evaluation, because RL can collapse (C-S11-14).

### 4.6 Flywheel closure (C-S11-15)

1. Run gumbo on benchmark-like and synthetic tasks.
2. Log trajectories in a stable format (C-S11-02).
3. Cluster column-level mismatches into failure categories.
4. Turn each category into new perturbation operators (generation targeted at failures) and new runtime validators.
5. Re-align validators against ground truth as criteria drift. New failure types change what "correct" means in practice (C-S12-16).
6. Re-screen the task pool for learnability.

---

## 5. Gaps

- **Slide coverage:** all 75 pages of lecture11.pdf and all 70 of lecture12.pdf were text-extracted and read. About 70 figure-heavy pages were also rendered at 60 dpi and inspected (for example, L11 p8, p10, p14-18, p23-37, p40-74; L12 p7, p11, p14-24, p30-49, p52-69). At that resolution, small figure text was only partly legible on several pages: OT-Agent curves (L11 p10, L12 p11), DreamGym and APIGen-MT pipeline details (L11 p55-57), the CoT-monitor plots (L11 p63-64), the SWE-Prime stage diagram (L12 p43), the AgentRefine pipeline (L12 p61-63), and the LEGO-RL learning curves (L12 p30). Chart values not printed as text were read approximately or omitted. Lecture videos (speaker narration) were not watched.
- **Slide attribution oddities:** L11 p68-70 carry the source line "OpenAI. Why we no longer evaluate SWE-bench Verified (2025)". The figure on p68 appears to come from a study of RLHF misleading human evaluators (QuALITY question answering), so that attribution may be a deck artifact. In L12 p66-67, the slide text says 4 to 100 repositories while the figure axis starts at 5.
- **Syllabus mismatch:** the course index describes S12 as also covering "tiny targeted benchmarks" and "annotation." The deck itself does not treat those as sections. Its closest material is LIMI and LIMA (small curated sets) and the SWE-bench Verified annotation protocol.
- **Readings:** all five were accessed through a fetch tool that returns model-generated summaries of the page, not raw text, so some detail may be compressed. Cross-checks: the SWE-smith yield table and repo-scaling numbers match the slides (L11 p49, L12 p67).
  - SWE-smith (arXiv HTML) was read in two passes covering the main text and appendices A-F. The paper itself gives inconsistent PR Mirror yields (13.18% in one place, 33.8% in Table 1) and reports the final trajectory count as both 5,016 and 5,000. The installation cost limit appears garbled in the source.
  - "Who Validates the Validators?" (arXiv HTML) was read through the main text and the appendix with the formal metric definitions.
  - The Shankar flywheel blog was read in full.
  - The Tan et al. survey (arXiv HTML) was read for its abstract and taxonomy sections 3-6 (the first ~100k characters). The remaining ~79k characters, mostly later discussion and references, were not read. This matches the "abstract plus key ideas" requirement for additional readings.
  - LIMA was read through the ar5iv HTML: abstract, data, evaluation, and ablation sections.
- **Secondary sources cited only on slides** (CodeMidas, LEGO-RL, Verification Horizon, SWE-Prime, NAT, EEF, LIMI, Orchard, AgentRefine, OpenThoughts-Agent, CWM, DAPO, WebRL, R2E-Gym, and others) were not read beyond what the slides state, and all numbers attributed to them come from the decks.
- **ELT-Bench details** in section 4.1 come from a local copy of the ELT-Bench repository (`elt_orig`, `address` task and `evaluation/eva_stage1.py` / `eva_stage2.py`), not from the course. Their correspondence to the current upstream benchmark was not re-verified.
