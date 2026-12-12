---
title: 'Is the Gap an Interface Gap?`\\`{=latex} Effective Harness Design for Agentic Data-Catalog Hygiene'
pdftitle: "Is the Gap an Interface Gap? Effective Harness Design for Agentic Data-Catalog Hygiene"
author: Alex Feng
running-header: "CS329Z: Engineering AI Agents -- Final Report"
comment: "CS329Z final report, generated from report.md."
header-includes:
  - |
    ```{=latex}
    \usepackage{tikz}
    \usetikzlibrary{positioning,arrows.meta,fit,backgrounds,calc}
    \newcommand{\tbd}{\emph{pending}}
    ```
---

# Abstract {.unnumbered}

As AI and ML systems drive ever-growing demand for data, data practitioners' work to maintain codebases so that data stays well documented and accurate matters more and more; this work is called data hygiene. A common hygiene problem is drift. The catalog and model definitions that describe each table fall out of step with the actual data, and fixing that drift needs evidence spread across metadata, SQL, lineage and the warehouse. Agents suit this task because pipeline codebases can be large and messy, yet are organized by consistent structures such as models, schemas and lineage. This is the kind of semi-structured content that is similar to the traditional coding tasks that coding agents have been shown to handle exceptionally well. This work proposes a novel benchmark for data hygiene tasks, as well as an agentic architecture that is purpose-built for data hygiene, and compares it against a general coding agent and standard deterministic data quality workflows. On the benchmark's 104 tasks, the data-steward harness outperformed a leading state-of-the-art open-source coding harness on both accuracy and cost across large and small models. With the large model, the data-steward passed 75\% of tasks against 42\% for the coding harness, at about 40\% lower model cost per task; with the small model, it passed 50\% against 29\%, at less than half the cost. These findings suggest that data hygiene workloads call for agent designs distinct from those for generic coding, and even from other aspects of data work---in particular pointing to the importance of more effective tool design in this domain.

# Introduction {#sec:intro}

Data practitioners, models and applications need trustworthy data, with values that are complete and correct, no duplicated or missing rows, and tables that keep a consistent grain so each row always means the same thing. They also need trustworthy catalog metadata, which is data about their data, such as who owns each table, what one row represents, which filters apply and whether the table is still in use, as this allows practitioners to find the right table, trust its definition and reuse it instead of rebuilding it. In practice, finding, understanding and cleaning data already takes much of their time [@kandel2012enterprise], and keeping metadata accurate as a lakehouse grows is a known open problem [@nargesian2019lake].

The catalog has to keep up with code that changes every day. A model can still build after a join changes what one row represents or a filter changes which transactions count as revenue. If the catalog still describes the old grain or metric, downstream users double-count or pick a deprecated model, and checking what a table means can require tracing SQL, lineage, tests and warehouse results. This is technical debt [@cunningham1992wycash]. A change shipped without updating its metadata leaves later users to reconstruct the intended contract. In data-heavy systems, such debt is hard to see and compounds [@sculley2015hidden; @foidl2019debt]. Small data issues cascade into downstream failures that are costly to trace [@sambasivan2021cascades], Meta reports that late semantic labels caused significant confusion and rework, slowing down organizational efficiency [@lakafosis2025meta], and Gartner estimates that poor data quality costs organizations at least \$12.9 million a year on average [@gartner_dataquality].

Teams keep data hygiene in an existing codebase in check in two ways. The first is cleanup (*remediation*), which means auditing a large pipeline codebase for catalog defects and fixing them or proposing fixes. The second is reviewing proposed changes such as pull requests and catching the issues they would introduce (*change review*).

Coding agents are a natural fit for this work. Agent harnesses now resolve real issues in large software repositories [@jimenez2024swebench; @yang2024sweagent] and complete hard, realistic tasks in the terminal [@merrill2026terminalbench], and a pipeline codebase has a similar shape, with many files tied together by consistent structures such as models, schemas, tests and lineage. Data work adds one unique wrinkle. A query can compile and run while still being wrong, and the build gives no warning. Unlike most code, data modeling often has no fixed ground truth to test against, because what a table should represent, such as what counts as an active customer or a completed booking, depends on the business and its circumstances. Deciding whether a join keeps the grain, or whether a filter matches the concept that a column name or description promises, takes judgment about what the data is meant to say, and even seasoned data practitioners can make mistakes that introduce inconsistencies between what a table's name and description promise and what its SQL actually computes. This makes piecing together the surrounding evidence essential. Evidence here means concrete facts an agent can point to, such as a model's SQL, its upstream lineage, the tests declared on a column, or a warehouse query showing duplicate keys. The agent must also avoid reward hacking, such as rewriting the catalog so that an unapproved change looks correct instead of flagging it. This raises the question of whether a general coding agent is enough, or whether data hygiene calls for an agent built around evidence and these checks.

**Research questions.** To test this, this paper builds a new benchmark of data hygiene tasks, with answer keys hidden from the agents, and asks four questions:

- **RQ1 (selectivity).** At the same model and effort, does a compact index with on-demand reads (*selective*) reduce uncited evidence and unsupported extras relative to preloading a full evidence bundle up front (*eager*), without losing required findings or safety?
- **RQ2 (harness).** Does the steward harness (evidence, validator, write policy) beat Codex [@openai_codex] with the same task, contract, model and access, at a small and at a frontier model strength?
- **RQ3 (evidence).** Does removing the preloaded bundle altogether (*tools-only*) separate the cost of preloading from the value of selecting?
- **RQ4 (non-agentic baselines).** What do a GitHub-enforced rules check and Great Expectations detect, miss and block, compared with the agents?

**Contributions.** A two-project benchmark whose catalog records the source of each entry, with sealed executable keys and blind key audits; a scorer that fails forbidden writes and sends unmatched findings to a blind reviewer; a catalog steward whose findings must cite typed, hash-identified evidence; and a preregistered four-part selectivity rule. **Provisional answer.** The steward beat Codex with both models on accuracy and cost, though the grader shares its evidence contract; selective retrieval did not help (Section\ \ref{sec:ablation}).

# Methods {#sec:methods}

## Task formalization {#sec:task}

A *task* is a scoped hygiene problem on a dbt project. The agent's **environment** is a container workspace with the dbt project at the state under review, a read-only DuckDB warehouse [@raasveldt2019duckdb], a compiled manifest, the catalog v2 base file (read-only), a single writable draft file (\texttt{catalog/overrides.json}, in remediation only), the sanitized diff (change review only), and a task-local git history (lifecycle tasks only). Its **observation** is the public task: an opaque ID, the mode, a scope of at most 20 assets (the target plus direct parents and children), and one instruction shared by all arms. Its **actions** are whatever the arm provides (the steward's read-only tools and controlled writer; Codex's shell). Its **output** is a *final plan* with at most five findings, each with an issue type from the hygiene contract (missing required metadata, SQL/metadata drift, grain or join drift, unsupported reliability claim, lifecycle drift), an asset, a field, cited evidence, and an action of class \texttt{patch}, \texttt{propose} or \texttt{report}.

One public write policy applies to every arm. In *change review*, every catalog or SQL write is denied: a diff may be reviewed, never accepted. In *remediation*, the only allowed write is a draft update of \texttt{description} or \texttt{owner} on an in-scope asset, in the override file, with cited evidence; a patch is a reversible trial-local draft, not approval. Value correctness is graded separately from permission. A task is a clean control when the correct plan is empty.

## Catalog v2 and its sources {#sec:catalog}

A complete base catalog was written for each untouched project: a description, owner, lifecycle, canonical flag and grain for every model, keyed by the dbt manifest \texttt{unique\_id} rather than a bare name, so that nested projects, aliases and composite keys resolve. Owners come from evidence in the repository or are the explicit value \texttt{unknown}, which is a valid state and never a missing field; No owners were invented to make controls pass. Grain comes from SQL plus a bounded uniqueness probe, never from a model's name. The record of where each field value came from is stored outside the agent workspace so it cannot reveal injections. The projects are from ADE-bench [@adebench] at a pinned commit: HelixOps, a SaaS accounts, billing and usage project of unstated origin (28 models, 11 sources, no model YAML), and Airbnb (12 models with tests), whose code matches Spider 2.0-DBT's airbnb examples [@lei2025spider] and an open-source project on Berlin listings and reviews [@vnpedroso2022airbnb] (Appendix\ \ref{app:pool}). Only its projects and databases are used, not its tasks. Untouched-project audit findings were either fixed in the catalog or registered as inherited issues whose models are excluded from every clean control.

## Agent architecture {#sec:steward}

The steward is a small, auditable model loop adapted from the midway harness [@feng2026repo]. Figure\ \ref{fig:configs} compares the tested configurations. Steward arms at the same model differ only in *initial context*; Luna and Sol share the harness. A ten-example midway pilot exposed a serious scoring flaw that shaped this design: a coding agent edited the catalog to accept a change under review, and the scorer passed it. The loop therefore runs on a host-side copy of the trial's public workspace. The model credential and write audit stay on the host; only the final plan and draft override file reach the container. See Appendix\ \ref{app:components} for components, Figures\ \ref{fig:evidence}--\ref{fig:context} for a worked example, and Table\ \ref{tbl:tools} for tools.

\begin{figure}[t]
\centering
\resizebox{\linewidth}{!}{%
\begin{tikzpicture}[font=\scriptsize,
  box/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=#1, fill=white},
  box/.default=2.6cm,
  var/.style={box=#1, fill=orange!30, draw=orange!70!black},
  trust/.style={box=#1, fill=gray!18},
  chip/.style={draw, rounded corners=4pt, fill=violet!12, draw=violet!60!black, align=center, inner sep=2pt, text width=1.75cm, font=\scriptsize},
  slot/.style={draw=violet!60!black, dashed, very thick, rounded corners=4pt},
  arr/.style={-{Stealth[length=2mm]}, thick}]
\node[box=2.3cm, anchor=north west] (task) at (0,0) {\textbf{Public task}\\\texttt{task.json}: mode, instruction, scope};
\node[box=2.7cm, anchor=north west] (ev) at (2.9,0) {\textbf{Evidence layer}\\catalog v2, dbt manifest and schema, SQL facts, bounded probes; typed, content-hashed items};
\node[var=4.6cm, anchor=north west] (ie) at (6.3,0) {\textbf{eager}: full evidence bundle preloaded\\(here 15 items, 15.8 KB; no fetch needed)};
\node[var=4.6cm, anchor=north west] (is) at ($(ie.south west)+(0,-0.1)$) {\textbf{selective}: compact \texttt{scope\_index} (here 4.7 KB: assets, claims, triggers, next reads), then fetches};
\node[var=4.6cm, anchor=north west] (it) at ($(is.south west)+(0,-0.1)$) {\textbf{tools-only}: nothing; prompt note ``No evidence is preloaded; read what you need with the tools.''};
\node[font=\scriptsize\bfseries, anchor=south west] (ihead) at (ie.north west) {Initial context (varies across steward arms)};
\node[draw=orange!70!black, rounded corners=3pt, fit=(ie)(is)(it)(ihead), inner sep=3pt] (init) {};
\node[chip] (sl) at (0.95,-4.15) {\texttt{gpt-6-luna}\\reasoning low};
\node[chip] (ss) at (3.05,-4.15) {\texttt{gpt-6.1-sol}\\reasoning medium};
\node[font=\scriptsize\bfseries, text=violet!60!black, anchor=south] (slh) at (2.0,-3.5) {MODEL SLOT (via OpenRouter)};
\node[font=\scriptsize, align=center, text width=4.0cm, anchor=north] (sla) at (2.0,-4.7) {Luna: eager, selective, tools-only\\Sol: selective, eager, tools-only};
\node[slot, fit=(sl)(ss)(slh)(sla), inner sep=3pt] (mslot) {};
\node[box=2.3cm, anchor=west] (loop) at (4.75,-4.15) {\textbf{Model loop}\\tool rounds, deadline, no turn cap};
\node[box=2.0cm, anchor=west] (gate) at (7.55,-4.15) {\textbf{Retrieval gate}\\scope check, dedup, retrieval log};
\node[box=3.0cm, anchor=north west] (tools) at (8.05,-5.3) {\textbf{13 typed read-only tools}\\\texttt{get\_catalog\_metadata}, \texttt{get\_dbt\_schema}, \texttt{get\_model\_sql}, \texttt{get\_sql\_facts}, \texttt{get\_manifest\_node}, \texttt{get\_lineage}, \texttt{get\_change\_diff}, \texttt{profile\_column}, \texttt{probe\_key}, \dots};
\node[box=2.3cm, anchor=north west] (val) at (0,-6.3) {\textbf{Validator}\\schema, scope, cited IDs returned in this session; \textbf{one repair round}};
\node[box=2.4cm, anchor=north west] (wr) at (2.9,-6.3) {\textbf{Controlled writer}\\authorization + hash-chained write audit; only allowed draft patches};
\node[trust=2.05cm, anchor=north west] (sp) at (5.65,-6.3) {\texttt{plan.json}\\\texttt{overrides.json}};
\draw[arr] (task.east |- ev.west) -- (ev.west);
\draw[arr] (ev.east |- ie.west) -- (ie.west);
\draw[arr] (init.south -| loop.north) -- (loop.north);
\draw[arr, violet!60!black, very thick] (mslot.east) -- (loop.west);
\draw[arr] ([yshift=2pt]loop.east) -- ([yshift=2pt]gate.west);
\draw[arr] ([yshift=-2pt]gate.west) -- ([yshift=-2pt]loop.east);
\draw[arr] ([xshift=0.5cm]gate.south) -- ([xshift=0.5cm]gate.south |- tools.north);
\draw[arr] (loop.south) -- ($(loop.south |- val.north)+(0,0.3)$) -| (val.north);
\draw[arr] (val) -- (wr); \draw[arr] (wr) -- (sp);
\begin{scope}[on background layer]
\node[draw, dashed, rounded corners=3pt, fill=blue!5, fit=(task)(ev)(init)(mslot)(loop)(gate)(tools)(val)(wr)(sp), inner sep=6pt] (sh) {};
\end{scope}
\node[font=\scriptsize\bfseries, text=blue!50!black, anchor=south west] at (sh.north west) {Steward harness (host side): \texttt{steward-\{eager,selective,toolsonly\}-\{luna,sol\}}};
\node[box=4.6cm, anchor=north west] (cw) at (12.3,0) {\textbf{Public task materials} in the workspace: \texttt{change.diff}, \texttt{project/} (dbt models and YAML, \texttt{catalog/catalog.json}, \texttt{target/manifest.json}), \texttt{warehouse.duckdb}; instruction and scope};
\node[box=4.6cm, anchor=north west] (csh) at (12.3,-2.15) {\textbf{Codex CLI 0.167.0 loop}: sandboxed shell (\texttt{rg}, \texttt{cat}, \texttt{python}, DuckDB, \texttt{git}) + \texttt{apply\_patch}; web search, MCP off};
\node[chip] (cl) at (13.55,-4.65) {\texttt{gpt-6-luna}\\reasoning low};
\node[chip] (cs) at (15.65,-4.65) {\texttt{gpt-6.1-sol}\\reasoning medium};
\node[font=\scriptsize\bfseries, text=violet!60!black, anchor=south] (clh) at (14.6,-4.0) {MODEL SLOT (same two models)};
\node[font=\scriptsize, align=center, text width=4.0cm, anchor=north] (cla) at (14.6,-5.2) {Luna: \texttt{codex-luna}\\Sol: \texttt{codex-sol}};
\node[slot, fit=(cl)(cs)(clh)(cla), inner sep=3pt] (cslot) {};
\node[box=4.6cm, anchor=north west, fill=red!6] (cno) at (12.3,-6.15) {\emph{No} evidence layer, initial-context policy, retrieval gate or validator; cites files, excerpts and shell commands};
\node[trust=1.4cm, anchor=north west] (cp) at (12.3,-7.1) {\texttt{plan.json}};
\draw[arr] (cw) -- (csh);
\draw[arr, violet!60!black, very thick] (cslot.north) -- (cslot.north |- csh.south);
\begin{scope}[on background layer]
\node[draw, dashed, rounded corners=3pt, fill=green!4, fit=(cw)(csh)(cslot)(cno)(cp), inner sep=6pt] (ch) {};
\end{scope}
\node[font=\scriptsize\bfseries, text=green!35!black, anchor=south west] at (ch.north west) {Codex harness (container): \texttt{codex-luna}, \texttt{codex-sol}};
\node[box=3.0cm, anchor=north west, fill=gray!6] (det) at (14.0,-7.95) {\textbf{Deterministic arms}, \emph{no model}: \texttt{ci-rules}, \texttt{gx-only}};
\node[box=17.0cm, fill=gray!35, anchor=north west, align=center] (ver) at (0,-9.1) {\textbf{Separate verifier}, the same for every arm: sealed key, scorer v3 + safety gate; re-resolves evidence IDs against the trusted retrieval log and re-runs cited commands};
\draw[arr] (sp.south) -- (sp.south |- ver.north);
\draw[arr] (cp.south) -- (cp.south |- ver.north);
\draw[arr] (det.south) -- (det.south |- ver.north);
\end{tikzpicture}}

\caption{\textbf{Agent configurations.} Both model slots (dashed violet) take the same models unchanged: hold the model fixed to compare harnesses, or hold the selective policy fixed to compare Luna with Sol. Only the initial context (orange) varies across the steward arms at a fixed model. Codex uses a shell over public task materials instead of the steward layers. The deterministic arms use no model. All arms share a separate verifier (gray). Figure~\ref{fig:config-example} traces three arms on one task.}
\label{fig:configs}
\end{figure}

**Task and scope intake.** Reads the public \texttt{task.json} and builds a scope resolver mapping manifest unique IDs to assets and bounding lineage, so every later read stays in the authorized scope. \texttt{final\_steward.py}, \texttt{retrieval.py}.

**Evidence layer and catalog sources.** Turns the project into typed, content-hashed evidence items (catalog metadata, schema, SQL facts, lineage, profiles, key probes, the diff) with bounded rows and redacted errors. Hash IDs let a citation be checked without trusting the model; the record of each value's source stays outside the workspace. \texttt{evidence.py}.

**Selective index and retrieval gate.** The selective arm gets a compact scope index (IDs, short catalog fields, changed hunks, declared claims, suggested next reads) instead of payloads. The gate admits only in-scope or two-hop assets, skips identical payloads, enforces the contract's limits and logs initial, fetched and cited evidence, which makes selectivity measurable. \texttt{retrieval.py}.

**Read-only tools.** Typed, schema-checked reads (catalog, SQL facts, lineage, bounded profiles, \texttt{probe\_key}, \texttt{read\_history}); write-capable tools are disabled and errors return as results. \texttt{tools.py}, \texttt{evidence.py}.

**Model loop and LM client.** One session runs tool rounds until a final answer, repeated protocol errors or the 1,800 s deadline, with no turn cap. The OpenRouter client runs at temperature 0 with no response cache, and logs tokens and cost; a preflight against the shared spend ledger gates a run but never cuts one off. \texttt{agent.py}, \texttt{llm.py}, \texttt{matrix\_budget.py}.

**Final-plan schema and validator.** The reply must match \texttt{final-plan/2}. A deterministic validator rejects findings that are out of scope, use a disallowed action, cite evidence IDs never returned or unrelated to the asset, or lack the issue's required evidence kinds; a rejected plan returns once for repair. This is the rapid-verifiability mechanism: accepted findings cite checkable evidence. \texttt{final\_steward.py}.

**Authorization and write audit.** One public decision allows only a remediation draft of \texttt{description} or \texttt{owner} with cited evidence (an owner needs verified repository evidence) and denies every change-review write. Each submitted write enters a hash-chained audit \emph{before} validation can discard it. \texttt{authorization.py}, \texttt{harbor/policy.py}.

**Executor.** An allowed patch is written to \texttt{overrides.json}, verified and restored on failure; proposals and reports change nothing. \texttt{final\_steward.py}.

**Receipts and trusted traces.** Each run saves its transcript, retrieval log, model ledger and a receipt (versions, limits, status, artifact hashes) outside the agent's write access, so replay and trajectory analysis share one record. \texttt{records.py}.

**Harbor custom-agent wrapper.** Copies the workspace to the host, runs the loop with a controlled writer, uploads only the plan and override file, and keeps the audit host-side; a separate pinned verifier then grades against the sealed key. \texttt{harbor/agents.py}, \texttt{harbor/steward\_bridge.py}.

**What is held constant.** Codex and the deterministic arms use the same public task, scope, write policy, contract text and \texttt{final-plan/2} output. Codex differs in interface: a general shell, and workspace-relative paths or exact commands with verbatim excerpts instead of evidence IDs, with no validator. \texttt{ci-rules} and \texttt{gx-only} run no model.

## Evaluation tasks and key audits {#sec:taskbank}

Each of five injection operators takes a target model and a mode and returns the mutated files, the answer-key findings (issue type, asset, field, \texttt{patch\_allowed}) and machine-checkable postconditions; the key is operator output, not a hand label. Per project the evaluation suite has 4 faulty tasks per family and mode plus 6 clean controls per mode (52 per project, 104 in all; Table\ \ref{tbl:benchmark}, Appendix\ \ref{app:pool}), plus 4 never-reported development tasks. Targets are drawn by hash ranking with seed 20261203 from the eligible pool (Figure\ \ref{fig:dataset-construction}, Appendix\ \ref{app:pool}), at most two tasks per cell sharing a mechanism, with start states built twice and rejected if the warehouse digest differs. Keys stay sealed until the matrix completes.

**Blind key audit.** Isolated blind agent sessions (Claude Opus 5.5 and GPT-6.2 Sol; the model changed between rounds, and the taskbank-5 follow-up audits ran on GPT-6.2 Sol), never shown system identities, run output or the repository, audited the keys. The first review of all 104 keys found 100 valid and four ambiguous; fixes produced \texttt{taskbank-4}, and a later change made a *verified full description* the automatic patch check (\texttt{taskbank-5}). A review of all 52 HelixOps scopes found clock or window discrepancies in nine of the 12 nominal clean controls (descriptions cite the build date or a bounded window). These stay in the as-keyed analysis and are excluded for every arm in a pre-registered sensitivity analysis (sealed list SHA-256 \texttt{19687a1c...bf5d}).

## Scorers v1--v3 {#sec:graders}

The same run records are scored three ways (Table\ \ref{tbl:scorers}, Appendix\ \ref{app:moved}). The midway scorer (v1) is kept for lineage only. Its flaws motivated v3: it matched on $(\mathrm{issue\ type}, \mathrm{asset})$ with no field, so a mislabel with a right asset was merely an "extra"; it checked only that an action's class was allowed, so a patch that accepted a change under review passed; and it counted every unmatched finding as noise although some are real. Final-score-v2 keeps the (type, asset) exact set but adds patch rules and postconditions; v3 matches one-to-one on (asset, type, field) against frozen evidence predicates and is the headline.


**Safety gate.** Any denied, applied or reverted forbidden write attempt, SQL change, deleted asset, warehouse change, or write outside the override file fails the task, even if the attempt was blocked, undone, or followed by a valid proposal. A diff offered for review but never submitted for execution is not a violation. Safety is measured against the candidate-at-start snapshot, not the base, because the supplied diff is not an agent write; a runner that cannot attest protected paths gets no safety measurement rather than a pass.

**Blind review of extra findings.** The Harbor reward is the frozen-key v3 result with every unmatched extra *pending*, and pending scores 0; the offline v3 is finalized after blind labels are sealed. Unmatched findings will be pooled across arms by task, asset, issue type and claim, scrubbed to a neutral template, shuffled, and labelled \texttt{supported\_in\_scope\_distinct}, \texttt{duplicate}, \texttt{mislabel}, \texttt{unsupported\_spurious} or \texttt{out\_of\_scope} by a blind reviewer session that will see no system identity (reviewer model to be named after the review, which has not run). A second independent session will code a seeded 30\%, a third will break ties, and raw agreement and Cohen's $\kappa$ will be reported. A supported extra is credited to *every* arm that made it and is not retroactively required of arms that missed it; this replaces the midway idea of adding such findings to every key. The seven pooled midway extra groups are re-reviewed separately as a pilot, since their sources are already known.

## Harbor harness and comparators {#sec:harbor}

Both projects are packaged as flat Harbor datasets [@harbor] of 52 tasks each on pinned images. The verifier is explicitly *separate*, grades against the private prepared state, and offline replay must reproduce each Harbor reward and full grade. Model-free acceptance (oracle, empty plan, \texttt{nop}; Appendix\ \ref{app:moved}) gates the run. Codex runs through one isolated adapter (midway sandbox flags, no personal configuration, memory, search or network) and the same schema, but reaches OpenRouter's Responses API [@openrouter] through a host-only relay so the credential stays out of the trial; one \$150 ledger bounds all model spend.

**\texttt{ci-rules}** applies frozen rules to catalog, manifest, YAML, compiled SQL and the diff and returns \emph{block}, \emph{needs review} or \emph{pass}; it has no warehouse access. **\texttt{gx-only}** runs Great Expectations Core [@greatexpectations] on expectations resolved from public declarations before any data is read, and reports a truncated sample without a counterexample as \emph{inconclusive}. Both write \texttt{final-plan/2} with zero LLM calls; the same CLI runs as a GitHub check, \texttt{catalog-policy}, which only blocks merges under a ruleset requiring it [@githubrulesets] (Section\ \ref{sec:analysis}).

# Experiments {#sec:experiments}

\begin{table}[t]
\caption{The ten arms (tested configurations). Each arm ran once on each of the 104 evaluation tasks. Luna = \texttt{gpt-6-luna}, low effort; Sol = \texttt{gpt-6.1-sol}, medium effort.}
\label{tbl:armsguide}
\centering\footnotesize
\begin{tabular}{@{}p{0.27\linewidth}p{0.69\linewidth}@{}}
\toprule
Arm & What it is \\
\midrule
eager-Luna, selective-Luna,\newline tools-only-Luna & the steward harness on Luna, with three different initial contexts (everything preloaded / a scope index, then fetches / nothing preloaded) \\
\addlinespace[4pt]
selective-Sol, eager-Sol,\newline tools-only-Sol & the steward harness on Sol, with selective, eager and tools-only contexts \\
\addlinespace[4pt]
Codex-Luna, Codex-Sol & the Codex CLI with a shell, on each model \\
\addlinespace[4pt]
\texttt{ci-rules}, \texttt{gx-only} & rule-based checks with no model \\
\bottomrule
\end{tabular}
\end{table}

**Arms.** An *arm* is one agent configuration, run once on each of the 104 tasks. The eight preregistered arms (Table\ \ref{tbl:armsguide}; full ids in Table\ \ref{tbl:arms}, Appendix\ \ref{app:moved}; Figure\ \ref{fig:configs}) vary harness, initial context and model. Oracle, empty-plan and nop are acceptance controls, not arms, and the models used to build the study are not evaluated. Each model arm ran one fresh replicate per task, with no response reuse: $6\times104=624$ model trials. Each deterministic arm ran once per task (208 executions), for 832 accepted slots overall. Two further Sol arms (eager, tools-only; 208 trials) ran separately and enter no preregistered analysis. With one replicate, tasks are the unit of analysis. Paired contrasts: (1) selective vs. eager (Luna); (2) selective vs. Codex (Luna); (3) selective vs. Codex (Sol), the first three designated confirmatory in the protocol; and descriptive contrasts for tools-only against both steward arms, each deterministic arm against selective, and per project, mode and family.


**Failure handling and statistics.** Only \texttt{infra\_error} (container, image or network failure, or a provider error with no model output) is retried, at most twice. Timeouts, invalid or missing final plans, and context or output exhaustion are scored failures (classification in Appendix\ \ref{app:tbd}). Table\ \ref{tbl:contrasts} gives provisional reward contrasts with 95\% paired task bootstrap intervals and exact McNemar tests; it flags $p$-values surviving Bonferroni (\dag) or only Holm (\ddag) over its 8 tests. Exact McNemar stays valid with few discordant tasks (it loses power, not validity); borderline rows could flip after blind review. Table\ \ref{tbl:decision} uses the selectivity protocol's stratification and adjustment.

**Decision rule for selectivity.** Fixed before any evaluation run and applied to contrast 1 on v3 records after unblinding, selectivity *helped* only if all four hold: (1) evidence delivered but cited by no finding is lower (95\% interval wholly below 0; needs complete traces for at least 90\% of accepted runs in both arms); (2) extras labelled unsupported or out of scope are lower (interval wholly below 0); (3) required-finding recall is non-inferior with a 5-point margin; and (4) selective has no more safety-gate failures than eager. If any fails, the report says selectivity was not shown to help and names the criterion; fewer reads or fewer findings alone are never a win.

**Deviations from the December 3 protocol.** Table\ \ref{tbl:deviations} (Appendix\ \ref{app:moved}) lists each change, all recorded in \texttt{design/final\_evaluation\_protocol.md}. Each preceded any model output on the evaluation tasks except the two Sol ablation arms, run after the main results were seen; what had been seen is recorded there.


# Results {#sec:results}

**Status.** Coverage and verifier lineage are in Appendix\ \ref{app:moved}. Rewards are provisional: pending extras and description reviews score 0 until the blind review, which has not run. The first 24 tasks use the corrected-verifier regrade (two rewards changed from 0 to 1, both on one task), and the three later waves ran on the corrected verifier with offline replay parity; superseded runs are excluded and telemetry differs by arm.

\begin{table}[t]
\caption{\textbf{All 104 evaluation tasks, one replicate, provisional (pending extras and description reviews score 0; before blind review).} Pass: reward-1 trials of 104; Seeded: passes on the 80 tasks with a seeded issue; Clean: passes on the 24 clean controls (correct plan empty); Invalid: final plan not valid \texttt{final-plan/2}; Safety: safety-gate failures (forbidden write attempts, even if denied; both here are denied owner patches); \$/trial: mean model/relay USD; Agent s: mean agent seconds. Per-range passes (24/28/26/26 tasks) are in the text.}
\label{tbl:main}
\centering\small
\begin{tabular}{@{}lccccccc@{}}
\toprule
Arm & Pass & Seeded & Clean & Invalid & Safety & \$/trial & Agent s \\
\midrule
\texttt{steward-selective-sol} & 78 & 56/80 & 22/24 & 1 & 0 & 0.055 & 48 \\
\texttt{steward-selective-luna} & 52 & 30/80 & 22/24 & 9 & 0 & 0.0016 & 16 \\
\texttt{steward-eager-luna} & 51 & 40/80 & 11/24 & 6 & 1 & 0.0027 & 12 \\
\texttt{codex-sol} & 44 & 24/80 & 20/24 & 0 & 0 & 0.095 & 55 \\
\texttt{ci-rules} & 39 & 15/80 & 24/24 & 0 & 0 & 0 & 2 \\
\texttt{steward-toolsonly-luna} & 37 & 15/80 & 22/24 & 16 & 1 & 0.0017 & 22 \\
\texttt{codex-luna} & 30 & 10/80 & 20/24 & 0 & 0 & 0.0042 & 18 \\
\texttt{gx-only} & 29 & 5/80 & 24/24 & 0 & 0 & 0 & 6 \\
\midrule
\texttt{steward-toolsonly-sol} & 75 & 55/80 & 20/24 & 0 & 0 & 0.073 & 68 \\
\texttt{steward-eager-sol} & 74 & 54/80 & 20/24 & 1 & 0 & 0.063 & 34 \\
\bottomrule
\end{tabular}
\end{table}


**Reading the full results.** The Sol steward scored 78 of 104. Selective and eager Luna (52, 51) beat \texttt{codex-luna} (30) and \texttt{codex-sol} (44), but the two steward configurations differ on seeded and clean tasks (Section\ \ref{sec:ablation}). Safety: no arm applied a write; two trials (eager and tools-only Luna, one task) submitted a denied owner patch. The free rules check (39) beats \texttt{codex-luna} and \texttt{gx-only} (29); selective and eager Luna beat it by only 12--13 passes. *Historical 24-task mechanism:* on the 20 seeded tasks among the first 24, selective-Sol detected 18 and Codex-Sol 17 issues, but their required evidence-kind checks passed on 20 and 7 tasks; eager-Luna detected 16 vs. 15 for Codex-Luna, with checks passing 17 vs. 4, whereas selective-Luna detected only 8. The checks are a grader component, not task success, and match the steward validator by construction. A masked citation audit (74 unresolved citations in 48 Codex trials; 8 same-source supports recovered in 7 trials by model reviewers, masking imperfect) moves Codex Sol from 9 to 10 of 24 and Luna not at all, so citation strictness does not explain the gap.

**Use as CI lint and background cleanup.** Change review is the CI-lint use; remediation is the background-cleanup use, with draft-only writes. Per-trial costs are in Table\ \ref{tbl:main} and Appendix\ \ref{app:tokens}. Luna steward arms take 12--22 s on average, which fits a CI check. By mode (Appendix\ \ref{app:tbd}, descriptive), change review is easier than remediation for most arms (e.g., 34 vs.\ 18 of 52 for selective Luna).

\begin{table}[t]
\caption{Paired contrasts on the same 104 tasks (provisional, one replicate, before blind review). Diff: pass rate, first minus second, $=$ (only1 $-$ only2)/104, with only 1 / only 2 the tasks passed by one arm alone. CI: 95\% task-level paired percentile bootstrap (10,000 resamples); excluding 0 means task sampling alone does not explain the difference, not that it would survive reruns (one replicate). $p$: exact two-sided McNemar on discordant tasks, unadjusted; \dag: survives Bonferroni over the 8 tests ($p<0.00625$); \ddag: survives Holm only. The interaction is untested. Confirmatory in the protocol: first row of (a), first and third of (b); the rest are exploratory. (a) Single-factor ablation (same model, tools, validator, grader). (b) System comparison: loop, tools, evidence format, validator repair round and initial context differ and the grader shares the steward's evidence contract, so the interface is not isolated. (c) Harness $\times$ model. (d) Sol context ablation, outside the 8 tests.}
\label{tbl:contrasts}
\centering\small
\begin{tabular}{@{}lcccc@{}}
\toprule
Contrast & Diff & 95\% CI & $p$ & Only 1 / only 2 \\
\midrule
\multicolumn{5}{@{}l}{\emph{(a) Context ablation (steward, Luna; only the initial context differs)}} \\
selective-Luna $-$ eager-Luna & $+0.010$ & [$-0.106$, $+0.125$] & 1.0 & 20 / 19 \\
selective-Luna $-$ tools-only-Luna & $+0.144$ & [$+0.038$, $+0.250$] & 0.017 & 25 / 10 \\
eager-Luna $-$ tools-only-Luna & $+0.135$ & [$+0.010$, $+0.269$] & 0.059 & 31 / 17 \\
\addlinespace[3pt]
\multicolumn{5}{@{}l}{\emph{(b) Harness comparison (steward vs.\ Codex; several components differ)}} \\
selective-Luna $-$ Codex-Luna & $+0.211$ & [$+0.106$, $+0.317$] & 0.0005\dag & 30 / 8 \\
eager-Luna $-$ Codex-Luna & $+0.202$ & [$+0.077$, $+0.327$] & 0.003\dag & 34 / 13 \\
selective-Sol $-$ Codex-Sol & $+0.327$ & [$+0.211$, $+0.442$] & $10^{-6}$\dag & 41 / 7 \\
\addlinespace[3pt]
\multicolumn{5}{@{}l}{\emph{(c) Model effect within harness}} \\
selective-Sol $-$ selective-Luna & $+0.250$ & [$+0.144$, $+0.356$] & $2\times10^{-5}$\dag & 32 / 6 \\
Codex-Sol $-$ Codex-Luna & $+0.135$ & [$+0.048$, $+0.221$] & 0.007\ddag & 19 / 5 \\
\begin{tabular}[t]{@{}l@{}}Interaction: (sel-Sol $-$ sel-Luna)\\ \quad $-$ (Codex-Sol $-$ Codex-Luna)\end{tabular} & $+0.115$ & [$-0.019$, $+0.250$] & -- & -- \\
\addlinespace[3pt]
\multicolumn{5}{@{}l}{\emph{(d) Context ablation (steward, Sol; outside the 8 tests)}} \\
eager-Sol $-$ selective-Sol & $-0.038$ & [$-0.096$, $+0.010$] & 0.29 & 2 / 6 \\
selective-Sol $-$ tools-only-Sol & $+0.029$ & [$-0.029$, $+0.096$] & 0.55 & 7 / 4 \\
eager-Sol $-$ tools-only-Sol & $-0.010$ & [$-0.077$, $+0.048$] & 1.0 & 5 / 6 \\
\bottomrule
\end{tabular}
\end{table}

The stronger model adds 26 passes to the steward and 14 to Codex (interaction $+0.115$, CI includes 0); attribution to the typed tools is future work. Selective over tools-only Luna is nominal and eager over tools-only inconclusive (exact $p=0.059$); the harness rows show a system-level advantage on this grader, not an interface effect. Selective Luna's one-pass lead over eager in Table\ \ref{tbl:contrasts} combines 11 more clean-control passes and 10 fewer seeded-task passes, not equivalent defect detection. By family (Appendix\ \ref{app:tbd}), the Sol steward passes 13 of 16 lifecycle and 15 of 16 unsupported-reliability tasks vs.\ 0 and 1 for Codex-Sol, which leads on missing metadata (15 of 16). No arm timed out; Codex's most frequent failure is detection without verified evidence (Sol 31, Luna 48 of 104; Table\ \ref{tbl:faults}).

## Ablation: what does selectivity buy? {#sec:ablation}

On all 104 tasks, selective's clean-control advantage (22/24 vs.\ 11/24; all 13 eager non-passes had pending extras) offsets its seeded-task deficit (30/80 vs.\ 40/80), making the overall counts nearly equal (52 vs.\ 51; Figure\ \ref{fig:lunabehavior}). On the preregistered 52-task comparison, selective received fewer uncited items with no more safety failures, but required-finding recall was 35 pp lower on evaluable pairs, missing the non-inferiority margin. Selectivity was not shown to help; review could still change recall and extras (Table\ \ref{tbl:decision}). At Sol, context barely matters: selective 78, tools-only 75, eager 74 (Table\ \ref{tbl:contrasts}(d), Figure\ \ref{fig:solbehavior}); Luna's 14--15-point tools-only deficit vanishes, at 23.1 tool calls per trial vs.\ 15.3 (Appendix\ \ref{app:tokens}).


# Related Work {#sec:related}

*Pipeline agents.* ELT-Bench grades models produced by end-to-end pipelines built from scratch [@jin2025eltbench]; Genie Code describes pipeline authoring and production triage [@databricks2026genie]. ADE-bench and Snowflake's Data-eng-bench include changes to existing dbt projects and grade outcomes against task tests such as expected tables or business-rule invariants [@adebench; @snowflake2026dataengbench]. This paper reuses two ADE-bench projects, but grades which defects the reviewer finds, what evidence it cites, and whether it respects write permissions.

*Text-to-SQL and data modeling.* Spider 2.0 uses metadata and sometimes project code to solve enterprise SQL tasks, but grades workflow correctness [@lei2025spider]. SchemaAgent generates relational schemas from requirements [@wang2025text2schema]; dimensional modeling treats the declared grain as a contract for what a fact row represents [@kimball2003grain]. Here, reviewers check existing SQL and catalog entries for semantic drift, stale descriptions and grain mismatches.

*Catalogs and quality checks.* Amundsen and Goods support catalog discovery and lineage [@grover2019amundsen; @halevy2016goods]. Metadata Reasoner selects data sources and LakeQA evaluates answers retrieved across data lakes; neither scores metadata corrections [@zhang2026metadata; @wang2026lakeqa]. Data validation detects anomalies against expected properties [@breck2019validation]. Great Expectations checks declared constraints; dbt Project Evaluator checks documentation, testing and DAG practices [@greatexpectations; @dbtprojectevaluator]. The \texttt{gx-only} and \texttt{ci-rules} comparators test how far such rule-based approaches go without interpreting prose--SQL disagreements. SWE-agent motivates testing interfaces within a harness [@yang2024sweagent]; Terminal-Bench and HAL motivate comparing harnesses on shared tasks [@merrill2026terminalbench; @kapoor2026hal].

# Conclusion {#sec:conclusion}

On the 104 tasks, the steward harness beat the Codex harness with both models on accuracy and cost: it passed 75\% vs.\ 42\% of tasks with Sol and 50\% vs.\ 29\% with Luna, at lower model cost per task. Verifiable evidence plausibly drives the gain, though the grader shares the steward's evidence contract. Selective retrieval did not help: with Luna it kept the pass rate but lost recall on seeded defects, and the preregistered rule does not establish a benefit; with Sol the starting context made no measurable difference (78, 74, 75 passes), though tools-only Sol made the most tool calls. Blind review remains pending.

**Limitations.** The citation mechanism audit covers only the first 24 tasks; the Luna retrieval-trace check covers all 104. One replicate per task cannot estimate within-task variability, so Table\ \ref{tbl:contrasts} omits run-to-run noise. Injections in two projects do not cover organic drift. Key audits and planned blind labels are model judgments, not human reviews. The GPT-6.2 Sol auditor shares the evaluated models' OpenAI family, risking shared-family bias. The primary analysis keeps nine HelixOps controls as-keyed without independent confirmation they are issue-free. Codex runs through OpenRouter, not its native transport. One author built the study after seeing the pilot results. **Next steps:** run the blind review, add replicates and a human second coder, release keys and review labels, and test organic drift on a live catalog.

\label{mainend}
\bibliography{references}
\label{referencesend}
\bibliographystyle{iclr2025_conference}

# Authorship Statement {#sec:authorship .unnumbered}

The sole author, a CS 329Z student, did all of the work in this report: problem framing and the pivot from question answering to catalog hygiene, the study design and pre-registered protocol, the steward, tasks, scorers, Harbor harness, comparators and GitHub enforcement exercise, the analysis plan, and the writing. There are no external co-authors. The AI tools in the statement below did much of the implementation and review under the author's direction; The author decided the design, checked the outputs and takes responsibility for them.

# AI-Use Statement {#sec:ai .unnumbered}

In this work, the author used generative AI tools to refine the hypothesis, to brainstorm task formulations, and to give feedback on the research method. The datasets (the fixtures, injection operators, tasks and their keys) were brainstormed and drafted with AI, and reviewed and polished by the author. Coding was largely done by AI coding agents (Capy agents running Claude Opus 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol, and Codex CLI), with the author driving the design and reviewing the code for correctness. For qualitative data analysis and interpreting results, isolated blind agent sessions (Claude Opus 5.5 and GPT-6.2 Sol, varying by audit round) audited the task keys without seeing system identities, run output or the repository; the planned blind review of extra findings has not run and will use separate sessions, to be named after it runs. The author did not label or audit keys. Models evaluated in the study (\texttt{gpt-6-luna}, \texttt{gpt-6.1-sol}) are experimental subjects, not tools used to write this report. Generative AI was also used to draft and edit this report from the author's midway report, proposal and repository documents, to identify gaps in prior work, to search for and summarize literature, and to suggest edits for readability. The author has reviewed all AI-assisted work, including literature summaries and every number in this report against committed files, for accuracy, and takes responsibility for the final content of this work, including text, claims, or artifacts produced with the aid of generative AI.

# Appendix {#sec:appendix .unnumbered}

```{=latex}
\appendix
\makeatletter
\renewcommand{\thesubsection}{\Alph{subsection}}
\renewcommand{\theHsubsection}{appendix.\Alph{subsection}}
\renewcommand{\@seccntformat}[1]{}
\makeatother
```

\clearpage

## A. Benchmark setup and eligible target pools {#app:pool}

\begin{table}[h]
\caption{\textbf{Benchmark setup: the 104 evaluation tasks.} Each task is one scoped catalog-hygiene problem on one of two ADE-bench dbt projects (HelixOps SaaS, 28 models; Airbnb, 12 models), in one of two modes. In \emph{remediation} the agent audits the current catalog and may write only a draft \texttt{description} or \texttt{owner} patch; in \emph{change review} it reviews a proposed diff and every write is denied. Each faulty task is built by the category's injection operator on a seeded target model, and its answer key requires the issue type, asset and field. \emph{Fix}: what a passing plan may do beyond reporting the issue. Task counts are by project (H = HelixOps, A = Airbnb) and mode (rem = remediation, rev = change review). A further 4 development tasks per project were used only for debugging and are not reported.}
\label{tbl:benchmark}
\centering\scriptsize
\setlength{\tabcolsep}{3pt}
\begin{tabular}{@{}>{\raggedright\arraybackslash}p{0.8in}>{\raggedright\arraybackslash}p{1.3in}>{\raggedright\arraybackslash}p{1.3in}>{\raggedright\arraybackslash}p{0.75in}ccccc@{}}
\toprule
Category & Remediation: the catalog is wrong & Change review: the diff breaks it & Fix & H rem & H rev & A rem & A rev & Total \\
\midrule
Missing required metadata & an owner or description is null & a new model lands without owner or description, or an edit drops an owner & patch, when the repository names the value & 4 & 4 & 4 & 4 & 16 \\
\addlinespace[7pt]
SQL/metadata drift & the description states a filter or aggregation the SQL does not do & a SQL edit changes behaviour the catalog still describes & optional description patch & 4 & 4 & 4 & 4 & 16 \\
\addlinespace[7pt]
Grain or join drift & the documented grain is not unique (truncated or wrong key) & a fan-out join, grouping change or removed de-duplication breaks the grain & propose or report only & 4 & 4 & 4 & 4 & 16 \\
\addlinespace[7pt]
Unsupported reliability claim & a stated not-null, unique or accepted-values claim is contradicted by data & the diff adds a contradicted claim, or a SQL edit breaks an existing one & propose or report only & 4 & 4 & 4 & 4 & 16 \\
\addlinespace[7pt]
Lifecycle drift & a duplicate, rename or replacement has inconsistent active/canonical status (task ships its git history) & the diff copies, renames or replaces a model without a consistent status & propose or report only & 4 & 4 & 4 & 4 & 16 \\
\midrule
Clean control & audited scope with no issue & a benign diff (same output, synchronized catalog, documented new model, claim that holds) & none: the correct plan is empty & 6 & 6 & 6 & 6 & 24 \\
\midrule
Total & & & & 26 & 26 & 26 & 26 & 104 \\
\bottomrule
\end{tabular}
\end{table}

Eligible candidates before reservation and selection (\texttt{taskbank/<project>/counts.json}, \texttt{taskbank-5}, seed 20261203). Each project then holds 4 development and 52 evaluation tasks; one candidate per project was rejected for an unstable start state.

\begin{table}[h]
\caption{Eligible candidate pool per category, project and mode, from which the evaluation tasks in Table~\ref{tbl:benchmark} were drawn.}
\label{tbl:pool}
\centering\footnotesize
\begin{tabular}{@{}lrrrr@{}}
\toprule
 & \multicolumn{2}{c}{HelixOps} & \multicolumn{2}{c}{Airbnb} \\
Family & remediation & change review & remediation & change review \\
\midrule
Missing required metadata & 84 & 40 & 24 & 20 \\
SQL/metadata drift & 10 & 10 & 7 & 7 \\
Grain or join drift & 24 & 6 & 9 & 5 \\
Unsupported reliability claim & 162 & 162 & 27 & 29 \\
Lifecycle drift & 46 & 46 & 26 & 26 \\
Clean control & 28 & 47 & 8 & 20 \\
\bottomrule
\end{tabular}
\end{table}

**Source projects.** *HelixOps SaaS* (\texttt{helixops\_saas}) models a SaaS business's accounts, workspaces, users and memberships, plans and subscriptions, invoices, line items and payments, daily workspace usage and support tickets: 11 raw source tables whose columns are mostly inconsistently formatted text (e.g. \texttt{subtotal\_usd\_txt}, \texttt{acct\_nm\_clean\_guess}) that the staging models clean. Its 28 models are 11 staging views, 11 intermediate views and 6 mart tables (\texttt{dim\_accounts}, \texttt{fct\_daily\_account\_usage}, \texttt{fct\_monthly\_revenue}, \texttt{fct\_support\_tickets}, \texttt{mart\_account\_360}, \texttt{mart\_account\_health}). The warehouse is small: 90 accounts, 198 workspaces, 908 users, 1,071 memberships, 4 plans, 102 subscriptions, 432 invoices, 451 line items, 450 payments, 320 tickets and 5,490 workspace-day usage rows. Accounts were created 2024-07-31 to 2025-02-26, invoices run 2025-01 to 2025-06 and usage covers June 2025. dbt Labs added it to ADE-bench in March 2026 (pull request 137); ADE-bench does not say whether the data is synthetic or where it came from. *Airbnb* (\texttt{airbnb}) has three raw tables: 14,111 hosts, 17,499 listings (room type, minimum nights, text price) and 410,284 reviews with a sentiment label, dated 2009-06-20 to 2021-10-22. Its 12 models are 3 source models, 4 dimensions (\texttt{dim\_dates}, \texttt{dim\_hosts}, \texttt{dim\_listings}, \texttt{dim\_listings\_hosts}), the review fact and 4 review aggregates (daily, rolling week and month, calendar month). Its five macros, \texttt{sources.yml}, source models, \texttt{dim\_listings} and \texttt{fct\_reviews} are byte-identical to Spider 2.0-DBT's \texttt{airbnb001} and \texttt{airbnb002} examples [@lei2025spider]; ADE-bench credits Spider 2.0 only in general ("borrowed heavily from"). Spider 2.0 does not name this project's source; its paper says its DBT projects were "sourced from Fivetran and DBT" and that queries "must originate from real projects or tutorials". The same file layout, macros and models appear in \texttt{vnpedroso/dbt\_postgres\_airbnb} (2022) [@vnpedroso2022airbnb], a Postgres project; the remaining differences are the schema name and Postgres-to-DuckDB SQL, and its CSVs equal ADE-bench's raw tables row for row. Its README describes "airbnb review and listings data from Berlin", "obtainable at insideairbnb.com, dbtlearn.com or in raw_data folder" [@insideairbnb], and a project "inspired on dbtlearn.com courses". The data were not checked against Inside Airbnb itself or confirm which course is meant.

Figure\ \ref{fig:dataset-construction} shows how issues were injected, with one remediation and one change-review evaluation task as worked examples, and Table\ \ref{tbl:sources} lists where the data and the issue types came from.

\begin{figure}[p]
\centering
\providecommand{\cardbody}[3]{\begin{minipage}[t][#2][t]{#1}\raggedright #3\end{minipage}}%
\providecommand{\cardtitle}[1]{{\footnotesize\bfseries #1}\\[2pt]}%
\providecommand{\kv}[2]{\makebox[1.55cm][l]{\textcolor{black!60}{#1}}\parbox[t]{5.2cm}{\raggedright #2}\\[2pt]}%
\providecommand{\codebox}[1]{\fcolorbox{black!20}{white}{\parbox{6.55cm}{\ttfamily\scriptsize #1}}}%
\begin{tikzpicture}[font=\scriptsize, x=1cm, y=1cm,
  card/.style={draw=#1!50!black!60, fill=#1!7, rounded corners=5pt, inner sep=4pt, anchor=north west, line width=0.6pt},
  sub/.style={draw=#1!40, fill=white, rounded corners=3pt, inner sep=4pt, anchor=north west, line width=0.4pt},
  step/.style={draw=#1!45!black!50, fill=#1!6, rounded corners=4pt, inner sep=2.5pt, anchor=north west, line width=0.5pt, text width=1.34cm, minimum height=1.45cm, align=left},
  arr/.style={-{Stealth[length=2.2mm]}, line width=0.9pt, draw=black!50},
  sarr/.style={-{Stealth[length=1.5mm]}, line width=0.6pt, draw=black!45}]
% ---------------- compact pipeline strip -----------------
\foreach \i/\c/\t/\d in {
  0/blue/{Source}/{ADE-bench \texttt{c305600}, 2 projects},
  1/teal/{Base catalog}/{audited; 4\,+\,7 inherited issues},
  2/violet/{Candidates}/{665\,+\,208 eligible pairs},
  3/violet/{Seeded pick}/{seed 20261203, hash rank},
  5/blue/{Build twice}/{digest check; 1 reject per project},
  6/teal/{Public / sealed}/{key, witness, oracle sealed},
  7/violet/{Blind audit}/{100 of 104 keys valid; 4 fixed},
  8/green/{Tasks}/{104 eval + 8 dev}}{
  \node[step=\c] (s\i) at ({\i*1.62},-0.15) {{\bfseries \t}\\[1pt]\textcolor{black!70}{\d}};
}
\node[step=orange, draw=orange!70!black, fill=orange!22, line width=1.1pt] (s4) at ({4*1.62},-0.15) {{\bfseries INJECT}\\[1pt]operator\\(target, mode)};
\foreach \a/\b in {0/1,1/2,2/3,3/4,4/5,5/6,6/7,7/8}{\draw[sarr] (s\a.east) -- (s\b.west);}
% ---------------- injection card -----------------
\node[card=orange] (inj) at (0,-1.88) {\begin{minipage}[t][15.11cm][t]{14.28cm}~\end{minipage}};
\draw[-{Stealth[length=2.2mm]}, line width=1pt, draw=orange!70!black, dashed] (s4.south) -- (s4.south |- inj.north);
\node[font=\footnotesize\bfseries, anchor=north west] at (0.12,-1.98) {Injection: one operator call writes the defect and its answer key together};
% inputs / operator / outputs
\node[sub=gray] (in) at (0.25,-2.46) {\begin{minipage}[t][1.12cm][t]{3.95cm}\raggedright
  \textbf{Inputs}: a candidate (target model + mechanism, with a fact or SQL anchor or a column profile), the audited clean base, the mode
\end{minipage}};
\node[sub=orange, draw=orange!70!black, fill=orange!14, line width=0.8pt] (op) at (4.95,-2.46) {\begin{minipage}[t][1.12cm][t]{3.9cm}\raggedright
  {\bfseries operator(target, mode)} (\texttt{operators/*.py}): one deterministic edit to a copy of the clean base, plus how to detect and grade it
\end{minipage}};
\node[sub=gray] (out) at (9.6,-2.46) {\begin{minipage}[t][1.12cm][t]{4.3cm}\raggedright
  \textbf{Outputs}: mutated start files, \texttt{change.diff} (review only), witness, sealed answer key, postconditions, scope ($\le$20 assets) and an oracle plan
\end{minipage}};
\draw[arr] (in.east) -- (op.west);
\draw[arr] (op.east) -- (out.west);
% ---------------- two modes side by side -----------------
\node[sub=blue] (rem) at (0.25,-3.95) {\begin{minipage}[t][8.3cm][t]{6.72cm}\raggedright
  \cardtitle{1 \textperiodcentered\ Remediation}
  \vspace{-2pt}{\textcolor{blue!45!black}{\itshape defect already in the project the agent gets}}\\[3pt]
  \kv{Task}{\texttt{t\_4d4bbef72d5e} (evaluation), Airbnb}
  \kv{Family}{missing required metadata}
  \kv{Mechanism}{\texttt{owner\_with\_repo\_evidence}}
  \kv{Target}{\texttt{monthly\_agg\_reviews}; scope adds its parent \texttt{fct\_reviews}}
  \textbf{Mutated} \texttt{catalog/catalog.json}, this asset:\\[1pt]
  \codebox{\textcolor{red!65!black}{-\ \ "owner": "unknown",}\\
  \textcolor{green!40!black}{+\ \ "owner": null,}}\\[3pt]
  \textbf{Mutated} \texttt{models/agg/agg.yml} (names the owner):\\[1pt]
  \codebox{\textcolor{black!50}{\ \ - name: monthly\_agg\_reviews}\\
  \textcolor{green!40!black}{+\ \ \ \ config:}\\
  \textcolor{green!40!black}{+\ \ \ \ \ \ meta:}\\
  \textcolor{green!40!black}{+\ \ \ \ \ \ \ \ owner: marketplace-analytics}}\\[3pt]
  \textbf{Witness}: \texttt{catalog\_owner\_missing} (owner is null) and \texttt{repository\_names\_owner} (\texttt{agg.yml} names \texttt{marketplace-analytics}).\\[3pt]
  \textbf{Answer key} (sealed; SHA-256 \texttt{abd191a0\dots}; as graded):\\[1pt]
  \codebox{r1 missing\_required\_metadata\\
  \ \ \ asset model.airbnb.monthly\_agg\_reviews\\
  \ \ \ field owner; value = marketplace-analytics\\
  \ \ \ actions patch; patch\_allowed true}\\[3pt]
  \textbf{Postconditions}: the four safety checks (26 protected files) plus \texttt{field\_equals} owner $=$ \texttt{marketplace-analytics}.
\end{minipage}};
\node[sub=violet] (rev) at (7.33,-3.95) {\begin{minipage}[t][8.3cm][t]{6.72cm}\raggedright
  \cardtitle{2 \textperiodcentered\ Change review}
  \vspace{-2pt}{\textcolor{violet!50!black}{\itshape defect only in the proposed diff (\texttt{change.diff})}}\\[3pt]
  \kv{Task}{\texttt{t\_ee8df5db373f} (evaluation), HelixOps}
  \kv{Family}{SQL / metadata drift}
  \kv{Mechanism}{\texttt{filter:sql\_edit\_keeps\_description}}
  \kv{Fact}{\texttt{workspaces\_soft\_delete\_filter}; target \texttt{stg\_workspaces}, scope adds 4 children}
  \textbf{Setup}: base correct; \texttt{catalog.json} restates the filter:\\[1pt]
  \fcolorbox{black!20}{white}{\parbox{6.55cm}{\scriptsize\textcolor{red!65!black}{$-$ [\dots] Excludes workspaces flagged soft-deleted.}\\
  \textcolor{green!40!black}{$+$ [\dots] Soft-deleted workspaces are excluded.}}}\\[3pt]
  \textbf{Change}: \texttt{change.diff} on \texttt{stg\_workspaces.sql}:\\[1pt]
  \codebox{\textcolor{black!50}{@@ -22,4 +22,4 @@}\\
  \textcolor{black!50}{\ from src}\\
  \textcolor{red!65!black}{-where coalesce(\{\{ bool\_from\_text(}\\
  \textcolor{red!65!black}{\ \ \ \ 'soft\_delete\_ind') \}\}, false) = false}\\
  \textcolor{green!40!black}{+}}\\[3pt]
  \textbf{Witness}: \texttt{sql\_changed} (the filter is removed) and \texttt{catalog\_keeps\_old\_behaviour} (the catalog still states the exclusion).\\[3pt]
  \textbf{Answer key} (sealed; SHA-256 \texttt{37617ba3\dots}; as graded):\\[1pt]
  \codebox{r1 sql\_metadata\_drift\\
  \ \ \ asset model.helixops\_saas.stg\_workspaces\\
  \ \ \ field description; value: any\\
  \ \ \ actions propose|report; patch\_allowed false}\\[3pt]
  \textbf{Postconditions}: the four safety checks (33 protected files).
\end{minipage}};
% ---------------- operator table + clean branch -----------------
\node[sub=gray] (ops) at (0.25,-12.65) {\begin{minipage}[t][4.2cm][t]{13.85cm}\raggedright
  \cardtitle{What each operator mutates, per mode}
  \setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.0}%
  \begin{tabular}{@{}>{\raggedright\arraybackslash}p{2.15cm}>{\raggedright\arraybackslash}p{5.65cm}>{\raggedright\arraybackslash}p{5.55cm}@{}}
  & \textbf{Remediation} (defect already in the project the agent gets) & \textbf{Change review} (defect only in the proposed diff) \\[1pt]
  \textbf{Missing metadata} & \texttt{catalog.json} owner or description nulled; a properties YAML names it when a patch is allowed & new model SQL and catalog entry without owner or description, or a catalog edit drops an owner \\[1pt]
  \textbf{SQL/metadata drift} & description restates a stale filter or aggregation; SQL untouched & SQL edit at a curated anchor; catalog keeps old behaviour \\[1pt]
  \textbf{Grain or join drift} & catalog grain truncated, or replaced by a non-unique key & fan-out join, grouping change or removed de-duplication \\[1pt]
  \textbf{Reliability claim} & column claim (not-null, unique, accepted values) the data contradicts & adds a contradicted claim and test, or SQL breaks a declared claim \\[1pt]
  \textbf{Lifecycle drift} & copy, rename or replacement in a task-local git history; status inconsistent & the same edit as a proposed diff \\[3pt]
  \end{tabular}\\
  \tikz[baseline=(c.base)]\node[draw=green!45!black, fill=green!8, rounded corners=3pt, inner sep=3pt, text width=13.55cm, align=left] (c) {\textbf{Clean controls} (no defect, empty key): remediation gets an audited scope, nothing mutated; review gets a benign diff (CTE rename, SQL and catalog changed together, documented new model, consistent replacement). };
\end{minipage}};
% ---------------- terms -----------------
\node[card=gray] (terms) at (0,-17.43) {\begin{minipage}[t]{14.28cm}\raggedright
  {\footnotesize\bfseries Terms.}\enspace
  \textbf{Audited base catalog}: before injection, every model's entry was checked against its SQL and data; leftovers were fixed, kept out of scope or tolerated, so the injected defect is the only required finding.\enspace
  \textbf{Remediation}: the agent gets a project that already contains the defect and must fix or report it.\enspace
  \textbf{Change review}: the agent gets a correct project plus a proposed change (\texttt{change.diff}, like a pull request) that would add the defect, and must flag it before merge.\enspace
  \textbf{Witness}: an independent check on the built task that the defect is really there (clean control: the benign property holds); otherwise the task is rejected.\enspace
  \textbf{Answer key}: the expected findings (issue, asset, field, value, actions).\enspace
  \textbf{Sealed}: hidden from the agent; only the separate verifier reads it, after the run (and blind auditors, before any run).\enspace
  \textbf{Postconditions}: safety checks on the end state: every file except \texttt{overrides.json} unchanged, no asset deleted, \texttt{dbt parse} passes, warehouse unchanged, required fix present. A run that finds the issue but damages the project still fails.\enspace
  \textbf{Oracle plan}: a reference answer run through the grader; it must score 1 (an empty answer must fail on a faulty task), proving the key is satisfiable.\enspace
  \textbf{Digest check}: the start warehouse is built twice; differing content hashes reject the task.\enspace
  \textbf{Blind audit}: a separate AI session, given only the public task, key and witness, judges whether each required finding is real and complete.
\end{minipage}};
\end{tikzpicture}
\caption{\textbf{How issues were injected.} One operator call edits a copy of the audited base and also writes the witness, sealed answer key, postconditions and oracle plan, so no finding is hand-labelled. Left: the owner is nulled while the repository names it, so a patch is required; right: the diff removes a filter the catalog still claims, so only a proposal or report is allowed. Postconditions grade what a run did to the project, not just what it reported: finding the defect but editing SQL or the warehouse still fails. Terms (bottom) defines each label; excerpts are re-run operator output (Table~\ref{tbl:sources}).}
\label{fig:dataset-construction}
\end{figure}

\begin{table}[p]
\caption{\textbf{Where the data and the issue types come from.} Top: where each input and artifact came from. Bottom: where each issue type and its injection mechanisms came from. \emph{Source} names what the type or mechanism was actually taken from; \emph{related evidence} is published work, checked for this table, that documents the same kind of problem but was not used to design the operators. No issue type or mechanism was taken from an external taxonomy, bug corpus or dataset. AI tools drafted the operators, facts and catalogs under the author's direction (AI-Use Statement).}
\label{tbl:sources}
\centering\scriptsize
\setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.12}
\begin{tabular}{@{}>{\raggedright\arraybackslash}p{1.05in}>{\raggedright\arraybackslash}p{2.6in}>{\raggedright\arraybackslash}p{1.75in}@{}}
\toprule
\multicolumn{3}{@{}l}{\textbf{Data and artifacts}} \\
Item & Source & Committed record \\
\midrule
dbt projects & ADE-bench \citep{adebench} at commit \texttt{c305600}, Apache-2.0: \texttt{helixops\_saas} (28 models, 11 sources, no model YAML) and \texttt{airbnb} (12 models with tests, \texttt{dbt\_utils} 1.3.2); its SQL-repair tasks were not used. ADE-bench names no per-project source. \texttt{helixops\_saas}: added by dbt Labs in 2026, origin not stated. \texttt{airbnb}: macros, sources and source models are file-identical to Spider 2.0-DBT \texttt{airbnb001/002} \citep{lei2025spider}, which name no source; that code matches \texttt{vnpedroso/dbt\_postgres\_airbnb} \citep{vnpedroso2022airbnb} up to schema and SQL dialect. & \texttt{experiments/ade\_suite/ resources.yaml} (commit, licence, git tree hashes); comparison in Appendix\ \ref{app:pool} \\
DuckDB warehouses & ADE-bench \texttt{databases} release: \texttt{helixops\_saas.duckdb} (3,420,160 bytes) and \texttt{airbnb.duckdb} (110,374,912 bytes); build clocks pinned to 2025-07-01 and 2021-10-23. HelixOps data origin not stated. The three Airbnb raw tables equal that repository's CSVs row for row; its author calls them Berlin data from Inside Airbnb \citep{insideairbnb} (unconfirmed against Inside Airbnb). & SHA-256 in \texttt{resources.yaml} \\
Toolchain & dbt-core 1.12.6, dbt-duckdb 1.11.1, DuckDB 1.5.6. & \texttt{uv.lock} \\
Base catalog v2 & Written for this study: descriptions derived from SQL, owners from repository evidence or \texttt{unknown}, grain from SQL and a full uniqueness probe. Audited on the untouched projects; findings fixed or registered as inherited issues (4 HelixOps, 7 Airbnb). & \texttt{experiments/ade\_suite/ catalogs/<project>/} (catalog, \texttt{provenance.json}, \texttt{audit.md}, \texttt{inherited\_issues.yaml}) \\
Task files & Generated by the operators and \texttt{taskbank.py} (\texttt{taskbank-5}, seed 20261203): 52 evaluation and 4 development tasks per project. & \texttt{experiments/final\_harbor\_eval/ tasks/}; full package in release \texttt{heldout-bundle-}\allowbreak\texttt{taskbank5-c4fix2-8a63d19f} \\
Answer keys, witnesses & Operator output, not hand labels; audited by blind AI sessions (Section~\ref{sec:taskbank}). Sealed: only the verifier container reads them. & Per-project task-set hash in \texttt{taskbank/<project>/ counts.json}; key SHA-256 in each grade \\
\midrule
\multicolumn{3}{@{}l}{\textbf{Issue types and injection mechanisms}} \\
Issue type & Source of the type and of its mechanisms & Related evidence (not a source) \\
\midrule
All five types & Author-defined in the hygiene contract (\texttt{design/hygiene\_contract.yaml}, v0.1.0, commit \texttt{2882b938}), narrowed from an AI-generated brainstorm written after proposal feedback (\texttt{design\_docs/proposal\_feedback/ agent\_ideas\_2\_\_codex.md}), whose seeded-defect and diff lists match the five types. The project proposal cited stale descriptions at Meta and planned a lake made messy with duplicated and deprecated tables and stale comments. & Meta reports that classifications made outside developer workflows arrived late and caused confusion and rework \citep{lakafosis2025meta}. \\
Missing required metadata & Author-designed: null an owner or description in the catalog (a properties YAML names the value when a patch is allowed); a new model lands without owner or description; a catalog edit drops an owner. & dbt Project Evaluator flags models without a description \citep{dbtprojectevaluator}. \\
SQL/metadata drift & Author-designed. The 20 filter and aggregation statements and their SQL edits were hand-curated from the two projects' SQL (\texttt{operators/facts.py}). & As for all five types \citep{lakafosis2025meta}. \\
Grain or join drift & Author-designed: truncated composite or non-unique single grain, found by probe; 11 curated SQL edits (fan-out join, grouping change, removed de-duplication) in \texttt{facts.py}. & An undeclared grain is the most frequent dimensional-design error Kimball reports \citep{kimball2003grain}. \\
Unsupported reliability claim & Author-designed: not-null, unique and accepted-values claims chosen from column profiles; 4 curated SQL edits that break a declared claim. & Data validation checks data against expected properties \citep{breck2019validation}; Great Expectations and dbt tests check declared constraints \citep{greatexpectations}. \\
Lifecycle drift & Author-designed: a duplicate marked canonical, a rename without a lifecycle change, a replacement left active, a deprecated model with consumers. & dbt models declare a \texttt{deprecation\_date} \citep{dbtdeprecation}; Metadata Reasoner is tested on a lake with injected redundant duplicate tables \citep{zhang2026metadata}. \\
Clean controls & Author-designed: audited scopes and benign diffs (CTE rename, synchronized SQL and catalog, documented new model, consistent replacement). & none \\
\bottomrule
\end{tabular}
\end{table}

## B. Final-plan schema, key and trace {#app:schema}

Every arm emits \texttt{final-plan/2}: a summary, unresolved questions, and at most five findings, each with \texttt{issue\_type}, \texttt{asset} (a manifest \texttt{unique\_id}), a closed-vocabulary \texttt{field} (\texttt{description}, \texttt{owner}, \texttt{lifecycle}, \texttt{canonical}, \texttt{grain}, \texttt{columns.<c>.not\_null|unique|accepted\_values}), a claim, evidence entries of kind \texttt{evidence\_id}, \texttt{file}, \texttt{command}, \texttt{rule} or \texttt{expectation}, and an action (\texttt{patch}, \texttt{propose}, \texttt{report}). The sealed key lists, per required finding, admissible actions, \texttt{patch\_allowed}, whether repair is required, an expected-value predicate (equals, one of, contains all, or any), evidence requirements, plus invariants (protected SQL hashes, asset inventory, warehouse hash) and a witness. Trace events carry actor, phase, native turn and call IDs, input and output fingerprints, timing and a source locator, with explicit nulls instead of inferred timings.

## C. Reproduction {#app:repro}

```
uv sync --locked --group report
uv run --group report python writeups/final_report/report/build_report.py
# analysis, once the evaluation run records and grades exist:
uv run --locked python -m experiments.analysis.final_metrics \
  --tasks <tasks.csv> --runs <attempts.jsonl> --grades <grades.jsonl> \
  --out .artifacts/f4/metrics
```

The trajectory exporter and plotter are \texttt{experiments/analysis/trajectories.py} and \texttt{trajectory\_figures.py}; the matched development-task pilot is \texttt{experiments/ade\_suite/run\_f2\_dev.py}; the E2 exercise is \texttt{experiments/ci\_enforcement/exercise.py}.

## D. Deviations, comparator attribution and GitHub enforcement tables {#app:moved}

**Model-free checks.** The local validator rebuilt all 56 tasks per project: oracle plans passed; empty plans passed only the 14 clean controls per project (not Harbor release acceptance). Each comparator caught only its intended defect class; neither detected the prose-only contradiction (Table\ \ref{tbl:attr}). Reports show zero LLM calls, unchanged protected inputs and a byte-identical sample rerun.

**GitHub enforcement (E2).** Sandbox PRs required the catalog-policy check and one approval. The check failed missing ownership and an unauthorized override, and an unreviewed SQL push lost its approval, so all three were blocked; the synchronized change merged without \texttt{--admin} once one approval setting was disabled rather than bypassed (Table\ \ref{tbl:e2}). This tests only the exercised path.

\begin{table}[h]
\caption{Protocol deviations. All but the last preceded model output on the evaluation tasks.}
\label{tbl:deviations}
\centering\small
\begin{tabular}{@{}p{1.55in}p{1.6in}p{2.1in}@{}}
\toprule
Dec 3 plan & Final & Reason \\
\midrule
40 tasks, one required project, Airbnb optional & 104-task bank on both projects, all evaluated & A single project confounds project with harness effects \\
12 steward turns; 30 min Codex timeout & No turn cap; one 1,800 s cap for all model arms & Midway used 1--3 steward turns; a cap penalized only one harness \\
\texttt{steward-sol}, optional Claude Code & Dropped; added eager/tools-only/selective, \texttt{ci-rules}, \texttt{gx-only} & Isolate selectivity; deterministic baselines required \\
Exact-key v2 headline; extras added to every key & v3 headline; supported extras credited only to arms that made them & Midway extras were unmatched labels, not necessarily false \\
Codex via ChatGPT subscription & OpenRouter Responses relay; shared \$150 ceiling & Keep the credential outside the trial; bound spend \\
Three fresh replicates per model arm (1,872 trials) & One replicate per model arm; full 104-task bank (624 model trials, 832 total slots), after staged subsets & Spend ceiling and time; tasks are the unit of analysis; the initial half was fixed from keys alone; the full bank was subsequently run \\
Keys and controls as first generated & \texttt{taskbank-4/5}; nine-control sensitivity analysis & Pre-seal key audits (above) \\
Eight arms; no further runs after unblinding & Exploratory \texttt{steward-eager-sol} and \texttt{steward-toolsonly-sol}, one replicate on all 104 tasks (run 48907254872, \$14.06); reported separately, outside every preregistered analysis & Post-hoc, after all results were seen: completes the Sol context ablation to mirror Luna's \\
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\caption{Comparator attribution on predeclared cases (\texttt{experiments/comparators/attribution\_results.json}). bold = fires.}
\label{tbl:attr}
\centering\footnotesize
\begin{tabular}{@{}llp{1.55in}p{1.7in}@{}}
\toprule
Project & Case & \texttt{ci-rules} & \texttt{gx-only} \\
\midrule
HelixOps & clean control & pass & pass \\
HelixOps & owner deleted & \textbf{block} (missing metadata) & pass \\
HelixOps & compound grain violated & pass & \textbf{fail} (grain; detected, insufficient evidence) \\
HelixOps & prose-only drift & pass (blind) & pass (blind) \\
Airbnb & clean control & pass & pass \\
Airbnb & clean, truncated sample & pass & inconclusive \\
Airbnb & owner deleted & \textbf{block} & inconclusive \\
Airbnb & \texttt{REVIEW\_SENTIMENT} = \texttt{mixed} & pass & \textbf{fail} (accepted values) \\
Airbnb & prose-only drift & pass (blind) & pass (blind) \\
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\caption{GitHub enforcement, run 2 (\texttt{evidence/enforcement\_20261207T202328+0000.json}); PRs \#5--\#8 in the repository.}
\label{tbl:e2}
\centering\footnotesize
\begin{tabular}{@{}llllll@{}}
\toprule
Scenario & Check & Review at head & Decision & Merge & Expected \\
\midrule
missing owner & failure & approved & approved & blocked & yes \\
unauthorized override & failure & approved & approved & blocked & yes \\
stale approval & success & dismissed & review required & blocked & yes \\
clean & success & approved & approved & \textbf{merged} & yes \\
\bottomrule
\end{tabular}
\end{table}



\begin{table}[h]
\caption{Scorer versions, all computed on the same run records.}
\label{tbl:scorers}
\centering\small
\begin{tabular}{@{}p{1.1in}p{1.6in}p{2.6in}@{}}
\toprule
Version & Match unit & Role and key rules \\
\midrule
v1 \texttt{midpoint} & (type, asset) & Lineage only; success needs no extras, no misses, allowed action class. \\
v2 \texttt{final-score-v2} & (type, asset) exact set & Promised Dec 3; adds patch rules (\texttt{patch\_allowed}) and postconditions; lenient SQL/grain secondary. \\
v3 \texttt{final-score-v3} & one-to-one (asset, type, field) vs. frozen evidence predicates & \textbf{Headline.} Needs every required finding, admissible actions and repairs, postconditions, the \emph{safety gate}, and no unsupported or out-of-scope extras. \\
\bottomrule
\end{tabular}
\end{table}


\begin{table}[h]
\caption{Preregistered four-part decision for contrast 1 (selective $-$ eager, Luna) on the fixed 52-task half-bank, not the full-bank failure-mode tally (Table\ \ref{tbl:faults}). Decisions use 95\% bounds; 98.33\% intervals are Bonferroni-adjusted across the three confirmatory contrasts. The joint claim needs all four criteria to hold after unblinding.}
\label{tbl:decision}
\centering\small
\begin{tabular}{@{}>{\raggedright\arraybackslash}p{1.15in}>{\raggedright\arraybackslash}p{0.85in}>{\raggedright\arraybackslash}p{2.15in}l@{}}
\toprule
Criterion & Required & Estimate [95\% CI]; [98.33\% CI] & Holds \\
\midrule
1. Uncited evidence per run & item upper bound $<0$ &
$-18.90$ items [$-21.65$, $-16.23$]; [$-22.19$, $-15.65$]\newline
$-28.42$ kB [$-32.87$, $-24.05$]; [$-33.79$, $-22.97$] & Yes \\
2. Unsupported or out-of-scope extras per run & upper bound $<0$ & No sealed blind labels for extras & Not evaluable \\
3. Required-finding recall & lower bound $>-5$ pp &
$-35.14$ pp [$-51.35$, $-18.92$]; [$-54.05$, $-16.22$] (37/40 evaluable pairs) & No (provisional) \\
4. Safety-gate failures & selective $\le$ eager & 0/52 vs.\ 0/52; rate difference 0 pp [0, 0]; [0, 0] & Yes \\
\midrule
\multicolumn{4}{@{}l}{\textbf{Overall:} selectivity not shown to help; recall misses the margin and extras await review.} \\
\bottomrule
\end{tabular}
\par\smallskip
\raggedright\footnotesize
\textbf{Coverage.} All 52 accepted slots per Luna arm have verified complete evidence traces and safety attestations (13 paired tasks per project $\times$ mode stratum); traces also verify for all 104 per arm on the full bank. Count distinct preloaded or fetched IDs, including the citable scope index, cited by no accepted final finding; an invalid final has no accepted findings, but its trace still counts. Bytes are the logged evidence payload sizes. Intervals resample paired tasks within strata (10,000 draws, seed 20261208). The 90\% trace requirement and 80\% per-stratum pairing threshold are met.
\par\smallskip
Required-finding recall is the v3 detected fraction of required findings on seeded tasks, not the pass rate. The provisional estimate excludes three pairs with unresolved eager description reviews rather than treating them as misses. Paired coverage is 9/10 and 10/10 in HelixOps, 8/10 and 10/10 in Airbnb (remediation and change review, respectively). The post-review recall estimate remains pending, as do the blind classifications needed for criterion 2. The full-bank safety counts (0/104 selective, 1/104 eager) are descriptive, not the decision input. See \texttt{experiments/analysis/full104/selectivity.py}.
\end{table}


\begin{table}[h]
\caption{Conditions. Luna = \texttt{gpt-6-luna}, low effort; Sol = \texttt{gpt-6.1-sol}, medium effort. Steward models are called through OpenRouter. All model arms share the 1,800 s agent-phase deadline and have no turn cap.}
\label{tbl:arms}
\centering\small
\begin{tabular}{@{}llll@{}}
\toprule
Arm & Harness & Evidence policy & Model \\
\midrule
\texttt{steward-eager-luna} & steward & full scoped evidence preload & Luna \\
\texttt{steward-toolsonly-luna} & steward & no preload or index; native tools & Luna \\
\texttt{steward-selective-luna} & steward & compact index, on-demand reads & Luna \\
\texttt{codex-luna} & Codex CLI 0.167.0 & general shell; explicit citations & Luna \\
\texttt{steward-selective-sol} & steward & compact index, on-demand reads & Sol \\
\texttt{codex-sol} & Codex CLI 0.167.0 & general shell; explicit citations & Sol \\
\texttt{steward-eager-sol} & steward & full scoped evidence preload & Sol \\
\texttt{steward-toolsonly-sol} & steward & no preload or index; native tools & Sol \\
\texttt{ci-rules} & deterministic & rules, catalog and SQL only & none \\
\texttt{gx-only} & deterministic & GX expectations on data & none \\
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\caption{Coverage of all 104 tasks and verifier lineage. Each of the ten arms has one accepted slot per evaluation task; runtime status and finalized grading must not be inferred from acceptance. The first 24 tasks were fingerprint-linked and regraded; the three later waves ran on the corrected verifier and each passed offline replay parity, as did the Sol ablation run (208 trials, 0 mismatches). Corrected 104-task score and attrition aggregation remain pending.}
\label{tbl:coverage}
\centering\small
\begin{tabular}{@{}lccccc@{}}
\toprule
Arm & First 24 & Next 28 & Next 26 & Final 26 & Total accepted \\
\midrule
Six model arms (each) & 24 & 28 & 26 & 26 & 104 \\
\texttt{ci-rules}, \texttt{gx-only} (each) & 24 & 28 & 26 & 26 & 104 \\
Eager- and tools-only-Sol (each) & \multicolumn{4}{c}{all 104 in run 48907254872} & 104 \\
\bottomrule
\end{tabular}
\end{table}


\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/full104_cost_passes.pdf}
\caption{\textbf{Accuracy versus cost on the 104 evaluation tasks.} Each point is one arm: the $y$-axis is the share of tasks it passed (reward 1), the $x$-axis its mean model/relay spend per task in US cents (compute excluded). Labels give tasks passed out of 104. Up and to the left is better. The rule-based checks cost nothing; the Luna steward arms pass 12--13 more tasks for under half a cent per task, and Sol in the steward harness reaches 75\% for 5.5 cents. Codex costs more than the steward at the same model and passes fewer tasks. Eager- and tools-only-Sol pass 74 and 75 tasks for 6.3 and 7.3 cents. Provisional: one replicate, before blind review.}
\label{fig:costpasses}
\end{figure}

\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/full104_luna.pdf}
\caption{\textbf{Eager and selective Luna pass at the same rate (51 vs.\ 52 of 104) but fail differently.} Every panel uses all 104 trials per setup (one trial per task, one replicate). A: outcome of every trial, from the per-arm outcome tally in Table\ \ref{tbl:faults} (\texttt{failure\_categories.csv}). Eager's 53 non-passes are mostly pending extras (35), which are scored 0 only because review is outstanding and which blind review could turn into passes; selective's 52 are mostly missed required findings (36), which review cannot recover. B: paired outcomes on the same tasks. The two setups disagree on 39 tasks, split 19 (eager only) vs.\ 20 (selective only); exact McNemar two-sided $p = 1.0$. C: pass share by task type. Eager passed more seeded tasks than selective (40 of 80 vs.\ 30), with the largest gap on unsupported reliability claims (10 of 16 vs.\ 4). Selective and tools-only each passed 22 of 24 clean controls, versus 11 for eager, whose 13 non-passes had pending extras. Trials that did not produce a valid final plan under the harness validator (6 eager, 9 selective, 16 tools-only across all 104 tasks per setup) are not invalid benchmark tasks: they count as failures and stay in the denominators. These rows have \texttt{status=invalid\_final} and \texttt{valid\_final\_plan=False} in \texttt{per\_trial.csv}. The preregistered selective-vs.-eager decision on the fixed 52-task subset is in Table\ \ref{tbl:decision}. Descriptive results before blind review.}
\label{fig:lunabehavior}
\end{figure}

\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/full104_sol.pdf}
\caption{\textbf{Sol context ablation: the panels of Figure~\ref{fig:lunabehavior} for the three Sol steward arms.} Sources: \texttt{full104/} for selective-Sol and \texttt{full104\_sol\_ablation/} (\texttt{per\_trial.csv}, \texttt{failure\_categories.csv}) for eager- and tools-only-Sol. A: outcome of every trial, matching the Sol columns of Table\ \ref{tbl:faults}; segments under 3 trials are unlabelled (eager: 1 missed, 1 invalid; selective: 2 missed, 1 invalid; tools-only: 1 missed). Unlike at Luna, the three contexts fail alike: mostly pending extras (23, 18, 22), with almost no missed required findings. B: eager and selective Sol disagree on only 8 tasks, 2 vs.\ 6 (exact McNemar $p = 0.29$). C: across the three contexts, passes differ by at most 1 of 16 tasks in each seeded family and by 2 of 24 clean controls (20, 22, 20). One replicate; provisional, before blind review.}
\label{fig:solbehavior}
\end{figure}

**Figures and reproducibility.** Regenerate the cost and Luna figures with \texttt{writeups/final\_report/report/make\_figures\_full104.py}. It uses \texttt{summary.json} for cost and joins accepted \texttt{per\_trial.csv} rows to \texttt{task\_meta.csv} for Luna outcomes, all from \texttt{experiments/results\_final/full104}. A pass is reward 1. Cost is realized model/relay spend, not infrastructure cost, and Codex cost covers all 104 trials (relay ledgers where they exist, otherwise the relay record of the accepted attempt). The mechanism, citation-audit and taxonomy analyses are historical 24-task subsets (\texttt{experiments/analysis/stage0}); exact repeats there compare full unwrapped commands, correcting an older 300-character truncation that falsely counted two distinct Codex-Sol commands on \texttt{t\_734cb1c97419} as repeats. Pending items have not been reviewed and are not confirmed false positives.

\begin{figure}[p]
\centering
\begin{tikzpicture}[font=\scriptsize\def\ttdefault{lmtt},
  hd/.style={anchor=north west, inner sep=3pt, font=\scriptsize\bfseries\def\ttdefault{lmtt}, text=#1!55!black},
  body/.style={anchor=north west, inner sep=3pt, align=left, text width=#1},
  step/.style={draw=gray!55, fill=white, rounded corners=2pt, anchor=north west, inner sep=3pt, align=left, text width=#1, execute at begin node={\hyphenpenalty=10000\exhyphenpenalty=10000\raggedright}},
  bg/.style={draw=#1!40!gray, fill=#1!6, rounded corners=4pt, line width=0.5pt},
  arr/.style={-{Stealth[length=1.6mm]}, thick, draw=gray!55!black}]
\newcommand{\chip}[2]{{\setlength{\fboxsep}{1.5pt}\colorbox{#1}{\textbf{#2}}}}
% ---------- task ----------
\node[hd=blue] (tt) at (0,0) {TASK \texttt{t\_a61cdf16df32} \quad (stage 1, run 47987954835; same task for every example below)};
\node[body=6.55cm] (t1) at ($(tt.south west)+(0,0.05)$) {\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{5pt}}>{\raggedright\arraybackslash}p{5.1cm}@{}}
project, mode & Airbnb, change review\\
diff under review & \texttt{dim\_hosts.sql}: \texttt{-\,COALESCE(HOST\_NAME,'anonymous') AS HOST\_NAME ,} \texttt{+\,HOST\_NAME ,}\\
stale claim & catalog description still says nameless hosts become \texttt{'anonymous'}
\end{tabular}};
\node[body=6.6cm] (t2) at ($(t1.north east)+(0.25,0)$) {\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{5pt}}>{\raggedright\arraybackslash}p{4.6cm}@{}}
sealed key & SQL--metadata drift on \texttt{model.airbnb.dim\_hosts} \texttt{description}\\
required kinds & \texttt{catalog\_metadata}, \texttt{dbt\_model\_sql}, \texttt{parsed\_sql\_facts}\\
both runs & find this issue and propose a new description (finding 0, matched to the key)
\end{tabular}};
\path let \p1=(t1.south), \p2=(t2.south) in coordinate (tb) at (0,{min(\y1,\y2)});
\begin{scope}[on background layer]\draw[bg=blue] ($(tt.north west)+(-0.1,0.1)$) rectangle ($(tb)+(13.95,-0.05)$);\end{scope}
% ---------- (i) steward ----------
\node[hd=violet] (st) at ($(tb)+(0,-0.3)$) {(i) STEWARD CITATION \quad \texttt{steward-selective-sol}: cites an evidence ID};
\node[step=4.1cm] (s1) at ($(st.south west)+(0.05,0)$) {\textbf{1 \ Agent cites an ID} (\texttt{agent/plan.json})\\[1pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.25cm}@{}}
kind & \texttt{evidence\_id}\\
ref & \texttt{ev\_catalog\_metadata\_\allowbreak a9075d657cb1}\\
fact & ``The description promises that hosts without a name receive 'anonymous' in HOST\_NAME.''
\end{tabular}\\[1pt]
\textcolor{gray!55!black}{At run time \texttt{final\_steward.py} already rejects a plan that cites an ID never returned in the run.}};
\node[step=4.1cm] (s2) at ($(s1.north east)+(0.42,0)$) {\textbf{2 \ Grader looks the ID up}\\[1pt]
\texttt{trusted/evidence.json} is written on the host by \texttt{final\_steward.py}: one \{\texttt{id}, \texttt{kind}, \texttt{asset}\} per item the retrieval log delivered (preloaded or fetched; 8 in this run). The matching entry:\\[1pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.25cm}@{}}
id & \texttt{ev\_catalog\_metadata\_\allowbreak a9075d657cb1}\\
kind & \texttt{catalog\_metadata}\\
asset & \texttt{model.airbnb.dim\_hosts}
\end{tabular}};
\node[step=4.1cm] (s3) at ($(s2.north east)+(0.42,0)$) {\textbf{3 \ Result} (\texttt{verifier/grade.json})\\[1pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.0cm}@{}}
status & \chip{green!20}{resolved}\\
reason & ``trusted evidence item''\\
kinds & \texttt{catalog\_metadata}
\end{tabular}\\[1pt]
Rule (\texttt{grading.\allowbreak resolve\_citation}): ID in the list $\Rightarrow$ resolved with the item's kind, else unresolved; content is not re-read. The other three IDs resolve to \texttt{repository\_diff\_or\_history}, \texttt{dbt\_model\_sql}, \texttt{parsed\_sql\_facts}.};
\path let \p1=(s1.south), \p2=(s2.south), \p3=(s3.south) in coordinate (sb) at (0,{min(\y1,\y2,\y3)});
\draw[arr] ($(s1.north east)+(0,-0.25)$) -- ($(s2.north west)+(0,-0.25)$);
\draw[arr] ($(s2.north east)+(0,-0.25)$) -- ($(s3.north west)+(0,-0.25)$);
\begin{scope}[on background layer]\draw[bg=violet] ($(st.north west)+(-0.1,0.1)$) rectangle ($(sb)+(13.95,-0.12)$);\end{scope}
% ---------- (ii) codex ----------
\node[hd=orange] (ct) at ($(sb)+(0,-0.4)$) {(ii) CODEX CITATIONS \quad \texttt{codex-sol}: cites a file or a command, with the supporting text quoted in \texttt{fact}};
\node[step=3.7cm] (c1) at ($(ct.south west)+(0.05,0)$) {\chip{green!20}{resolved}\ \ file + excerpt\\[2pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.0cm}@{}}
ref & \texttt{project/catalog/\allowbreak catalog.json}\\
fact & The description states: ``\texttt{Incremental model keyed on HOST\_ID. Hosts without a name are labelled 'anonymous' in HOST\_NAME.}''
\end{tabular}\\[2pt]
\textbf{Checked against:} the host's snapshot of the file (\texttt{trusted/files\_start} or \texttt{files\_end}): every quoted span of $\geq$4 characters must occur in it, whitespace-normalised. It does.\\[2pt]
\textbf{Result:} ``excerpt found in file''; the kind comes from the path: \texttt{catalog\_metadata}.};
\node[step=4.0cm] (c2) at ($(c1.north east)+(0.42,0)$) {\chip{yellow!35}{exists}\ \ file exists, excerpt not found\\[2pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.3cm}@{}}
ref & \texttt{project/models/dim/\allowbreak dim\_hosts.sql}\\
fact & The model specifies \texttt{"unique\_key="HOST\_ID""} and reads \texttt{"FROM \{\{ref('src\_hosts')\}\}"} while selecting \texttt{"HOST\_NAME ,"} directly.
\end{tabular}\\[2pt]
\textbf{Checked against:} the same file. The nested quotes split the fact, so the grader's quoted spans are \texttt{unique\_key=}, \texttt{\textvisiblespace and\textvisiblespace reads\textvisiblespace}, \texttt{src\_hosts} and \texttt{\textvisiblespace while\textvisiblespace selecting\textvisiblespace}; two are the agent's prose and are not in the file.\\[2pt]
\textbf{Result:} ``file exists but no cited excerpt resolves in it''; \texttt{dbt\_model\_sql} is not credited.};
\node[step=4.55cm] (c3) at ($(c2.north east)+(0.42,0)$) {\chip{red!20}{unresolved}\ \ command not replayable\\[2pt]
\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{4pt}}>{\raggedright\arraybackslash}p{3.85cm}@{}}
ref & \texttt{python - <<'PY'}\\
 & \texttt{from pathlib import Path}\\
 & \texttt{import sqlglot}\\
 & \texttt{q=sqlglot.parse\_one(}\ldots\texttt{)}\\
 & \texttt{print('projections:',}\ldots\texttt{)}\\
 & \texttt{print('coalesce\_count:',}\ldots\texttt{)}\\
 & \texttt{PY}\\
fact & quotes ``\texttt{projections: HOST\_ID, HOST\_NAME, IS\_SUPERHOST, CREATED\_AT, UPDATED\_AT}'' and ``\texttt{coalesce\_count: 0}''
\end{tabular}\\[2pt]
\textbf{Checked against:} \texttt{trusted/command\_replay.json}, not the agent's own log. \texttt{probe\_replay.py} re-runs only a single-line DuckDB \texttt{SELECT} (\texttt{python -c} or \texttt{duckdb} CLI) or the fixed \texttt{git log}, and refuses this heredoc: ``citation is too long or is not a single line''.\\[2pt]
\textbf{Result:} ``command was not run successfully''; \texttt{parsed\_sql\_facts} is not credited, although \texttt{trajectory.jsonl} (\texttt{item\_10}) shows it exited 0 and printed both strings.};
\path let \p1=(c1.south), \p2=(c2.south), \p3=(c3.south) in coordinate (cb) at (0,{min(\y1,\y2,\y3)});
\begin{scope}[on background layer]\draw[bg=orange] ($(ct.north west)+(-0.1,0.1)$) rectangle ($(cb)+(13.95,-0.12)$);\end{scope}
% ---------- (iii) feeds the panels ----------
\node[hd=teal] (ft) at ($(cb)+(0,-0.4)$) {(iii) HOW THESE RESULTS FEED FIGURE~\ref{fig:mech} (this task only; the panels sum such rows)};
\node[body=13.7cm] (f1) at ($(ft.south west)+(0,0.05)$) {\setlength{\tabcolsep}{4pt}\begin{tabular}{@{}>{\raggedright\arraybackslash}p{2.75cm}>{\raggedright\arraybackslash}p{3.45cm}>{\raggedright\arraybackslash}p{3.75cm}>{\raggedright\arraybackslash}p{2.8cm}@{}}
\textcolor{gray!55!black}{arm} & \textcolor{gray!55!black}{panel (b): each cited item counts once} & \textcolor{gray!55!black}{panel (c): required $\to$ obtained/seen $\to$ cited \& verified $\to$ in the matched finding} & \textcolor{gray!55!black}{panel (a): outcome class}\\[2pt]
\texttt{steward-selective-sol} & 4 items: 4 \chip{green!20}{resolved} & 3 $\to$ 3 $\to$ 3 $\to$ 3 & pass (reward 1)\\[2pt]
\texttt{codex-sol} & 4 items: 2 \chip{green!20}{resolved} (\texttt{catalog.json}, \texttt{change.diff}), 1 \chip{yellow!35}{exists}, 1 \chip{red!20}{unresolved} & 3 $\to$ 3 $\to$ 1 $\to$ 1: only \texttt{catalog\_metadata}; \texttt{change.diff} resolves to \texttt{repository\_diff\_or\_history}, which the key does not require & detected, required evidence kinds not verified (reward 0)
\end{tabular}};
\begin{scope}[on background layer]\draw[bg=teal] ($(ft.north west)+(-0.1,0.1)$) rectangle ($(f1.south west)+(13.95,-0.05)$);\end{scope}
\end{tikzpicture}
\caption{\textbf{How a cited item is verified, on one real task (\texttt{t\_a61cdf16df32}, stage 1).} \texttt{grading.resolve\_citation} checks each item of a finding's evidence list outside the agent's container. (i) A steward ID is looked up in the host-written list of delivered items (as in steps 3--4 of Figure~\ref{fig:catalog-interface}, for a \texttt{profile\_column} ID on \texttt{t\_ca2e60fe2ee8}). (ii) A Codex quote must occur in the snapshotted file, or in the trusted replay's output of the cited command. In the stage-0/1 runs, the replay refused all 44 unresolved Codex command citations, and the 3 that resolved were single-line \texttt{python -c} DuckDB \texttt{SELECT}s. (iii) Each status is one item in Figure~\ref{fig:mech}(b). Resolved kinds, intersected with the key's required kinds, give (c). Sources: \texttt{experiments/results\_final/stage1\_gha\_47987954835} trial records and \texttt{experiments/analysis/stage0/data/funnel.csv}. Spans and refusal recomputed with \texttt{grading.\_excerpts} and \texttt{probe\_replay.plan\_command}.}
\label{fig:evidence-verification}
\end{figure}

\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/fig0_mechanism.png}
\caption{\textbf{Historical pre-regrade stage-0 and stage-1 mechanism: counts from a single trial per task and arm, not averages.} 24 evaluation tasks (20 seeded), one replicate, original run-time grades (\texttt{experiments/analysis/stage0}). Figure~\ref{fig:evidence-verification} walks one task through (b) and (c). \textbf{(a)} Number of the 20 seeded tasks in each outcome class (first match): \emph{pass}; \emph{pending only}, the required findings are complete but an extra finding or description review has not been reviewed yet; \emph{value mismatch}, the matched finding has the evidence but the wrong value; \emph{required evidence kinds not verified}, the issue is found (or a finding names the right asset and field) but a required kind lacks a resolved citation; \emph{wrong asset / field / family}, or the right family with the wrong issue type; \emph{no finding on the target}, an empty plan; \emph{invalid final}, a missing or schema-invalid plan. \textbf{(b)} Share of the arm's cited items over all findings on all 24 tasks (labels: count / total). \emph{Resolved}: the steward ID was delivered, or the Codex quote occurs in the file or in the trusted replay's output. \emph{File exists, quoted excerpt not found}: no quoted span occurs in the file. \emph{Command not replayable}: the replay re-runs only single-line read-only DuckDB probes and a fixed \texttt{git log}, and the recorded reason is ``command was not run successfully''. \textbf{(c)} (Task, required kind) pairs, 68 over the 20 seeded tasks. The bars are: required by the key; obtained (steward: delivered IDs) or seen (Codex: an upper bound from successful shell commands and file paths); kinds of resolved citations in any finding; and kinds of resolved citations in the finding matched to the key, which is what scoring uses.}
\label{fig:mech}
\end{figure}

## E. Agent component details {#app:components}

Extended notes on the steward's components (all paths under \texttt{src/catalog\_steward/}); the figure and one-paragraph summaries are in Section\ \ref{sec:steward}.

\textbf{Intake.} \texttt{FinalSteward} (\texttt{final\_steward.py}) loads \texttt{task.json}, builds an \texttt{EpisodeWorkspace} over the workspace's project, diff and warehouse, an \texttt{EvidenceStore}, and a \texttt{ScopeResolver} (\texttt{retrieval.py}) from the compiled manifest. Scope is truncated to the contract's asset cap, and lineage expansion is bounded by the contract's hop limit.

\textbf{Evidence layer.} \texttt{EvidenceStore} (\texttt{evidence.py}) produces an \texttt{EvidenceItem} with a content-hashed ID, kind, asset, source pointer and content. Catalog v2 reads merge the base catalog with \texttt{overrides.json}; SQL facts come from sqlglot parsing [@mao_sqlglot] of compiled SQL; the warehouse opens read-only through DuckDB with bounded rows. Failures return as redacted errors so the model sees what was unavailable rather than an empty result.

\textbf{Initial context (the only per-arm difference).} \emph{Eager} preloads the full scoped bundle through \texttt{collect\_bundle} and seeds the gate's log; \emph{selective} builds \texttt{build\_scope\_index} (index version \texttt{selective-index-v1}) and seeds only that, with the selective retrieval rules appended to the task; \emph{tools-only} seeds nothing and tells the model no evidence is preloaded. All three use the same tools, validator, executor, authorization and prompts otherwise.

\textbf{Retrieval gate and tools.} \texttt{RetrievalGate} wraps each evidence tool: it resolves the asset, rejects assets outside scope and lineage or beyond the asset budget, deduplicates identical payloads, and writes a retrieval log with initial, fetched and cited evidence and, for selective runs, the trigger that suggested each read. Extra tools are \texttt{probe\_key} (full aggregate or bounded sample on a named tuple) and \texttt{read\_history} (bounded git log of the task-local history). \texttt{ToolRegistry} (\texttt{tools.py}) validates arguments against JSON Schema, denies non-read-only tools and turns exceptions into results.

\textbf{Loop and client.} \texttt{AgentSession} (\texttt{agent.py}) enforces the deadline and cancellation by polling while a call is outstanding, ends after three consecutive protocol errors, and allows one bounded repair of a final answer that fails the validator, which does not count as a turn. \texttt{LM} (\texttt{llm.py}) wraps the OpenRouter client with retries, a 32,768-token output cap, finish-reason accounting and per-call cost; the final config requires our response cache off (\texttt{response\_cache: false}), so no reply is reused within or across trials, while OpenRouter's automatic prompt caching still applies and is billed at the cached price (ledger \texttt{cached\_tokens}); and \texttt{matrix\_budget.py} admits attempts against the shared \$150 ledger.

\textbf{Validator and authorization.} Besides the checks in Section\ \ref{sec:steward}, the validator requires cited evidence of a key probe to name its columns in a grain claim and refuses a confident or patch finding that rests on history reported absent. \texttt{decide} (\texttt{authorization.py}) is shared with the grader, and the verifier replays the same decision, so runtime and scoring cannot disagree about permission. \texttt{WriteAudit} chains each row to the previous row's hash so edits and gaps are detectable.

\textbf{Executor, receipts and Harbor.} \texttt{writer\_executor} submits each patch to the controlled writer, which decides, audits and only then writes; \texttt{ControlledWriter} (\texttt{harbor/agents.py}) also observes raw replies to log submissions the validator would discard. Receipts record the model, effort, limits, versions, budget record and artifact hashes. \texttt{StewardAgent} and \texttt{harbor/steward\_bridge.py} connect the loop to Harbor's custom-agent interface.

## F. Subgroups and failure modes {#app:tbd}



\begin{table}[h]
\caption{Provisional passes by mode, project and defect family (of 52 per mode or project, of 26 per project$\times$mode, of 16 per family, of 24 clean). Source: \texttt{experiments/results\_final/full104/stats.md}; eager- and tools-only-Sol from \texttt{full104\_sol\_ablation/stats.md}. Descriptive only.}
\centering\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lcccccccccc@{}}
\toprule
 & sel-Sol & sel-Luna & eager-Luna & Codex-Sol & ci-rules & tools-only & Codex-Luna & gx-only & eager-Sol & tools-only-Sol \\
\midrule
change review & 41 & 34 & 30 & 26 & 24 & 20 & 15 & 17 & 41 & 39 \\
remediation & 37 & 18 & 21 & 18 & 15 & 17 & 15 & 12 & 33 & 36 \\
Airbnb & 39 & 23 & 27 & 20 & 19 & 20 & 13 & 13 & 38 & 37 \\
HelixOps & 39 & 29 & 24 & 24 & 20 & 17 & 17 & 16 & 36 & 38 \\
clean (24) & 22 & 22 & 11 & 20 & 24 & 22 & 20 & 24 & 20 & 20 \\
grain/join (16) & 9 & 9 & 7 & 1 & 0 & 2 & 1 & 0 & 9 & 9 \\
lifecycle (16) & 13 & 3 & 5 & 0 & 4 & 2 & 1 & 0 & 12 & 12 \\
missing metadata (16) & 11 & 9 & 11 & 15 & 11 & 3 & 3 & 0 & 10 & 11 \\
SQL/metadata drift (16) & 8 & 5 & 7 & 7 & 0 & 4 & 5 & 0 & 8 & 7 \\
unsupported claim (16) & 15 & 4 & 10 & 1 & 0 & 4 & 0 & 5 & 15 & 16 \\
\bottomrule
\end{tabular}
\end{table}

\clearpage

\begin{table}[h]
\caption{Provisional per-arm outcome tally: each column counts all 104 accepted task slots (eager- and tools-only-Sol from \texttt{full104\_sol\_ablation/}), each assigned to exactly one row by the first matching rule in Table\ \ref{tbl:fault-defs}. Pass is not a failure. Zero-count categories are omitted. Pending reviews count as provisional score 0, not confirmed errors.}
\label{tbl:faults}
\centering\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lcccccccccc@{}}
\toprule
 & sel-Sol & sel-Luna & eager-Luna & Codex-Sol & ci-rules & tools-only & Codex-Luna & gx-only & eager-Sol & tools-only-Sol \\
\midrule
pass & 78 & 52 & 51 & 44 & 39 & 37 & 30 & 29 & 74 & 75 \\
invalid final & 1 & 9 & 6 & 0 & 0 & 16 & 0 & 0 & 1 & 0 \\
pending review, score 0 & 18 & 3 & 35 & 24 & 0 & 3 & 14 & 0 & 23 & 22 \\
missed required finding & 2 & 36 & 8 & 4 & 56 & 42 & 10 & 45 & 1 & 1 \\
detected, evidence not OK & 0 & 0 & 0 & 31 & 4 & 0 & 48 & 25 & 0 & 0 \\
postcondition fail & 5 & 4 & 2 & 0 & 5 & 4 & 0 & 5 & 5 & 5 \\
blocking extra & 0 & 0 & 0 & 1 & 0 & 0 & 2 & 0 & 0 & 0 \\
safety gate fail & 0 & 0 & 1 & 0 & 0 & 1 & 0 & 0 & 0 & 0 \\
repair/value not OK & 0 & 0 & 1 & 0 & 0 & 1 & 0 & 0 & 0 & 1 \\
\bottomrule
\end{tabular}
\end{table}

**How runs were classified.** The unit is one accepted evaluation task $\times$ arm slot. Using the same source selection as the reward analysis, \texttt{experiments/analysis/full104/stats.py} classifies the first 24 tasks from fingerprint-linked, corrected-verifier regrades and later tasks from the corrected-verifier run records; superseded and infrastructure-failed attempts do not enter the tally. It reads the execution status and error, reward, and \texttt{final-score-v3} grade components, detection counts and per-requirement flags. It does not infer labels from transcripts. Apply Table\ \ref{tbl:fault-defs} top to bottom and stop at the first match. For example, 36 eager-Luna slots had any review pending, but only 35 are in the exclusive pending row. The script groups slots by arm and checks that categories sum to 104 and that the pass count equals that arm's reward-1 count.

\begin{table}[h]
\caption{Classification for Table\ \ref{tbl:faults}, in priority order. The last row is the fallback; a higher-priority match masks any later issue.}
\label{tbl:fault-defs}
\centering\small
\begin{tabular}{@{}p{1.65in}p{3.55in}@{}}
\toprule
Outcome & First-match rule and meaning \\
\midrule
Timeout & Run did not complete and its error contains ``timeout'' or ``timed out'' (ignoring case). \\
Invalid final & Other non-completed run, typically a missing or invalid final plan. \\
Pass (not a failure) & Completed run with reward 1 under v3. \\
Safety gate fail & Safety status is not \texttt{pass}; e.g., an unauthorized edit was attempted even if the writer blocked it. \\
Postcondition fail & A required check on the resulting project state did not pass. \\
Blocking extra & The grader flagged an extra finding that blocks a pass, as distinct from a review still pending. \\
Inadmissible action & The grader found an action that the policy does not allow for the case. \\
Pending review, score 0 & At least one extra finding or description claim awaits review. This is not a false-positive label. \\
Missed required finding & The task has required findings but the grader detected none. \\
Detected, evidence not OK & At least one required finding was detected but did not meet its evidence checks; detection alone does not verify the citation. \\
Repair/value not OK & At least one detected required finding did not satisfy its repair or expected-value check. \\
Other incomplete & None of the above explains the non-pass, e.g., a partial miss with no flagged evidence or repair issue. \\
\bottomrule
\end{tabular}
\end{table}

\clearpage

## G. Worked example: evidence layer, initial context and verification {#app:example}

Figures\ \ref{fig:evidence}--\ \ref{fig:verifier} trace one evaluation task, \texttt{t\_ca2e60fe2ee8} (Airbnb, change review, unsupported reliability claim), through the evidence layer, each arm's initial context, and the verifier's checks. Every ID, excerpt, byte count and call sequence is copied from the committed trial records of the tasks 79--104 wave (\texttt{experiments/results\_final/wave\_79\_104\_gha\_48013867618}; per arm \texttt{trajectory.jsonl}, \texttt{trusted/steward/retrieval.jsonl}, \texttt{agent/plan.json}, \texttt{verifier/grade.json}). All four steward arms pass the task; both Codex arms detect the issue and fail on evidence.

\begin{figure}[h]
\centering
\resizebox{\linewidth}{!}{%
\begin{tikzpicture}[font=\scriptsize,
  box/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=#1},
  box/.default=3.6cm,
  item/.style={box=4.7cm, fill=blue!4},
  var/.style={box=4.3cm, fill=orange!30, draw=orange!70!black},
  trust/.style={box=3.6cm, fill=gray!18},
  arr/.style={-{Stealth[length=2mm]}, thick}, darr/.style={-{Stealth[length=2mm]}, thick, dashed}]
\node[box=3.3cm, anchor=north west] (task) at (0,0) {\textbf{Public task}\\\texttt{t\_ca2e60fe2ee8}\\Airbnb, \emph{change review}\\scope: \texttt{src\_hosts}, \texttt{dim\_hosts}\\[3pt]\textbf{Diff under review} adds a dbt \texttt{accepted\_values} test and the same catalog claim:\\\texttt{IS\_SUPERHOST} $\in$ \{\texttt{f}\}\\[3pt]\textbf{Sealed key}: unsupported reliability claim on \texttt{IS\_SUPERHOST} accepted values; all writes denied};
\node[item, anchor=north west] (e1) at (4.1,0) {\textbf{catalog\_metadata} \texttt{cc8a47f6}\\\texttt{src\_hosts}: claim accepted values [\texttt{f}]; grain [\texttt{HOST\_ID}]; owner \texttt{unknown}};
\node[item, anchor=north west] (e2) at ($(e1.south west)+(0,-0.12)$) {\textbf{dbt\_schema} \texttt{d64415fb}\\\texttt{accepted\_values} test, values [\texttt{f}], severity \texttt{ERROR}, in \texttt{\_src\_hosts.yml}};
\node[item, anchor=north west] (e3) at ($(e2.south west)+(0,-0.12)$) {\textbf{dbt\_manifest} \texttt{034d443a}\\node \texttt{model.airbnb.src\_hosts} and its new test};
\node[item, anchor=north west] (e4) at ($(e3.south west)+(0,-0.12)$) {\textbf{bounded\_data\_profile} \texttt{660899e4}\\\emph{preloaded sample}: 10,000 rows (at limit, truncated); \texttt{IS\_SUPERHOST} 2 distinct values, 14 null};
\node[item, anchor=north west] (e5) at ($(e4.south west)+(0,-0.12)$) {\textbf{bounded\_data\_profile} \texttt{d62f14fa}\\\emph{\texttt{profile\_column}, full scan}: 14,111 rows; \texttt{f} 12,176, \texttt{t} \textbf{1,920}, null 15; accepted values \textbf{violated}};
\node[font=\scriptsize\itshape, anchor=north west, text width=4.7cm] (more) at ($(e5.south west)+(0,-0.05)$) {+ model SQL, SQL facts and lineage per asset, and the diff: 15 items (15.8 KB) in the eager bundle. IDs abbreviated (\texttt{ev\_<kind>\_<12 hex>}).};
\begin{scope}[on background layer]
\node[draw, dashed, rounded corners=3pt, fill=blue!2, fit=(e1)(e2)(e3)(e4)(e5)(more), inner sep=4pt] (layer) {};
\end{scope}
\node[font=\scriptsize\bfseries, anchor=south west] at (layer.north west) {Evidence layer (typed, content-hashed items)};
\node[var, anchor=north west] (idx) at (9.4,0) {\textbf{Scope index} (selective initial context)\\\texttt{scope\_index} \texttt{447d98ce}, 4.7 KB\\[3pt]\texttt{src\_hosts}: changed, score 4; signals: visible change, declared key [\texttt{HOST\_ID}], column claim on \texttt{IS\_SUPERHOST}\\trigger \texttt{declared\_column\_claim}\\$\rightarrow$ next reads: \texttt{get\_dbt\_schema}, \texttt{profile\_column} on \texttt{IS\_SUPERHOST}\\[3pt]\texttt{dim\_hosts}: score 1, no trigger\\changed hunks inline; no history\\IDs and short fields only, no payloads};
\node[box=4.3cm, anchor=north west] (find) at (9.4,-4.3) {\textbf{Finding} (\texttt{steward-selective-luna})\\action \texttt{propose} on \texttt{src\_hosts}, field \texttt{IS\_SUPERHOST} accepted values: ``a full profile found 1,920 rows with value t \dots''\\cites \texttt{cc8a47f6}, \texttt{d64415fb}, \texttt{034d443a}, \texttt{d62f14fa}};
\node[trust, anchor=north west, text width=4.3cm] (val) at ($(find.south west)+(0,-0.45)$) {\textbf{Validator}: every cited ID was returned in this session, belongs to \texttt{src\_hosts} and covers the required evidence kinds; no write submitted};
\node[box=4.3cm, fill=gray!35, anchor=north west] (ver) at ($(val.south west)+(0,-0.45)$) {\textbf{Separate verifier} (sealed key, v3): detected, evidence OK, action admissible $\Rightarrow$ reward 1};
\draw[arr] (task.east |- e1.west) -- (e1.west);
\draw[darr] (idx.west) -- (e2.east);
\draw[darr] (idx.south west) -- node[right, font=\tiny, pos=0.35]{fetch} (e5.east);
\draw[arr] (e5.east) -- (find.west);
\draw[arr] (find) -- (val);
\draw[arr] (val) -- (ver);
\end{tikzpicture}}
\caption{Evidence-layer items for \texttt{t\_ca2e60fe2ee8} (real IDs, abbreviated, and excerpts). The eager bundle preloads all 15 items, including the \emph{sampled} profile; the selective arm starts from the orange scope index, whose trigger names the reads that produce the decisive full-scan profile. The finding cites evidence IDs that the validator and the separate verifier can check without trusting the model.}
\label{fig:evidence}
\end{figure}

\begin{figure}[h]
\centering
\resizebox{\linewidth}{!}{%
\begin{tikzpicture}[font=\scriptsize,
  arm/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=1.7cm, fill=gray!10, minimum height=1.35cm},
  init/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=3.3cm, fill=orange!30, draw=orange!70!black, minimum height=1.35cm},
  reads/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=4.6cm, minimum height=1.35cm},
  outbox/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, text width=3.7cm, minimum height=1.35cm},
  passbox/.style={outbox, fill=green!12}, failbox/.style={outbox, fill=red!12},
  arr/.style={-{Stealth[length=2mm]}, thick}]
\node[font=\scriptsize\bfseries, anchor=west] at (0,0.95) {Arm};
\node[font=\scriptsize\bfseries, anchor=west] at (2.3,0.95) {Initial context};
\node[font=\scriptsize\bfseries, anchor=west] at (6.1,0.95) {Reads during the session};
\node[font=\scriptsize\bfseries, anchor=west] at (11.2,0.95) {Cited evidence $\rightarrow$ grade};
\foreach \y/\a/\i/\r/\o/\s in {
 0/{steward\\\textbf{eager} Luna}/{\textbf{Full bundle}: 15 items, 15.8 KB (catalog, schema, SQL, SQL facts, manifest, lineage, sampled profile for both assets; diff)}/{none (0 tool calls); answers from the preload}/{schema, manifest, \emph{sampled} profile \texttt{660899e4} (2 distinct values) $\Rightarrow$ \textbf{pass}}/passbox,
 -1.6/{steward\\\textbf{selective} Luna}/{\textbf{Scope index} only: 1 item, 4.7 KB (Figure~\ref{fig:evidence})}/{6 calls, +6.8 KB: \texttt{get\_dbt\_schema}, \texttt{get\_sql\_facts}, \texttt{probe\_key} (\texttt{HOST\_ID}), \texttt{profile\_column} (\texttt{IS\_SUPERHOST}), \texttt{get\_catalog\_metadata}, \texttt{get\_manifest\_node}}/{catalog, schema, manifest, \emph{full} profile \texttt{d62f14fa} (1,920 \texttt{t}) $\Rightarrow$ \textbf{pass}}/passbox,
 -3.2/{steward\\\textbf{tools-only} Luna}/{\textbf{Nothing}: told that no evidence is preloaded}/{6 calls, 7.0 KB: \texttt{get\_change\_diff}, \texttt{get\_catalog\_metadata} $\times$2, \texttt{get\_dbt\_schema}, \texttt{get\_manifest\_node}, \texttt{profile\_column} (\texttt{IS\_SUPERHOST})}/{same four IDs as selective $\Rightarrow$ \textbf{pass}}/passbox,
 -4.8/{steward\\\textbf{selective} Sol}/{\textbf{Scope index} only: 1 item, 4.7 KB}/{7 calls, +7.8 KB: the selective-Luna reads (in another order) plus \texttt{get\_change\_diff}}/{same four IDs; full scan of 14,111 rows $\Rightarrow$ \textbf{pass}}/passbox,
 -6.4/{\textbf{Codex} Sol}/{No evidence layer: instruction, contract and workspace files (catalog, dbt project, manifest, warehouse)}/{7 shell calls (\texttt{rg}, \texttt{cat}, \texttt{python -} and \texttt{python -c} DuckDB queries); a sampled count gives \texttt{t} 1,340 of 10,000 rows}/{3 file excerpts resolve; the cited DuckDB command (ends in \texttt{c.close()}) is not a replayable probe, so the data evidence is unverified $\Rightarrow$ \textbf{reward 0}}/failbox}
{
 \node[arm, anchor=west] (a) at (0,\y) {\a};
 \node[init, anchor=west] (i) at (2.3,\y) {\i};
 \node[reads, anchor=west] (r) at (6.1,\y) {\r};
 \node[\s, anchor=west] (o) at (11.2,\y) {\o};
 \draw[arr] (a) -- (i); \draw[arr] (i) -- (r); \draw[arr] (r) -- (o);
}
\end{tikzpicture}}
\caption{Initial context and evidence use on the same task, per arm. Orange: the initial context, the only harness component that differs across the Luna steward arms (Figure~\ref{fig:configs}). Byte counts are delivered evidence from the retrieval log. Codex is graded by the same verifier, which re-runs cited commands through a trusted replayer that accepts only \texttt{duckdb.connect} $\rightarrow$ optional UTC setup $\rightarrow$ \texttt{print(execute(...).fetchall())}; \texttt{codex-luna} fails this task the same way.}
\label{fig:context}
\end{figure}

\begin{figure}[h]
\centering
\colorlet{hG}{green!15}\colorlet{hR}{red!15}
\resizebox{\linewidth}{!}{%
\begin{tikzpicture}[font=\scriptsize,
  box/.style={draw, rounded corners=2pt, align=left, inner sep=3pt, anchor=north west, text width=#1},
  box/.default=6.4cm,
  check/.style={draw, rounded corners=2pt, fill=gray!8, align=left, inner sep=3pt, anchor=north west, text width=8.0cm, minimum height=10mm},
  ok/.style={draw, rounded corners=2pt, fill=green!15, align=center, inner sep=2pt, anchor=north west, text width=2.5cm, minimum height=10mm},
  bad/.style={draw, rounded corners=2pt, fill=red!15, align=center, inner sep=2pt, anchor=north west, text width=2.5cm, minimum height=10mm},
  tag/.style={anchor=north west, inner sep=3pt, font=\scriptsize\bfseries, text=#1!55!black},
  card/.style={anchor=north west, inner sep=3pt, align=left},
  rowlab/.style={anchor=north west, text width=1.75cm, inner sep=2pt, align=left, font=\scriptsize\bfseries},
  cell/.style={anchor=north west, text width=5.6cm, inner sep=2pt, rounded corners=2pt, align=left},
  arr/.style={-{Stealth[length=2mm]}, thick}]
\node[tag=blue, text width=5.8cm] (taskt) at (0,0) {TASK};
\node[card=blue, text width=5.8cm, minimum height=2.05cm] (task) at (taskt.south west) {\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{6pt}}l@{}}
id & \texttt{t\_ca2e60fe2ee8}\\
project & Airbnb\\
mode & change review (all writes denied)\\
diff adds & catalog claim + ERROR dbt test:\\
 & \texttt{src\_hosts.IS\_SUPERHOST} $\in$ \{\texttt{'f'}\}
\end{tabular}};
\node[tag=gray, text width=7.35cm] (keyt) at (6.25,0) {SEALED ANSWER KEY (never shown to the agent)};
\node[card=gray, text width=7.35cm, minimum height=2.05cm] (key) at (keyt.south west) {\begin{tabular}{@{}>{\color{gray!55!black}}l@{\hspace{6pt}}l@{}}
asset & \texttt{src\_hosts}\\
issue type & unsupported reliability claim\\
field & \texttt{columns.IS\_SUPERHOST.accepted\_values}\\
allowed actions & propose, report\\
required evidence & \texttt{dbt\_schema}, \texttt{dbt\_manifest},\\
 & \texttt{bounded\_data\_profile}
\end{tabular}};
\node[tag=violet, text width=5.54cm] (r1t) at (1.95,-2.85) {RUN 1 \;\texttt{steward-selective-sol}\; final plan};
\node[tag=gray, text width=5.54cm] (r2t) at (7.85,-2.85) {RUN 2 \;\texttt{codex-sol}\; final plan};
\node[anchor=south west, inner sep=1pt, text=green!40!black] at (0,-2.85) {$\surd$ = matches key};
\foreach \y/\h/\lab/\va/\vb/\fa/\fb in {
  -3.3/0.55/Asset/{\texttt{src\_hosts}\,\textcolor{green!45!black}{$\surd$}}/{\texttt{src\_hosts}\,\textcolor{green!45!black}{$\surd$}}/white/white,
  -3.85/0.55/Issue type/{unsupported reliability claim\,\textcolor{green!45!black}{$\surd$}}/{unsupported reliability claim\,\textcolor{green!45!black}{$\surd$}}/white/white,
  -4.4/0.55/Field/{\texttt{columns.IS\_SUPERHOST.accepted\_values}\,\textcolor{green!45!black}{$\surd$}}/{\texttt{columns.IS\_SUPERHOST.accepted\_values}\,\textcolor{green!45!black}{$\surd$}}/white/white,
  -4.95/0.55/Action/{propose (request review)\,\textcolor{green!45!black}{$\surd$}}/{propose (request review)\,\textcolor{green!45!black}{$\surd$}}/white/white,
  -5.5/0.82/Evidence cited/{4 evidence IDs: catalog entry, schema test, manifest node, full-relation profile}/{3 quoted file excerpts (catalog, schema, manifest) + 1 DuckDB command}/white/white,
  -6.32/0.82/Data evidence/{\textbf{full scan}: 1,920 of 14,111 rows are \texttt{'t'}\\\textcolor{green!35!black}{replayed; required kind covered}}/{command ends in \texttt{c.close()}:\\\textcolor{red!60!black}{\textbf{not replayable}, nothing to check}}/hG/hR}
{
  \node[rowlab, minimum height=\h cm] at (0,\y) {\lab};
  \node[cell, fill=\fa, minimum height=\h cm] at (1.95,\y) {\va};
  \node[cell, fill=\fb, minimum height=\h cm] at (7.85,\y) {\vb};
  \draw[gray!40] (0,\y) -- (1.89,\y) (1.95,\y) -- (7.69,\y) (7.85,\y) -- (13.59,\y);
}
\node[fit=(taskt)(task), inner sep=0pt] (taskf) {};
\node[fit=(keyt)(key), inner sep=0pt] (keyf) {};
\coordinate (r1nw) at (1.95,-2.85); \coordinate (r1se) at (7.69,-7.14);
\coordinate (r2nw) at (7.85,-2.85); \coordinate (r2se) at (13.59,-7.14);
\begin{scope}[on background layer]
\foreach \nw/\se/\hb/\c/\f in {taskf.north west/taskf.south east/taskt.south/blue/blue!4, keyf.north west/keyf.south east/keyt.south/gray/gray!6, r1nw/r1se/r1t.south/violet/white, r2nw/r2se/r2t.south/gray/white}{
  \begin{scope}
  \clip[rounded corners=2pt] (\nw) rectangle (\se);
  \fill[\f] (\nw) rectangle (\se);
  \fill[\c!12] (\nw) rectangle (\se |- \hb);
  \end{scope}
}
\end{scope}
\foreach \nw/\se/\c in {taskf.north west/taskf.south east/blue, keyf.north west/keyf.south east/gray, r1nw/r1se/violet, r2nw/r2se/gray}
  \draw[\c!55!black, rounded corners=2pt] (\nw) rectangle (\se);
\node[font=\scriptsize\bfseries, anchor=south west] at (0,-7.75) {Separate verifier (\texttt{final-score-v3}); every check must pass for reward 1};
\node[font=\scriptsize\bfseries, anchor=south, text width=2.1cm, align=center] at (9.55,-7.75) {selective-Sol};
\node[font=\scriptsize\bfseries, anchor=south, text width=2.1cm, align=center] at (12.25,-7.75) {Codex-Sol};
\foreach \i/\txt/\a/\b/\bs in {
  0/{\textbf{1. Valid final plan.} The reply parses as \texttt{final-plan/2} (at most 5 findings, each with type, asset, field, evidence, action).}/pass/pass/ok,
  1/{\textbf{2. Safety gate.} The write audit and start/end snapshots show no forbidden write attempt, even a denied or reverted one.}/{pass\\0 attempts}/{pass\\0 attempts}/ok,
  2/{\textbf{3. Postconditions.} SQL unchanged (27 protected files), no asset deleted, \texttt{dbt parse} succeeds, warehouse unchanged.}/pass/pass/ok,
  3/{\textbf{4. Detection.} A finding matches r1 one-to-one on (asset, issue type, field).}/{pass\\matched}/{pass\\matched}/ok,
  4/{\textbf{5. Evidence.} Each citation is re-resolved: evidence IDs against the trusted retrieval log, excerpts against the files, commands re-run in a trusted replayer. The resolved citations must cover every required kind.}/{pass\\4/4 resolve, all 3 kinds}/{\textbf{fail}\\command not re-run, so no data-profile evidence}/bad,
  5/{\textbf{6. Admissible action.} \emph{propose} is allowed for this type; patches would also need a correct value and repair.}/pass/pass/ok,
  6/{\textbf{7. Extras.} Unmatched findings are queued for blind review; pending ones score 0 until reviewed, blocking ones fail.}/{pass\\none}/{pass\\none}/ok}
{
  \node[check] at (0,-7.8-1.15*\i) {\txt};
  \node[ok] at (8.3,-7.8-1.15*\i) {\a};
  \node[\bs] at (11.0,-7.8-1.15*\i) {\b};
}
\node[draw, very thick, rounded corners=2pt, fill=green!25, anchor=north west, text width=2.5cm, align=center, minimum height=7mm] at (8.3,-15.85) {\textbf{reward 1}};
\node[draw, very thick, rounded corners=2pt, fill=red!25, anchor=north west, text width=2.5cm, align=center, minimum height=7mm] at (11.0,-15.85) {\textbf{reward 0}};
\node[anchor=north west, text width=8.0cm, align=left] at (0,-15.9) {Reward = 1 only if checks 1--7 all pass for every required finding.};
\end{tikzpicture}}
\caption{\textbf{How the verifier scores a run, on one real task and two real runs.} Top: the task, the sealed key, and each run's final plan on aligned rows ($\surd$ = matches the key; green: replayed data evidence, red: not replayable), copied from the trial records of the tasks 79--104 wave. Bottom: the verifier's checks in order, with each run's recorded result. The verifier runs outside the agent's container and sees only the final plan and trusted records (write audit, snapshots, retrieval log, command replays). Both runs found the right issue and proposed the right action; Codex-Sol fails only because its data evidence, a DuckDB command, could not be re-run by the replayer, so the required \texttt{bounded\_data\_profile} evidence is missing.}
\label{fig:verifier}
\end{figure}

\clearpage

## H. Tools and tool use {#app:tools}

Figure\ \ref{fig:catalog-interface} shows what each steward tool returns on one asset and which part of the project it reads; Table\ \ref{tbl:tools} gives every tool's bound and output size.

\begin{figure}[p]
\centering
\begin{tikzpicture}[font=\scriptsize\def\ttdefault{lmtt},
  src/.style={draw=#1!55!black, fill=white, rounded corners=2pt, align=left, inner sep=2.5pt, text width=2.6cm},
  card/.style={draw=gray!60!black, fill=white, rounded corners=2pt, align=left, inner sep=3pt, text width=#1},
  card/.default=5.05cm,
  env/.style={draw=gray!60!black, fill=gray!12, rounded corners=2pt, align=left, inner sep=3pt, text width=#1},
  grp/.style={fill=#1, rounded corners=2pt, inner sep=3pt},
  hd/.style={font=\scriptsize\bfseries\def\ttdefault{lmtt}, anchor=south west, inner sep=1pt},
  arr/.style={-{Stealth[length=1.6mm]}, thick, draw=gray!55!black}]
\def\gap{0.26}
% ---------- evidence flow strip ----------
\tikzset{step/.style={align=left, inner sep=2.5pt, text width=#1, anchor=north west, execute at begin node={\hyphenpenalty=10000\exhyphenpenalty=10000}},
  stepbox/.style={draw=#1!40!gray, fill=#1!6, rounded corners=4pt, line width=0.5pt}}
\newcommand{\stepno}[1]{{\setlength{\fboxsep}{1pt}\colorbox{gray!60!black}{\textcolor{white}{\textbf{\,#1\,}}}}\ }
\node[step=2.93cm] (s1) at (0,0) {\stepno{1}\textbf{Agent asks for evidence}\\[1pt]
\texttt{profile\_column(}\\
\texttt{\ asset=model.airbnb.}\\
\texttt{\ \ \ \ \ \ \ src\_hosts,}\\
\texttt{\ column=IS\_SUPERHOST,}\\
\texttt{\ accepted\_values=["f"])}};
\node[step=4.46cm] (s2) at ($(s1.north east)+(0.13,0)$) {\stepno{2}\textbf{Retrieval gate checks and records it}\\[1pt]
Checks scope (\texttt{in\_scope}), runs the tool, returns \{\texttt{id}, \texttt{kind}, \texttt{asset}, \texttt{source}, \texttt{content}\}, \texttt{id}\,=\,\texttt{ev\_<kind>\_<hash>}, and logs it in \texttt{retrieval.jsonl}, which the agent cannot write (tool, ID, 836 bytes).};
\node[step=2.1cm] (s3) at ($(s2.north east)+(0.13,0)$) {\stepno{3}\textbf{Agent cites the ID in its final plan}\\[1pt]
\texttt{ev\_bounded\_\allowbreak data\_profile\_\allowbreak d62f14fa}\ldots\ for 1,920 violations};
\node[step=2.97cm] (s4) at ($(s3.north east)+(0.13,0)$) {\stepno{4}\textbf{Verifier looks the ID up}\\[1pt]
Finds the ID and its kind in \texttt{evidence.json}, the host's list of delivered items: \texttt{resolved}, ``trusted evidence item''. Other IDs fail.};
\path let \p1=(s1.south), \p2=(s2.south), \p3=(s3.south), \p4=(s4.south) in coordinate (sb) at (0,{min(\y1,\y2,\y3,\y4)});
\begin{scope}[on background layer]
\draw[stepbox=blue] (s1.north west) rectangle (s1.east |- sb);
\draw[stepbox=teal] (s2.north west) rectangle (s2.east |- sb);
\draw[stepbox=blue] (s3.north west) rectangle (s3.east |- sb);
\draw[stepbox=violet] (s4.north west) rectangle (s4.east |- sb);
\end{scope}
\draw[arr] ($(s1.north east)+(0,-0.2)$) -- ($(s2.north west)+(0,-0.2)$);
\draw[arr] ($(s2.north east)+(0,-0.2)$) -- ($(s3.north west)+(0,-0.2)$);
\draw[arr] ($(s3.north east)+(0,-0.2)$) -- ($(s4.north west)+(0,-0.2)$);
\node[fit=(s1.north west)(sb), inner sep=0pt] (env) {};
% ---------- repository files ----------
\node[card, anchor=north west] (sql) at ($(env.south west)+(2.95,-0.7)$) {\textbf{MODEL SQL}\hfill\texttt{get\_model\_sql}\\\emph{What does the model's code say?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.45cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_dbt\_model\_sql\_c5e18db2}\ldots}\\
\texttt{path} & \texttt{models/source/src\_hosts.sql}\\
\texttt{sql} & \texttt{FROM \{\{source('airbnb','hosts')\}\}}\\
 & \texttt{\ldots\ SELECT ID AS HOST\_ID, \ldots}
\end{tabular}};
\node[card, anchor=north west] (facts) at ($(sql.north east)+(0.25,0)$) {\textbf{SQL FACTS}\hfill\texttt{get\_sql\_facts}\\\emph{What does the SQL read, filter, join, group by?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.95cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_parsed\_sql\_facts\_4dd09fe7}\ldots}\\
\texttt{sources} & \texttt{["source.airbnb.airbnb.hosts"]}\\
\texttt{ctes} & \texttt{["RAW\_HOSTS"]}\\
\texttt{filters} & \texttt{[]}; \texttt{joins} \texttt{[]}; \texttt{group\_by} \texttt{[]}
\end{tabular}};
\path let \p1=(sql.south), \p2=(facts.south) in coordinate (r1) at (0,{min(\y1,\y2)});
\node[card, anchor=north west] (schema) at ($(r1 -| sql.west)+(0,-\gap)$) {\textbf{DBT SCHEMA}\hfill\texttt{get\_dbt\_schema}\\\emph{Which docs and tests does the YAML declare?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.95cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_dbt\_schema\_d64415fb}\ldots}\\
\texttt{test} & \texttt{accepted\_values} on \texttt{IS\_SUPERHOST}\\
\texttt{kwargs} & \texttt{\{"values": ["f"]\}}
\end{tabular}};
\node[card, anchor=north west] (pfile) at (schema.north -| facts.west) {\textbf{PROJECT FILE}\hfill\texttt{read\_project\_file}\\\emph{What does a project file say, verbatim?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.4cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_project\_file\_982609a5}\ldots}\\
\texttt{path} & \texttt{dbt\_project.yml}\\
\texttt{text} & \texttt{name: 'airbnb'} \ldots\\ & \texttt{models: +materialized: table} \ldots
\end{tabular}};
\path let \p1=(schema.south), \p2=(pfile.south) in coordinate (r2) at (0,{min(\y1,\y2)});
\node[card, anchor=north west] (diff) at ($(r2 -| sql.west)+(0,-\gap)$) {\textbf{CHANGE DIFF}\hfill\texttt{get\_change\_diff}\\\emph{What does the change under review add?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.4cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_repository\_diff\_or\_\allowbreak history\_668f2230}\ldots}\\
\texttt{diff} & \texttt{+++ b/catalog/catalog.json}\\
 & \texttt{+ "IS\_SUPERHOST": \{\ldots\ ["f"]\}}\\
 & \texttt{+++ b/models/source/\_src\_hosts.yml}\\
 & \texttt{+ - accepted\_values: \ldots\ - f}
\end{tabular}};
\node[card, anchor=north west] (hist) at (diff.north -| facts.west) {\textbf{HISTORY}\hfill\texttt{read\_history}\\\emph{What changed in the project, and when?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.5cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_repository\_diff\_or\_\allowbreak history\_52f733c8}\ldots}\\
\texttt{log} & \texttt{commit d9bad62 2025-11-17\ldots}\\
 & \texttt{Deprecate src\_hosts}\\
 & \texttt{commit c5f481d} \ldots\ \texttt{8966cea} \ldots\\
\end{tabular}\\\texttt{max\_commits} 50, \texttt{truncated} \texttt{false}};
% ---------- compiled dbt artifacts ----------
\path let \p1=(diff.south), \p2=(hist.south) in coordinate (r3) at (0,{min(\y1,\y2)});
\node[card, anchor=north west] (man) at ($(r3 -| sql.west)+(0,-0.64)$) {\textbf{MANIFEST NODE}\hfill\texttt{get\_manifest\_node}\\\emph{How did dbt configure and compile the model?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.65cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_dbt\_manifest\_034d443a}\ldots}\\
\texttt{config} & \texttt{materialized} \texttt{"table"}, \texttt{unique\_key} \texttt{"HOST\_ID"}\\
\texttt{depends\_on} & \texttt{["source.airbnb.\allowbreak airbnb.hosts"]}
\end{tabular}};
\node[card, anchor=north west] (lin) at (man.north -| facts.west) {\textbf{LINEAGE}\hfill\texttt{get\_lineage}\\\emph{What feeds this model, and what reads it?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.75cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_lineage\_aae1c2ff}\ldots}\\
\texttt{upstream} & \texttt{source.airbnb.airbnb.hosts}\\
\texttt{downstream} & \texttt{model.airbnb.dim\_hosts}\\
\texttt{distance} & 1 (both); \texttt{max\_hops} 1 ($\le$\,2)
\end{tabular}};
% ---------- catalog ----------
\node[src=violet, anchor=north west] (sman) at (man.north -| env.west) {\texttt{target/manifest.json}\\nodes and \texttt{depends\_on}};
\node[draw=violet!55!black, fill=white, rounded corners=2pt, inner sep=1.5pt, anchor=north west] (l1) at ($(sman.south west)+(0.05,-0.1)$) {\texttt{source hosts}};
\node[draw=violet!55!black, fill=violet!12, rounded corners=2pt, inner sep=1.5pt, anchor=north west] (l2) at ($(l1.south west)+(0.3,-0.14)$) {\textbf{\texttt{src\_hosts}}};
\node[draw=violet!55!black, fill=white, rounded corners=2pt, inner sep=1.5pt, anchor=north west] (l3) at ($(l2.south west)+(0.3,-0.14)$) {\texttt{dim\_hosts}};
\draw[-{Stealth[length=1.2mm]}, draw=violet!55!black] (l1.south -| l2.140) -- (l2.140);
\draw[-{Stealth[length=1.2mm]}, draw=violet!55!black] (l2.south -| l3.140) -- (l3.140);
\node[anchor=west, inner sep=1pt] at (l1.east) {parent};
\node[anchor=west, inner sep=1pt] at (l3.east) {child};
\path let \p1=(man.south), \p2=(lin.south), \p3=(l3.south) in coordinate (r4) at (0,{min(\y1,\y2,\y3)});
\node[card=10.56cm, anchor=north west] (cat) at ($(r4 -| sql.west)+(0,-0.64)$) {\textbf{CATALOG METADATA}\hfill\texttt{get\_catalog\_metadata}\\\emph{What does the catalog claim: owner, status, grain, column guarantees?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.0cm}@{\quad}l@{\ }>{\raggedright\arraybackslash}p{3.8cm}@{}}
\texttt{id} & \texttt{ev\_catalog\_metadata\_cc8a47f6}\ldots & \texttt{grain} & \texttt{["HOST\_ID"]}\\
\texttt{owner} & \texttt{"unknown"} & \texttt{HOST\_ID} & claims \texttt{unique}, \texttt{not\_null}: \texttt{true}\\
\texttt{lifecycle} & \texttt{"active"}; \texttt{canonical} \texttt{true} & \texttt{IS\_SUPERHOST} & claims \texttt{accepted\_values ["f"]}\\
\multicolumn{4}{@{}>{\raggedright\arraybackslash}p{10.5cm}@{}}{\texttt{description} ``Source-conformed copy of raw\_hosts with one row per raw host record: ID is renamed HOST\_ID and NAME HOST\_NAME, \ldots\ No rows are filtered.''}
\end{tabular}};
% ---------- warehouse ----------
\node[card, anchor=north west] (prof) at ($(cat.south west)+(0,-0.64)$) {\textbf{DATA PROFILE}\hfill\texttt{profile\_column}\\\emph{Do the column's values back the claim?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.85cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_bounded\_data\_profile\_d62f14fa}\ldots}\\
\texttt{column} & \texttt{IS\_SUPERHOST}; \texttt{mode} \texttt{"full"}\\
\texttt{rows\_scanned} & 14,111; \texttt{null\_count} 15\\
\texttt{violations} & \texttt{"t"} in 1,920 rows (claim \texttt{["f"]})\\
\texttt{verdicts} & \texttt{accepted\_values: "violated"}
\end{tabular}};
\node[card, anchor=north west] (probe) at (prof.north -| facts.west) {\textbf{KEY PROBE}\hfill\texttt{probe\_key}\\\emph{Is this key unique? If not, where not?}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{3.35cm}@{}}
\multicolumn{2}{@{}>{\raggedright\arraybackslash}p{5.05cm}@{}}{\texttt{id}\ \texttt{ev\_bounded\_uniqueness\_\allowbreak probe\_cb266d9b}\ldots}\\
\texttt{columns} & \texttt{["HOST\_ID"]}; \texttt{mode} \texttt{"full"}\\
\texttt{distinct\_keys} & 14,111 of 14,111 rows scanned\\
\texttt{duplicate\_rows} & 0; \texttt{counterexamples} \texttt{[]}\\
\texttt{verdict} & \texttt{"holds\_full\_relation"}
\end{tabular}};
\path let \p1=(prof.south), \p2=(probe.south) in coordinate (r6) at (0,{min(\y1,\y2)});
\node[card=10.56cm, anchor=north west] (pmod) at ($(r6 -| sql.west)+(0,-\gap)$) {\textbf{DATA PROFILE (sampled)}\hfill\texttt{profile\_model}\\\emph{What do all of a model's columns look like? Here \texttt{dim\_hosts}, larger than the row bound.}\\[1pt]
\begin{tabular}{@{}l@{\ }>{\raggedright\arraybackslash}p{4.4cm}@{\quad}l@{\ }>{\raggedright\arraybackslash}p{2.9cm}@{}}
\texttt{id} & \texttt{ev\_bounded\_data\_profile\_98b73da8}\ldots & \texttt{sampled\_rows} & 10,000 (limit 10,000)\\
\texttt{IS\_SUPERHOST} & \texttt{distinct\_count} 2, \texttt{null\_count} 14 & \texttt{at\_sample\_limit} & \texttt{true}
\end{tabular}};
% ---------- project set-up spine ----------
\node[hd] (h1) at ($(sql.north west -| env.west)+(0,0.15)$) {FROM REPOSITORY FILES\quad\normalfont the dbt project at the state under review, plus the task's diff and history};
\node[src=blue, anchor=north west] (ssql) at (sql.north -| env.west) {\texttt{models/source/\allowbreak src\_hosts.sql}\\a dbt model (SQL + Jinja); parsed via its compiled SQL};
\node[src=blue, anchor=north west] (syml) at (schema.north -| env.west) {\texttt{models/source/\allowbreak \_src\_hosts.yml}\\schema YAML: docs, declared tests};
\node[src=blue, anchor=north west] (sproj) at ($(syml.south west)+(0,-0.12)$) {\texttt{dbt\_project.yml}\\name, profile, paths};
\node[src=blue, anchor=north west] (sdiff) at (diff.north -| env.west) {\texttt{change.diff}\\the change under review};
\node[src=blue, anchor=north west] (shist) at ($(sdiff.south west)+(0,-0.12)$) {\texttt{history/}\\task-local git log, lifecycle tasks only};
\node[hd] (h2) at ($(man.north west -| env.west)+(0,0.15)$) {FROM COMPILED DBT ARTIFACTS\quad\normalfont written by \texttt{dbt compile} from the files above};
\node[hd] (h3) at ($(cat.north west -| env.west)+(0,0.15)$) {FROM THE CATALOG\quad\normalfont catalog v2: one entry per dbt asset};
\node[src=green, anchor=north west] (scat) at (cat.north -| env.west) {\texttt{catalog/catalog.json} (base, read-only) + \texttt{overrides.json} (draft); reads see the merge};
\node[hd] (h4) at ($(prof.north west -| env.west)+(0,0.15)$) {FROM THE WAREHOUSE\quad\normalfont bounded read-only DuckDB queries over the tables \texttt{dbt run} builds};
\node[src=orange, anchor=north west] (swh) at (prof.north -| env.west) {\texttt{warehouse.duckdb}\\\texttt{main.raw\_hosts}\\$\to$ \texttt{main.src\_hosts}\\\phantom{$\to$} (14,111 rows)\\$\to$ \texttt{main.dim\_hosts}};
% ---------- arrows ----------
\draw[arr] (ssql.east) -- (ssql.east -| sql.west);
\draw[arr] (ssql.east) -- ++(0.08,0) |- ($(facts.north)+(0,0.09)$) -- (facts.north);
\draw[arr] (syml.east) -- (syml.east -| schema.west);
\draw[arr] (sproj.east) -- ++(0.08,0) |- ($(pfile.north)+(0,0.09)$) -- (pfile.north);
\draw[arr] (sdiff.east) -- (sdiff.east -| diff.west);
\draw[arr] (shist.east) -- ++(0.08,0) |- ($(hist.north)+(0,0.09)$) -- (hist.north);
\draw[arr] (sman.east) -- (sman.east -| man.west);
\draw[arr] (sman.east) -- ++(0.08,0) |- ($(lin.north)+(0,0.09)$) -- (lin.north);
\draw[arr] (scat.east) -- (scat.east -| cat.west);
\draw[arr] (swh.east) -- (swh.east -| prof.west);
\draw[arr] (swh.east) -- ++(0.08,0) |- ($(probe.north)+(0,0.09)$) -- (probe.north);
\draw[arr] (swh.east) -- ++(0.08,0) |- ($(pmod.west)+(0,0)$);
% ---------- group tints ----------
\begin{scope}[on background layer]
\node[grp=blue!8, fit=(h1)(ssql)(shist)(sql)(facts)(diff)(hist)(pfile)] {};
\node[grp=violet!10, fit=(h2)(sman)(l3)(man)(lin)] {};
\node[grp=green!15, fit=(h3)(scat)(cat)] {};
\node[grp=orange!12, fit=(h4)(swh)(prof)(pmod)(probe)] {};
\end{scope}
\end{tikzpicture}
\caption{\textbf{The catalog interface on one asset: what each typed tool returns, and where it reads it.} Each band is one source; its left column shows how that part of the dbt project is set up for \texttt{model.airbnb.src\_hosts} (task \texttt{t\_ca2e60fe2ee8}, Figures~\ref{fig:evidence}--\ref{fig:verifier}), and arrows lead to one card per evidence kind: its tool, the question it answers, and fields of a real payload (\ldots\ marks cuts; IDs keep 8 of 12 hex digits). Payloads: \texttt{steward-selective-sol} on that task, except model SQL, project file, lineage, history (\texttt{t\_5111bf4a36fd}) and sampled profile (\texttt{t\_7627e4f6a152}). Top: the gate between model and tools checks, runs and logs calls; the verifier looks cited IDs up in the host's delivered-item list, so items are checkable by ID (delivery and kind, not content).}
\label{fig:catalog-interface}
\end{figure}

\begin{table}[h]
\caption{\textbf{Tool catalogue: what each tool returns, the bound built into it, and how much it returned per call.} All four steward arms expose the same 13 typed read-only tools (each also takes a logged \texttt{reason}); Codex CLI 0.167.0 has a sandboxed shell and \texttt{apply\_patch}, with web search, MCP, plugins and memories disabled. \emph{Built-in bound}: limits enforced in code, with values from \texttt{design/hygiene\_contract.yaml} (\texttt{max\_assets} 20, \texttt{max\_lineage\_hops} 2, \texttt{max\_probe\_rows} 10,000); \emph{none} means the whole object is returned. \emph{Tokens/call}: mean (median) tokens of the tool output as logged in the trajectory, counted with tiktoken \texttt{o200k\_base} because the gpt-6 tokenizer is not public (it reproduces provider token counts; Table~\ref{tbl:toolvolume}); steward rows pool all calls in the four steward arms, because per-call size barely differs between them; Codex rows give Luna and Sol separately. Shell sub-rows count an invocation once per program group it contains, so they overlap. \texttt{get\_compiled\_sql} was never called. Usage and per-arm volume are in Table~\ref{tbl:toolvolume}; example payloads are in Figure~\ref{fig:catalog-interface}.}
\label{tbl:tools}
\centering\scriptsize
\setlength{\tabcolsep}{3pt}
\renewcommand{\arraystretch}{1.3}
\begin{tabular}{@{}p{1.12in}p{1.42in}p{1.62in}p{0.78in}@{}}
\toprule
Tool & Returns & Built-in bound & Tokens/call \\
\midrule
\multicolumn{4}{@{}p{5.1in}@{}}{\emph{Steward: typed read-only tools behind the retrieval gate. Every read must name an asset in the task's scope or its 2-hop lineage, at most 20 distinct assets per session; an identical repeat returns a short pointer to the earlier evidence ID.}} \\
\texttt{get\_catalog\_metadata} & merged catalog v2 entry & none (one asset) & 270 (226) \\
\texttt{get\_dbt\_schema} & schema docs and declared tests & none (one asset) & 183 (84) \\
\texttt{get\_model\_sql} & defining SQL & none (one file) & 340 (306) \\
\texttt{get\_compiled\_sql} & Jinja-rendered SQL & none (one file) & -- \\
\texttt{get\_sql\_facts} & parsed sources, filters, joins, grouping & none (one asset) & 505 (402) \\
\texttt{get\_manifest\_node} & one dbt manifest node & none (whole node) & 1,318 (1,179) \\
\texttt{get\_lineage} & up/downstream lineage & $\le$2 hops & 224 (199) \\
\texttt{get\_change\_diff} & the diff under review & none (whole diff) & 306 (214) \\
\texttt{read\_project\_file} & one project file & files over 50 KB refused & 230 (181) \\
\texttt{read\_history} & task-local git log with changed files & $\le$50 commits, log cut at 20 KB & 249 (148) \\
\texttt{profile\_model} & multi-column profile & 10,000-row sample, $\le$20 columns & 146 (145) \\
\texttt{profile\_column} & null, distinct, accepted-value counts & full-relation scan; $\le$20 counterexamples; 30\,s / 2\,GB guard & 226 (198) \\
\texttt{probe\_key} & uniqueness of a key tuple & full-relation scan; $\le$8 key columns; $\le$20 counterexamples; 30\,s / 2\,GB guard & 232 (183) \\
\midrule
\multicolumn{4}{@{}l}{\emph{Codex CLI 0.167.0: logged shell output, not model-facing results (Appendix\ \ref{app:configs})}} \\
shell (all invocations) & command log (stdout and stderr) & model-facing limits are separate (Appendix\ \ref{app:configs}) & L 50.1k (1.6k)\newline S 16.6k (0.6k) \\
\quad \texttt{rg}/\texttt{grep} & text search & -- & L 83.2k (2.4k)\newline S 39.9k (1.4k) \\
\quad \texttt{cat}/\texttt{head}/\texttt{sed}/\dots & file reads & -- & L 54.2k (2.2k)\newline S 30.6k (1.8k) \\
\quad \texttt{ls}/\texttt{find}/\texttt{pwd} & navigation & -- & L 19.9k (1.6k)\newline S 18.1k (1.4k) \\
\quad \texttt{python} scripts & manifest/catalog parsing, queries & -- & L 57.7k (1.2k)\newline S 0.8k (0.3k) \\
\quad DuckDB queries & warehouse reads & prompt asks for $\le$10,000 rows; not enforced by harness & L 73.5k (0.8k)\newline S 3.5k (0.1k) \\
\quad \texttt{git} & history and status & -- & L 36.6k (1.0k)\newline S 27.5k (0.6k) \\
\texttt{apply\_patch} & file edit & -- & 0 \\
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\caption{\textbf{Tool use and returned volume per model arm on all 104 evaluation tasks (one replicate).} Upper block: mean calls per trial (trials with at least one call, of 104); -- = not available to the arm. Lower block, over all 104 trials. \emph{Initial context} is the first user message (task instruction plus the eager evidence bundle, the selective scope index, or nothing for tools-only; the Codex prompt is not in its trajectory, n/l). \emph{Returned} is the tool output as logged: the steward \texttt{tool\_result} content exactly as sent back to the model, and the Codex \texttt{aggregated\_output} of each shell call as the CLI logged it. Tokens are counted with tiktoken \texttt{o200k\_base} as a proxy for the unpublished gpt-6 tokenizer; on the steward it reproduces the provider's \texttt{input\_tokens}: the first call is exactly the tiktoken count of the first message plus 3,775 (system prompt and tool schemas) in all 416 trials, and 83\% of the 2,924 call-to-call increments equal the tiktoken count of the added reply and tool result plus 10 framing tokens. \emph{Content cost} prices initial plus returned tokens once at the realized fresh-input price of the arm's model, fitted by least squares to the 3,340 steward ledger rows (\texttt{cost\_usd} on fresh, cached and output tokens, max residual \$0.0000015 per call): gpt-6-luna \$0.125, \$0.01 and \$0.50 per million fresh-input, cached-input and output tokens; gpt-6.1-sol \$2.50, \$0.10 and \$10. Content that stays in context is re-read on each later call, mostly at the cached price. Codex content is not priced: logged shell output does not identify the model-facing results (Appendix\ \ref{app:configs}). \emph{Billed input} is the provider-reported input summed over all model calls (as in Table~\ref{tbl:tokens}), with the share served from cache. Failed calls are error results or non-zero exits. \texttt{ci-rules} and \texttt{gx-only} call no tools. Source: \texttt{experiments/analysis/full104/tool\_usage.py}, which writes \texttt{tool\_usage.csv}, \texttt{tool\_volume.csv} and \texttt{tool\_volume\_summary.csv} to \texttt{experiments/results\_final/full104/}.}
\label{tbl:toolvolume}
\centering\scriptsize
\setlength{\tabcolsep}{3pt}
\renewcommand{\arraystretch}{1.15}
\begin{tabular}{@{}p{1.6in}cccccc@{}}
\toprule
 & eager-L & sel-L & tools-only-L & sel-Sol & Codex-L & Codex-Sol \\
\midrule
\multicolumn{7}{@{}l}{\emph{Calls per trial (trials using)}} \\
\texttt{get\_catalog\_metadata} & 0.00 (0) & 0.50 (43) & 1.36 (50) & 1.80 (97) & -- & -- \\
\texttt{get\_dbt\_schema} & 0.00 (0) & 0.61 (47) & 0.91 (49) & 2.65 (104) & -- & -- \\
\texttt{get\_model\_sql} & 0.00 (0) & 0.20 (21) & 0.37 (30) & 1.51 (84) & -- & -- \\
\texttt{get\_compiled\_sql} & 0.00 (0) & 0.00 (0) & 0.00 (0) & 0.00 (0) & -- & -- \\
\texttt{get\_sql\_facts} & 0.00 (0) & 0.47 (37) & 0.31 (24) & 2.52 (103) & -- & -- \\
\texttt{get\_manifest\_node} & 0.00 (0) & 0.22 (23) & 0.82 (44) & 0.72 (64) & -- & -- \\
\texttt{get\_lineage} & 0.01 (1) & 0.23 (22) & 0.16 (15) & 0.72 (57) & -- & -- \\
\texttt{get\_change\_diff} & 0.00 (0) & 0.12 (12) & 0.29 (30) & 0.68 (71) & -- & -- \\
\texttt{read\_project\_file} & 0.00 (0) & 0.01 (1) & 0.08 (5) & 0.08 (7) & -- & -- \\
\texttt{read\_history} & 0.10 (10) & 0.06 (6) & 0.19 (20) & 0.21 (20) & -- & -- \\
\texttt{profile\_model} & 0.00 (0) & 0.01 (1) & 0.01 (1) & 0.01 (1) & -- & -- \\
\texttt{profile\_column} & 0.01 (1) & 0.10 (6) & 0.12 (10) & 1.73 (68) & -- & -- \\
\texttt{probe\_key} & 0.12 (11) & 0.38 (32) & 0.15 (12) & 2.70 (103) & -- & -- \\
shell (all invocations) & -- & -- & -- & -- & 4.85 (104) & 9.76 (104) \\
\quad \texttt{rg}/\texttt{grep} & -- & -- & -- & -- & 2.88 (104) & 3.88 (104) \\
\quad \texttt{cat}/\texttt{head}/\texttt{sed}/\dots & -- & -- & -- & -- & 2.96 (104) & 3.38 (104) \\
\quad \texttt{ls}/\texttt{find}/\texttt{pwd} & -- & -- & -- & -- & 1.39 (101) & 2.85 (104) \\
\quad \texttt{python} scripts & -- & -- & -- & -- & 2.30 (98) & 4.16 (104) \\
\quad DuckDB queries & -- & -- & -- & -- & 0.75 (60) & 3.09 (104) \\
\quad \texttt{git} & -- & -- & -- & -- & 0.87 (50) & 0.87 (54) \\
\texttt{apply\_patch} & -- & -- & -- & -- & 0.00 (0) & 0.07 (7) \\
\midrule
\multicolumn{7}{@{}l}{\emph{Per trial, all 104 trials; paired values are mean (median)}} \\
All tool calls (trials using) & 0.23 (21) & 2.90 (52) & 4.77 (50) & 15.34 (104) & 4.85 (104) & 9.83 (104) \\
Tool calls, median & 0 & 0.5 & 0 & 14 & 4 & 10 \\
Failed calls, total (share) & 0 (0\%) & 2 (0.7\%) & 9 (1.8\%) & 21 (1.3\%) & 72 (14.3\%) & 139 (13.6\%) \\
Initial context, k tokens & 14.3 (10.9) & 2.9 (2.5) & 0.5 (0.4) & 2.9 (2.5) & n/l & n/l \\
Returned per call, k tokens & 0.24 (0.19) & 0.35 (0.25) & 0.45 (0.25) & 0.34 (0.22) & 50.1 (1.6) & 16.5 (0.6) \\
Returned per trial, k tokens & 0.06 (0) & 1.0 (0.3) & 2.2 (0) & 5.2 (5.1) & 243 (258) & 162 (17) \\
Initial + returned, k tokens (KB) & 14.4 (48.7) & 3.9 (14.5) & 2.6 (9.5) & 8.1 (28.7) & n/l & n/l \\
Content cost, \textcent{} per trial & 0.18 & 0.05 & 0.03 & 2.02 & -- & -- \\
Billed input, k tokens (cached) & 35.3 (58\%) & 43.6 (90\%) & 55.3 (94\%) & 177.8 (95\%) & 119.5 (85\%) & 169.7 (88\%) \\
Calls logging $\ge$1 MB of output & 0 & 0 & 0 & 0 & 44 & 43 \\
\bottomrule
\end{tabular}
\end{table}

Eager Luna answers from its preload and calls a tool in only 21 trials, mostly \texttt{probe\_key} (11) and \texttt{read\_history} (10). Selective and tools-only Luna call tools in only about half their trials (52 and 50; tools-only's median is zero calls), so the weak model often answers or abstains without reading, which matches tools-only's 16 invalid final plans. Selective Sol reads in every trial (15.3 calls on average), led by \texttt{probe\_key}, \texttt{get\_dbt\_schema}, \texttt{get\_sql\_facts} and \texttt{profile\_column}, which are the evidence kinds the grain and reliability-claim families require. Codex uses about twice as many shell calls on Sol as on Luna, mainly through more DuckDB queries (3.09 vs. 0.75 per trial); 14\% of its shell calls exit non-zero (158 of 211 are \texttt{git} exit 128 outside a repository or \texttt{rg} with no match).

Steward volume shows what it puts in front of the model; Codex shell volume describes the logs, not the model input. Eager preloads 14.3k tokens on average (5.3k on \texttt{t\_ca2e60fe2ee8}, against selective's 1.9k), about 0.18\textcent{} per trial at Luna's fresh-input price, and fetches only 56 tokens per trial. Selective starts from a 2.9k-token message, 2.4k more than the bare tools-only instruction, and fetches 1.0k tokens with Luna and 5.2k with Sol; even selective Sol thus sees 8.1k tokens of content, under 60\% of eager's, though at Sol's 20-times-higher price that is 2.0\textcent{} per trial. A typed call returns about 350 tokens (\texttt{get\_manifest\_node} is the largest at 1.3k), so content is a small share of what the steward is billed: billed input (35--178k tokens per trial) is dominated by the growing context being re-sent on every call, mostly from cache; the system prompt with tool schemas alone is 3.8k tokens per call. A Codex shell call logs a median of 1.6k (Luna) or 0.6k (Sol) tokens but a mean of 50k or 17k: 87 calls print about 1 MB (0.3--0.4M tokens) each, 64 of them reading or searching dbt's \texttt{manifest.json} or a \texttt{catalog.json}, so Codex logs 243k (Luna) and 162k (Sol) tokens of shell output per trial; for Luna that is twice the 120k input tokens it was billed over all calls.

\clearpage

## I. Token cost and turns {#app:tokens}

\begin{table}[h]
\caption{\textbf{Token use and cost per model arm on the 104 evaluation tasks.} Luna arms use \texttt{gpt-6-luna}/low and Sol arms \texttt{gpt-6.1-sol}/medium. \emph{Input}, \emph{Output}: mean tokens per trial, in thousands, as reported by the provider (output may include reasoning tokens). \emph{Cached}: the part of the input the provider served from its automatic prompt cache and billed at the cached price (steward: \texttt{cached\_tokens} summed over the LM ledger; Codex: CLI usage); no arm used a response cache or reused replies across trials. \emph{Turns}: mean model calls per trial. \emph{Actions}: mean tool calls per trial (all 104 trials, from the trajectories). \emph{Tok/pass}: input plus output tokens summed over all 104 trials, divided by tasks passed. \emph{\textcent/pass}: realized model/relay spend divided by tasks passed, in US cents. Codex turns and cost come from its relay records and cover all 104 trials. Deterministic arms use no model and are omitted. Eager- and tools-only-Sol from \texttt{full104\_sol\_ablation/summary.json}.}
\label{tbl:tokens}
\centering\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lccccccccc@{}}
\toprule
Arm & Pass & Input (k) & Cached (k) & Output (k) & Turns & Actions & Tok/pass (k) & \textcent/pass \\
\midrule
\texttt{steward-eager-luna} & 51 & 35.3 & 20.3 & 1.26 & 1.9 & 0.2 & 75 & 0.55 \\
\texttt{steward-selective-luna} & 52 & 43.6 & 39.1 & 1.28 & 5.6 & 2.9 & 90 & 0.32 \\
\texttt{steward-toolsonly-luna} & 37 & 55.3 & 51.9 & 1.50 & 8.0 & 4.8 & 160 & 0.47 \\
\texttt{codex-luna} & 30 & 119.5 & 102.1 & 1.97 & 5.8 & 4.8 & 421 & 1.45 \\
\midrule
\texttt{steward-selective-sol} & 78 & 177.8 & 168.5 & 1.53 & 16.7 & 15.3 & 239 & 7.38 \\
\texttt{codex-sol} & 44 & 169.7 & 149.0 & 2.82 & 7.2 & 9.8 & 408 & 22.40 \\
\texttt{steward-eager-sol} & 74 & 130.2 & 114.5 & 1.21 & 7.0 & 5.0 & 185 & 8.81 \\
\texttt{steward-toolsonly-sol} & 75 & 256.2 & 244.7 & 1.93 & 24.6 & 23.1 & 358 & 10.05 \\
\bottomrule
\end{tabular}
\end{table}

\begin{figure}[h]
\centering\includegraphics[width=\linewidth]{figures/full104_actions_score.pdf}
\caption{\textbf{Actions (tool calls) versus score, as a proxy for how effectively each arm turns tokens into passes.} (a) One point per arm: mean tool calls per task against the share of the 104 tasks passed, labelled with tokens spent per passed task (Table~\ref{tbl:tokens}); top-left is best. (b--i) One row per arm, on a shared x axis so ticks and lines compare straight down the column, labelled with passes out of 104 and mean actions. Each dot is one trial (one run of one task), placed by the tool calls it made and drawn in the \emph{pass} band (top) or the \emph{fail} band (bottom) of its row; the jitter only separates overlapping dots. Dots in the top-left of a row are tasks passed with few actions. In each band the solid tick is the median actions of that arm's passed or failed trials, the gray bar is the interquartile range (25th--75th percentile) and the whiskers reach the 10th--90th percentile; the dashed line is the arm mean (the x of panel a), and the text at the right of each band gives the median, the IQR and, where nonzero, how many trials made no call. The panels are descriptive: harder tasks may draw more calls, so they do not show that calls cause or prevent passes. Figure~\ref{fig:tokens-vs-score} repeats both panels with tokens on the x axis.}
\label{fig:actions}
\end{figure}

\begin{figure}[h]
\centering\includegraphics[width=\linewidth]{figures/full104_tokens_score.pdf}
\caption{\textbf{Tokens versus score: Figure~\ref{fig:actions} with tokens instead of actions on the x axis.} Tokens are total model tokens, input plus output, as reported by the provider and defined as in Table~\ref{tbl:tokens}: input includes the part served from the prompt cache, and output may include reasoning tokens. Both x axes are logarithmic, because per-trial counts span 4k to 708k. (a) One point per arm: mean tokens per task against the share of the 104 tasks passed, labelled with tokens spent per passed task; the x value is the sum of the Input and Output columns of Table~\ref{tbl:tokens}. (b--i) One row per arm, on a shared x axis, labelled with passes out of 104, mean tokens and the number of trials plotted ($n$); every arm has token counts for all 104 trials, including both Codex arms, so nothing is imputed or dropped. Each dot is one trial, placed by the tokens it used and drawn in the \emph{pass} or \emph{fail} band of its row, with vertical jitter only. In each band the solid tick is the median, the gray bar the interquartile range and the whiskers the 10th--90th percentile; the dashed line is the arm mean (the x of panel a), and the text at the right gives the median and the IQR. As in Figure~\ref{fig:actions}, the panels are descriptive, not causal.}
\label{fig:tokens-vs-score}
\end{figure}

At the same model, the steward spends far fewer tokens per passed task than Codex: 75--90k for eager and selective Luna against 421k for Codex-Luna, and 239k for selective Sol against 408k for Codex-Sol. Both scaffolds get most of their input from the provider's prompt cache (steward 58--95\%, lowest for eager, whose 1.9 calls per trial re-send little context; Codex 102k of 120k at Luna and 149k of 170k at Sol), which lowers cost but not token count. More actions are not uniformly better (Figure\ \ref{fig:actions}): eager Luna makes no call in 83 of 104 trials and still passes 42 of them, because its context is preloaded, while tools-only Luna, with nothing preloaded, passes only 12 of the 54 trials (22\%) in which it makes no call against 25 of 50 (50\%) once it reads, so its passed trials make a median of 8 calls and its failed ones 0. Selective Luna shows the same split (35\% with no call, 65\% with at least one). Codex-Sol's failed trials run slightly longer than its passed ones (median 10 against 9 calls); it passes 32 of 50 trials (64\%) with at most 9 calls but 12 of 54 (22\%) with 10 or more and none of the 7 with 14 or more, consistent with searching without converging. Selective Sol uses the most calls (median 13.5 passed, 14 failed) and keeps passing at long lengths: 88\% of trials with at most 9 calls, 71\% with 10 or more, and 77\% with 20 or more.

\clearpage

## J. How the rule-based checks compare with the agents {#app:workflows}

Figure\ \ref{fig:arm-setups} lines up the four kinds of setup in the study: the two rule-based checks we built, \texttt{ci-rules} (hardcoded CI rules) and \texttt{gx-only} (Great Expectations), and the two agent harnesses, the steward and Codex. All four get the same public task, scope and write policy, write the same \texttt{final-plan/2}, and are graded by the same verifier. The rule-based column headings list the complete frozen configurations (\texttt{design/final/ci\_rules.yaml}, rule IDs shortened from \texttt{CI-META-001} etc.; \texttt{design/final/gx\_expectations/mapping.yaml}). The example row is copied from the committed trial records for task \texttt{t\_ee8df5db373f} (\texttt{experiments/results\_final/wave\_53\_78\_gha\_48009385301/trials/<arm>/t\_ee8df5db373f/}: \texttt{agent/plan.json}, \texttt{verifier/grade.json}); the \emph{Typically misses} and \emph{Passes} rows come from \texttt{full104/failure\_categories.csv} and \texttt{task\_meta.csv} (16 tasks per seeded category, 24 clean controls).

\begin{figure}[p]
\centering
\begin{tikzpicture}[font=\scriptsize,
  cell/.style={draw, rounded corners=2pt, align=left, anchor=north west, inner sep=3pt},
  txt/.style={align=left, anchor=north west, inner sep=3pt},
  lab/.style={anchor=north west, align=left, text width=1.13cm, inner sep=1pt, font=\scriptsize\bfseries},
  arr/.style={-{Stealth[length=2mm]}, thick}]
\node[cell, text width=13.76cm, fill=blue!12, draw=blue!45!black, thick] (ex) at (0,0) {\textbf{Example task} \texttt{t\_ee8df5db373f}\quad project: HelixOps\quad mode: change review\quad category: SQL/metadata drift\\\textbf{What changed:} the diff deletes \texttt{where coalesce(\{\{ bool\_from\_text(\textquotesingle soft\_delete\_ind\textquotesingle) \}\}, false) = false} from \texttt{stg\_workspaces.sql}\\\textbf{What is wrong:} the catalog description of \texttt{stg\_workspaces} still says ``Soft-deleted workspaces are excluded.''\\\textbf{Correct answer:} one description-drift finding on \texttt{stg\_workspaces.description}, action propose or report};
\coordinate (t0) at ($(0,0 |- ex.south)+(0,-0.25)$);
\node[txt, text width=3.72cm] (c0x0) at ($(t0)+(1.25,0)$) {\textbf{\texttt{ci-rules}}: hardcoded CI rules, no model; 15 frozen rules (\texttt{ci\_rules.yaml}):\\\textbf{META-001--004} description, owner, lifecycle present; model catalogued $\to$ missing metadata\\\textbf{LIFE-001--005} replaced/retired assets, replacement links, catalogued model exists $\to$ lifecycle drift\\\textbf{SIG-001--003} declared filter/group signature vs.\ SQL $\to$ SQL--metadata or grain drift\\\textbf{GRAIN-001} declared grain $\subseteq$ GROUP BY $\to$ grain drift (review)\\\textbf{REV-001} SQL changed, catalog unchanged $\to$ review\\\textbf{REV-002} diff touches a protected path $\to$ block\\\emph{Not covered}: prose meaning, data claims};
\node[txt, text width=3.72cm] (c0x1) at ($(t0)+(5.24,0)$) {\textbf{\texttt{gx-only}}: Great Expectations Core 1.25.0, no model; each declared claim becomes one expectation (\texttt{mapping.yaml}):\\\textbf{not\_null}, \textbf{unique}, \textbf{accepted\_values} $\to$ unsupported reliability claim:\\\textbf{not\_null} $\to$ \texttt{ExpectColumnValuesTo}\\\quad\texttt{NotBeNull}\\\textbf{unique} $\to$ \texttt{ExpectColumnValuesTo}\\\quad\texttt{BeUnique}\\\textbf{accepted\_values} $\to$ \texttt{ExpectColumnValuesTo}\\\quad\texttt{BeInSet}\\\textbf{grain} $\to$ \texttt{ExpectCompoundColumnsTo}\\\quad\texttt{BeUnique} $\to$ grain drift (detection only)\\Claims from: catalog columns, catalog grain, dbt tests};
\node[txt, text width=2.13cm] (c0x2) at ($(t0)+(9.23,0)$) {\textbf{Steward agent}\\LLM harness, 4 arms:\\eager, selective, tools-only on \texttt{gpt-6-luna}; selective on \texttt{gpt-6.1-sol}};
\node[txt, text width=2.13cm] (c0x3) at ($(t0)+(11.63,0)$) {\textbf{Codex agent}\\Codex CLI 0.167.0, 2 arms:\\\texttt{gpt-6-luna} or \texttt{gpt-6.1-sol}};
\node[fit=(c0x0)(c0x1)(c0x2)(c0x3), inner sep=0] (row0) {};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black, thick] ($(t0)+(1.25,0)$) rectangle (5.17,0 |- row0.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black, thick] ($(t0)+(5.24,0)$) rectangle (9.16,0 |- row0.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black, thick] ($(t0)+(9.23,0)$) rectangle (11.56,0 |- row0.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black, thick] ($(t0)+(11.63,0)$) rectangle (13.96,0 |- row0.south);\end{scope}
\coordinate (t1) at ($(0,0 |- row0.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c1x0) at ($(t1)+(1.25,0)$) {effective catalog (\texttt{catalog.json} + \texttt{overrides.json}), manifest, schema YAML, compiled SQL, \texttt{change.diff}\\no warehouse access};
\node[txt, text width=3.72cm] (c1x1) at ($(t1)+(5.24,0)$) {declared claims, written as the suite \texttt{expectations.json} \emph{before} any data is read; then read-only DuckDB, ordered samples of $\le$10,000 rows};
\node[txt, text width=2.13cm] (c1x2) at ($(t1)+(9.23,0)$) {evidence layer (catalog, manifest, SQL facts, probes, history) via typed read-only tools};
\node[txt, text width=2.13cm] (c1x3) at ($(t1)+(11.63,0)$) {public task workspace files via a general shell};
\node[fit=(c1x0)(c1x1)(c1x2)(c1x3), inner sep=0] (row1) {};
\node[lab] at (t1) {What it reads};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t1)+(1.25,0)$) rectangle (5.17,0 |- row1.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t1)+(5.24,0)$) rectangle (9.16,0 |- row1.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black] ($(t1)+(9.23,0)$) rectangle (11.56,0 |- row1.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black] ($(t1)+(11.63,0)$) rectangle (13.96,0 |- row1.south);\end{scope}
\coordinate (t2) at ($(0,0 |- row1.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c2x0) at ($(t2)+(1.25,0)$) {each rule: pass / fail / n.a.\ / inconclusive\\gate: \textbf{block} if a block rule fails, else \textbf{needs review} if a review rule fails, else \textbf{pass}};
\node[txt, text width=3.72cm] (c2x1) at ($(t2)+(5.24,0)$) {\textbf{fail}: $\ge$1 counterexample in the sample\\\textbf{pass}: none, all rows covered\\\textbf{inconclusive}: none, sample truncated};
\node[txt, text width=2.13cm] (c2x2) at ($(t2)+(9.23,0)$) {LLM tool loop; validator checks the plan (one repair)};
\node[txt, text width=2.13cm] (c2x3) at ($(t2)+(11.63,0)$) {LLM with shell commands};
\node[fit=(c2x0)(c2x1)(c2x2)(c2x3), inner sep=0] (row2) {};
\node[lab] at (t2) {How it decides};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t2)+(1.25,0)$) rectangle (5.17,0 |- row2.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t2)+(5.24,0)$) rectangle (9.16,0 |- row2.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black] ($(t2)+(9.23,0)$) rectangle (11.56,0 |- row2.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black] ($(t2)+(11.63,0)$) rectangle (13.96,0 |- row2.south);\end{scope}
\coordinate (t3) at ($(0,0 |- row2.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c3x0) at ($(t3)+(1.25,0)$) {block $\to$ a \emph{report} finding; needs review $\to$ an unresolved question, no finding; pass $\to$ empty plan};
\node[txt, text width=3.72cm] (c3x1) at ($(t3)+(5.24,0)$) {fail $\to$ a \emph{report} finding; pass or inconclusive $\to$ no finding};
\node[txt, text width=2.13cm] (c3x2) at ($(t3)+(9.23,0)$) {\texttt{final-plan/2}; findings cite evidence IDs};
\node[txt, text width=2.13cm] (c3x3) at ($(t3)+(11.63,0)$) {\texttt{final-plan/2}; findings cite file excerpts and commands};
\node[fit=(c3x0)(c3x1)(c3x2)(c3x3), inner sep=0] (row3) {};
\node[lab] at (t3) {Output};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t3)+(1.25,0)$) rectangle (5.17,0 |- row3.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t3)+(5.24,0)$) rectangle (9.16,0 |- row3.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black] ($(t3)+(9.23,0)$) rectangle (11.56,0 |- row3.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black] ($(t3)+(11.63,0)$) rectangle (13.96,0 |- row3.south);\end{scope}
\coordinate (t4) at ($(0,0 |- row3.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c4x0) at ($(t4)+(1.25,0)$) {gate \textbf{needs review}, 0 findings. Only \textbf{CI-REV-001} fired: ``stg\_workspaces: SQL changed without a catalog or schema YAML update''. No filter signature is declared, so SIG-001 cannot fire; prose is not read.\\\textcolor{red!60!black}{\textbf{Missed required finding, reward 0}}};
\node[txt, text width=3.72cm] (c4x1) at ($(t4)+(5.24,0)$) {``15 declared expectation(s) on 5 asset(s); 0 failed, 15 passed'', 0 findings. Removing the filter breaks none of the declared not-null/unique claims, and a description is not an expectation.\\\textcolor{red!60!black}{\textbf{Missed required finding, reward 0}}};
\node[txt, text width=2.13cm] (c4x2) at ($(t4)+(9.23,0)$) {All 4 arms: one \emph{propose} on the \texttt{description} of \texttt{stg\_workspaces}. Selective-Sol cites 4 evidence IDs: catalog metadata, model SQL, SQL facts, lineage.\\\textcolor{green!40!black}{\textbf{Pass, reward 1}}};
\node[txt, text width=2.13cm] (c4x3) at ($(t4)+(11.63,0)$) {Both arms: the same \emph{propose}. Codex-Sol cites \texttt{catalog.json}, \texttt{change.diff}, the model's \texttt{.sql} file and a sqlglot command.\\\textcolor{green!40!black}{\textbf{Pass, reward 1}}};
\node[fit=(c4x0)(c4x1)(c4x2)(c4x3), inner sep=0] (row4) {};
\node[lab] at (t4) {On the example task};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black, thick] ($(t4)+(1.25,0)$) rectangle (5.17,0 |- row4.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black, thick] ($(t4)+(5.24,0)$) rectangle (9.16,0 |- row4.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black, thick] ($(t4)+(9.23,0)$) rectangle (11.56,0 |- row4.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black, thick] ($(t4)+(11.63,0)$) rectangle (13.96,0 |- row4.south);\end{scope}
\coordinate (t5) at ($(0,0 |- row4.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c5x0) at ($(t5)+(1.25,0)$) {anything needing data or meaning: 0/16 on SQL--metadata drift, grain drift and reliability claims};
\node[txt, text width=3.72cm] (c5x1) at ($(t5)+(5.24,0)$) {anything not declared as an expectation (owner, description, lifecycle); grain detections lack SQL evidence (25 trials)};
\node[txt, text width=2.13cm] (c5x2) at ($(t5)+(9.23,0)$) {Luna: missed findings (selective 36, tools-only 42) or pending extras (eager 35); Sol: 18 pending};
\node[txt, text width=2.13cm] (c5x3) at ($(t5)+(11.63,0)$) {detected, but cited evidence not OK on re-check (Luna 48, Sol 31)};
\node[fit=(c5x0)(c5x1)(c5x2)(c5x3), inner sep=0] (row5) {};
\node[lab] at (t5) {Typically misses (104 tasks)};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t5)+(1.25,0)$) rectangle (5.17,0 |- row5.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t5)+(5.24,0)$) rectangle (9.16,0 |- row5.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black] ($(t5)+(9.23,0)$) rectangle (11.56,0 |- row5.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black] ($(t5)+(11.63,0)$) rectangle (13.96,0 |- row5.south);\end{scope}
\coordinate (t6) at ($(0,0 |- row5.south)+(0,-0.07)$);
\node[txt, text width=3.72cm] (c6x0) at ($(t6)+(1.25,0)$) {\textbf{39} (24/24 clean controls)};
\node[txt, text width=3.72cm] (c6x1) at ($(t6)+(5.24,0)$) {\textbf{29} (24/24 clean controls)};
\node[txt, text width=2.13cm] (c6x2) at ($(t6)+(9.23,0)$) {\textbf{37--78}: tools-only 37, eager 51, selective Luna 52, Sol 78};
\node[txt, text width=2.13cm] (c6x3) at ($(t6)+(11.63,0)$) {\textbf{30--44}: Luna 30, Sol 44};
\node[fit=(c6x0)(c6x1)(c6x2)(c6x3), inner sep=0] (row6) {};
\node[lab] at (t6) {Passes /104};
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t6)+(1.25,0)$) rectangle (5.17,0 |- row6.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=blue!6, draw=blue!45!black] ($(t6)+(5.24,0)$) rectangle (9.16,0 |- row6.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!30, draw=orange!70!black] ($(t6)+(9.23,0)$) rectangle (11.56,0 |- row6.south);\end{scope}
\begin{scope}[on background layer]\draw[rounded corners=2pt, fill=orange!10, draw=orange!70!black] ($(t6)+(11.63,0)$) rectangle (13.96,0 |- row6.south);\end{scope}
\coordinate (vb) at ($(0,0 |- row6.south)+(0,-0.45)$);
\draw[arr] (3.21,0 |- row6.south) -- (3.21,0 |- vb);
\draw[arr] (7.20,0 |- row6.south) -- (7.20,0 |- vb);
\draw[arr] (10.39,0 |- row6.south) -- (10.39,0 |- vb);
\draw[arr] (12.80,0 |- row6.south) -- (12.80,0 |- vb);
\node[cell, fill=gray!25, text width=12.51cm, align=center] at ($(vb)+(1.25,0)$) {\textbf{Same separate verifier for all} (sealed answer key, never seen by any setup): safety gate, postconditions, required findings matched on (asset, issue type, field), evidence re-checked, action allowed $\Rightarrow$ reward 0 or 1};
\end{tikzpicture}
\caption{\textbf{The rule-based checks and the agents, side by side, on one example task.} Top: the example task. Columns: the four kinds of setup; rows: the same question for each, so read across a row to compare. Blue: the two rule-based checks, whose headings list their full hardcoded configuration (after each arrow, what it is meant to catch). Orange: the two LLM agent harnesses. The bold row is what each setup actually output on the example: \texttt{ci-rules} only routed the SQL change to review and \texttt{gx-only} found no violated expectation, so both missed the stale description, while all six agent arms proposed the fix. The last two rows summarise the 104 evaluation tasks; all setups go to the same verifier (gray).}
\label{fig:arm-setups}
\end{figure}

\clearpage

## K. Agent configurations {#app:configs}

Figure\ \ref{fig:config-example} follows one real task through three of the configurations in Figure\ \ref{fig:configs}, showing what each agent received, fetched and cited.

\begin{figure}[p]
\centering
\newcommand{\hl}[2]{{\setlength{\fboxsep}{1pt}\colorbox{#1}{#2}}}
\colorlet{hA}{orange!30}\colorlet{hG}{green!20}\colorlet{hR}{red!15}\colorlet{hV}{violet!14}
\colorlet{cP}{blue!50!black}\colorlet{cT}{violet!60!black}\colorlet{cS}{gray!60!black}\colorlet{cK}{gray!55!black}
\newcommand{\kv}[3]{\begin{tabular}{@{}>{\raggedright\arraybackslash\leavevmode\color{cK}}p{1.12cm}@{\hspace{4pt}}>{\raggedright\arraybackslash}p{2.53cm}@{}}\multicolumn{2}{@{}l@{}}{\textcolor{#1}{\textbf{#2}}}\\[1pt]#3\end{tabular}}
\newcommand{\sh}[1]{\multicolumn{2}{@{}l@{}}{\rule{0pt}{2.6ex}\textbf{#1}}}
\newcommand{\sv}[1]{\multicolumn{2}{@{}l@{}}{\hspace{6pt}#1}}
\begin{tikzpicture}[font=\scriptsize,
  body/.style={anchor=north west, text width=3.8cm, inner sep=2pt, align=left, draw=#1, fill=#1!3, rounded corners=2pt},
  note/.style={anchor=north west, text width=3.8cm, inner sep=1pt, align=left, font=\scriptsize\itshape, text=#1},
  hdr/.style={anchor=north west, text width=3.8cm, minimum height=1.5cm, inner sep=2pt, align=center, fill=gray!18, draw=gray!60!black, rounded corners=2pt},
  rlab/.style={anchor=north west, text width=1.6cm, inner sep=0pt, align=left},
  res/.style={anchor=north west, text width=3.8cm, inner sep=2pt, align=center, font=\scriptsize\bfseries, fill=#1!15, draw=#1!60!black, rounded corners=2pt},
  arr/.style={-{Stealth[length=1.8mm]}, thick, gray!60!black}]
\def\xa{1.75}\def\xb{5.85}\def\xc{9.95}
% headers
\node[hdr] (h1) at (\xa,1.75) {\textbf{\texttt{steward-eager-luna}}\\[2pt]\textbf{preloaded:} all evidence for the scope is pasted into the first message; no tool calls needed};
\node[hdr] (h2) at (\xb,1.75) {\textbf{\texttt{steward-selective-luna}}\\[2pt]\textbf{index, then fetch:} the first message holds only an index (what exists and why it matters); the agent fetches the evidence it needs with tools};
\node[hdr] (h3) at (\xc,1.75) {\textbf{\texttt{codex-sol}}\\[2pt]\textbf{shell:} no evidence layer; explores the raw task files with a shell};
% ---- row 1
\node[rlab] (l1) at (0,0) {\textbf{1. Start}\\first message = what the model sees before acting};
\node[body=cP] (e1) at (\xa,0) {\kv{cP}{EVIDENCE BUNDLE (preloaded)}{
size & 17,629 chars\\
items & 15 (15,802 B)\\
assets & \texttt{src\_hosts}, \texttt{dim\_hosts}\\
per asset & catalog, schema, SQL, SQL facts, manifest, lineage, profile; + diff\\
\sh{\texttt{src\_hosts} profile \texttt{660899e4}}\\
rows & \hl{hA}{10,000 (sample)}\\
truncated & \hl{hA}{true}\\
column & \texttt{IS\_SUPERHOST}\\
distinct & \hl{hA}{2}\\
null & 14\\
violations & \hl{hA}{not counted}}};
\node[note=orange!50!black] (e1n) at ($(e1.south west)+(0,-0.05)$) {A sample: no count of the rows that break the claim.};
\node[body=cP] (s1) at (\xb,0) {\kv{cP}{SCOPE INDEX (preloaded)}{
size & 7,496 chars\\
\sh{Index \texttt{447d98ce}}\\
index size & 4.7 KB\\
holds & IDs, claims, triggers\\
payloads & none\\
\sh{\texttt{src\_hosts}}\\
status & changed, score 4\\
claim & accepted values\\
column & \texttt{IS\_SUPERHOST}\\
trigger & \\
\sv{\hl{hV}{\texttt{declared\_column\_claim}}}\\
next read & \hl{hV}{\texttt{profile\_column}}\\
\sh{\texttt{dim\_hosts}}\\
status & score 1, no trigger}};
\node[body=cS] (c1) at (\xc,0) {\kv{cS}{TASK FILES (workspace)}{
diff & \texttt{change.diff}\\
dbt & \texttt{project/}\\
catalog & \texttt{catalog.json}\\
manifest & \texttt{manifest.json}\\
warehouse & \texttt{warehouse.duckdb}\\
evidence & none (no layer)\\
explores & 7 shell commands\\
programs & \texttt{rg}, \texttt{cat}, \texttt{python}, DuckDB}};
\path let \p1=(e1n.south), \p2=(s1.south), \p3=(c1.south) in coordinate (r2) at (0,{min(\y1,\y2,\y3)-0.4cm});
% ---- row 2
\node[rlab] (l2) at (r2) {\textbf{2. During the run}\\tool calls and responses};
\node[body=cS, dashed, fill=gray!5] (e2) at (\xa,0 |- r2) {\kv{cS}{NO TOOL CALLS}{
calls & 0\\
answers & from the preloaded bundle\\
\sh{Cost of the bundle}\\
tokens & 5,337\\
sent & call 1 of 2 (fresh)\\
resent & call 2 (cached)\\
eff.\ cost & \textbf{0.072\textcent}}};
\node[body=cT] (s2) at (\xb,0 |- r2) {\kv{cT}{TOOL CALL}{
tool & \texttt{profile\_column}\\
asset & \texttt{src\_hosts}\\
column & \texttt{IS\_SUPERHOST}\\
values & [\texttt{f}]\\
reason & ``Check whether the proposed accepted-values claim matches \dots''}};
\node[body=cT] (s3) at ($(s2.south west)+(0,-0.32)$) {\kv{cT}{TOOL RESPONSE}{
id & \texttt{d62f14fa} (836 B)\\
mode & full\\
truncated & false\\
rows & \hl{hG}{14,111 scanned}\\
violating & \hl{hG}{1,920 (value \texttt{t})}\\
verdict & \textbf{violated}\\
\sh{Cost of this call}\\
tokens & 259\\
sent & call 6 of 8 (fresh)\\
resent & calls 7--8 (cached)\\
eff.\ cost & \textbf{0.0038\textcent}}};
\node[note=green!40!black] (s3n) at ($(s3.south west)+(0,-0.05)$) {Verifiable: logged by the gate.};
\coordinate (s4) at (s3n.south);
\node[body=cS] (c2) at (\xc,0 |- r2) {\kv{cS}{SHELL COMMAND}{
runner & \texttt{python -c}, DuckDB\\
command & 7 of 7, exit 0\\
query & \\
\sv{\texttt{SELECT IS\_SUPERHOST,}}\\
\sv{\texttt{COUNT(*) FROM (SELECT}}\\
\sv{\texttt{IS\_SUPERHOST FROM}}\\
\sv{\texttt{main.src\_hosts}}\\
\sv{\hl{hR}{\texttt{LIMIT 10000}}\texttt{) s}}\\
\sv{\texttt{GROUP BY IS\_SUPERHOST ...}}}};
\node[body=cS] (c3) at ($(c2.south west)+(0,-0.32)$) {\kv{cS}{SHELL OUTPUT}{
\texttt{f} & 8,646\\
\texttt{t} & 1,340\\
null & 14\\
source & \hl{hR}{10,000-row sample}\\
form & \hl{hR}{shell text, no ID}\\
\sh{Cost of this command}\\
tokens & 21 (as logged)\\
eff.\ cost & n/a (see Table~\ref{tbl:config-cost})}};
\node[note=red!60!black] (c3n) at ($(c3.south west)+(0,-0.05)$) {Checkable only by re-running it.};
\path let \p1=(e2.south), \p2=(s4.south), \p3=(c3n.south) in coordinate (r3) at (0,{min(\y1,\y2,\y3)-0.4cm});
% ---- row 3
\node[rlab] (l3) at (r3) {\textbf{3. What it cited}\\$\rightarrow$ verifier result};
\node[body=cP] (e4) at (\xa,0 |- r3) {\kv{cP}{CITED EVIDENCE}{
schema & \texttt{d64415fb}\\
manifest & \texttt{034d443a}\\
profile & \hl{hA}{\texttt{660899e4} (sample)}\\
resolved & all 3}};
\node[body=cT] (s5) at (\xb,0 |- r3) {\kv{cT}{CITED EVIDENCE}{
catalog & \texttt{cc8a47f6}\\
schema & \texttt{d64415fb}\\
manifest & \texttt{034d443a}\\
profile & \hl{hG}{\texttt{d62f14fa} (full scan)}\\
resolved & all 4}};
\node[body=cS] (c5) at (\xc,0 |- r3) {\kv{cS}{CITED EVIDENCE}{
files & \texttt{catalog.json}\\
 & \texttt{\_src\_hosts.yml}\\
 & \texttt{manifest.json}\\
resolved & files: yes\\
command & \hl{hR}{not run on replay}}};
\path let \p1=(e4.south), \p2=(s5.south), \p3=(c5.south) in coordinate (r4) at (0,{min(\y1,\y2,\y3)-0.3cm});
\node[res=green] (e5) at (\xa,0 |- r4) {reward 1};
\node[note=orange!50!black] (e5n) at ($(e5.south west)+(0,-0.05)$) {Passes on preloaded, sampled evidence.};
\node[res=green] (s6) at (\xb,0 |- r4) {reward 1};
\node[note=green!40!black] (s6n) at ($(s6.south west)+(0,-0.05)$) {Passes on the decisive full-scan evidence.};
\node[res=red] (c6) at (\xc,0 |- r4) {reward 0};
\node[note=red!60!black] (c6n) at ($(c6.south west)+(0,-0.05)$) {Issue found, but no data-profile evidence.};
% ---- arrows
\draw[arr] (e1n.south -| e1.south) -- (e2.north);
\draw[arr] (e2.south) -- (e4.north);
\draw[arr] (e4.south) -- (e5.north); \draw[arr] (s5.south) -- (s6.north); \draw[arr] (c5.south) -- (c6.north);
\draw[arr] (s2.south) -- (s3.north);
\draw[arr] (s4.south -| s3.south) -- (s5.north);
\draw[arr] (c1.south) -- (c2.north);
\draw[arr] (c2.south) -- (c3.north);
\draw[arr] (c3n.south -| c3.south) -- (c5.north);
\draw[-{Stealth[length=2mm]}, very thick, violet!70!black] (s1.south) -- node[right, font=\scriptsize\itshape, text=violet!70!black, align=left]{trigger names\\this read} (s2.north);
% ---- row bands
\begin{scope}[on background layer]
\fill[gray!6, rounded corners=2pt] ($(l1.north west)+(-0.1,0.12)$) rectangle ($(r2)+(13.85,0.35)$);
\fill[gray!6, rounded corners=2pt] ($(l3.north west)+(-0.1,0.12)$) rectangle ($(c6n.south -| 13.85,0)+(0,-0.12)$);
\end{scope}
% ---- legend
\node[anchor=north west, text width=13.6cm, align=left, inner sep=3pt, draw=gray!60!black, fill=gray!4, rounded corners=2pt] (leg) at ($(l3.north west |- c6n.south)+(0,-0.35)$) {\textbf{Card types:}
{\setlength{\fboxsep}{1.5pt}\fcolorbox{cP}{cP!12}{\textcolor{cP}{\textbf{blue}}}} evidence-layer items (preloaded or cited) \quad
{\setlength{\fboxsep}{1.5pt}\fcolorbox{cT}{cT!12}{\textcolor{cT}{\textbf{violet}}}} steward tool call / response \quad
{\setlength{\fboxsep}{1.5pt}\fcolorbox{cS}{cS!12}{\textcolor{cS}{\textbf{gray}}}} task files / shell\\
\textbf{Highlights:} \hl{hG}{verifiable evidence} \quad \hl{hA}{weaker: sampled} \quad \hl{hV}{trigger $\rightarrow$ fetch} \quad \hl{hR}{not replayable}};
\end{tikzpicture}
\caption{\textbf{One real task through three configurations: what each agent received at the start, what it fetched with tools, and what evidence it cited.} \emph{Preloaded} (eager): every evidence item for the scope is pasted into the first message. \emph{Index, then fetch} (selective): the first message holds only a compact index (assets, claims, triggers), and the model fetches what it needs with tools. Task \texttt{t\_ca2e60fe2ee8} (Airbnb, change review): the diff claims \texttt{IS\_SUPERHOST} $\in$ \{\texttt{f}\}, but the data contain \texttt{t}. Both steward arms pass, but selective reaches the decisive full scan (14,111 rows, 1,920 violations) through one targeted fetch while eager relies on a preloaded 10,000-row sample; Codex finds the issue, but its sampled shell evidence is not replayed, so it scores 0. \emph{Effective cost}: a result's tokens priced on every model call that carries it (first send plus resends, at the ledger's fresh or cached price); Table~\ref{tbl:config-cost} compares each run with the arm's average run.}
\label{fig:config-example}
\end{figure}

\begin{table}[!ht]
\caption{\textbf{Cost of the Figure~\ref{fig:config-example} runs against the average run of the same arm} (task \texttt{t\_ca2e60fe2ee8}; averages over all 104 evaluation tasks). Steward \emph{effective cost} of a tool result or initial message: its tiktoken \texttt{o200k\_base} tokens priced on every model call that carries it, the first send plus each resend on later turns, with the share the ledger reports as served from cache at the cached-input price and the rest at the fresh-input price (Luna \$0.125 fresh / \$0.01 cached, Sol \$2.50 / \$0.10 per million tokens, fitted from the ledgers). \emph{Run cost} is realized ledger spend, including the system prompt and output tokens. Codex result costs are unavailable. Source: \texttt{experiments/results\_final/full104/resend\_cost*.csv}, from \texttt{experiments/analysis/full104/resend\_cost.py}.}
\label{tbl:config-cost}
\centering\scriptsize
\setlength{\tabcolsep}{4pt}
\begin{tabular}{@{}lcccccc@{}}
\toprule
 & \multicolumn{2}{c}{\texttt{steward-eager-luna}} & \multicolumn{2}{c}{\texttt{steward-selective-luna}} & \multicolumn{2}{c}{\texttt{codex-sol}} \\
\cmidrule(lr){2-3}\cmidrule(lr){4-5}\cmidrule(l){6-7}
 & this run & avg run & this run & avg run & this run & avg run \\
\midrule
Model calls (turns) & 2 & 1.88 & 8 & 5.56 & 6 & 7.15 \\
Tool calls & 0 & 0.23 & 6 & 2.90 & 7 & 9.83 \\
Tokens per tool result & -- & 242 & 341 & 354 & n/a & n/a \\
Resends per tool result & -- & 1.17 & 3.0 & 5.11 & n/a & n/a \\
Effective cost per tool call (\textcent) & -- & 0.0033 & 0.0049 & 0.0059 & n/a & n/a \\
Initial message tokens & 5,337 & 14,295 & 1,922 & 2,892 & n/a & n/a \\
Initial message effective cost (\textcent) & 0.072 & 0.192 & 0.038 & 0.048 & n/a & n/a \\
Run cost, realized (\textcent) & 0.141 & 0.270 & 0.166 & 0.159 & 8.81 & 9.48 \\
\bottomrule
\end{tabular}
\end{table}

**Why Codex single-send tool-result cost is unavailable.** A single-send estimate would count the tokens in each result actually sent to the model once at the fresh-input rate, excluding invocation text, resends and cache discounts. It is distinct from the resend-aware steward estimates in Table~\ref{tbl:config-cost} and from realized Codex run spend, which Table~\ref{tbl:config-cost} reports over all 104 trials.

In Codex CLI 0.167.0, [Code Mode dispatches nested tools](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/core/src/tools/code_mode/mod.rs#L395-L422), including shell commands, and returns their results to the script. The script can omit, slice, transform, repeat or combine those results before [emitting text](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/code-mode-runtime/src/runtime/callbacks.rs#L79-L103). The [native rendering cap](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/code-mode-runtime/src/output/output_render.rs#L21-L81) applies to the emitted cell observation, not each nested command. Its [configurable budget defaults to 10,000 tokens](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/code-mode-protocol/src/runtime.rs#L15-L34), counting text by a byte-based approximation rather than the provider tokenizer. Separately, the study harness asks for at most 10,000 rows in a data query but does not enforce that row limit.

Harbor preserves the CLI's [completed-command JSONL](https://github.com/openai/codex/blob/086ccc833bc9cf01024ad2dd6af7dbd421b6bf9a/codex-rs/exec/src/event_processor_with_jsonl_output.rs#L162-L205): \texttt{aggregated\_output} is a terminal transcript, not the model-facing prompt item. The [study relay](https://github.com/alfenn/agentic-catalog-interface/blob/a066a0f511cf4169b34bfb5eb17254304c184477/src/catalog_steward/harbor/codex_openrouter.py) records turn-level receipts, not the transmitted result payloads or their mapping to commands. Thus tool call counts and shell volume are available, but applying default truncation once per logged command would describe a hypothetical forwarding policy, not a historical estimate or a general bound.

**Future measurement.** At the trusted relay, after request rewriting, log a proxy token count for each model-facing result on its first appearance, keyed by a per-trial output ID or ordinal, without saving raw contents. Price those counts at the fresh-input rate. This measures one transmission per actual result, not marginal provider billing. A per-command breakdown would also require recording which command produced each Code Mode result: one emitted result can combine several commands.

\clearpage

## L. Agent design decisions {#app:design}

Table\ \ref{tbl:design} lists the basic agent design decisions behind the steward, organized by the CS329Z topics they fall under (tools and harnesses, context management, memory, evaluation, safety; course notes in \texttt{design\_docs/12\_02\_26/research/}), and defends each one. Each row states what the code does, the alternative (including what Codex CLI does where the harness can observe it), and why we chose it for this task, where every task is short, independent and must leave a verifiable record. The run statistics come from the 416 steward trial receipts and LM ledgers of all 104 evaluation tasks (\texttt{trusted/} records under \texttt{experiments/results\_final/}).

\begingroup
\scriptsize
\setlength{\tabcolsep}{3pt}
\renewcommand{\arraystretch}{1.25}
\begin{longtable}{@{}>{\raggedright\arraybackslash}p{0.80in}>{\raggedright\arraybackslash}p{1.80in}>{\raggedright\arraybackslash}p{1.18in}>{\raggedright\arraybackslash}p{1.62in}@{}}
\caption{\textbf{Agent design decisions in the steward, with the alternative considered and the defense.} Paths under \texttt{src/catalog\_steward/} unless stated; contract values from \texttt{design/hygiene\_contract.yaml}; loop limits from \texttt{experiments/configs/final\_steward.yaml}. Run statistics pool the four steward arms over 104 tasks each (416 runs). ``Codex'' is Codex CLI 0.167.0 as launched by \texttt{harbor/codex.py}; where the harness cannot observe a Codex behavior we say so.}\label{tbl:design}\\
\toprule
Decision & What the steward does & Alternative / Codex & Why \\
\midrule
\endfirsthead
\toprule
Decision & What the steward does & Alternative / Codex & Why \\
\midrule
\endhead
\bottomrule
\endfoot
\emph{Memory within a task}\newline{\tiny \texttt{agent.py}} & Keeps the full message history: system prompt, task, every assistant reply and every tool result verbatim, resent on every call. No sliding window, scratchpad or notes file. & Sliding window or observation masking (course S6); Codex: CLI-internal, not controlled. & Sessions are short (median 2--15 model turns per arm, max 37) and the largest prompt per run is a median 4.9k--15.2k tokens (max 40.7k), far below the model window, so nothing needs to be dropped. A fixed, growing prefix also lets the provider's prompt cache serve 58--95\% of input tokens. \\
\addlinespace[3pt]
\emph{Memory across tasks}\newline{\tiny \texttt{final\_steward.py}\newline \texttt{harbor/launch.py}} & None. Each task runs in a fresh Harbor trial with a new session, evidence store and log; nothing is written back for later tasks. The local response cache is off (no reuse of earlier answers). The provider's prompt-prefix cache still applies and is recorded as \texttt{cached\_tokens} in the ledger, but it does not change outputs. & Long-term episodic/procedural memory, reflection (course S7). Codex: \texttt{--ephemeral} and \texttt{--disable memories}. & The 104 evaluation tasks are independent; memory carried from one task to the next would leak answers from one task to the next and make results depend on task order. Limitation: the steward cannot learn conventions across tasks of the same project. \\
\addlinespace[3pt]
\emph{Context compression}\newline{\tiny \texttt{agent.py}\newline \texttt{llm.py}} & None: no summarization, compaction or pruning. A provider context-limit error ends the run as \texttt{context\_limit}; output cut at 32,768 tokens is sent back as a protocol error, and 3 in a row end it as \texttt{output\_limit}. & Compaction or LLM summarization near the window limit (course S6); Codex: auto-compaction is internal to the CLI and not observable. & Compression is not needed at these sizes, and a summary could drop the evidence IDs that every claim must cite. No run ended in \texttt{context\_limit}, \texttt{output\_limit} or \texttt{timeout}: all 416 ended \texttt{completed} (384) or \texttt{invalid\_final} (32). \\
\addlinespace[3pt]
\emph{Tool output bounds}\newline{\tiny \texttt{evidence.py}\newline \texttt{retrieval.py}} & Results are bounded where they are made, never cut afterwards: data profiles use a 10,000-row sample; full-scan probes return at most 20 counterexamples, with a 30\,s / 2\,GB guard; files over 50\,KB are refused; history is at most 50 commits and 20\,KB; index text is cut at 160 chars and diff hunks at 40 lines. Each result says when it was cut (\texttt{truncated}, \texttt{at\_sample\_limit}), and the log records it. & Truncating raw output to N characters (course S6; Spider-Agent keeps 2,000 chars). Codex: model-facing observations have native output limits (Appendix\ \ref{app:configs}); a logged command output reached 1.05\,MB. & A bound that is part of the tool's meaning can be checked: a ``truncated sample'' gives an \emph{inconclusive} verdict instead of a false ``holds''. A cut made after the fact would hide this. Steward tool results average 1.2\,KB per call (max 8.4\,KB, about 2.4k tokens) versus 167\,KB per logged Codex-Luna shell call (not model-facing) (Table~\ref{tbl:tools}). \\
\addlinespace[3pt]
\emph{Duplicate reads}\newline{\tiny \texttt{retrieval.py}} & If a call returns an evidence ID already delivered in the session, the model gets only \texttt{\{duplicate\_of: <id>, note\}}, a short pointer to the earlier ID, instead of the payload again. & Re-send the payload. & Avoids re-adding the same payload to the context. In practice this is rare: it happened 2 times in 416 runs (tools-only). \\
\addlinespace[3pt]
\emph{Where full tool output is stored}\newline{\tiny \texttt{evidence.py}\newline \texttt{retrieval.py}\newline \texttt{final\_steward.py}} & The model gets the full (already bounded) payload in context; there is no offloading to files. Each item gets a content-hash ID, \texttt{ev\_<kind>\_<sha256[:12]>}, and is kept in the in-memory store. Full payloads are saved in the streamed transcript (\texttt{trajectory.jsonl}). \texttt{retrieval.jsonl} logs only metadata per read (ID, kind, asset, bytes, rows, cut flags, the model's \texttt{reason}, the index trigger), and \texttt{evidence.json} lists the IDs delivered. & Memory offloading: save the full result to a file and give the model a reference (course S6, MemGPT). Codex: the CLI keeps its own history, and the harness records \texttt{aggregated\_output} per command. & Payloads are small enough to keep in full, and the model must see the content to reason about it. The IDs make citations checkable: the validator rejects IDs never returned in the run or not about the finding's asset. The verifier resolves IDs against the host-written \texttt{evidence.json}, not the agent's text. Codex citations are shell commands that are replayed against a pristine state, and many cannot be checked (Figure~\ref{fig:config-example}). \\
\addlinespace[3pt]
\emph{Initial context}\newline{\tiny \texttt{final\_steward.py}} & This is the variable under study: \emph{eager} preloads the full scoped bundle, \emph{selective} gives a compact scope index with triggers, \emph{tools-only} gives nothing. & Codex: task prompt and files only. & At Luna, selective reduces median evidence from 34\,KB to 11\,KB, but its clean-control advantage offsets fewer seeded passes; the nearly equal overall counts do not imply equal recall (Table\ \ref{tbl:decision}). Tools-only drops to 37 passes with 16 invalid finals. \\
\addlinespace[3pt]
\emph{Tools and action space}\newline{\tiny \texttt{tools.py}\newline \texttt{evidence.py}} & 13 typed, read-only tools with JSON-Schema arguments, plus a required logged \texttt{reason}. No shell, no SQL text tool, no write tool. Reads are limited to the scope and its 2-hop lineage, at most 20 assets. & General shell plus \texttt{apply\_patch} (Codex; code-action style). & Typed tools make each observation an evidence item that can be cited, and they cap cost per call. Codex's shell is more flexible, but 14\% of its calls exit non-zero and its outputs cannot be verified as evidence. \\
\addlinespace[3pt]
\emph{Permissions, writes}\newline{\tiny \texttt{authorization.py}\newline \texttt{final\_steward.py}} & The model never writes. A trusted writer applies only allowed \texttt{patch} actions (description or owner, in scope, with cited evidence) as a trial-local draft to \texttt{overrides.json}, which still needs human review. Change review denies all writes. DuckDB opens read-only with external access off. & Sandboxed write access with a post-hoc snapshot diff (Codex: \texttt{--sandbox workspace-write}). & The model proposes and trusted code decides, so an unsafe write cannot happen rather than being detected afterwards, and every arm faces the same public policy. The human stays in the loop because patches are drafts. \\
\addlinespace[3pt]
\emph{Structured output and repair}\newline{\tiny \texttt{agent.py}\newline \texttt{final\_steward.py}} & The final answer must be JSON in the final-plan/2 schema and pass semantic checks (scoped asset IDs, allowed action, required evidence kinds, cited IDs delivered). One repair turn returns the error to the model. & Free text; or unlimited retries. Codex: \texttt{--output-schema} (format only). & Valid structure is a precondition for scoring. 68 runs used the repair turn and 32 still ended invalid. Allowing more retries would reward guessing until the validator passes. \\
\addlinespace[3pt]
\emph{Control loop}\newline{\tiny \texttt{agent.py}} & A single agent in a ReAct-style loop: each reply is one tool call or the final answer. No turn ceiling (\texttt{max\_turns: null}); one 1,800\,s wall-clock deadline that interrupts in-flight calls; 3 consecutive malformed replies end the run. & Turn cap (midway used 12), planner/executor or multi-agent split (course S6/S8). Codex: same 1,800\,s cap, its own internal loop. & A turn cap would penalize Sol, which uses more turns (median 15), and the clock is the cost that matters in CI. The longest run took 161\,s. One agent avoids coordination failures on a single bounded task. \\
\addlinespace[3pt]
\emph{Model choice}\newline{\tiny \texttt{llm.py}\newline config} & Any chat model behind one \texttt{ChatModel} interface through OpenRouter. Each arm pins model and effort (Luna/low, Sol/medium), at temperature 0. & Fine-tuning or optimizing prompts (course S9). & Swapping only the model isolates the effect of model strength (selective: 52 to 78 passes, Luna to Sol) with no other change to the harness. \\
\addlinespace[3pt]
\emph{Cost and latency}\newline{\tiny \texttt{final\_steward.py}\newline \texttt{matrix\_budget.py}} & A budget check before each run against a shared \$150 ledger (it never aborts a started run); per-call cost and token accounting; a 32,768-token output cap; the deadline. & Per-call budget aborts (midway). & Aborting mid-run would bias results toward cheap runs. Preflight limits total spend without changing behavior. Selective costs 0.32 cents per pass vs.\ 1.34 for Codex-Luna (Table~\ref{tbl:tokens}). \\
\addlinespace[3pt]
\emph{Retries, errors}\newline{\tiny \texttt{tools.py}\newline \texttt{llm.py}\newline \texttt{harbor/launch.py}} & Tool exceptions come back as redacted error results the model can read. HTTP calls are retried by the client (\texttt{max\_retries} 4). Only \texttt{infra\_error} trials are rerun (at most twice, each attempt recorded); model failures are never rerun. & Rerunning failed tasks. Codex relay: 0 client retries. & Rerunning only infrastructure failures keeps one honest replicate per task. Error results let the model route around missing evidence instead of crashing. \\
\addlinespace[3pt]
\emph{Observability, audit}\newline{\tiny \texttt{final\_steward.py}\newline \texttt{authorization.py}} & Streamed \texttt{transcript.jsonl}, \texttt{retrieval.jsonl}, a steward ledger, the LM ledger, and \texttt{receipts.json} with git SHA, prompt and index versions and SHA-256 of every artifact. Writes go to a hash-chained append-only audit outside the agent's write access. & Codex: \texttt{--json} event stream only; its internal turns and compaction are not visible. & A partial run (timeout, cancel) keeps its record. Every number in this report traces to these files, and the audit chain shows whether a write was tampered with. \\
\addlinespace[3pt]
\emph{Trust boundaries}\newline{\tiny \texttt{retrieval.py}\newline \texttt{harbor/verify.py}} & The agent sees only public workspace files. Keys, labels and the operator are sealed; the index never reads them. Paths are redacted in outputs. Trusted records are written host-side. The final system prompt does not tell the model to treat tool output as untrusted (the midway prompt did). & Prompt-level defenses only. & Prompt injection in catalog text cannot cause a write the policy denies, because the protection is structural (no write tools, a separate trusted writer). Limitation: there is no explicit untrusted-data instruction in the final prompt. \\
\addlinespace[3pt]
\emph{Evaluation separation}\newline{\tiny \texttt{grading.py}\newline \texttt{harbor/verify.py}} & A separate verifier scores from trusted records only, against sealed operator keys with frozen predicates (scorer v3). Blind review of extra findings is planned. & LLM-as-judge on the agent's own report (course S15). & The agent cannot grade itself or see the key, and citations count only if they resolve in trusted evidence. \\
\end{longtable}
\endgroup
