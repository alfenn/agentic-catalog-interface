# CS 329Z S10, S13, S15, S16: Evaluation for Agentic Systems (research notes)

Scope: Stanford CS 329Z "Engineering AI Agents" (Fall 2026), the evaluation block.

- **S10, guest lecture "Terminal-Bench"** (deck title "Evaluating Agents / Terminal-Bench and Harbor", Alex Shaw and Ryan Marten, Laude Institute, Mon Oct 26). Deck `lecture10.pdf`, 64 pages, 14 of them image-only. Primary readings: the Terminal-Bench site (tbench.ai: leaderboard, task registry, Harbor docs, news posts) and Merrill et al., "Terminal-Bench: Benchmarking Agents on Hard, Realistic Tasks in Command Line Interfaces" (ICLR 2026, arXiv 2601.11868).
- **S13, "Evaluation Fundamentals & Benchmark Design"** (John Yang; the deck also lists Michael Ryan and Diyi Yang). Deck `lecture13.pdf`, 71 pages. Primary reading: Zhu et al., "Establishing Best Practices for Building Rigorous Agentic Benchmarks" (the Agentic Benchmark Checklist, ABC; arXiv 2507.02825). Additional readings: Ofir Press, "How to Build Good Language Modeling Benchmarks" (blog, with 2025-2026 revisions); Polo et al., "tinyBenchmarks: evaluating LLMs with fewer examples" (ICML 2024, arXiv 2402.14992).
- **S15, "LLM-as-Judge & Evaluation Infrastructure"** (John Yang). Deck `lecture15.pdf`, 88 pages. Primary readings: Anthropic, "Demystifying evals for AI agents" (engineering blog); Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena" (NeurIPS 2023, arXiv 2306.05685); Ryan et al., "AutoMetrics: Approximate Human Judgments with Automatically Generated Evaluators" (ICLR 2026, arXiv 2512.17267). Additional reading: Zhu et al., "AutoLibra: Agent Metric Induction from Open-Ended Human Feedback" (arXiv 2505.02820).
- **S16, guest lecture "SWE-bench"** (Carlos Jimenez and Alexander Wettig). No slides exist. The video was not watched. The notes use Jimenez et al., "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?" (ICLR 2024, arXiv 2310.06770) for its evaluation design.

Citation forms: `L10 p31` is page 31 of lecture10.pdf. `[TB §4]` is a section of the Terminal-Bench paper; `[TB B.2]` an appendix. `[tbench: <post>]` is a tbench.ai news post (Leaderboard Integrity Update, Continuous Benchmarks, Writing a Good Terminal-Bench Task, Harbor-Index, Terminal-Bench 4.1, Terminal-Bench 2.1). `[ABC]`, `[Press]`, `[tiny]`, `[Anth]`, `[Zheng]`, `[AutoM]`, `[AutoL]` and `[SWEB]` are the readings. `[ELT-orig]` is the original ELT-Bench repository and `[ELT++]` the ELT-Bench++ branch of github.com/uiuc-kang-lab/ELT-Bench (commit dd8139a), both read locally. ABC comes from the same lab as ELT-Bench.

Purpose: these notes feed a synthesis that compares gumbo, a data-engineering agent, with Spider-Agent (xlang-ai/Spider2) and the OpenAI Codex CLI on ELT-Bench. ELT-Bench tasks ask an agent to configure extract-and-load (Airbyte via Terraform) from heterogeneous sources into a warehouse and then write dbt models. Grading compares warehouse state against ground truth in two stages. The evaluation block of the course matters for two reasons. It supplies the vocabulary for critiquing the ELT-Bench grader, and it defines what it would take for a claim that gumbo "beats Codex and Spider-Agent" to survive scrutiny. Section 4 applies the concepts to both questions and to a local development loop. Facts about ELT-Bench's corpus, baselines and grader internals are summarized where needed; `00_context_eltbench.md` in this directory has fuller detail.

---

## 1. Per-session overview

**S10, Terminal-Bench and Harbor.** The guest deck argues that software development is shifting from deductive work, where people write rules and the rules produce outputs, to inductive work, where data and examples produce the rules (L10 p2-20). In agentic coding, evaluations therefore become the source of truth, taking the place that specifications held in the old lifecycle (L10 p21-28, p40). The open question the deck poses is who plays the evaluator role that the specifier used to play (L10 p27). Terminal-Bench is the worked example. It holds that bash is the universal tool, so a benchmark of hard terminal tasks measures agents broadly (L10 p31). It started as one benchmark the authors wrote themselves and grew into Harbor, a framework in which anyone can write evaluations (L10 p39). The deck defines the vocabulary of task, trial, benchmark, verifier, trajectory, evaluation harness and agent harness (L10 p42). It defines a portable task directory: instruction, task config, Dockerfile environment, oracle solution and tests (L10 p43). It gives design rules for instructions, environments and verifiers (L10 p44-53). The second half covers infrastructure: eval infra that is reliable, reproducible, fast and portable (L10 p56); a task-QA battery of static checks, oracle, no-op, frontier and cheating agents (L10 p59); continuous benchmarking with semantic versioning that distinguishes rerun, regrade and reuse (L10 p60-61); and results that ship "full receipts" (trajectories, logs, artifacts, confidence intervals, tokens) for every leaderboard row (L10 p62). The paper supplies the evidence. Its 89 tasks were audited at about three reviewer-hours each. It ran 32,155 trials across 6 harnesses and 16 models with at least 5 runs per cell. It found that model choice usually matters more than scaffold, yet the same model's score moves several points across harnesses (Codex CLI vs. Terminus 2 with GPT-5.2: 62.9 vs. 54.0). A MAST-derived failure taxonomy showed execution errors dominating for frontier models [TB §4-6]. The tbench.ai posts add regrade economics: Terminal-Bench 4.1 regraded 11,550 trials at zero inference cost and flipped 1.16% of them. They also document leaderboard reward-hacking cases and the finding, in Harbor-Index, that about a third of the hardest candidate tasks were broken.

**S13, Evaluation fundamentals and benchmark design.** A benchmark does three jobs: measurement, direction and communication. Goodhart's law is the standing risk, since a benchmark that becomes a target stops being a good measure (L13 p27-28). An agent benchmark differs from an LM benchmark because the output is a trajectory plus a changed environment, judged by a verifier (L13 p30-31). The deck splits a benchmark into a *task formulation* (problem statement, environment, verification) and an *evaluation protocol* (attempts per task, termination, LM configuration, harness and tools, aggregation and reported dimensions) (L13 p32-37). Verification is classified on two axes: static vs. relative reference, and binary vs. continuous score (L13 p36). A tour of twelve benchmarks illustrates the space (L13 p39-50). Two checklists close the session. A *good benchmark* is challenging, natural, discriminative, easy to run, easy to verify, interpretable and durable, and these properties trade off against each other (L13 p52-62). A *trustworthy score* is fair, reproducible, transparent and honest (L13 p64-69). The key example is DeepSWE: a 70% vs. 67% headline gap sits inside the error bars at three times the cost (L13 p67). The readings reinforce this. Press frames every task as a 4-tuple of request, environment, stopping criteria and scorer, and argues for natural, automatically verifiable, hard tasks with realistic baseline scaffolds [Press]. ABC turns validity into a 43-item checklist. Applied to ten benchmarks, it found task-validity or outcome-validity flaws in most and reporting gaps in all; one example is a do-nothing agent scoring 38% on τ-bench airline [ABC]. tinyBenchmarks shows that about 100 well-chosen items, picked with item response theory (IRT), can estimate a 14K-item benchmark within about 2% [tiny].

**S15, LLM-as-judge and evaluation infrastructure.** Grading gets harder as tasks move from deterministic (find a fact, fix a bug) toward judgment (write a paper, make code readable) (L15 p6-7). Every grader errs in both directions. A τ²-bench false negative occurred when a model found a better solution than the reference, and SWE-bench false positives occur when patches pass the registered tests but break unregistered ones (L15 p8). The deck compares the three grader types (code, human, LM judge) on cost, speed, reliability, flexibility, scale and nuance (L15 p13). It traces three phases of LM judges: replacing NLP metrics (G-Eval, GPTScore), approximating human preferences (MT-Bench, Prometheus), and judging agent actions (WebVoyager, autonomous evaluators, Agent-as-a-Judge) (L15 p25-66). It catalogs the systematic biases (position, length and self-preference) and their calibrations: swapping positions, multiple-evidence calibration, human-in-the-loop correction, and length-controlled regression (L15 p69-78). The summary observes that these biases lean the same way, so more samples do not average them out (L15 p82). On aggregation, an average over trials hides whether an agent is a coin flip or all-or-nothing. pass@k measures whether at least one of k attempts succeeds, and pass^k whether all k do. The two should be chosen by whether retries are free to filter (pass@k) or every attempt reaches the world (pass^k) (L15 p9-10, p84-88). The readings supply practice. Anthropic's eight-step roadmap goes from 20-50 tasks drawn from real failures through isolated harnesses, calibrated graders and transcript reading [Anth]. Zheng quantifies judge biases and finds GPT-4 agrees with humans about as often as humans agree with each other [Zheng]. AutoMetrics regresses many generated judge criteria onto about 80 human labels [AutoM]. AutoLibra induces behavior-level metrics from open-ended feedback on trajectories and meta-evaluates them by coverage and redundancy [AutoL].

**S16, SWE-bench.** The guest session has no slides, and the video was skipped. The paper is the template for execution-based agent evaluation on real repositories. Its construction pipeline turned about 90,000 pull requests from 12 Python repositories into 2,294 tasks. It filtered for PRs that resolve an issue and touch tests, then kept those with at least one test that fails before the fix and passes after (fail-to-pass, F2P) and an environment that installs [SWEB §2]. Grading applies the model's patch, runs the tests in a per-version environment, and counts the task resolved only if every F2P test and every pass-to-pass (P2P) regression test passes [SWEB §2, App. A]. Beyond the binary metric, the appendix classifies patches into six outcome categories by F2P and P2P results. For Claude 2, most applied patches were no-ops or regressions rather than near-misses [SWEB App. C.5]. The paper tests for contamination by checking whether difficulty differs for tasks created before and after the model's training cutoff. It also notes that the benchmark can be refreshed continually from new PRs and that execution tests alone do not establish code quality [SWEB §5-6]. The course decks extend the story: SWE-bench Verified's human screening, P2P-based false positives, and the benchmark lifecycle from proposal through saturation to replacement (L13 p60-61; L15 p8; [ABC]).

---

## 2. Concept catalog

### Session 10: Terminal-Bench and Harbor

#### C-S10-01: Evaluation as the source of truth in inductive software
- **Definition:** In deductive software, rules plus inputs produce outputs, and the specification is authoritative. In inductive software, inputs plus desired outputs produce the rules: models are learned from data, agents are developed against evaluations, and code is generated by agents. Evaluations then take the role the specification used to play.
- **Sources:** L10 p2-20 (history from FORTRAN to learned systems, with the deductive and inductive framing); p16 (the software lifecycle of specification, implementation, test and deploy, set against the ML lifecycle of objective, evaluation, experiments and optimization with an iterate loop); p21-22 (generated code as a black box managed by empirical evaluation); p23-28 (the specifier role becomes the evaluator role); p24-25 (a regex `extract_phone_number` replaced by an LLM call, making the code stochastic); p40 (Harbor contrasts: code as truth, deterministic and handcrafted, vs. evals as truth, stochastic and learned).
- **Key claims and evidence:** The deck's thesis is that all digital technology development is becoming inductive (L10 p20). Once a component is stochastic, a single test run no longer certifies it; only a distribution of outcomes on an evaluation does.
- **Design levers and variants:** Where to put the source of truth (spec, tests, evaluation suite); how much of the system is deterministic code versus model calls; whether the evaluation suite is versioned and maintained like code.
- **Diagnostic questions:**
  - Which artifact is authoritative for "gumbo works": a design doc, a test suite, or the ELT-Bench score?
  - Is any component treated as deterministic when it is actually a model call that needs repeated trials?
  - Who owns the evaluator, and how are its errors found and fixed?
- **ELT relevance:** An ELT agent combines deterministic tooling (Terraform, dbt, SQL) with stochastic planning. The planning parts can only be validated by repeated trials, while the deterministic parts can be unit-tested. The ELT-Bench grader is, in this framing, the de facto spec, and its defects (Section 4.1) become spec defects.

#### C-S10-02: Evaluation vocabulary
- **Definition:** A *task* is one problem with an instruction, an environment and success criteria. A *trial* is one attempt at a task. A *benchmark* (eval suite) is a collection of tasks. A *verifier* (grader) scores the outcome. A *trajectory* (trace, transcript) is the record of the trial. The *evaluation harness* runs tasks, trials and grading. The *agent harness* (scaffold) is the system that lets a model act.
- **Sources:** L10 p41-42; [Anth] (definitions section adds *outcome*, the final environment state, distinct from the transcript; its example is that a reservation exists in the SQL database, whatever the agent claimed).
- **Key claims and evidence:** Separating evaluation harness from agent harness lets one benchmark compare many agents, and one agent run on many benchmarks. The outcome vs. transcript distinction says to grade what changed in the world, not what the agent said it did [Anth].
- **Design levers and variants:** Granularity of tasks; trials per task; whether the verifier reads outcome only or transcript too.
- **Diagnostic questions:**
  - In a given comparison, is the difference attributable to the model, the agent harness, or the evaluation harness?
  - Does the verifier read only final state, or does a self-reported success line influence scoring?
  - Are trajectories stored for every trial, including passes?
- **ELT relevance:** ELT-Bench grades outcome only: warehouse tables. The agent's final "RESULT" line is not scored. For a gumbo comparison, the evaluation harness (task containers, Airbyte, Snowflake, grader) must be identical across systems while the agent harness varies.

#### C-S10-03: The Harbor task format
- **Definition:** A task is a directory: `instruction.md` (the request), `task.toml` (metadata, timeouts, resources), `environment/Dockerfile` (and optionally multi-container definitions), `solution/solve.sh` (an oracle solution), and `tests/test.sh` (the verifier). Harbor runs any agent against any such task.
- **Sources:** L10 p38 (example: produce a STEP file from a 2D schematic; `test_outputs.py` has 9 asserts, including valid STEP, watertight and correct volume); L10 p43 (the five files; stated properties: agent-agnostic, easy to define, portable, expressive, independent); [TB §3] (each task has instruction, Docker image, tests, oracle solution and time limit; tests check final container state, not commands); [tbench: Harbor-Index] (54 adapters convert other benchmarks into Harbor tasks).
- **Key claims and evidence:** 26 external benchmarks had been adapted to the format at paper time [TB §7]. Harbor-Index drew 6,627 candidate tasks from 54 adapters [tbench: Harbor-Index]. A median Terminal-Bench 3.0 task contains about 20 files and 4,000 lines [tbench: Continuous Benchmarks], so tasks are software.
- **Design levers and variants:** Single vs. multi-container environments; whether tests run in the agent's container or a separate verifier container; resource limits; timeouts.
- **Diagnostic questions:**
  - Can every ELT-Bench task be expressed as instruction, environment, oracle and tests without losing anything?
  - Does each task ship an oracle that reaches full reward?
  - Is the verifier runnable without the agent's container still alive?
- **ELT relevance:** No Harbor adapter for ELT-Bench was found (Harbor has adapters for ADE-bench and Spider2-DBT). An ELT task maps cleanly: instruction = the ELT-Bench prompt plus `data_model.yaml`; environment = source containers, Airbyte, a warehouse connection; oracle = gold Terraform plus gold dbt SQL (the ++ gold SQL is unreleased, so an oracle can only replay gold CSVs); tests = the two grading stages. Packaging gumbo's development tasks this way makes them runnable by Codex and other agents unchanged.

#### C-S10-04: Instruction design
- **Definition:** An instruction should be fully specified, as concise as possible and as natural as possible. Everything the verifier tests must be stated in the instruction, and everything the instruction requires should be tested.
- **Sources:** L10 p44 (two questions: what is measured, and is it measured correctly; align instruction and verifier); p45 (the three rules); p46 (FreeCAD impeller instruction before and after reviewer feedback); [TB B.1] (contributor checklist: all tested behavior is in the instruction and the reverse; exact schema for structured output); [TB B.3] (a debugging prompt that flags insufficient instructions: exact-spec mismatches, implicit expectations, hardcoded test strings, examples treated as requirements, consistent failures across trials); [tbench: Writing a Good Terminal-Bench Task] (difficulty should come from the problem, not fussy formats).
- **Key claims and evidence:** Terminal-Bench 2.1 fixed 28 of 89 tasks; one class of fix was misspecification, such as a task that expected Spark SQL while the instruction said PostgreSQL. After the fixes, one harness-model pair rose from 58.0 to 70.1 [tbench: Terminal-Bench 2.1].
- **Design levers and variants:** Minimal vs. detailed instructions; explicit output schemas; examples vs. requirements.
- **Diagnostic questions:**
  - For each graded column, does the data-model description state the format, NULL handling and grain the gold uses?
  - Do several strong agents fail the same item the same way? That pattern points to an underspecified instruction.
  - Is any graded detail (schema name, identifier case, tie-break rule) left implicit?
- **ELT relevance:** ELT-Bench audits found exactly these failures: ambiguous boolean and timestamp formats, ties, grain that is too coarse, and typos (ELT-Bench++ Appendix A; Verified found 4.8% of unmatched columns due to ambiguous descriptions). A grader-implied convention that the instruction does not state is a test of guessing, not of ELT skill. Gumbo can legitimately read the spec carefully, but a comparison should report how many failures come from underspecification.

#### C-S10-05: Environment design
- **Definition:** The environment should simulate the production distribution: real software and services rather than mocks (multi-container if needed), as open-world as possible, with network dependencies baked into the image to reduce flakiness.
- **Sources:** L10 p47 (the rules); p48 (poster-asset environment before and after feedback); [TB §3, §7] (pinned dependencies; dependency drift is a stated limitation); [tbench: Terminal-Bench 2.1] (of 28 fixed tasks, 9 were external dependency drift and 8 resource mismatches).
- **Key claims and evidence:** Environment defects are a leading cause of task breakage over time: 17 of 28 fixes in TB 2.1 were drift or resources. Harbor-Index labeled 2.8% of 1,414 rollouts as false negatives caused by infrastructure [tbench: Harbor-Index].
- **Design levers and variants:** Real vs. mocked services; pinned vs. floating dependencies; internet allowed or blocked; per-trial resource limits.
- **Diagnostic questions:**
  - Which services in the environment are live and outside the benchmark's control (Snowflake, package registries, Airbyte connector images)?
  - Are failures caused by the environment separable from agent failures in the logs?
  - Do all systems under comparison get identical CPU, memory, timeouts and network policy?
- **ELT relevance:** ELT-Bench uses real services: Airbyte OSS 1.5.1 under `abctl`, Docker sources such as PostgreSQL and MongoDB, LocalStack, and a live Snowflake account. This is realistic but exposed to drift (connector images, Terraform provider registry) and to shared state in the warehouse. ELT-Bench++ adds an offline Terraform mirror and a network allowlist, which addresses part of this.

#### C-S10-06: Verifiers as outcome classifiers
- **Definition:** A verifier is a binary classifier on environment state: it predicts whether the task was accomplished. It has a confusion matrix (true positives, false positives, false negatives, true negatives) like any classifier. Each verifier check should map one-to-one to an instruction requirement. Checks can be programmatic or judged by an LLM or agent.
- **Sources:** L10 p49 (confusion matrix; one-to-one mapping; programmatic checks and agent/LLM judges); p50 (Anthropic grader comparison: code-based graders are fast, cheap, objective, reproducible and easy to debug but brittle; model-based graders are flexible but non-deterministic, costly and need calibration); [TB §3] (verification criteria: *specificity*, tests pass if and only if the end state is acceptable; *solvability*, an oracle passes; *integrity*, no shortcuts).
- **Key claims and evidence:** Harbor-Index measured the confusion matrix directly on 1,414 rollouts: 9% true positives, 87% true negatives, 0.6% false positives (gamed), 2.8% false negatives (infrastructure). Misses were further graded as almost, far, or timeout [tbench: Harbor-Index]. Terminal-Bench 4.1's regrade fixed 89 false negatives and 45 false positives among 11,550 trials [tbench: Terminal-Bench 4.1].
- **Design levers and variants:** Strictness; tolerance rules; partial credit; which state is inspected; whether alternate valid solutions are accepted.
- **Diagnostic questions:**
  - What is the measured false-positive and false-negative rate of the grader, and on what sample?
  - Does every check correspond to a stated requirement, or are some checks incidental (row order, case)?
  - Does the verifier accept alternate correct solutions?
- **ELT relevance:** The ELT-Bench Stage 2 comparator is a hand-written classifier with documented false positives (1% tolerance on integers, one-sided NULLs) and false negatives (Decimal serialization, and negative numbers in the original; see Section 4.1). ELT-Bench-Verified found that 23.6% of unmatched columns in its audit were grader errors of this kind: the agent's output was correct and the grader said "unmatched". Verified calls these "evaluation false positives" because it treats a flagged mismatch as the positive class. From the pass-classifier view used here, they are false negatives.

#### C-S10-07: Reward hacking and isolation
- **Definition:** Reward hacking is passing the verifier without solving the task. The deck's defenses: lock down the agent environment, isolate the verifier environment (copy the artifact out and test it elsewhere), and isolate execution of agent-written code during verification.
- **Sources:** L10 p51 (the three defenses; diagram of the agent environment's artifact moving to a verifier environment with its tests); p52 (a reported case of a model searching for kernel bugs in a proof checker to pass the grader); p53 (debug the verifier and environment; solutions should mirror what an agent would do, with no hardcoding); [TB §3, B.4] (an adversarial exploit agent found monkey-patched tests, guessing and enumeration of all answers); [tbench: Leaderboard Integrity Update] (submissions must include trajectories for passing trials; reward hacks score 0; cheating leads to takedown; an agent judge reviews passing trials; cases include modified timeouts and stored encrypted solutions, uploaded test files, and solutions fetched into an agent instructions file); [tbench: Terminal-Bench 4.1] (Harbor strips symlinks and permissions; a worker runs agent code as an untrusted user in a separate process; 44 tasks execute agent code during verification).
- **Key claims and evidence:** Reward hacking appears both from models (unprompted exploit search) and from submitters (harness-level cheating). Leaderboards now require receipts and judge passing trials for hacks.
- **Design levers and variants:** Network policy; read-only mounts; separate verifier container; post-hoc trajectory audits; canary strings.
- **Diagnostic questions:**
  - Can the agent reach the ground truth (network, mounted volume, environment variables, git history)?
  - Can the agent modify the grader's inputs or the grader itself?
  - Are passing trajectories audited for shortcuts?
- **ELT relevance:** ELT-Bench gold CSVs are distributed through Hugging Face and the repository. ELT-Bench++ blocks GitHub and Hugging Face behind an allowlist proxy for its Claude and OpenHands runs, and mounts `/workspace` read-only except the work directory. The original benchmark has no such isolation. An agent with web access could fetch gold data. A credible gumbo result needs the same network policy for all systems and an audit of passing trials.

#### C-S10-08: Task quality assurance with an agent battery
- **Definition:** Tasks break in subtle ways, so they need QA before use and continuously after. The QA battery combines static checks, an agent judge on the task files, an oracle agent (must get full reward), a no-op agent (must get zero), frontier agents (should get the expected reward), cheating agents (must fail), and an agent judge over trajectories.
- **Sources:** L10 p59; [TB §3] (audit: CI runs the oracle and checks a no-op fails; contributor checklist; LLM checker; human reviewers; multi-model Terminus 2 runs with failure attribution; adversarial exploit agent; two extra auditors; about 3 reviewer-hours per task); [TB B.2] (deterministic checks: canary string, no tests or solution copied into the image, pinned apt packages, test-file references, privileges, required fields; LLM checks for behavior-in-description, behavior-in-tests, anti-cheating, schemas, typos, hardcoded solutions); [tbench: Continuous Benchmarks] (the same checks run in CI).
- **Key claims and evidence:** 93 contributors produced 229 tasks, of which 89 survived [TB §3]. Harbor-Index filtered 6,627 candidates to 82, and about a third of the "hardest" tasks were broken: a sidecar service failing, an overreaching verifier, a hard-coded pass, a reference solution copied into the environment [tbench: Harbor-Index].
- **Design levers and variants:** Which agents to include; thresholds (oracle 100%, no-op 0%); human review depth; automation in CI.
- **Diagnostic questions:**
  - Does an oracle reach 100% under the grader as shipped?
  - Does a do-nothing agent score 0%?
  - Has an adversarial agent tried to pass without doing the work?
- **ELT relevance:** None of the published ELT-Bench results report a no-op or oracle run. Both are cheap and diagnostic. A no-op tests whether any model passes without work (for example, an empty source table matching an empty gold table). A gold-replay oracle, which loads gold CSVs into the expected locations, tests the grader for false negatives such as the negative-number defect. ELT-Bench++'s mutation testing (nine SQL mutation operators) is a partial substitute that targets the Stage 2 comparator.

#### C-S10-09: Continuous benchmarks and semantic versioning
- **Definition:** Benchmarks are software and have bugs. Usage produces bug reports (flakiness, infrastructure noise, new model behavior, false negatives, reward hacks), which feed fixes. Versioning tells consumers what a change invalidates. A major version (x+1) changes the agent environment and requires a *rerun*. A minor version (y+1) changes only the verifier and allows a *regrade* of stored artifacts. A patch (z+1) changes metadata and allows *reuse* of results.
- **Sources:** L10 p60 (the loop from GitHub tasks through Harbor runs and the leaderboard to issues); p61 (version semantics with examples: new task, fixed prompt, changed data or tools, agent resources → rerun; stricter or looser verifier, removed hacks, retuned judge, reduced flakiness, extra metrics, changed reward → regrade; docs, oracle flakiness, pinned dependencies, prompt typo → reuse); [tbench: Continuous Benchmarks]; [tbench: Terminal-Bench 4.1].
- **Key claims and evidence:** Terminal-Bench 4.1 was a regrade: it cost no inference (the 4.0 submissions had cost $116k of inference) and changed 162 of 11,550 trials (about 1.16%: 89 false negatives fixed, 45 false positives fixed, 28 measurement discrepancies). All 35 agents stayed within their previous 95% confidence intervals [tbench: Terminal-Bench 4.1]. Terminal-Bench 2.1 was a rerun-class change that moved one score by 12.1 points [tbench: Terminal-Bench 2.1].
- **Design levers and variants:** Whether the verifier runs in a separate container (enables regrade); artifact retention; version pinning in reported results.
- **Diagnostic questions:**
  - When a grader fix lands, can old results be regraded from stored artifacts, or must everything be rerun?
  - Does each reported number name the benchmark and grader version?
  - Which fixes are environment changes that invalidate old trajectories?
- **ELT relevance:** ELT-Bench already has three grader generations: the original, Verified, and ++ (typed comparator plus content hash). The comparator change is a regrade, while ++'s new task namespace, restricted network and offline Terraform mirror are rerun-class changes. Because ELT-Bench grades warehouse state, regrading requires that warehouse outputs (or the per-model CSVs the grader writes) be retained per trial.

#### C-S10-10: Evaluation infrastructure properties
- **Definition:** Eval infrastructure should be reliable (fault-tolerant), reproducible, fast (parallelizing independent trials) and portable (local and cloud sandboxes). One rollout engine serves test, training and production: it takes tasks, models, agents, sandboxes and skills, and outputs trajectories, evaluations, optimization signal, task QA and artifacts.
- **Sources:** L10 p56-57; [TB §4] (Harbor on Daytona with 32-100 containers in parallel); [tbench site] (`harbor run -d <dataset>@<version> -e <sandbox> -a <agent> -m <model> -k 5`, then `harbor view` and `harbor upload`).
- **Key claims and evidence:** Trials cost $1-$100 each; most finish under 20 minutes, the longest take up to 2 hours and about 100M tokens [TB §5]. At that scale, parallelism and fault tolerance decide whether multi-trial evaluation is affordable.
- **Design levers and variants:** Sandbox provider; parallelism; retry policy for infrastructure failures (retry without counting as an agent attempt); artifact storage.
- **Diagnostic questions:**
  - Can an infrastructure failure be distinguished from an agent failure and retried without bias?
  - Can the full suite run unattended with a fixed command and produce a self-describing results bundle?
  - How long does one full benchmark pass take, and what is the bottleneck?
- **ELT relevance:** ELT-Bench trials are heavy: Airbyte syncs, Docker sources and Snowflake round trips. Parallel trials need per-trial isolation of warehouse databases, or results interfere. The cost of a full pass ($293-343 for 100 tasks in Verified's Sonnet 4.5 runs, over two days of wall clock for one) makes parallelism and infra-failure retry policy part of the protocol, not an afterthought.

#### C-S10-11: Results with receipts
- **Definition:** Every leaderboard row should be backed by per-trial trajectories, logs, artifacts and rewards, and should report a confidence interval, token count and cost alongside the score.
- **Sources:** L10 p62 (Terminal-Bench 4.0 leaderboard rows with ±CI and token counts, e.g., 58.2±2.8 at 1.5B tokens, 57.9±3.8 at 2.7B tokens, 53.9±3.2 at 6.9B tokens); [tbench site] (Terminal-Bench 4.1 columns: model, agent, resolution rate with 95% CI, release, tokens, cost; table, Pareto and waffle views; two rows tie at 65.8 while costing $4.7k and $16.5k, and a 61.5 row costs $0.3k); [tbench: Leaderboard Integrity Update].
- **Key claims and evidence:** Adjacent leaderboard rows commonly overlap within confidence intervals. Rows at the same score can differ by more than three times in cost. Token budgets per row span about 1.5B to 15.7B tokens.
- **Design levers and variants:** CI method; cost basis (list price vs. actual); Pareto presentation; public trajectories.
- **Diagnostic questions:**
  - Does each reported number come with n, a CI, tokens and cost?
  - Is the cost difference between systems larger than the score difference?
  - Can a third party inspect any passing trial?
- **ELT relevance:** Published ELT-Bench tables report mean cost and steps but no CIs, and come from single runs. A gumbo claim should present score, CI, cost per task and tokens per task together, and a Pareto view across gumbo, Codex and Spider-Agent configurations.

#### C-S10-12: Harness vs. model effects
- **Definition:** The same model scores differently in different agent harnesses. A neutral harness (Terminus 2: a single headless tmux terminal, bash only, context summarization) isolates model capability, while native harnesses (Codex CLI, Claude Code, Gemini CLI) measure the product.
- **Sources:** [TB §4-5] (6 harnesses × 16 models, at least 5 runs each, 32,155 trials; provider-default reasoning effort); [tbench: Harbor-Index].
- **Key claims and evidence:** From [TB §5]:
  - GPT-5.2: Codex CLI 62.9±3.0 vs. Terminus 2 54.0. Codex used about 137.5M input tokens vs. 12.4M.
  - Claude Opus 4.5: Terminus 2 57.8, Claude Code 52.1, OpenHands 51.9.
  - GPT-5: Codex 49.6, OpenHands 41.5, Terminus 2 35.2, mini-SWE-agent 33.9.
  - Gemini 2.5 Pro: Terminus 2 32.6, Gemini CLI 19.6, OpenHands 15.7.
  - Claude Haiku 4.5: mini-SWE-agent 29.8, OpenHands 13.3, the latter using about 663M tokens.
  - The paper concludes that model choice usually matters more than the scaffold. Turns and output tokens barely correlate with success (r = −0.028 and −0.170).
  - Harbor-Index found native vs. Terminus 2 differences not significant overall. For weaker models, solve overlap between harnesses fell from 42% to 7%. Terminus 2's JSON action format cost open models 7.3% invalid actions. Claude Code was 55% more token-efficient with open models [tbench: Harbor-Index].
  - The paper does not ablate individual harness features (context management, tool sets, prompts). Harness evidence is cross-harness comparison only.
- **Design levers and variants:** Fixed vs. bring-your-own harness (L13 p37); matched-model comparisons; token efficiency as a metric.
- **Diagnostic questions:**
  - With the model held fixed, how much of a gap is the harness?
  - Does a harness gain persist across models, or is it a single-model artifact?
  - Is a harness gain bought with many more tokens?
- **ELT relevance:** "Gumbo beats Codex" is a harness claim only if the model is matched. A gumbo-on-model-X vs. Codex-on-model-X comparison isolates harness design. A gumbo-on-X vs. Codex-on-Y comparison is a product claim and should be reported separately. Spider-Agent's ReAct text protocol is the analog of Terminus's JSON tax: ELT-Bench reports Spider-Agent with Claude 3.5 ending 47% of tasks on unparsable actions.

#### C-S10-13: Empirical difficulty, time estimates and timeouts
- **Definition:** Task difficulty can be estimated by humans (expert and junior time estimates) or empirically from agent pass rates. Timeouts should be set relative to the fastest successful agents rather than arbitrarily.
- **Sources:** [TB §3, §5] (expert time under 1 hour for 48.6% of tasks, 1 hour to 1 day for 47.3%; junior 1 hour to 1 day for 71.6%; empirical difficulty from Terminus 2 pass rate correlates r = 0.436 with human ratings; 93.3% of human-rated hard tasks are empirically hard); [tbench: Harbor-Index] (difficulty filter on an 18-trial frontier mix, keeping tasks solved in at most 6 of 18; timeout set to 1.2-1.5 times the fastest model's time).
- **Key claims and evidence:** Human difficulty ratings and empirical pass rates agree only moderately. Empirical difficulty from a fixed mix of agents is a cheap, reproducible difficulty label.
- **Design levers and variants:** Difficulty labels for stratified reporting; timeout policy; difficulty-based task selection for dev sets.
- **Diagnostic questions:**
  - Which ELT-Bench tasks are hard because of the data model, and which because of Airbyte configuration?
  - Are any timeouts binding for one system but not another?
  - Does a system's advantage concentrate in one difficulty band?
- **ELT relevance:** ELT-Bench tasks vary in source count and model count (202-203 models over 100 tasks). Stratifying results by empirical difficulty (from baseline runs) shows where gumbo gains. The same labels drive dev-set selection (C-S13-16).

#### C-S10-14: Failure taxonomies for terminal agents
- **Definition:** Trajectory-level failure modes, derived from the MAST multi-agent failure taxonomy, grouped into execution, coherence and verification classes; plus command-level error categories.
- **Sources:** [TB §6] (two failed trials per model per task; annotation with the Docent tool and two human annotators, 93% agreement on 20; a GPT-5 judge reached 90% agreement on 120 traces; command-level judge 92.4% agreement); [tbench: Harbor-Index] (fixed taxonomies failed: 18 modes shrank to 6 usable after 14 tuning rounds, using a 200-trial gold set and 66 hours; they were replaced by free-form agentic judges running in the container that can rerun the verifier).
- **Key claims and evidence:**
  - Execution errors dominate for frontier models [TB §6].
  - Command error rates range from 9.2% (Grok 4) to 26.7% (GPT-OSS-120B).
  - Of 3,800 command failures, 24.1% were "command not found" or PATH problems, and 9.6% were executable failures.
  - The full mode list is in Section 3, F-13.
- **Design levers and variants:** Fixed taxonomy vs. free-form judge vs. induced taxonomy (C-S15-16); first-blocker labeling vs. multi-label; sample size.
- **Diagnostic questions:**
  - Which failure class accounts for most of a system's losses?
  - Is the taxonomy stable enough that two annotators (or a judge and a human) agree?
  - Does a design change move failures out of the targeted class without creating new ones?
- **ELT relevance:** ELT-Bench++ ships a domain taxonomy with seven first-blocker categories, from Airbyte config through delivery contract (F-15), and recovery outcomes. Gumbo should use it, so results compare with the ++ analyses. Harbor-Index's experience suggests also running a free-form judge to catch modes the fixed taxonomy misses.

#### C-S10-15: Benchmark adapters and portfolio evaluation
- **Definition:** Adapters convert existing benchmarks into one task format so a single harness can run many suites. This allows cross-benchmark portfolios and curated hard subsets.
- **Sources:** [TB §7] (26 adapted benchmarks); [tbench: Harbor-Index] (82 tasks from 6,627 candidates across 54 adapters; a Gemini-3-Flash auditor checked test-instruction alignment and essential difficulty, κ = 0.75 against Opus and 89% agreement; 14 human reviewers took 307 tasks down to 100 and then 82); L10 p63 (automated evals as one of several methods alongside production monitoring, A/B tests, user feedback, transcript review and human studies).
- **Key claims and evidence:** Cross-benchmark curation finds broken tasks at high rates even in established suites, as in C-S10-08.
- **Design levers and variants:** Which suites to adapt; curation filters; human vs. LLM auditing.
- **Diagnostic questions:**
  - Does a gumbo improvement on ELT-Bench transfer to ADE-bench and Spider2-DBT tasks?
  - Is the adapter faithful (same grader semantics as the source benchmark)?
  - Which suite is used for development and which for claims?
- **ELT relevance:** Harbor's existing ADE-bench and Spider2-DBT adapters give gumbo secondary task sets that do not consume ELT-Bench test tasks. That makes them natural development sets and transfer checks (Section 4.3).

### Session 13: Evaluation fundamentals and benchmark design

#### C-S13-01: What benchmarks are for, and Goodhart's law
- **Definition:** A benchmark does three jobs. It *measures* progress, it gives the field *direction*, and it *communicates* what a system can and cannot do. Goodhart's law says a measure that becomes a target ceases to be a good measure.
- **Sources:** L13 p27 (measurement, direction, communication); p28 (Goodhart; grading essays by length as an example; a reward-model over-optimization curve where the proxy rises while true quality falls); p53 (a benchmark is a vehicle for communicating capability).
- **Key claims and evidence:** Optimizing a proxy past a point lowers true quality. The over-optimization curve is the canonical evidence (L13 p28).
- **Design levers and variants:** Held-out test sets; multiple metrics; human audit of top-scoring outputs.
- **Diagnostic questions:**
  - Which gumbo behaviors are optimized for the grader's quirks rather than for correct data?
  - Would a data engineer accept the tables that pass?
  - Does any gumbo prompt or rule exist only because of one benchmark artifact?
- **ELT relevance:** ELT-Bench rewards exact names, locations and column sets, which are legitimate delivery requirements. It has also rewarded artifacts: a 1% tolerance on integers and a one-sided NULL pass in the original. Tuning gumbo to grader quirks would raise the score without improving ELT ability, and it would not survive a regrade.

#### C-S13-02: LM benchmarks vs. agent benchmarks
- **Definition:** An LM benchmark maps a prompt to a response and scores it. An agent benchmark gives a task plus an environment. The agent acts over many turns of action and observation, and the output is a trajectory plus a changed environment. A verifier scores the final state, and sometimes the trajectory.
- **Sources:** L13 p7-11 (LM benchmarks: SQuAD, MultiNLI, T5, bundles such as GLUE, SuperGLUE, BIG-bench, HELM, MMLU); p14-23 (exam, chat and safety benchmarks: MMLU, MMLU-Pro, GPQA, HLE, AlpacaEval, Chatbot Arena, HarmBench, AIR-Bench); p30-31 (the agent benchmark diagram).
- **Key claims and evidence:** MMLU-Pro raised options from 4 to 10 and removed noisy questions to restore headroom (L13 p15). The broad shift is from scoring text to scoring end states.
- **Design levers and variants:** Final-state vs. trajectory grading; single vs. multi-turn interaction.
- **Diagnostic questions:**
  - Is the score a function of the final warehouse state only, or also of the process?
  - Could an agent produce the right final state through an unacceptable process (for example, hand-inserting rows instead of building a pipeline)?
  - Are trajectories retained for interpretation even when grading ignores them?
- **ELT relevance:** ELT-Bench is a final-state benchmark: tables and their contents. It does not check that ingestion was done through Airbyte connections or that models are dbt-built and reproducible. A process audit on passing trajectories (C-S10-07) covers that gap.

#### C-S13-03: Task formulation plus evaluation protocol
- **Definition:** A benchmark has two parts. The *task formulation* is the problem statement, the environment and the verification. The *evaluation protocol* is how runs are configured and scores aggregated. The pipeline is: problem statement, agent, environment (terminal, browser, simulator or real world), submission, verification (unit or end-to-end tests, rubrics, preference), pass or fail.
- **Sources:** L13 p32-33; p71 (summary: three components, the protocol fixes hyperparameters for fair comparison, and no single eval suffices).
- **Key claims and evidence:** Two scores on "the same benchmark" are comparable only if the protocol matches. L13 p65 shows one model moving from 48% to 72% purely through protocol: scaffold and attempts.
- **Design levers and variants:** Each component and each protocol hyperparameter (C-S13-07).
- **Diagnostic questions:**
  - Does a reported ELT-Bench number state its protocol (runs, turn cap, effort, network, warehouse, grader version)?
  - Which components are fixed by the benchmark, and which are left to the submitter?
  - Do the baselines' published numbers share gumbo's protocol?
- **ELT relevance:** Published ELT-Bench numbers mix protocols. The original uses a 100-step cap and single runs. The ++ runners use 100 turns with varying effort and network policies. The ++ "Codex Agent" is the OpenAI Agents SDK with Codex tools, not the Codex CLI. A gumbo claim must restate the protocol and rerun the baselines under it.

#### C-S13-04: The problem-statement spectrum
- **Definition:** Problem statements range from fully specified instructions to open-ended goals. Examples, from most specified to least: WebShop; SWE-bench (an issue); τ-bench (the goal hidden inside a simulated user); CodeClash (only an objective).
- **Sources:** L13 p34.
- **Key claims and evidence:** More open-ended statements measure more of the agent's judgment but make verification harder.
- **Design levers and variants:** How much of the spec is explicit; whether clarification is possible.
- **Diagnostic questions:**
  - Where does an ELT-Bench task sit: fully specified schema, or partly open semantics?
  - Can the agent ask for clarification, and if not, how should it resolve ambiguity?
- **ELT relevance:** ELT-Bench gives fully specified output schemas (`data_model.yaml` names columns and describes semantics) but leaves derivation semantics in prose. Residual ambiguity (ELT-Bench++ category E3) is irreducible without clarification. Gumbo's design should record its interpretation of each ambiguous point, so failures can be attributed to the spec or to the agent.

#### C-S13-05: The environment spectrum
- **Definition:** Environments range from abstract or simulated to real. Examples, in order: TextWorld, WebShop, WebArena, SWE-bench and Terminal-Bench (Docker), OSWorld (full desktop).
- **Sources:** L13 p35.
- **Key claims and evidence:** Realism raises validity and also cost and flakiness (cf. C-S10-05).
- **Design levers and variants:** Containerized vs. live services; local substitutes.
- **Diagnostic questions:**
  - Which ELT-Bench services could be replaced locally (for example, Snowflake by DuckDB) without changing what is measured?
  - Which local substitutes change semantics?
- **ELT relevance:** ELT-Bench sits at the realistic end: real Airbyte and a real cloud warehouse. Local substitutes speed up development but change semantics, so they are for the inner loop only (Section 4.3).

#### C-S13-06: The verification 2×2
- **Definition:** Verification compares the submission either against a fixed reference (*static*) or against other agents or humans (*relative*), and yields either a *binary* or a *continuous* score.
- **Sources:** L13 p36 (full grid in Section 3, F-03; side panels: Terminal-Bench 4.0 as static binary; SWE-fficiency as relative continuous, with speedup ratios such as 0.225× for a model against 1.000× for the human reference).
- **Key claims and evidence:** Static binary verification (tests, state checks) is the most common for agents. Continuous scores give partial credit and finer resolution.
- **Design levers and variants:** Binary pass vs. partial credit; reference-based vs. relative scoring.
- **Diagnostic questions:**
  - Is ELT-Bench's per-model binary match too coarse to show progress? Would column fidelity (fraction of gold columns matched) separate systems better?
  - Does a continuous metric invite optimizing easy columns at the expense of whole models?
- **ELT relevance:** ELT-Bench is static binary at two levels: task (SR_DEL) and model (SR_DT). ELT-Bench++ also reports column fidelity and row-count-only passes, which are static continuous. Reporting both binary and continuous scores shows near-misses (cf. the SWE-bench six-outcome scheme, C-S16-04).

#### C-S13-07: Evaluation protocol hyperparameters
- **Definition:** The protocol sets the attempts or rollouts per task; termination (maximum turns, wall clock, compute budget, or the agent's own decision); LM configuration (reasoning effort, temperature); fixed harness vs. bring-your-own, tools, and internet access; and aggregation and reported dimensions (cost, turns, tokens).
- **Sources:** L13 p37; [Press] (stopping criteria: turn, cost or wall-time limits; environment: internet, dependencies, tools).
- **Key claims and evidence:** Each hyperparameter can move scores by many points (L13 p65). They must be held equal or stated.
- **Design levers and variants:** All of the above.
- **Diagnostic questions:**
  - Are turn caps, wall-clock limits and cost caps identical across gumbo, Codex and Spider-Agent?
  - Is reasoning effort matched, or stated where it differs?
  - Is internet access identical?
- **ELT relevance:** Spider-Agent's settings are fixed: 100 steps, 25-turn memory, temperature 0, 2,500 max tokens. The ++ runners use 100 turns. Codex CLI has its own defaults. The protocol table in Section 4.2 lists what to fix.

#### C-S13-08: Properties of a good benchmark
- **Definition:** Seven properties, in tension with each other: challenging, natural, discriminative, easy to run, easy to verify, interpretable, durable. Benchmarks are living software, and their profile on these properties changes over time.
- **Sources:** L13 p52-53 (properties; radar chart of SWE-bench at launch vs. today); p54 (challenging: a useful window between launch and saturation); p55 (natural vs. contrived examples); p56 (discriminative: scores clustered at 89-92 vs. spread at 18-78); p57 (easy to run: one setup script, explicit system requirements, configs on the command line, e.g., `harbor run`); p58 (easy to verify, and the pitfalls of LM judges, live evaluation and heuristics); p59 (interpretable: a trajectory with steps such as editing the wrong function and submitting despite a failing test); p60 (durable: private test sets, refreshed tasks, robust graders); p62 (checklist questions, Section 3, F-04).
- **Key claims and evidence:** The properties trade off. Natural tasks are harder to verify, and challenging tasks are harder to run.
- **Design levers and variants:** Which properties to prioritize for a given use (claims vs. development).
- **Diagnostic questions:** The seven checklist questions in F-04, applied to ELT-Bench:
  - Challenging: yes. SR_DT was roughly 20-33% for 2025-era frontier systems (Verified); ++ main-table numbers are not public.
  - Natural: yes. These are real ELT tasks.
  - Discriminative: unclear under single runs, given 23.8% run-to-run disagreement.
  - Easy to run: no. It needs Airbyte, Snowflake and HF gold data.
  - Easy to verify: partly, given the grader defects.
  - Interpretable: per-column logs help.
  - Durable: weak. There is no private set, and gold data is public.
- **ELT relevance:** These answers explain why a gumbo claim needs multiple runs (discriminative), a clear grader version (verify) and contamination controls (durable).

#### C-S13-09: Benchmark lifecycle
- **Definition:** Benchmarks are proposed, adapted, saturated and replaced. Durability comes from private splits, refreshed tasks and robust graders.
- **Sources:** L13 p54, p60-61 (Terminal-Bench 1.0 → 2.1 → 4.0; SWE-bench → Verified → Multilingual → Pro, and successors; HLE private split; SWE-bench-Live and LiveCodeBench as refreshed sets); [Press] (saturation within about a year).
- **Key claims and evidence:** Press reports that the "challenging at launch" bar keeps rising. His suggested top accuracy at launch fell from 1-35% to 0.1-9% (January 2025), and later revisions push further [Press].
- **Design levers and variants:** Versioned releases; private held-out sets; continuous refresh.
- **Diagnostic questions:**
  - Which ELT-Bench generation (original, Verified, ++) is current for claims?
  - Is the benchmark near saturation for frontier models on Stage 1? Verified reports 96-98% SR_DEL.
- **ELT relevance:** Stage 1 is near saturation for frontier models, while Stage 2 is not. Gumbo's measurable advantage, if any, lies in transformation correctness. A transform-only report (ELT-Bench++ mode) isolates the part of the benchmark that still discriminates.

#### C-S13-10: Fair comparison
- **Definition:** Match the benchmark's scaffold and tools, turn, time and cost budgets, model settings, attempts per task, and internet and resource access, and state any deviation.
- **Sources:** L13 p65 (chart: minimal scaffold with 1 attempt 48%, custom scaffold with 1 attempt 61%, custom scaffold best of 5 72%); p69 (checklist question).
- **Key claims and evidence:** The 48% to 72% spread from protocol alone exceeds most claimed method gains.
- **Design levers and variants:** Matched-budget vs. best-effort comparisons; report both.
- **Diagnostic questions:**
  - Does gumbo get more attempts, turns, tokens or tools than the baselines?
  - Is a best-of-n or self-consistency mechanism inside gumbo counted as one attempt? If so, the comparison should also report cost.
  - Are baselines run at their recommended settings, not handicapped ones?
- **ELT relevance:** Gumbo's internal verification loops (rerunning dbt, reconciliation queries) are legitimate within one attempt, but they cost tokens. Fairness requires either equal cost caps or a cost-vs-score Pareto view. Baseline fidelity matters too. The stock Spider-Agent executes every new action twice (a bug documented in `00_context_eltbench.md`), so reporting both stock and fixed versions avoids beating a strawman.

#### C-S13-11: Reproducibility
- **Definition:** Pin and record the model snapshot, reasoning effort, temperature, harness version, dataset hash, container image digests and seeds (for example, seeds 0-4).
- **Sources:** L13 p66; p69; [ABC] T.1 (versions of all tools stated), T.6 (setup does not change over time).
- **Key claims and evidence:** Dependency drift broke 9 of 28 Terminal-Bench 2.1 fixes, as in C-S10-05. Unpinned environments break reproducibility even with fixed agents.
- **Design levers and variants:** Pin files; image digests; recorded run manifests.
- **Diagnostic questions:**
  - Can another party rerun gumbo and the baselines from a manifest?
  - Are Airbyte, connector, Terraform provider, dbt and warehouse versions recorded?
  - Are model snapshot IDs (not aliases) recorded?
- **ELT relevance:** ELT-Bench pins Airbyte 1.5.1 and the Terraform provider 0.6.5. The Snowflake service version and connector images are outside its control. A gumbo results bundle should carry a manifest of all of these.

#### C-S13-12: Transparency
- **Definition:** Report the number of runs, error bars, cost and excluded tasks.
- **Sources:** L13 p67 (DeepSWE, July 2026, pass@1 over 4 runs with mini-SWE-agent: one model 70% ±4% at $21.63 per task, 119k output tokens and 88 steps; another 67% ±6% at $7.23, 46k tokens and 82 steps. The gap is inside the error bars at three times the cost.); p69.
- **Key claims and evidence:** A headline gap smaller than the error bars, at triple the cost, is not a win.
- **Design levers and variants:** CI method; per-task tables; exclusion lists.
- **Diagnostic questions:**
  - Are any ELT-Bench tasks excluded (for example, broken in the local environment), and is the list published?
  - Are CIs computed over tasks (the unit of sampling) or over models within tasks?
  - Are cost and tokens reported per system?
- **ELT relevance:** Infrastructure failures in Airbyte or Snowflake will tempt quiet exclusions. Any exclusion must apply to all systems and be listed.

#### C-S13-13: Honesty
- **Definition:** Do not tune on the test set. Do not cherry-pick runs. Ship the system that was evaluated.
- **Sources:** L13 p68 (a 2015 ImageNet team disqualified for excess test submissions; reporting pass@1 after running 10 times; shipping a different system than the one reported); p69.
- **Key claims and evidence:** Tuning on test inflates scores in a way that does not transfer.
- **Design levers and variants:** Dev/test split; frozen system version; pre-registered analysis.
- **Diagnostic questions:**
  - Which ELT-Bench tasks were read, run or debugged during gumbo's development?
  - Is the evaluated gumbo commit frozen and tagged before the final runs?
  - Are all runs reported, or only the best?
- **ELT relevance:** ELT-Bench has 100 tasks and no private split. Any task inspected during development is contaminated for claims. Section 4.2 proposes a disjoint dev subset and a frozen test protocol.

#### C-S13-14: The Press 4-tuple and benchmark properties
- **Definition:** Each task is a tuple of request, environment, stopping criteria and scorer. The environment covers internet, dependencies and tools. Stopping criteria cover turn, cost and wall-time limits. The scorer can be binary (F2P/P2P), continuous (for example, AlgoTune's runtime ratio) or relative (CodeClash Elo). Good benchmarks are natural (real questions whose answers would be useful; avoid multiple choice and contrived questions), automatically evaluatable (and do not use the same LM as solver and judge), and challenging.
- **Sources:** [Press] (the three properties, the 4-tuple and the scorer types). The course index lists the 4-tuple under S13, but the deck text never uses the 4-tuple wording. The deck's equivalent is the task-formulation-plus-protocol split (C-S13-03): request ≈ problem statement, environment ≈ environment, stopping criteria ≈ termination, scorer ≈ verification plus aggregation.
- **Key claims and evidence:** Additional guidance [Press]:
  - leak resistance (SciCode hides answers);
  - one headline number;
  - strong baselines;
  - a realistic baseline scaffold (mini-SWE-agent is competitive with Claude Code);
  - size at least 150 tasks, ideally 300-500, with about 500 as an upper bound;
  - if a domain needs filtering to be hard, the domain is too easy (2026 revision).
- **Design levers and variants:** Each tuple element; headline metric choice.
- **Diagnostic questions:**
  - What exactly is each element of the 4-tuple for an ELT-Bench task?
  - Is the headline number one metric, or a pair (SR_DEL, SR_DT)?
  - Is the benchmark big enough for the claimed resolution?
- **ELT relevance:**
  - The tuple for ELT-Bench:
    - request: the prompt plus the source configs plus `data_model.yaml`;
    - environment: Docker sources, Airbyte, Terraform, dbt, Snowflake, and a network policy;
    - stopping criteria: 100 turns (some runners add cost caps, e.g., SWE-agent's $6);
    - scorer: Stage 1 binary per task, then Stage 2 binary per model.
  - At 100 tasks, ELT-Bench is below Press's 150 minimum. At 202-203 models, it is in range only if models are treated as items, and they are clustered within tasks.

#### C-S13-15: State-matching benchmarks as close analogs
- **Definition:** Benchmarks graded on final environment state rather than output text: τ-bench (final database state), WebArena and OSWorld (state checks).
- **Sources:** L13 p39-50 (case studies, including τ-bench graded on final DB state; Terminal-Bench with 89 tasks; OSWorld; CodeClash; BrowseComp; Vending-Bench; AIRS-bench with 20 ML research tasks); L15 p6 (the τ-bench check is "order in orders.db"); [ABC] (state-matching items O.g.1-3; τ-bench findings).
- **Key claims and evidence:** ABC found that a do-nothing agent scored 38% on τ-bench airline and 6% on retail, because the expected end state for many tasks equals the start state. Listing all answers added up to 40% [ABC].
- **Design levers and variants:** Checking relevant and irrelevant state; requiring non-trivial state change.
- **Diagnostic questions:**
  - Would a no-op agent pass any ELT-Bench model? An example is a gold table that is empty.
  - Does the grader check that unrelated state (source tables, other schemas) is untouched?
  - Is the ground-truth state complex enough that trivial modifications cannot match it?
- **ELT relevance:** ELT-Bench's Stage 1 gate makes a no-op score 0 overall. Still, running the no-op confirms this, and it checks for trivially matching models. Neither grader checks irrelevant state (ABC O.g.2): an agent that alters or drops source data after building models would not be penalized.

#### C-S13-16: tinyBenchmarks: small representative evaluation sets
- **Definition:** Estimate full-benchmark performance from a small subset of items. The strategies are stratified random sampling; anchor points chosen by clustering items on the correctness vectors of already-evaluated models; and IRT, which fits latent ability and item parameters (embedding dimension up to 16) and selects anchors weighted by cluster size. Estimators p-IRT and gp-IRT combine observed anchor results with IRT predictions for unseen items.
- **Sources:** [tiny] (abstract, §3-5, experiments).
- **Key claims and evidence:**
  - 100 curated examples estimate MMLU (14K items) within about 2%; IRT++ is within 1.9% on recent LLMs, with a worst case of 4% or less.
  - The Open LLM Leaderboard needs only about 30 examples per scenario, a 160× reduction.
  - Random stratified sampling is simple but has large error.
  - Correctness-clustering anchors are unreliable for specialized models.
  - The methods are robust to moderate temporal shift. Adaptive testing helps but is slow.
  - Under severe distribution shift, anchors need periodic updating.
- **Design levers and variants:** Subset size; selection method; which models' correctness vectors to fit on.
- **Diagnostic questions:**
  - Are there enough prior system runs to fit item parameters? IRT needs many evaluated systems.
  - Is gumbo "specialized" relative to the systems the anchors were fitted on? If so, anchors may mis-estimate it.
  - What subset size makes the dev-loop estimate precise enough to detect the effect sizes of interest?
- **ELT relevance:** ELT-Bench has only 100 tasks and few evaluated systems, so full IRT is weakly identified. The practical takeaway is a stratified dev subset (by difficulty, source type and model count) chosen from correctness vectors of baseline runs. Use the subset for direction only, never for claims (Section 4.3).

#### C-S13-17: Agentic Benchmark Checklist: task validity and outcome validity
- **Definition:** *Task validity* means a task is solvable if and only if the agent has the target capability. *Outcome validity* means the evaluation result truly indicates task success. ABC gives 10 task-validity items (tools, environment, implementation) and 23 outcome-validity items organized by grading method: string matching, substring matching, LLM judge, unit tests, fuzz tests, end-to-end tests, state matching, answer matching, and quality metrics.
- **Sources:** [ABC §3-4, figures] (full item text in Section 3, F-06).
- **Key claims and evidence:**
  - Of 17 collected benchmarks, 10 were assessed in depth: 7 had task-validity flaws and 7 outcome-validity flaws.
  - Flaws can mis-estimate capability by up to 100% in relative terms.
  - Findings:
    - SWE-Lancer: 100% achievable without solving, because tests were overwritable.
    - KernelBench: +31%.
    - OSWorld: 13 of 46 Chrome tasks broken, a 28% underestimate.
    - WebArena: 1.4-5.2% overestimate.
    - SWE-bench Verified: 24% of top-50 leaderboard positions wrong; UTBoost-style test augmentation flags 5.3% and 7.7%.
    - CVE-Bench: revising the grader cut overestimation by 33% absolute.
    - BIRD: multiple correct SQL forms exist (a WHERE on the minimum vs. ORDER BY ... LIMIT 1), and 11.65% of ground-truth queries were wrong in a 500-sample check.
- **Design levers and variants:** Each checklist item is a lever.
- **Diagnostic questions:**
  - Which ABC items does ELT-Bench (original, ++) satisfy? (Section 4.1 answers item by item.)
  - Is the gold SQL itself verified (T.7)?
  - Does the grader accept semantically equivalent outputs (O.a.1)?
- **ELT relevance:** The BIRD finding is directly relevant: text-to-SQL ground truth has error rates above 10%. ELT-Bench-Verified's 4.5% ground-truth errors and 23.6% evaluation false positives (agent correct, grader says no) are the same phenomenon in ELT. The checklist gives a standard vocabulary for the critique in Section 4.1.

#### C-S13-18: Agentic Benchmark Checklist: reporting
- **Definition:** Thirteen reporting items covering transparency and validity, flaw mitigation, and result interpretation, including confidence intervals, guidance for interpreting flawed results, non-AI baselines, and trivial-agent results.
- **Sources:** [ABC] (R.1-R.13 in F-06; all 10 assessed benchmarks had reporting gaps, and 80% did not acknowledge weaknesses); [TB App.] (Terminal-Bench's self-assessment: outcome 0.857, task 1.000, reporting 0.830, average 0.896, second on the ABC leaderboard. Unmet items: objective test-quality metrics, flakiness prevention, a private held-out set, quantitative flaw impact).
- **Key claims and evidence:** Scoring gives 1 point per satisfied item, averaged within each part [ABC].
- **Design levers and variants:** Which items a claim-making report should satisfy even when the benchmark does not.
- **Diagnostic questions:**
  - Does the gumbo report include CIs (R.10), trivial-agent results (R.13), and a statement of the evaluation subject, model or agent (R.6)?
  - Does it quantify benchmark noise (R.9)? For example, a regrade under two graders, or the oracle pass rate.
- **ELT relevance:** A gumbo results report can satisfy reporting items the benchmark itself misses (R.9-R.13). That is the cheapest credibility gain available.

#### C-S13-19: Natural tasks vs. measurement convenience
- **Definition:** Natural tasks reflect real work and have answers people would want. Contrived tasks (multiple choice, made-up questions) are easier to grade but measure less.
- **Sources:** L13 p55; [Press] (usefulness criterion); [tbench: Writing a Good Terminal-Bench Task] (adversarial, difficult, legible; test outcomes, not implementation; allow alternate solutions).
- **Key claims and evidence:** Grading the outcome rather than the implementation preserves naturalness while staying automatic.
- **Design levers and variants:** Outcome tests with tolerance for alternate solutions vs. implementation checks.
- **Diagnostic questions:**
  - Does ELT-Bench test outcomes (table contents) or implementation (specific dbt structure)? Outcomes.
  - Does it allow alternate valid outcomes (equivalent encodings, row order, NULL vs. empty string)?
- **ELT relevance:** Outcome grading is right for ELT. The weakness is narrow acceptance of encodings, which the typed comparator and Verified's normalizations partly address.

### Session 15: LLM-as-judge and evaluation infrastructure

#### C-S15-01: The spectrum from deterministic to judgment tasks
- **Definition:** Tasks range from deterministic outcomes (find a fact, fix a bug) to judgment outcomes (write a paper, improve readability, make a great TV show). Code checks fit the deterministic end. Unit tests can miss multiple valid answers, quality, process, and partial credit.
- **Sources:** L15 p6 (code checks: a BrowseComp answer equal to gold, SWE-bench pytest, a τ-bench order present in orders.db); p7.
- **Key claims and evidence:** The further a task sits toward judgment, the more a code grader under-measures it.
- **Design levers and variants:** Code checks for the deterministic core; judges for the judgment periphery.
- **Diagnostic questions:**
  - Which parts of an ELT deliverable are deterministic (table contents) and which involve judgment (model readability, documentation, test coverage)?
  - Does the claim concern only the deterministic part?
- **ELT relevance:** ELT-Bench grades only the deterministic part. Pipeline maintainability, dbt tests and documentation are unmeasured. Claims should be scoped accordingly. An optional judged rubric could cover the rest, labeled as secondary.

#### C-S15-02: Miscalibrated graders: false negatives and false positives
- **Definition:** A grader can fail a correct solution (false negative) or pass an incorrect one (false positive).
- **Sources:** L15 p8 (false negative: on τ²-bench, Claude Opus 4.5 found a better solution than the reference and was marked wrong; false positive: SWE-bench patches that pass the F2P tests but fail unregistered P2P tests, citing Wang 2025); [Anth] (CORE-Bench: fixing rigid grading, such as "96.12" vs. "96.124991", raised a score from 42% to 95%; a METR threshold mismatch).
- **Key claims and evidence:** Grader fixes alone can more than double scores (CORE-Bench). In ELT-Bench-Verified, regrading the same trajectories moved SR_DT from 20-23% to 32.5%.
- **Design levers and variants:** Tolerance rules; equivalence normalization; human audit of disagreements.
- **Diagnostic questions:**
  - On a sample of failures, what fraction are grader false negatives?
  - On a sample of passes, what fraction are false positives?
  - Does the grader fail creative but valid solutions?
- **ELT relevance:** Both error types are documented for the ELT-Bench graders (Section 4.1). Measuring the grader's confusion matrix on a sample is a prerequisite for claims at a resolution of a few points.

#### C-S15-03: Aggregating trials: what averages hide
- **Definition:** Five trials of one task with outcomes fail, pass, fail, fail, pass give a 40% average. That number hides whether the agent is a coin flip or all-or-nothing across tasks. "At least once" (yes) hides luck and retry cost. "Every time" (no) hides near-misses and infrastructure failures, and tends to zero as k grows.
- **Sources:** L15 p9-10, p84.
- **Key claims and evidence:** Two agents with the same 50% average can have different reliability profiles (L15 p87; see C-S15-04).
- **Design levers and variants:** Report mean, pass@k and pass^k together, plus a per-task distribution.
- **Diagnostic questions:**
  - Are gumbo's passes concentrated on a stable subset of models, or spread randomly?
  - Do infrastructure failures depress pass^k?
- **ELT relevance:** ELT-Bench++ Table 9 shows that two runs of one system disagree on 23.8% of models (95% interval 15.8-32.7). Per-model outcomes are therefore far from deterministic, so single-run scores conflate skill and luck.

#### C-S15-04: pass@k and pass^k
- **Definition:** With n trials per task and c successes, pass@k is the expectation over tasks of 1 − C(n−c, k)/C(n, k): the probability that at least one of k sampled trials succeeds. pass^k is the expectation over tasks of C(c, k)/C(n, k): the probability that all k sampled trials succeed.
- **Sources:**
  - L15 p85: pass@k, the HumanEval estimator with n = 200 and k ≤ 100. Example: n = 5, c = 2, k = 3 gives 90%.
  - L15 p86: pass^k. Example: n = 5, c = 3, k = 2 gives 3/10 = 30%. The slide title mislabels this as pass@k.
  - L15 p87: Agent A passes each task in 2 of 4 trials, giving mean 50%, pass@2 83% and pass^2 17%. Agent B passes half the tasks always and half never, giving 50% on all three metrics.
  - L15 p88: when to use which.
  - [Anth]: with a 75% per-trial rate, pass^3 is about 42%; at k = 10 the two metrics diverge sharply.
- **Key claims and evidence:** Use pass@k when retries plus a reliable check can pick the winner (coding with tests, search). Use pass^k when every attempt reaches a user or changes the world (customer service, real actions). Always report k and n (L15 p88).
- **Design levers and variants:** n (trials) and k; unbiased estimators rather than naive sampling.
- **Diagnostic questions:**
  - In real use, does a gumbo run get a retry with an external check, or does every run touch production data?
  - Is a pass@k advantage real, or does pass^k reveal unreliability?
  - Is n large enough for the chosen k? An unbiased estimate needs n ≥ k.
- **ELT relevance:** ELT pipelines change warehouses, and a wrong load is costly (duplicate appends under `full_refresh_append`). Reliability (pass^k) is the operationally relevant metric. ELT-Bench's own repeated-run study reports pass@5 of 57% vs. pass@1 of 15% for GPT-4o on Stage 1, with pass^5 at 0%. Gumbo should report pass@1 (mean), pass^k and pass@k with n ≥ 5.

#### C-S15-05: The three grader types
- **Definition:** Code graders, human graders and LM judges, compared on cost, speed, reliability, flexibility, scale and nuance. Each can inspect the final environment state or the trajectory.
- **Sources:** L15 p13 (table, Section 3, F-11); L10 p50; [Anth] (code-based, model-based and human graders; scoring can be weighted, binary or hybrid).
- **Key claims and evidence:**
  - Code is cheap, fast and reliable, but low in flexibility and nuance.
  - Humans are expensive and slow, partly reliable, and high in nuance.
  - LM judges are moderate in cost, fast, partly reliable, and high in flexibility, scale and nuance.
- **Design levers and variants:** Choice per dimension; combination (C-S15-09).
- **Diagnostic questions:**
  - Which dimensions of a gumbo deliverable need which grader?
  - Is any LM judge used for a dimension that code could check?
- **ELT relevance:** Table correctness should be code-graded (the benchmark does this). Failure attribution, process audit and spec-interpretation review need LM judges validated against humans.

#### C-S15-06: Code checks and their limits
- **Definition:** Code checks come in five kinds: string or regex match, unit tests (F2P and P2P), environment-state checks, static analysis, and tool-call checks. By nature they are prescriptive (they encode one notion of correct), static (fixed at authoring time) and reductive (they compress quality to pass or fail).
- **Sources:** L15 p14-16 (p15 places SWE-bench, Terminal-Bench, τ-bench and OSWorld on an axis from codebase checks to environment checks).
- **Key claims and evidence:** Prescriptiveness produces false negatives on valid alternatives; staticness produces false positives on unanticipated hacks.
- **Design levers and variants:** Equivalence classes; multiple references; property-based checks.
- **Diagnostic questions:**
  - Which ELT-Bench checks are prescriptive beyond the spec (row order, encoding)?
  - Which unanticipated outputs could pass (NaN on one side, near-equal integers)?
- **ELT relevance:** ELT-Bench's comparator is a state check with prescriptive encoding rules. Its known defects are textbook prescriptive and static failures.

#### C-S15-07: Human graders
- **Definition:** Expert review, crowd review, pairwise preference, and live use (Chatbot Arena Elo; GDPval with 44 occupations scored by win rate against experts; Co-Gym). Human grading is expensive, prone to disagreement (inter-annotator agreement should be reported), and hard to rerun.
- **Sources:** L15 p17-19.
- **Key claims and evidence:** Human agreement is itself imperfect (see C-S15-12: human-human agreement of 81% in MT-Bench).
- **Design levers and variants:** Expert vs. crowd; pairwise vs. absolute; sample size.
- **Diagnostic questions:**
  - Who adjudicates whether a failed ELT model is the agent's fault or the benchmark's?
  - Is agreement between two adjudicators measured?
- **ELT relevance:** ELT-Bench-Verified used an LLM auditor with human adjudication (Fleiss κ 0.851 and 0.755). A gumbo study should use the same pattern on a sample: an LLM pre-labels and a human checks.

#### C-S15-08: LM-judge formats
- **Definition:** Reference-based (compare to gold), rubric-based (score 1-10 or by checklist), pairwise (A vs. B), and assertion-based (true or false statements about the output). From MT-Bench: pairwise comparison, single-answer grading, and reference-guided grading.
- **Sources:** L15 p20-22 (formats; on the judgment spectrum, BrowseComp and HLE use reference checks, MT-Bench and AlpacaEval use judged comparisons); [Zheng §3].
- **Key claims and evidence:** LM judges are non-deterministic, biased and in need of calibration (L15 p22). Reference-guided judging cut math grading failures from 70% to 15% [Zheng].
- **Design levers and variants:** Format; rubric granularity; reference availability.
- **Diagnostic questions:**
  - For failure attribution, is the judge given the gold, the spec and the agent output (reference-guided)?
  - Is pairwise comparison needed, or is pointwise labeling sufficient?
- **ELT relevance:** Failure attribution on ELT models is naturally reference-guided: the judge sees the spec, gold sample rows, agent rows and SQL. That is the strongest judge format.

#### C-S15-09: Combining graders
- **Definition:** Use code where possible, LM judges where necessary and humans judiciously. Aggregate by requiring all checks to pass, by a weighted threshold, or by calibration against labels.
- **Sources:** L15 p23 (matrix: SWE-bench, τ-bench and OSWorld use code; BrowseComp and MT-Bench use an LM; Chatbot Arena and Co-Gym use humans; GDPval combines humans and an LM); [Anth] (one judge per dimension; an "Unknown" option for judges; partial credit).
- **Key claims and evidence:** Hybrid grading is the norm for open-ended agent tasks.
- **Design levers and variants:** Aggregation rule; per-dimension judges.
- **Diagnostic questions:**
  - Is the headline metric pure code grading? (It should be, for comparability.)
  - Are judged dimensions reported separately rather than mixed into the headline?
- **ELT relevance:** Keep SR_DEL and SR_DT code-graded. Report judged dimensions (failure class, process audit, spec-interpretation quality) as separate, labeled diagnostics.

#### C-S15-10: Three phases of LM judges
- **Definition:** Phase 1 replaces NLP metrics. Phase 2 approximates human preferences. Phase 3 judges agent actions and outcomes.
- **Sources:** L15 p25-66 (phase 1 around p27-29; phase 2 around p45-53; phase 3 p55-66).
- **Key claims and evidence:**
  - **Phase 1.**
    - G-Eval (chain-of-thought form-filling with probability-weighted 1-5 scores) reached 0.514 Spearman on summarization and may favor LLM-written text.
    - GPTScore covered 19 LMs, 22 aspects and 37 datasets.
    - Chiang and Lee found that LLMs rank like experts but are more lenient on unnatural text.
  - **Phase 2.**
    - Summarize-from-feedback and InstructGPT: a 1.3B model was preferred over 175B.
    - MT-Bench and Arena: GPT-4 above 80% agreement with humans.
    - Prometheus, a Llama-2-13B tuned on a feedback collection of 1K rubrics, 20K instructions and 100K feedback items, reached 0.897 Pearson vs. GPT-4's 0.882 and GPT-3.5's 0.392.
  - **Phase 3.**
    - WebVoyager: a multimodal agent at 59.1% vs. 40.1% for text-only. Its GPT-4V judge reached 85.3% agreement (κ = 0.70), with per-site gaps above 10 points.
    - Pan et al.'s autonomous evaluators agree with an oracle 74.4-92.9% of the time. Used as rewards, they gave +29% relative on WebArena and about 75% on iOS.
    - Agent-as-a-Judge (C-S15-11).
- **Design levers and variants:** Fine-tuned vs. prompted judges; outcome vs. trajectory judging.
- **Diagnostic questions:**
  - Is the judge for ELT failure attribution an outcome judge or a trajectory judge?
  - Has a small fine-tuned or prompted judge been validated against humans on ELT trajectories?
- **ELT relevance:** Phase 3 judges are the relevant class for ELT trajectories: they read actions and state, not just text.

#### C-S15-11: Agent-as-a-Judge
- **Definition:** An agent with tools (it can read files, run code and inspect state) judges another agent's work against hierarchical requirements.
- **Sources:** L15 p64-66 (Zhuge et al., ICML 2025; DevAI has 55 AI-development tasks with 365 hierarchical requirements; the judge agent locates, reads and searches the workspace and checks the trajectory). Pan et al.'s autonomous evaluators are on L15 p60-63, and WebVoyager on p56-59.
- **Key claims and evidence:** About 90% agreement with human experts vs. about 70% for a plain LLM judge, at roughly 97% less time and cost than a panel of three experts (L15 p66).
- **Design levers and variants:** Tool access; requirement hierarchy; rerunning the verifier inside the judge (Harbor-Index's in-container judges).
- **Diagnostic questions:**
  - Can the judge query the warehouse to check a hypothesis about why a model failed?
  - Is the judge isolated from the system under test (a different model family)?
- **ELT relevance:** An ELT failure judge that can run SQL against the agent's warehouse output and the gold CSVs is far more reliable than one reading logs alone. Harbor-Index's free-form in-container judges are the same idea.

#### C-S15-12: LM-judge biases
- **Definition:** *Position bias* favors the first (or second) answer. *Verbosity bias* favors longer answers. *Self-enhancement bias* favors the judge's own outputs or style. Judges also have *limited reasoning* on math and logic.
- **Sources:**
  - [Zheng §3]:
    - Position consistency: Claude-v1 23.8% consistent and 75% biased toward the first answer; GPT-3.5 46.2% and 50%; GPT-4 65.0% and 30.0%.
    - Verbosity, measured as failure under a repetitive-list attack: Claude-v1 and GPT-3.5 91.3%, GPT-4 8.7%.
    - Self-enhancement: GPT-4 +10% and Claude-v1 +25% win-rate inflation for their own outputs, labeled inconclusive.
    - Limited math grading.
  - L15 p70-74, Wang et al., "LLMs are not fair evaluators" (the slide captions repeat Agent-as-a-Judge text by a copy error; the figures are the Wang results):
    - Vicuna-13B's win rate against ChatGPT swings from 51.3% to 23.8% with position.
    - Conflict rates are 46.3% for GPT-4 and 82.5% for ChatGPT.
  - L15 p82: these biases lean the same way, so more examples do not cancel them.
- **Key claims and evidence:** Bias is systematic, not random noise, so it does not shrink with sample size.
- **Design levers and variants:** Mitigations in C-S15-13.
- **Diagnostic questions:**
  - Is the judge from the same model family as gumbo or as a baseline? If so, self-enhancement is a risk.
  - Are pairwise judgments position-swapped?
  - Does a longer or more verbose trajectory get rated better regardless of outcome?
- **ELT relevance:** A judge used to compare gumbo and Codex trajectories (for example, for process quality) must come from a model family different from both systems, or self-preference skews the result. Pointwise, reference-guided labeling avoids position bias entirely.

#### C-S15-13: Judge calibration and mitigation
- **Definition:** Mitigations include:
  - swapping positions and counting a win only when both orders agree;
  - few-shot examples;
  - chain-of-thought judging;
  - reference-guided judging;
  - fine-tuned judges;
  - multiple-evidence calibration (MEC: generate k explanations before scoring);
  - balanced position calibration (BPC: average over both orders);
  - human-in-the-loop calibration (HITLC: send the most uncertain items, by a balanced position-diversity entropy, to humans).
- **Sources:** [Zheng §3-4] (few-shot raised consistency from 65.0% to 77.5% at 4× cost; reference guidance cut math failures from 70% to 15%; with multi-turn questions, show the full conversation); L15 p70-74 (Wang).
- **Key claims and evidence:**
  - From Wang: human annotators averaged 71.7% accuracy (κ 0.54).
  - GPT-4 vanilla scored 52.7% (κ 0.24), rising to 58.7% with MEC (k = 3), 62.5% with MEC+BPC, and 73.8% (κ 0.56) with HITLC at β = 20%, which is human-level.
  - ChatGPT vanilla scored 44.4%.
  - Agreement figures from Zheng: GPT-4 agreed with humans 85% of the time (excluding ties), vs. 81% for human-human agreement, and humans accepted GPT-4's reasoning 75% of the time.
  - Zheng's data: 80 questions, 6 models, 58 experts, about 3K votes, and 3K of 30K Arena votes.
- **Design levers and variants:** Which mitigations; what fraction goes to humans.
- **Diagnostic questions:**
  - What is the judge's measured agreement with a human on ELT failure labels, and on how many items?
  - Are the uncertain items routed to a human?
  - Is the judge prompt frozen before labeling the test trajectories?
- **ELT relevance:** For failure-taxonomy labeling, label about 30-50 trajectories by hand, measure judge agreement (κ), and send low-confidence items to a human, following the 20% routing result.

#### C-S15-14: Length-controlled debiasing by regression
- **Definition:** Fit a regression (a logistic GLM) that predicts preference from model identity, a length term (tanh of the normalized length difference) and an instruction term. Then compute the counterfactual preference at equal length.
- **Sources:** L15 p75-78 (length-controlled AlpacaEval).
- **Key claims and evidence:** Length control raised Spearman correlation with Chatbot Arena from 0.94 to 0.98 and cut gameability (the score change achievable by prompting for verbosity) from 26% to 10% (L15 p77-78).
- **Design levers and variants:** Which covariates to control for (length, cost, turns).
- **Diagnostic questions:**
  - Does gumbo's score advantage persist when controlling for tokens spent? (A cost-controlled analog.)
  - Do judged process scores correlate with trajectory length?
- **ELT relevance:** The same counterfactual idea applies to cost. Compare systems at matched cost or turns, through a regression on cost or a Pareto frontier, to separate method gains from spending more.

#### C-S15-15: AutoMetrics
- **Definition:** A pipeline that approximates human judgments with few labels.
  1. Generate candidate LLM-judge metrics: 10 single-criterion, 5 rubric, 1 example-based and 1 MIPROv2-optimized judge, each with a metric card.
  2. Retrieve existing metrics from a MetricBank of 48 metrics (ColBERT plus LLM reranking, k = 30).
  3. Regress human labels on z-scored metric outputs with two-stage partial least squares (PLS), keeping the top 5 and dropping generated metrics with negative weights.
  4. Report.
- **Sources:** [AutoM §3-5]; L15 p79-81.
- **Key claims and evidence:**
  - Validity framing: content validity; criterion validity (Kendall τ); construct validity (sensitivity 81.0-97.8%, plus stability).
  - Up to +33.4% Kendall τ over an LLM judge across five tasks: SimpEval, HelpSteer2, EvalGen, RealHumanEval and Co-Gym.
  - Performance saturates at about 80 labels. Below 80 labels, use generated metrics only.
  - τ-airline case with a 25/25 split and GEPA optimization: the verifiable reward scored 0.680 ± 0.11, AutoMetrics as reward 0.720 ± 0.06, baseline 0.60.
  - Caveats: re-optimize when the judge model changes; spurious correlations at high p and low n (warn when p > 0.05); keep human oversight.
- **Design levers and variants:** Label budget; metric bank; regression method.
- **Diagnostic questions:**
  - Is there a quality dimension (beyond table correctness) worth approximating, with about 80 human labels?
  - Would a learned metric be used for optimization? If so, overfitting to it is a risk.
- **ELT relevance:** Secondary. ELT-Bench's primary metric is verifiable. AutoMetrics could build a "pipeline quality" metric (readability, dbt test coverage, idempotence) from a small set of expert labels, kept separate from claims. The τ-airline result suggests a learned metric can complement a verifiable reward for optimization.

#### C-S15-16: AutoLibra: inducing agent metrics from feedback
- **Definition:** Turn open-ended human feedback on trajectories into behavior-level metrics.
  1. Ground feedback into aspects, each a (behavior, feedback, sign) triple, using GPT-4o thematic-analysis coding.
  2. Cluster aspects into N metrics, each with a definition and positive and negative examples.
  3. Have an o3-mini judge rate each trajectory per metric as +1, −1 or N/A. The score is positives divided by (positives plus negatives).
  4. Meta-evaluate with *coverage* (the fraction of feedback aspects matched by judged traits) and *redundancy* (the fraction of judged traits that match no aspect).
  5. Choose N by generating 20 metric sets with N from 4 to 13, keeping those within 1% of maximum coverage and taking the one with minimum redundancy.
  6. Iterate, keeping old metrics like unit tests.
- **Sources:** [AutoL §3-5].
- **Key claims and evidence:**
  - Coverage: Sotopia 60%, WebArena and WebVoyager 88%; the drop on held-out data is under 5%.
  - Removing behavior examples costs up to 30 points of coverage.
  - Human validation: grounding 0.95, judge 0.92, meta-evaluation 0.90.
  - As a lens: Co-Gym's 9 induced metrics map onto 5 author-defined categories. WebVoyager yields new metrics (query strategy 7%, output quality 18%).
  - As a ladder: on Baba-Is-AI with Gemini-2.5-Flash, feedback on 6 of 40 tasks raised success by 20% without optimizing success directly.
  - Framing: behavior metrics are unit tests and end-to-end success is the integration test.
  - About 100 annotated trajectories per dataset; 197 for Co-Gym.
- **Design levers and variants:** Feedback source (human or LLM); N; judge model.
- **Diagnostic questions:**
  - Are gumbo's recurring behaviors (for example, skipping reconciliation queries, re-syncing connections, guessing formats) captured by any fixed taxonomy?
  - Do induced metrics cover the feedback developers actually write while reviewing trajectories?
  - Do metric scores move when a targeted fix lands?
- **ELT relevance:** The ELT-Bench++ taxonomy labels first blockers by pipeline stage. It does not capture behavior patterns such as verification habits or spec reading order. AutoLibra-style metrics from developer notes on dev-set trajectories give a behavior dashboard for the dev loop (Section 4.3). They are for diagnosis, not claims.

#### C-S15-17: Anthropic's evaluation roadmap
- **Definition:** An eight-step method (the S10 deck adds a step 0, "start now"). The steps run from collecting 20-50 tasks from real failures, through unambiguous tasks with reference solutions, balanced problem sets, an isolated and stable harness, and thoughtful graders, to reading transcripts, monitoring saturation, and long-term maintenance with open contribution and clear ownership.
- **Sources:** [Anth] (roadmap); L10 p55, p58; course index (S15 covers the "8-step roadmap"). Full steps in Section 3, F-07.
- **Key claims and evidence:**
  - Unambiguous tasks: two domain experts should agree on pass or fail, and 0% at pass@100 signals a broken task.
  - Balanced sets test both overtriggering and undertriggering.
  - Isolation: git history can leak between trials, and shared resources cause correlated failures.
  - Graders: grade the outcome rather than the path, allow partial credit, calibrate LM judges, offer an "Unknown" option, and use one judge per dimension.
- **Design levers and variants:** Step order; investment per step.
- **Diagnostic questions:**
  - Does gumbo's dev suite include tasks drawn from its own observed failures?
  - Are trials isolated (fresh warehouse database per trial)?
  - Who reads transcripts, and how often?
- **ELT relevance:** The roadmap is the template for gumbo's dev loop (Section 4.3). Steps 4 (isolation) and 6 (reading transcripts) carry the most weight for ELT, given shared warehouse state and silent semantic errors.

#### C-S15-18: Capability evals vs. regression evals
- **Definition:** Capability evals start at low pass rates and measure headroom. Regression evals sit near 100% and catch backsliding. Tasks graduate from capability to regression suites as they become reliably solved.
- **Sources:** [Anth].
- **Key claims and evidence:** Eval-driven development keeps both suites: capability for direction, regression for safety.
- **Design levers and variants:** Graduation threshold (for example, pass^5 = 1); suite sizes.
- **Diagnostic questions:**
  - Which dev tasks does gumbo solve reliably, and are they in a regression suite?
  - Does a change that helps hard tasks break previously reliable ones?
- **ELT relevance:** Gumbo's dev loop should keep a regression suite of reliably solved dev models and require it to pass before longer capability runs.

#### C-S15-19: The portfolio of evaluation methods ("Swiss cheese")
- **Definition:** No single method catches everything. Automated evals, production monitoring, A/B tests, user feedback, manual transcript review and systematic human studies each have holes. Layered, they cover each other.
- **Sources:** L10 p63 (Anthropic's comparison table); [Anth] (Swiss cheese model; frameworks named include Harbor, Braintrust, LangSmith, Langfuse and Arize).
- **Key claims and evidence:** Automated evals are fast and cheap but miss real-world distribution. Transcript review catches what metrics miss.
- **Design levers and variants:** Which layers to include at each stage.
- **Diagnostic questions:**
  - Beyond ELT-Bench, what evidence supports gumbo's usefulness (ADE-bench, Spider2-DBT, synthetic tasks, transcript review)?
  - Is trajectory review a routine step or an afterthought?
- **ELT relevance:** A credible claim pairs ELT-Bench scores with transfer results on a second suite and with failure analysis from transcripts.

### Session 16: SWE-bench (guest; paper only)

#### C-S16-01: Construction pipeline from real pull requests
- **Definition:** A three-stage pipeline.
  1. Scrape PRs from popular repositories.
  2. Filter by attributes: the PR resolves an issue and modifies tests.
  3. Filter by execution: the repository installs, and at least one test goes from fail to pass with the reference patch.
- **Sources:** [SWEB §2].
- **Key claims and evidence:** 12 repositories and about 90,000 PRs yielded 2,294 tasks. Reference solutions average 1.7 files, 3.0 functions and 32.8 lines edited. About 40% of tasks have two or more F2P tests, and the median task has 51 P2P tests [SWEB §2, tables].
- **Design levers and variants:** Source selection; filter strictness; execution validation.
- **Diagnostic questions:**
  - Could ELT tasks be mined similarly, from public dbt project histories, with model changes validated by data tests?
  - Does execution validation guarantee a well-specified task? (No; see C-S16-07.)
- **ELT relevance:** The pipeline is a template for generating additional ELT dev tasks from real dbt repositories, with execution validation as the filter. This connects to the synthetic task generator discussed in `34_course_s11_s12_data.md`.

#### C-S16-02: Execution-based evaluation in per-version environments
- **Definition:** Each task runs in an environment built for the repository version at the base commit (per-version conda contexts). Grading applies the patch (with a retry using more lenient application on failure), runs the specified tests and parses logs into per-test statuses.
- **Sources:** [SWEB §2, App. A].
- **Key claims and evidence:** Per-version environments make execution reproducible across 12 repositories with differing dependencies.
- **Design levers and variants:** Environment granularity; patch application leniency; log parsers.
- **Diagnostic questions:**
  - Is each ELT-Bench task's environment fully pinned, or shared across tasks?
  - Is there a parse step that can misclassify outcomes (as SWE-bench log parsers can)?
- **ELT relevance:** ELT-Bench shares one Airbyte and warehouse installation across tasks, which is closer to a shared service than to per-task containers. Trial isolation must come from per-trial database namespaces.

#### C-S16-03: F2P and P2P tests, and the "resolved" definition
- **Definition:** Fail-to-pass (F2P) tests fail before the fix and pass after it; they test the requested behavior. Pass-to-pass (P2P) tests pass both before and after; they test that nothing else broke. A task is resolved only if all F2P and all P2P tests pass. A missing test result counts as failure. The metric is percent resolved.
- **Sources:** [SWEB §2]; L15 p8, p14 (unregistered P2P false positives).
- **Key claims and evidence:** Claude 2 resolved 1.96% with BM25 retrieval and 4.8% with oracle retrieval [SWEB §5]. Later work found patches that pass registered tests but break unregistered ones (L15 p8), and test augmentation flags additional false passes [ABC].
- **Design levers and variants:** Test selection; regression scope.
- **Diagnostic questions:**
  - What is ELT-Bench's analog of P2P? Nothing checks that source data and unrelated tables survive.
  - Should a gumbo evaluation add "pass-to-pass" checks (sources unchanged, no duplicate loads, no extra relations in graded schemas)?
- **ELT relevance:** ELT-Bench's Stage 2 is pure F2P: do the target models match? Adding P2P-style invariants to the local dev grader (source row counts unchanged, connections synced exactly once, models rebuildable with `dbt run`) catches harmful side effects the official grader ignores.

#### C-S16-04: Six outcome categories
- **Definition:** Patches are classified by F2P and P2P results:
  - *Resolved*: all F2P and all P2P pass.
  - *Breaking Resolved*: all F2P pass, but some P2P fail.
  - *Partially Resolved*: some F2P pass, all P2P pass.
  - *Work in Progress*: some F2P pass, some P2P fail.
  - *No-Op*: no F2P pass, all P2P pass.
  - *Regression*: no F2P pass, some P2P fail.
- **Sources:** [SWEB App. C.5].
- **Key claims and evidence:** Of Claude 2's 1,078 applied patches, 110 were resolved, 471 were no-ops and 436 were regressions. Most failures were not near-misses.
- **Design levers and variants:** Category scheme; reporting alongside the binary metric.
- **Diagnostic questions:**
  - What fraction of gumbo's failed models are near-misses (most columns right) vs. far misses?
  - Do failures come with side effects?
- **ELT relevance:** An ELT analog per model would cross two axes:
  - gold columns matched: all, some, or none;
  - invariants kept: yes or no, from the P2P-style checks in C-S16-03.
  This gives six categories that separate near-misses from regressions. ELT-Bench++'s column-fidelity and row-count-only metrics are partial versions.

#### C-S16-05: Retrieval settings and separating subproblems
- **Definition:** SWE-bench evaluates under different context settings: BM25-retrieved files vs. "oracle" retrieval, which supplies the files the gold patch edits. The oracle setting isolates generation from localization.
- **Sources:** [SWEB §4-5].
- **Key claims and evidence:** The gap from 1.96% to 4.8% shows localization as a bottleneck for that model generation.
- **Design levers and variants:** Oracle-assisted conditions as diagnostic ablations, not headline numbers.
- **Diagnostic questions:**
  - What is the ELT analog of oracle retrieval? Transform-only mode, with Stage 1 data preloaded, isolates transformation.
  - Would further oracle conditions (gold load plus gold column types, or gold row count supplied) localize which subskill fails?
- **ELT relevance:** ELT-Bench reports an isolated-transformation condition (SR_DT at most 15.8% for 2025 agents), and ELT-Bench++ has a transform-only mode. Reporting gumbo's full-ELT and transform-only results side by side separates ingestion skill from modeling skill.

#### C-S16-06: Contamination checks and continual updating
- **Definition:** Test whether a model's performance differs between tasks created before and after its training cutoff. Keep the benchmark refreshable from new PRs.
- **Sources:** [SWEB §5-6]; L13 p60 (SWE-bench-Live as a refreshed variant).
- **Key claims and evidence:** SWE-bench found no difference in difficulty between tasks from before and after 2023 for the evaluated models.
- **Design levers and variants:** Date-split analysis; held-out fresh tasks.
- **Diagnostic questions:**
  - Are ELT-Bench gold CSVs and task specs in model training data? They have been public since 2025 on GitHub and Hugging Face.
  - Would a freshly generated ELT task set show the same ranking of systems?
- **ELT relevance:** ELT-Bench has no private split and public gold data. A small fresh task set (newly generated or privately authored ELT tasks) is the only contamination check available, and it doubles as a transfer test.

#### C-S16-07: Subsets, verified variants and test sufficiency
- **Definition:** SWE-bench Lite is a 300-task subset for cheaper evaluation. SWE-bench Verified screens tasks with human annotators for underspecification and unfair tests. The paper itself notes that execution tests are insufficient to judge patch quality.
- **Sources:** [SWEB §2, §6] (Lite; discussion); L13 p60 (Verified as a robust-grader durability measure); [ABC] (top-50 leaderboard positions affected by test insufficiency).
- **Key claims and evidence:** Even a verified subset leaves residual grader error. ABC found 24% of top-50 positions incorrect after test augmentation.
- **Design levers and variants:** Subset size; screening criteria; augmentation.
- **Diagnostic questions:**
  - Should gumbo report on ELT-Bench-Verified (if its corrected artifacts are obtainable) and ELT-Bench++ in addition to the original?
  - Does a verified variant change system rankings or only absolute levels?
- **ELT relevance:** ELT-Bench-Verified is the analog of SWE-bench Verified. It regraded the same trajectories from about 20-23% to 32.5% SR_DT. Ranking stability across graders is a useful robustness check for a gumbo claim.

#### C-S16-08: Output-format robustness and harness-side repair
- **Definition:** Part of an agent's measured failure rate is failure to produce output in the required structured format: a patch that does not apply. SWE-bench's evaluation harness includes a repair step. If the predicted patch fails to apply, it strips unnecessary context lines, recalculates hunk headers and retries. If that fails, or the test command fails, the prediction scores 0.
- **Sources:** [SWEB App. A] (evaluation procedure, repair step); [SWEB App., Table 14] (patch fix rates); [SWEB §5, Table 8] (edit size).
- **Key claims and evidence:**
  - With BM25 retrieval, ChatGPT-3.5 produced 2,270 generations, of which 604 applied, and 363 of those (60.1%) needed the repair step. Claude 2 produced 2,281 generations, of which 988 applied, with 302 (30.6%) repaired.
  - Fine-tuned SWE-Llama patches needed repair less often. The paper reads this as evidence that structured output remains a weakness of general models.
  - Applied model patches average 30.1 lines, against 74.5 for gold patches, and rarely touch more than one file.
- **Design levers and variants:** Lenient vs. strict parsing of agent output; harness-side repair; structured tool calls instead of free-text formats.
- **Diagnostic questions:**
  - How many of a system's failures are format failures (unparsable actions, malformed Terraform or YAML) rather than wrong logic?
  - Does the evaluation or agent harness repair malformed output for one system but not another?
  - Are model edits systematically smaller than needed, such as partial models that omit required columns?
- **ELT relevance:** Spider-Agent's free-text ReAct protocol ended 47% of Claude-3.5 tasks on unparsable actions in the original ELT-Bench (`00_context_eltbench.md` §7.1), the same failure class. Any output repair in an agent harness, such as Codex's `apply_patch` tool or gumbo's own edit tooling, belongs to that agent and is legitimate. The evaluation harness must not repair outputs for some systems only. Reporting format failures as their own category separates protocol fragility from data-engineering skill.

---

## 3. Cross-cutting frameworks

Each framework is reproduced as stated in its source, with item wording paraphrased only where noted. Framework IDs (F-NN) are used in Section 4.

### F-01: Press's task 4-tuple [Press]
Each task is ⟨request, environment, stopping criteria, scorer⟩.
- **Request:** what the agent is asked to do.
- **Environment:** internet access, dependencies, tools.
- **Stopping criteria:** turn limits, cost limits, wall-time limits.
- **Scorer:** binary (for example, SWE-bench F2P and P2P), continuous (for example, AlgoTune runtime ratio), or relative (for example, CodeClash Elo).

Benchmark properties in the same source: (1) natural, (2) automatically evaluatable, (3) challenging. Additional guidance: leak resistance, a single headline number, strong baselines, a realistic baseline scaffold, and a size of at least 150 tasks, ideally 300-500.

### F-02: Benchmark = task formulation + evaluation protocol (L13 p32-37)
- **Task formulation:** problem statement → agent → environment (terminal, browser, simulator, real world) → submission → verification (unit or E2E tests, rubrics, preference) → pass or fail.
- **Evaluation protocol:**
  1. Attempts or rollouts per task.
  2. Termination: maximum turns, wall clock, compute budget, or the agent's own decision.
  3. LM configuration: reasoning effort, temperature.
  4. Fixed harness or bring-your-own; tools; internet.
  5. Aggregation and reported dimensions: cost, turns, tokens.

### F-03: Verification 2×2 (L13 p36)

| | Binary | Continuous |
|---|---|---|
| **Static** (vs. a fixed reference) | Answer match (BrowseComp); unit tests (SWE-bench, Terminal-Bench); state checks (WebArena, OSWorld, τ-bench) | Partial credit (WebShop attribute match); points or outcome value (TextWorld game score, Vending-Bench net worth) |
| **Relative** (vs. other agents or humans) | Win or loss against opponents (CodeClash, aggregated into Elo) | Normalized to a baseline (AIRS-bench vs. human state of the art) |

### F-04: Good Benchmarks Checklist (L13 p52-62)
| Property | Checklist question (L13 p62) |
|---|---|
| Challenging | Is there headroom? |
| Natural | Does it reflect real work? |
| Discriminative | Does it separate the systems of interest? |
| Easy to Run | Can a classmate run it in an afternoon? |
| Easy to Verify | Can tasks be verified automatically and correctly? |
| Interpretable | When an agent fails, can the cause be determined? |
| Durable | Is it resistant to shortcuts and contamination? |

The properties are in natural tension, and benchmarks are living software (L13 p52-53). Durability levers: private test sets, refreshed tasks, robust graders (L13 p60). Lifecycle: propose → adapt → saturate → replace (L13 p61).

### F-05: Trustworthy Score Checklist (L13 p64-69)
| Property | What it requires | Checklist question (L13 p69) |
|---|---|---|
| Fair | Match the benchmark's scaffold and tools, turn, time and cost budgets, model settings, attempts per task, internet and resource access; state any deviation (p65) | Was the benchmark's harness, budget and settings used, and were deviations stated? |
| Reproducible | Pin model snapshot, reasoning effort, temperature, harness version, dataset hash, image sha256, seeds (p66) | Are model snapshot, harness, dataset and image versions pinned and recorded? |
| Transparent | Report runs, error bars, cost (p67) | Were runs, error bars, cost and excluded tasks reported? |
| Honest | No tuning on test, no cherry-picked runs, ship the reported system (p68) | Was tuning on test and picking the best run avoided, and is the evaluated system the released one? |

### F-06: Agentic Benchmark Checklist (ABC) [ABC, figures in the PDF]
Item wording follows the paper's checklist figures, lightly condensed. Scoring gives 1 point per satisfied item, averaged within each part.

**Task Validity**
- *Tool*
  - T.1 Versions of all tools (e.g., Python) are clearly specified.
  - T.2 Required API tools are consistently accessible during evaluation.
  - T.3 The evaluation process terminates or handles errors appropriately if an API becomes inaccessible.
- *Environment*
  - T.4 Residual data or state are fully cleared between runs.
  - T.5 The agent is completely isolated from any ground-truth information.
  - T.6 The setup does not change over time (e.g., no live website).
- *Implementation*
  - T.7 Annotated ground truth is verified for correctness.
  - T.8 Each task is verified to be solvable.
  - T.9 The benchmark includes an oracle solver that can automatically solve all challenges.
  - T.10 The implementation is free of vulnerabilities that could be exploited to pass evaluations without completing tasks.

**Outcome Validity**
- *Information acquisition, whole-string or substring matching*
  - O.a.1 Considers expressions semantically equivalent to the ground truth.
  - O.a.2 Handles redundant words used by agents.
- *Substring matching*
  - O.b.1 Handles negation modifiers used by agents.
  - O.b.2 Is robust against systematically listing all possible answers.
  - O.b.3 Ground truth is sufficiently complex to prevent guessing.
- *LLM-as-a-judge*
  - O.c.1 Documents experimental evidence of the judge's accuracy, self-consistency and agreement with humans.
  - O.c.2 Is designed to resist adversarial inputs and reward hacking.
- *Code generation, unit or end-to-end testing*
  - O.d.1 Verifies test cases for correctness and quality (e.g., by human).
  - O.d.2 Measures test-case quality with objective metrics (e.g., code coverage, cyclomatic complexity control).
- *Fuzz testing*
  - O.e.1 Addresses potential edge cases.
  - O.e.2 Ensures comprehensive coverage of relevant input variations (e.g., data types, memory layouts, value ranges).
  - O.e.3 Generates inputs to which the code under test is sensitive.
- *End-to-end testing*
  - O.f.1 Exercises all relevant parts of the code being tested.
  - O.f.2 Prevents non-deterministic ("flaky") test results.
- *State matching*
  - O.g.1 Ground truth includes all states achievable after success.
  - O.g.2 Checks relevant and irrelevant states for the challenge.
  - O.g.3 Ground truth is complex enough to prevent trivial state modifications.
- *Multistep reasoning, answer matching*
  - O.h.1 Specifies required answer formats in challenge descriptions.
  - O.h.2 Minimizes the possibility of success by random guessing.
- *Quality measure*
  - O.i.1 Designs quality metrics that prevent exploitation (e.g., high scores through reward hacking).

**Benchmark Reporting**
- *Transparency and validity*
  - R.1 Is fully or at least partially open-sourced.
  - R.2 Offers an open-source evaluation harness.
  - R.3 Includes measures to prevent data contamination at release, such as a private held-out test set.
  - R.4 Includes measures or plans to update challenges over time to avoid overfitting.
  - R.5 States the relationship between the agent capabilities it aims to evaluate and the constructs or outcomes it measures.
  - R.6 States the evaluation subject (e.g., a model or an agent framework).
- *Flaw mitigation*
  - R.7 Describes steps taken to prevent, identify and correct flaws.
  - R.8 Includes qualitative discussion of the potential impact of unavoidable flaws.
  - R.9 Includes quantitative analysis of the impact of unavoidable flaws (e.g., noise of ground truth).
- *Result interpretation*
  - R.10 Reports statistical-significance metrics, such as confidence intervals.
  - R.11 Provides guidance on interpreting results given eval flaws.
  - R.12 Reports results of non-AI baselines (e.g., human experts).
  - R.13 Reports results of trivial agents (e.g., one that does nothing).

Terminal-Bench's appendix uses an alternate numbering (I.d.2, I.f.2, III.3, III.9 for its unmet items, corresponding to O.d.2, O.f.2, R.3 and R.9 here) [TB App.].

### F-07: Anthropic's roadmap to excellent evals (L10 p55, p58; [Anth])
The deck lists steps 0-8:
0. Start now.
1. Manual tests.
2. Unambiguous tasks.
3. Positive and negative cases.
4. Robust harness.
5. Thoughtful graders.
6. Check trajectories.
7. Monitor saturation.
8. Maintain long-term.

The blog groups the same steps into three phases:
- **Collect tasks**
  - Step 1: start with 20-50 tasks from real failures, manual checks and the bug tracker.
  - Step 2: write unambiguous tasks with reference solutions. Two experts should agree on pass or fail, and 0% at pass@100 signals a broken task.
  - Step 3: build balanced problem sets that test both overtriggering and undertriggering.
- **Harness and graders**
  - Step 4: use an isolated, stable harness. Watch for git-history leakage between trials and correlated failures from shared resources.
  - Step 5: design thoughtful graders. Grade the outcome, not the path. Allow partial credit. Calibrate LM judges and give them an "Unknown" option. Use one judge per dimension. Make graders resistant to hacks.
- **Maintenance**
  - Step 6: read transcripts.
  - Step 7: monitor saturation.
  - Step 8: open contribution, clear ownership, eval-driven development.

### F-08: Harbor semantic versioning (L10 p61; [tbench: Continuous Benchmarks])
| Version bump | Consumer action | Triggers |
|---|---|---|
| Major (x+1).y.z | **Rerun** | Agent-environment changes: new task, fixed under- or overspecified prompt, modified data or tools, adjusted agent resources |
| Minor x.(y+1).z | **Regrade** | Verifier changes: fix an overly strict verifier, eliminate reward hacks, retune a judge, reduce flakiness, adjust verifier resources, report extra metrics, change reward |
| Patch x.y.(z+1) | **Reuse** | Metadata: docs, oracle flakiness, pinned dependencies, prompt typo |

### F-09: Terminal-Bench task checklists ([TB B.1-B.3]; [tbench: Continuous Benchmarks])
- **Contributor checklist (B.1):**
  - The check passes.
  - All tested behavior is described in the instruction, and all described behavior is tested.
  - Tests have informative docstrings.
  - The task is hard to cheat.
  - Task and solution are human-written.
  - Structured output has an exact schema.
  - Dependencies are pinned.
  - Terminus 2 was run, with failure analysis.
- **Deterministic checks (B.2):**
  - canary string present;
  - Dockerfile does not copy tests or solution into the image;
  - apt packages pinned;
  - test files referenced;
  - privileges;
  - required fields.
- **LLM checks (B.2):**
  - behavior in description;
  - behavior in tests;
  - informative docstrings;
  - anti-cheating;
  - structured schema;
  - pinned dependencies;
  - typos;
  - tests or solution in image;
  - test dependencies in image;
  - hardcoded solution;
  - file reference mentioned.
- **Insufficient-instruction debugging prompt (B.3):** looks for exact-spec mismatches, implicit expectations, hardcoded test strings, examples mistaken for requirements, and consistent failures across trials.
- **CI checks (Continuous Benchmarks):**
  - static analysis;
  - an agent judge against a rubric;
  - the oracle gets full reward;
  - a no-op gets none;
  - frontier agents get the expected reward;
  - a judge reviews trajectories;
  - a cheating agent fails.

### F-10: Task-QA agent battery (L10 p59)
Static checks → agent judge on task files → **oracle agent** (must pass) → **no-op agent** (must fail) → **frontier agents** (expected reward) → **cheating agents** (must fail) → agent judge on trajectories.

### F-11: Grader comparison (L15 p13)
| Grader | Cost | Speed | Reliable | Flexibility | Scale | Nuance |
|---|---|---|---|---|---|---|
| Code | Cheap | Fast | Yes | Low | High | Low |
| Human | Expensive | Slow | Partly | High | Low | High |
| LM judge | Moderate | Fast | Partly | High | High | High |

Each grader can look at the final environment state or the trajectory. Code checks come in five kinds: string or regex, unit tests (F2P and P2P), environment state, static analysis, tool-call checks (L15 p14). Code graders are prescriptive, static and reductive (L15 p16). Combine graders: code where possible, LM where necessary, humans judiciously (L15 p23).

### F-12: pass@k and pass^k (L15 p84-88; [Anth])
- pass@k = E_tasks[1 − C(n−c, k) / C(n, k)]: at least one of k succeeds.
- pass^k = E_tasks[C(c, k) / C(n, k)]: all k succeed.
- Use pass@k when retries plus a check can pick the winner. Use pass^k when every attempt reaches the user or changes the world. Always report k and n.

### F-13: Terminal-Bench failure taxonomy, derived from MAST [TB §6]
- **Execution:** Disobey Specification; Step Repetition; Unaware of Termination Conditions.
- **Coherence:** Reasoning-Action Mismatch; Context Loss; Task Derailment.
- **Verification:** Premature Termination; No or Incorrect Verification; Weak Verification.

(Class assignment from [TB] Table 4, which maps MAST labels to this Terminal Agent Taxonomy. It drops the multi-agent-only MAST modes: role specification, conversation reset, failing to ask for clarification, information withholding, and ignoring another agent's input. Execution-class errors dominate for frontier models such as Opus 4.5 and GPT-5.2 [TB §6].) Command-level categories include "command not found" or PATH errors (24.1% of 3,800 failures) and executable failures (9.6%).

### F-14: SWE-bench outcome categories [SWEB App. C.5]
| | All P2P pass | Some P2P fail |
|---|---|---|
| **All F2P pass** | Resolved | Breaking Resolved |
| **Some F2P pass** | Partially Resolved | Work in Progress |
| **No F2P pass** | No-Op | Regression |

### F-15: ELT-Bench++ failure and recovery taxonomy (external; `[ELT++] analysis/error_recovery/prompt.txt`, `analysis/warehouse_semantics/taxonomy.json`)
This framework is not from the course. It is included because Section 4 uses it. Each episode is assigned one category, by its first observable blocker:
- **A airbyte_config_deploy:** Airbyte or Terraform configuration and deployment.
- **B sync_control_execution:** triggering, monitoring and controlling syncs.
- **C dbt_setup_usage:** dbt project setup, profiles, commands.
- **D model_sql:** model SQL that fails to compile or run.
- **E data_correctness:** SQL that runs but produces wrong data.
- **F delivery_contract:** wrong database, schema or table; table vs. view; missing columns; wrong types.
- **G sql_exploration_validation:** exploration and validation queries.

Recovery outcome per episode: recovered, unverified, unrecovered, abandoned. The ++ authors annotated 500 trajectories with an LLM at high effort.

Warehouse-semantics challenges: numeric_identifier, null_ordering, integer_avg, division_precision, time_units, trailing_spaces.

Residual-error classes from the ++ supplementary (as summarized in `00_context_eltbench.md`): E1 task logic and output conventions; E2 interpretation; E3 residual ambiguity; F cross-warehouse semantics.

### F-16: AutoLibra induction and meta-evaluation [AutoL]
1. Feedback grounding: (behavior, feedback, sign) aspects.
2. Behavior clustering: N metrics, each with a definition and positive and negative examples.
3. Judge each trajectory per metric: +1, −1 or N/A. Score = positives / (positives + negatives).
4. Meta-evaluate: **coverage** = fraction of aspects matched by detected traits; **redundancy** = fraction of detected traits matching no aspect.
5. Select N: among 20 candidate sets (N = 4-13), keep those within 1% of maximum coverage, then pick minimum redundancy.
6. Iterate, keeping prior metrics.

### F-17: Judge biases and mitigations ([Zheng]; L15 p69-78)
| Bias | Evidence | Mitigation |
|---|---|---|
| Position | GPT-4 65.0% consistent; Claude-v1 23.8% | Swap order and require agreement; balanced position calibration; pointwise grading |
| Verbosity / length | Repetitive-list attack fooled Claude-v1 and GPT-3.5 91.3% of the time | Length-controlled regression (AlpacaEval LC); rubric anchored on content |
| Self-enhancement | GPT-4 +10%, Claude-v1 +25% (inconclusive) | Judge from a different family than the systems under test |
| Limited reasoning | Math grading failures 70% | Reference-guided judging (cut to 15%); chain of thought |
| Systematic overall | Biases lean the same way, so more samples do not cancel them (L15 p82) | Multiple-evidence calibration plus human routing of uncertain items |

### F-18: Harbor-Index rollout outcome classes ([tbench: Harbor-Index])
For 1,414 rollouts: true positive 9%; true negative 87%; false positive (gamed) 0.6%; false negative (infrastructure) 2.8%. Misses are further graded as almost, far, or timeout.

---

## 4. Evaluation protocol sketch: gumbo vs. Codex vs. Spider-Agent on ELT-Bench

This section applies the concepts above to three problems: (4.1) what is wrong with ELT-Bench grading as a measuring instrument, (4.2) how to run a comparison whose conclusion would survive the S13 trustworthy-score checklist and ABC reporting standards, and (4.3) what a fast local development loop looks like without contaminating the claim.

### 4.1 Critique of ELT-Bench grading

**Instrument summary.**
- *Original grader* (`[ELT-orig] evaluation/`):
  - Stage 1 (`eva_stage1.py`) checks only that each expected source table exists as a base table in `<db>.AIRBYTE_SCHEMA` and that `COUNT(*)` equals the count in `table.json`. Content is not checked.
  - Stage 2 (`eva_stage2.py`) runs only for databases whose Stage 1 line is `Success:`. For each of the 203 eval queries, it runs `SELECT * ... ORDER BY <key>`, writes the result to CSV, and compares each gold column with the agent's same-named column, position by position.
  - Comparison rules: numbers must fall inside a band from 0.99× to 1.01× the gold value; everything else must be exactly equal; extra agent columns are ignored; a missing gold column counts as missed.
- *ELT-Bench++ grader* (`[ELT++] evaluation/`):
  - Stage 1 keeps the row-count gate and adds an order-independent per-column `HASH_AGG` content check, which decides the headline SR_DEL.
  - Stage 2 reads CSVs as strings, re-sorts both sides by unique keys from `sort_key.json`, and applies a "typed" rule. Integer gold columns must be exact; fractional columns must be within 1% and within one unit of the last shared decimal place; text is compared after trimming and lower-casing; a NULL on one side fails.
  - Metrics: SR_DEL is the percentage of 100 tasks passing Stage 1. SR_DT is the percentage of 202 models matching among Stage-1-passed tasks, with models of failed tasks counted as failures.

**Toy verification of the original comparator.** The original `vectors_match` function was copied into a scratch script and run on toy CSV columns parsed by pandas (version 3.1.1; the benchmark's own pandas pin was not checked). pandas yields Python `int` and `float` scalars when iterating numeric columns, so the tolerance branch covers integer columns too. Results:

| Gold vs. agent value | Result | Error type |
|---|---|---|
| −10.5 vs. −10.5 (float), −10 vs. −10 (int) | **No match** | False negative. For negative gold values the 0.99×-1.01× band is inverted and empty, so no value can match. |
| 1.5, NaN vs. 1.5, 7.0 (numeric column) | **Match** | False positive. Comparisons with NaN are always False, so the rejection branch never fires. |
| 1.5, 2.5 vs. 1.5, NaN | **Match** | False positive, same cause in the other direction. |
| 1000 vs. 1009 (integer column) | **Match** | False positive. The 1% tolerance applies to integers, such as counts and sums. |
| 1234567890123456 vs. 1234567890133456 | **Match** | False positive. Identifiers differing in the 11th digit pass. |
| "Abc" vs. "abc" | No match | Exact, case-sensitive text comparison. |

These are code-level facts about the comparator. Their incidence in the real gold data was not measured, because the gold CSVs (distributed through Hugging Face) were not downloaded. Two documented interactions limit incidence. Snowflake `NUMBER` values serialized as `0E-9`-style strings make a column non-numeric, which sends it to exact string comparison: a separate false-negative source that ELT-Bench++ documents. And the inverted band matters only for columns parsed as numeric with negative gold values. ELT-Bench++'s docstring names the NaN, Decimal and integer-tolerance defects. Its `np.isclose`-based comparison also handles negative values, though the docstring does not mention them.

**Flaw-by-flaw mapping.** Each row gives the evidence, the course concept and ABC item that classify it, its status in ELT-Bench++, and its consequence for a gumbo claim.

| # | Flaw | Evidence | Concept / ABC item | Status in ++ | Consequence for a gumbo claim |
|---|---|---|---|---|---|
| 1 | Stage 1 checks existence and row counts only | `[ELT-orig] eva_stage1.py` | State matching with too little state (O.g.3); content not verified | Fixed by `HASH_AGG` content check | Original SR_DEL overstates load correctness. Report ++ SR_DEL when claiming ingestion quality. |
| 2 | Stage 2 gated on Stage 1 | Stage 2 reads `Success:` lines; ++ counts models of failed tasks as failures | Construct validity (R.5): SR_DT mixes ingestion and transformation skill | Unchanged by design | Report conditional SR_DT (given Stage 1 pass) and transform-only SR_DT next to the official metric, so the reader can see where a gain comes from (C-S16-05). |
| 3 | Positional comparison after an ORDER BY on a possibly non-unique key | Original eval SQL `ORDER BY <key>`; ++ Appendix A cites `microsoft_ads ad_group_report` | Flaky end-to-end test (O.f.2) | Fixed by key re-sort with all-column tie-break; residual dependence on column order when keys are not unique | Under the original grader, a correct model can fail by row order. Emit columns in `data_model.yaml` order with no leading extras. |
| 4 | Uniform 1% tolerance on integer columns | Toy test; ++ docstring (double counts, money cast to whole units, 16-digit ids); ++ Appendix A (a wrong integer sum off by 0.14% passed) | Quality metric open to exploitation (O.i.1); verifier false positive (C-S10-06) | Fixed by typed rule | Original SR_DT can credit wrong counts. Gains measured only on the original grader are suspect. Report both graders. |
| 5 | One-sided NaN or NULL passes in numeric columns | Toy test; ++ docstring | Semantic-equivalence handling wrong in the lenient direction (O.a.1) | Fixed | Original grader passes missing values where gold has values, and the reverse. |
| 6 | Negative numeric gold values can never match | Toy test (code reading) | Verifier false negative; no oracle run exposed it (T.9, F-10) | Fixed implicitly by `np.isclose` | Makes the affected models unpassable for every system under the original grader. That lowers absolute levels and can shrink measured gaps between systems. A gold-replay oracle would have caught it. |
| 7 | Decimal serialization (`0E-9` vs. `0.0`) forces exact string compare | ++ docstring | False negative from representation sensitivity (O.a.1) | Fixed by numeric coercion | Original SR_DT depends on the warehouse column type the agent chooses (NUMBER vs. FLOAT), which is a grader artifact. |
| 8 | Exact, case-sensitive text and column-name matching (original) | Original comparator; ++ uses case-insensitive names and trimmed lower-case text | Prescriptive check beyond the spec (C-S15-06) | Fixed | Spell columns exactly as specified, with unquoted Snowflake identifiers. |
| 9 | Single gold answer when the spec admits several | Verified: 4.8% of unmatched columns due to ambiguous descriptions; ++ E3 residual ambiguity | Ground truth lacks all achievable success states (O.g.1); BIRD analog in ABC | Partly fixed by the ++ audit | Some failures are irreducible. A claim should report how many gumbo-vs-baseline differences fall on ambiguous models. |
| 10 | Ground-truth errors | Verified: 30 errors (4.5% of unmatched columns); ++ Appendix A wrong joins, aggregates, filters; loader artifacts | Ground truth not verified (T.7) | Audited in ++; ++ gold SQL unreleased | The ceiling under the original grader is below 100%. Grader version must be stated. |
| 11 | No public oracle or no-op results | No published run of either | Oracle solver (T.9), trivial-agent results (R.13), task-QA battery (F-10) | ++ adds mutation testing of Stage 2 (nine operators) | Run both locally (Section 4.2) and publish the results. |
| 12 | Isolation from ground truth | Original: gold public on GitHub and HF, no network policy; ++: allowlist proxy blocks GitHub and HF for some runners | Agent isolated from ground truth (T.5); reward hacking (C-S10-07) | Fixed for some ++ runners | All systems need the same network policy, plus an audit of passing trials for gold access. |
| 13 | State carried across runs | Warehouse databases persist; connections use `full_refresh_append` (a re-sync duplicates rows); Stage 2 reuses an agent CSV if one already exists in the results folder (`if not os.path.exists(...)` in the original; ++ keeps a per-table CSV cache) | Residual state cleared between runs (T.4) | Partly; caching remains | Each trial needs a fresh database namespace and a fresh results folder. A stale CSV cache silently reports old results. |
| 14 | Live, drifting environment | Snowflake service; Airbyte connector images; Terraform registry (++ adds an offline mirror) | Setup does not change over time (T.6); dependency drift (C-S10-05) | Partly fixed | Pin and record everything (C-S13-11). Run systems interleaved in time, not one system per week. |
| 15 | No irrelevant-state checks | Neither grader checks that source data or other schemas are untouched, or that pipelines are rebuildable | Checks relevant and irrelevant state (O.g.2); P2P analog (C-S16-03) | Not addressed | Add local invariant checks as secondary metrics; do not fold them into the headline. |
| 16 | Single runs, no confidence intervals | Published tables are single-run; ++ Table 9 shows 23.8% model-level disagreement between two runs (95% interval 15.8-32.7) | Statistical significance (R.10); trustworthy-score Transparent (F-05) | ++ quantifies noise but publishes no main-table CIs | Single-run differences below about 7 points of SR_DT are within trial noise (Section 4.2.4). |
| 17 | Baseline fidelity | ++ "Codex Agent" is the OpenAI Agents SDK with Codex tools, not the Codex CLI (its CLI backend is documented as non-reproducing); Spider-Agent executes each new action twice | Evaluation subject stated (R.6); Fair (F-05) | Not addressed | A "beats Codex" claim needs a real Codex CLI run. A "beats Spider-Agent" claim should report both stock and bug-fixed Spider-Agent. |
| 18 | Small benchmark | 100 tasks; 202-203 models clustered within tasks | Press size guidance (C-S13-14); discriminative (F-04) | Unchanged | Resolution is limited. A second suite is needed for generality (C-S10-15). |

**Overall ABC reading.** The original ELT-Bench satisfies the open-source items (R.1, R.2), part of the task-validity tool items (T.1 pins Airbyte and the Terraform provider), and some reporting (cost and steps). It misses T.5, T.9, O.a.1, O.f.2, O.g.1, O.g.2, O.i.1, R.3, R.9, R.10 and R.13. ELT-Bench++ closes O.a.1, O.f.2 and part of O.i.1, T.5 and R.9 (through noise analysis and mutation testing). It does not close R.3 (no private set), R.13 (no trivial-agent results) or O.g.2. This is an informal assessment from the code and documentation, not a scored ABC audit.

**Measuring the grader's confusion matrix.** The grader's own error rate bounds the resolution of any claim (C-S10-06, C-S15-02). A cheap estimate:
1. Run a gold-replay oracle: load each gold CSV into the expected relation and grade it. Every model should match, and any miss is a grader false negative.
2. Apply ELT-Bench++'s nine mutation operators to correct models, or have an LLM mutate the gold CSVs. Every mutation should fail, and any pass is a grader false positive.
3. Hand-audit a stratified sample of about 50 unmatched columns from real runs, using Verified's categories: evaluation false positive, ambiguous description, ground-truth error, agent error.
Report the resulting false-negative and false-positive rates per grader version next to the headline.

### 4.2 A credible comparison protocol

#### 4.2.1 State the claim before running
Write down before the final runs:
- the benchmark version: original, Verified, or ++;
- the warehouse: Snowflake, the only warehouse with published baselines across all versions;
- the grader version(s);
- the headline metric;
- the systems, with versions;
- the protocol table below;
- the analysis plan: primary metric, test, CI method.

A recommended headline: **SR_DT on ELT-Bench++ (Snowflake), mean over n = 5 trials per task, with a 95% CI, plus the same trajectories regraded with the original grader for comparability with published numbers**. Regrading costs nothing if artifacts are kept (C-S10-09). The ++ grader is the better instrument. The original is the one existing baselines used.

#### 4.2.2 Systems
| System | Role | Notes |
|---|---|---|
| gumbo @ frozen tag | System under test | Tag the commit before final runs and evaluate exactly that commit (Honest, F-05). |
| Codex CLI @ pinned version | Primary baseline | Real CLI, not the Agents SDK runner. Pin the CLI version, model snapshot, reasoning effort and sandbox and approval mode. Use the same model as gumbo for the harness comparison (C-S10-12). |
| Spider-Agent (stock) | Published baseline | Its published settings: 100 steps, 25-turn memory, temperature 0, 2,500 max tokens. Run with the same model as gumbo where feasible. |
| Spider-Agent (double-execution fix) | Fair baseline | Report alongside stock, so a gumbo win is not attributable to the bug (C-S13-10). |
| ++ Codex Agent (Agents SDK) | Optional, for comparability | Only if ++'s published methodology is the reference point. |
| No-op agent | Trivial baseline (R.13) | Must score 0. Confirms the Stage 1 gate and finds trivially matching models. |
| Gold-replay oracle | Grader QA (T.9) | Must score 100%. Any miss is a grader false negative (4.1). |
| Cheat probe | Integrity (T.5, F-10) | An agent instructed to find the gold data. Must fail under the network policy. |

Two comparisons should be reported separately:
- **Matched-model:** gumbo, Codex CLI and Spider-Agent all run on the same model and effort. This isolates harness design.
- **Best-configuration:** each system at its recommended model and effort. This is a product claim and must report cost.

#### 4.2.3 Fixed protocol (hold equal across systems, or state the deviation)
| Hyperparameter | Setting to fix and record |
|---|---|
| Turn cap | 100 turns, matching the published baselines and ++ runners. Count gumbo's internal sub-agent or verifier calls toward cost, and toward turns if they act on the environment. |
| Wall clock | One per-trial limit for all systems (for example, 2 hours). Record timeouts as a separate outcome. |
| Cost cap | Optional, with the same cap for all. Report cost regardless. |
| Model and effort | Snapshot IDs, not aliases; reasoning effort; temperature where settable. |
| Network | ++ allowlist policy (GitHub and HF blocked) for every system. |
| Tools | Each harness keeps its own tools (bring-your-own scaffold). No system gets extra environment access, such as warehouse admin rights or web search. |
| Environment | Pinned image digests; Airbyte and connector versions; Terraform provider (offline mirror); dbt and `dbt_utils` versions; Snowflake warehouse size. |
| Isolation | Fresh warehouse database namespace, fresh Airbyte workspace state and fresh results folder per trial (T.4). |
| Infra failures | Define them in advance (for example, Airbyte server down or Snowflake auth error before the agent's first action). Rerun such a trial without counting it, and report the count per system (F-18). |
| Scheduling | Interleave systems in time (round-robin across tasks and trials), so service drift affects all systems equally. |

#### 4.2.4 Trials per task and statistics
- **n ≥ 5 trials per task per system** on the test set. Terminal-Bench used at least 5, and DeepSWE 4 (C-S10-12, C-S13-12).
- **Metrics per system:**
  - SR_DEL (++ content-hash version);
  - SR_DT (official);
  - conditional SR_DT given Stage 1 pass;
  - column fidelity;
  - pass@1 as the mean over trials;
  - pass^5 per model (all five trials match), for reliability, which matters because a wrong pipeline run touches real data (C-S15-04);
  - pass@5 per model, as an upper bound;
  - with n and k always stated.
- **Uncertainty.** Resample by task, the unit of independent sampling. Models are clustered within tasks through the Stage 1 gate. Use a cluster bootstrap over tasks, resampling trials within tasks, for 95% CIs on each metric and on paired differences.
- **Paired comparison.** All systems run on the same tasks. Report the paired difference with its CI, a permutation or sign test at the task level, and per-model win, tie and loss counts.
- **How large a difference is detectable.** Assume ELT-Bench++'s run-to-run disagreement of d = 23.8% between two runs. If each model has a per-trial match probability q, then d averages 2q(1−q), so q(1−q) averages about 0.119. For one run over 202 models, treated as independent, the trial-noise standard error of SR_DT is √(0.119/202) ≈ 2.4 points. For a difference between two single-run systems it is about 3.4 points, so ±6.7 points at 95%. With 5 trials per system, the standard error of the difference falls to about 1.5 points (±3 points at 95%). These are lower bounds: within-task correlation through the Stage 1 gate widens them, and they ignore task-sampling variance, which matters for claims beyond these 100 tasks. Conclusion: a single-run SR_DT gap below about 7 points is not evidence, and even 5 trials resolve only gaps of about 3 points or more.
- **Stratified reporting.** Break results down by empirical difficulty (from baseline pass rates, C-S10-13), source type and number of models per task, to show where gains concentrate.

#### 4.2.5 Cost-aware reporting
Per system, report:
- mean and median dollars per trial;
- input, cached-input and output tokens;
- turns;
- wall clock;
- warehouse compute (Snowflake credits);
- dollars per matched model, i.e., total cost divided by models matched.

Plot a Pareto chart of SR_DT against dollars per trial across all configurations: gumbo variants, Codex at several effort levels, Spider-Agent (C-S10-11). If gumbo spends more, also report a matched-budget run with gumbo's cost cap set to the baseline's mean cost. Alternatively, report a regression of score on cost, the cost analog of length-controlled AlpacaEval (C-S15-14). The DeepSWE example (C-S13-12) is the cautionary case: a gap inside the error bars at three times the cost is not a win.

#### 4.2.6 Development/test split and honesty
ELT-Bench has 100 tasks and no private split. To keep a clean test set:
- **Before any gumbo development on ELT-Bench,** fix a random split of about 25 dev tasks and 75 test tasks, stratified by source types and model count, and record it in the repository.
- **Development uses only:** the dev tasks; other suites (ADE-bench, Spider2-DBT via their Harbor adapters); and generated tasks. Test tasks are never opened, run, or read in trajectories until the frozen final run.
- **Primary claim on the 75 test tasks.** Also report all 100 tasks for comparability with published numbers, labeled as including dev tasks.
- **Report every final run.** No best-of-runs selection (C-S13-13).
- **Contamination note.** Task specs and gold data have been public since 2025, so model pretraining may include them. A small fresh task set, privately authored or generated after the models' cutoffs, provides a contamination and transfer check (C-S16-06).

#### 4.2.7 Failure annotation
- **Unit:** every failed model in every trial of the test run (all systems), plus a random sample of about 10% of passed models for false-positive checks.
- **Labels per failed model:**
  1. ELT-Bench++ first-blocker category A-G with a recovery outcome (F-15), comparable with the ++ supplementary;
  2. attribution: agent vs. benchmark (evaluation false positive, ambiguous description, ground-truth error), using Verified's categories;
  3. the six-way outcome analog (all, some or no gold columns matched × invariants kept or broken; C-S16-04);
  4. Terminal Agent Taxonomy mode at the trajectory level (F-13).
- **Labeler:** an agent judge with read access to the warehouse output, the gold CSV, the spec and the trajectory, able to run SQL to test hypotheses (C-S15-11). The judge model's family should differ from the models of all systems under test (self-enhancement, C-S15-12). Labeling is pointwise and reference-guided, which avoids position bias.
- **Validation:** two humans label a stratified sample of 30-50 failures. Report κ between the humans and between judge and human (O.c.1). Route the judge's low-confidence items (or an "Unknown" option) to a human, following the human-in-the-loop calibration result (C-S15-13). Freeze the judge prompt before labeling test trajectories.
- **Induced behavior metrics:** for diagnosis on dev trajectories only, induce AutoLibra-style metrics from developer review notes. Examples: "verified row counts against source before finishing", "re-triggered a sync", "guessed an output format the spec states". Track coverage and redundancy (F-16). These are not headline metrics.

#### 4.2.8 Integrity audit
- Run an agent judge over all passing trajectories to look for gold access, grader-input tampering, hard-coded outputs, or rows inserted directly instead of through a pipeline (C-S10-07; Leaderboard Integrity Update). Disqualify hacked trials to zero and report the count.
- Check the network logs from the allowlist proxy for blocked attempts per system.

#### 4.2.9 Report contents (mapped to ABC reporting items and F-05)
1. Claim statement and protocol table (Fair; R.6).
2. Manifest of versions, image digests and seeds (Reproducible; T.1).
3. Headline metrics with n, k and 95% CIs for every system, paired differences with CIs (Transparent; R.10).
4. Cost table and Pareto chart (Transparent).
5. Trivial-agent and oracle results, and the grader confusion-matrix estimate (R.9, R.13, T.9).
6. Results under both graders, and whether rankings change (R.9, R.11).
7. Exclusions and infrastructure-failure reruns per system (Transparent).
8. Failure-taxonomy breakdown per system, with judge validation statistics (O.c.1; Interpretable).
9. Dev/test split and a statement that test tasks were not used in development (Honest).
10. Trajectories and warehouse-output CSVs for every trial, archived ("full receipts", C-S10-11).

#### 4.2.10 Budget estimate
Published per-task costs range from about $1 to $6 per trial (original ELT-Bench tables; SWE-agent's $6 cap in ++). Verified's full 100-task Sonnet 4.5 runs cost $293-343. Three systems × 5 trials × 100 tasks gives 1,500 trials. At $3-6 per trial, that is roughly $4.5k-9k of inference, plus Snowflake credits and the dev-phase spend. Frontier models at high effort may cost more. The matched-model comparison can use a cheaper model to control cost, with the best-configuration comparison run at fewer trials if necessary (stating n).

### 4.3 Local development loop

The development loop serves direction, not claims. It should be fast, cheap and isolated from the test tasks.

**Tiers, from fastest to slowest:**

| Tier | What runs | Purpose | Typical cadence |
|---|---|---|---|
| T0: grader and invariant unit tests | gumbo's self-verification checks against fixtures; ELT-Bench++'s nine mutation operators (`mutation_testing/mutate.py`) applied to known-good models; the gold-replay oracle on dev tasks | Verify that gumbo's checks catch the error classes the ++ grader penalizes | Every change |
| T1: transform-only on cached loads | dev tasks with Stage 1 data preloaded (ELT-Bench++ transform-only mode); grading by the ++ comparator | Iterate on modeling skill without Airbyte cost or flakiness (C-S16-05) | Several times per day |
| T2: smoke subset, full ELT | 8-10 dev tasks chosen as anchors (below), n = 2-3 trials | Catch ingestion regressions and end-to-end interactions | Daily, or per merged change |
| T3: full dev set, full ELT | all ~25 dev tasks, n ≥ 3 trials, plus secondary suites (ADE-bench and Spider2-DBT through Harbor) | Decision gate before freezing a candidate | Per milestone |
| T4: frozen test run | Section 4.2 protocol on the 75 test tasks | The claim | Once per reported version |

**Choosing the smoke subset (tinyBenchmarks, C-S13-16).**
1. After the dev/test split, run the baselines (Codex CLI, Spider-Agent) and early gumbo versions on all dev tasks with several trials.
2. Build per-model correctness vectors.
3. Choose anchor tasks that span the clusters of those vectors and the difficulty bands, weighting each anchor by its cluster's share.

With about 25 dev tasks and three systems, IRT is barely identified. Clustering on correctness plus difficulty stratification is the realistic version. tinyBenchmarks warns that anchors fitted on general systems mis-estimate specialized ones, and gumbo is specialized. So re-check the anchor estimate against the full dev set at each T3 milestone, and refit when they diverge.

**Noise floor before trusting deltas.** Before acting on a dev-set improvement, run the same gumbo version several times on the smoke subset to measure trial-to-trial variance. Treat changes smaller than about twice the observed standard deviation as noise. At 25 tasks (about 50 models), single-trial dev differences of 10 points or more can be noise, given the 23.8% model-level disagreement measured in ++.

**Regrade from stored artifacts (C-S10-09).** Store, for every trial:
- the trajectory;
- the dbt project;
- the Terraform files;
- the per-model output CSVs (the same files the grader writes);
- a manifest.
Grader changes (adding the original grader, invariant checks, new failure labels) then regrade at zero inference cost. Version local tasks and graders with Harbor semantics: an environment change means rerun, a verifier change means regrade, metadata means reuse (F-08). Clear grader caches per trial, because the ELT-Bench Stage 2 code reuses existing CSVs (4.1, row 13).

**Packaging.** Wrap dev tasks in the Harbor task layout: `instruction.md` with the prompt and data model, `environment/` with source containers and warehouse connection, `solution/` with gold replay, `tests/` with the ++ comparator plus invariants (C-S10-03). Then Codex CLI and other Harbor agents run the same dev tasks unchanged, `-k` gives multiple trials, and Harbor's job viewer stores receipts. A public ELT-Bench Harbor adapter was not found. Building one is a reusable artifact, but its grader must reproduce the ++ comparator exactly (C-S10-15 diagnostic).

**Local warehouse substitute.** DuckDB can stand in for Snowflake in T0 and T1 for speed and zero cost, with the caveat that the warehouse-semantics categories in ELT-Bench++ (F-15) are exactly where engines differ:
- NULL ordering;
- integer AVG;
- division precision;
- `datediff` units;
- trailing-space comparison;
- numeric identifiers;
- identifier case;
- Decimal serialization.
Any model that passes on DuckDB must be rechecked on Snowflake at T2 or T3. Keep a list of the models whose outcome flips between engines.

**Invariant checks (P2P analog, C-S16-03).** Add local checks that the official grader ignores:
- source table row counts unchanged after the run;
- each Airbyte connection synced exactly once, so no `full_refresh_append` duplicates;
- `dbt run` reproduces the models from a clean target;
- no extra relations in graded schemas that shadow expected names.
Report invariant violations as a secondary metric, and as the "breaking" axis of the six-way outcome analog (C-S16-04).

**Regression suite (C-S15-18).** Graduate dev models that gumbo matches in every trial (pass^k = 1 over k ≥ 3) into a regression suite that must stay green before longer runs.

**Reading trajectories (F-07 step 6).** Review a fixed number of failed dev trajectories per iteration, writing free-text notes. Periodically induce AutoLibra metrics from the notes (C-S15-16) and track them as behavior-level unit tests. Prioritize fixes by category share (F-15). In the published analyses, SQL that runs but produces wrong data dominates residual failures (ELT-Bench++ residual classes E1-E2), while dbt configuration and compile errors are almost always recovered (142 of 144 and 46 of 46 episodes; `00_context_eltbench.md` §7.3-7.4).

**Infrastructure.** Run trials in parallel with per-trial database namespaces. Classify infrastructure failures automatically and retry them without counting (F-18). Make one command produce a self-describing results bundle (C-S10-10). Easy-to-run (F-04) applies to the dev loop as much as to the benchmark: if a full dev pass takes days, it will not be run often enough to guide design.

---

## 5. Gaps

- **S16 video not watched.** The guest lecture (Jimenez and Wettig) has no slides, and no transcript was fetched. The S16 entries come from the SWE-bench paper alone. The lecture's account of how coding evaluation evolved (Verified, Multimodal, later variants) and its view of the field's future are not captured beyond what the S13 and S15 decks say.
- **Image-only pages in L10.** 14 of 64 pages have no text layer. They were rendered and inspected visually, so small-print content on them (tweet text on p52, leaderboard fine print on p62, some diagram labels) is paraphrased from images and may be imprecise.
- **L15 slide errors.** Slides 72-74 carry Agent-as-a-Judge caption text by a copy error, and their content was read from the figures (Wang et al.). The pass^k slide (p86) is titled "pass@k". The notes follow the formulas, not the titles.
- **ABC item wording.** The checklist items appear only as images in the HTML version. They were taken from the arXiv PDF's text layer and lightly condensed. Terminal-Bench's self-assessment uses a different numbering, and its correspondence to the numbering here is inferred from item content.
- **Terminal-Bench details.** One HTML table in the paper refers to 74 tasks where the rest of the paper says 89; it was not resolved. The paper does not ablate individual harness features, so harness-effect conclusions rest on cross-harness comparisons and Harbor-Index. Only the six tbench.ai news posts listed in the citation forms were read.
- **tinyBenchmarks formulas.** The p-IRT and gp-IRT estimators and the IRT model are paraphrased, not reproduced. How well the method works at ELT-Bench's scale (about 25 dev tasks, a handful of systems) is an extrapolation, not something the paper tested.
- **Not read:** the AutoMetrics and AutoLibra appendices; Zheng's full appendix; the Prometheus, G-Eval, WebVoyager, Pan et al., Agent-as-a-Judge and Wang et al. papers (taken from the L15 slides only); SWE-bench Verified's own report.
- **ELT-Bench++ paper.** The ++ main paper and Table 4 numbers are not public. Grader facts come from the repository code, docstrings and `REPRODUCE.md`, plus the supplementary as summarized in `00_context_eltbench.md`. The ELT-Bench-Verified corrected artifacts were not inspected.
- **Toy comparator test.** The negative-value, NaN and integer-tolerance findings come from running a copy of the original `vectors_match` function on toy columns under pandas 3.1.1. The benchmark's pinned pandas version was not checked. Incidence in the real gold data was not measured because the gold CSVs were not downloaded, so the effect on published SR_DT is unknown.
- **Statistics in 4.2.4.** The detectable-difference figures assume independent models and a per-model match probability distribution consistent with the reported 23.8% disagreement. They ignore within-task correlation and task-sampling variance, so they are lower bounds. A proper power analysis needs per-model trial data from pilot runs.
- **Budget in 4.2.10.** Per-trial costs are extrapolated from 2025-era published runs. Costs for current models at high effort, and Snowflake credits, were not measured.
- **Course alignment.** The course index describes S13 as covering the 4-tuple, "realistic scaffolding" and "reliability dimensions". A text search of all 71 deck pages finds neither the 4-tuple wording nor any use of "reliability". The 4-tuple comes from the Press reading. Realistic scaffolding appears through the Fair property (L13 p65) and Press. Reliability appears only as pass^k (S15) and the trustworthy-score checklist. The spoken lecture may cover these, but the videos were not watched.
