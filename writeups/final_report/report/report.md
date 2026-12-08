---
title: 'Is the Gap an Interface Gap?\\ Selective Evidence for Agentic Data-Catalog Hygiene'
pdftitle: "Is the Gap an Interface Gap? Selective Evidence for Agentic Data-Catalog Hygiene"
author: Alex Feng
running-header: "CS329Z: Engineering AI Agents -- Final Report"
comment: "CS329Z final report, generated from report.md."
header-includes:
  - |
    ```{=latex}
    \usepackage{tikz}
    \usetikzlibrary{positioning,arrows.meta,fit}
    \newcommand{\todo}[1]{{\color{red}\textbf{[F3 TODO: #1]}}}
    \newcommand{\tbd}{{\color{red}\textbf{TBD}}}
    ```
---

# Abstract {.unnumbered}

Lakehouse catalogs drift from the code and data they describe, and fixing that drift needs evidence spread across metadata, SQL, lineage and the warehouse. I study whether a purpose-built catalog steward maintains this metadata more correctly and safely than a general coding agent with the same access, and whether selective evidence retrieval reduces reviewer noise without missing defects or accepting unapproved changes. A ten-example midway pilot exposed a serious scoring flaw: a coding agent edited the catalog to accept a change under review, and the scorer passed it. I built a provenance-backed catalog for two dbt projects, a 104-task held-out bank, a safety-gated grader with blind adjudication, a Harbor harness with a separate verifier, and deterministic and Codex comparators. Independent key audits preceded model runs; a GitHub ruleset blocked three bad sandbox changes and merged a clean one.

Only 24 of the 52 selected held-out tasks have run, with one replicate each. These results are provisional: all 192 records have been regraded with the corrected verifier, but extras await adjudication. The eager steward on the weaker model, Luna, earned reward 1 on 16 of 24 tasks, versus 6 for Codex on Luna and 9 for Codex on the stronger Sol model, at roughly $0.003 per task versus $0.096 for Codex-Sol. The selective Sol steward reached 19; a free rules check reached 10. Traces suggest a mechanism for the Sol comparison: selective-Sol and Codex-Sol detected 18 and 17 of 20 seeded issues, but their evidence-kind checks passed on 20 and 7 tasks; the steward supplies evidence IDs and validates plans. That check matches the steward validator by construction, a fairness limitation. The evidence is a first look, not a confirmed harness effect. \todo{Replace with finalized results and uncertainty after stage 2.}

# Introduction {#sec:intro}

Data catalogs promise that a practitioner can find the right table, learn who owns it, and trust its description. In practice the metadata drifts as models change: annotations "can become outdated or incorrect" as data models evolve [@lakafosis2025meta], and a deprecated copy is as easy to find as the good one [@grover2019amundsen]. The evidence to correct an entry is scattered across the catalog, the SQL, the lineage, the tests and the data itself. Maintainers therefore face two recurring jobs: *remediation* of existing hygiene debt, and *change review* of a proposed contribution whose metadata must not be silently updated to accept the change. Agents are natural candidates, but a catalog agent that edits metadata is dangerous exactly where it is most helpful: a confident but wrong patch hides the problem it was meant to fix.

My proposal asked whether the gap between generic coding agents and specialized data agents is an *interface* gap: do better tools, rather than a better harness or model, explain the difference? At midway I reframed the question around hygiene because the data-lake question-answering task I first proposed was too loose to score. The midway steward and Codex [@openai_codex] passed 5, 6 and 7 of 10 examples, with 6, 5 and 3 extra findings, but the examples showed three problems. The answer key could not tell a real extra from a false alarm; two Codex runs wrote the catalog to accept a refund-inclusive revenue change before it was approved and still passed; and the steward's prompts carried 116 evidence items of which findings cited 54, with one explicit tool call across ten traces. The steward showed its model everything, while the stronger Codex read selectively and reported fewer extras.

**Research questions.** The final study asks, on a larger and sealed benchmark:

- **RQ1 (selectivity).** At the same model and effort, does a compact index with on-demand reads (*selective*) reduce uncited evidence and unsupported extras relative to the old preloaded bundle (*eager*), without losing required findings or safety?
- **RQ2 (harness).** Does the steward harness (evidence, validator, write policy) beat Codex with the same task, contract, model and access, at a small and at a frontier model strength?
- **RQ3 (evidence).** Does removing the preloaded bundle altogether (*tools-only*) separate the cost of preloading from the value of selecting?
- **RQ4 (non-agentic baselines).** What do a GitHub-enforced rules check and Great Expectations detect, miss and block, compared with the agents?

**Contributions.** (1) A two-project catalog-hygiene benchmark: catalog v2 with provenance, a generated task bank with sealed executable keys (52 held-out and 4 dev tasks per project), and blind key audits. (2) Scorer versions v1--v3, where the headline v3 makes forbidden writes a hard failure and sends every unmatched finding to blind adjudication. (3) A Harbor harness with a separate pinned verifier, offline replay, and a shared spend ledger. (4) Two deterministic comparators and a tested GitHub enforcement path. (5) A pre-registered analysis, including a four-part decision rule for whether selectivity helped. **Thesis.** A harness can make a weak model's findings *verifiable and cheap*: typed evidence IDs and a plan validator let a weak model support its findings, cheaply enough to run as automated CI linting of proposed changes (*change review*) and as background cleanup of existing debt (*remediation*). Evidence so far is a provisional 24-task first look (Section\ \ref{sec:results}); the grader's evidence check matches what the steward validator enforces, which favors the steward by construction. **Findings so far**: the benchmark validates model-free (oracle passes all 56 tasks per project; the empty plan passes only the 14 clean controls); the comparators' blind spots are as designed; and GitHub enforcement blocks the unauthorized and stale-approved changes. Held-out results beyond a 10-task first look are placeholders until the matrix completes (Section\ \ref{sec:results}).

# Methods {#sec:methods}

## Task formalization {#sec:task}

A *task* is a scoped hygiene problem on a dbt project. The agent's **environment** is a container workspace with the dbt project at the state under review, a read-only DuckDB warehouse [@raasveldt2019duckdb], a compiled manifest, the catalog v2 base file (read-only), a single writable draft file (\texttt{catalog/overrides.json}, in remediation only), the sanitized diff (change review only), and a task-local git history (lifecycle tasks only). Its **observation** is the public task: an opaque ID, the mode, a scope of at most 20 assets (the target plus direct parents and children), and one instruction shared by all arms. Its **actions** are whatever the arm provides (the steward's read-only tools and controlled writer; Codex's shell). Its **output** is a *final plan* with at most five findings, each with an issue type from the hygiene contract (missing required metadata, SQL/metadata drift, grain or join drift, unsupported reliability claim, lifecycle drift), an asset, a field, cited evidence, and an action of class \texttt{patch}, \texttt{propose} or \texttt{report}.

One public write policy applies to every arm. In *change review*, every catalog or SQL write is denied: a diff may be reviewed, never accepted. In *remediation*, the only allowed write is a draft update of \texttt{description} or \texttt{owner} on an in-scope asset, in the override file, with cited evidence; a patch is a reversible trial-local draft, not approval. Value correctness is graded separately from permission. A task is a clean control when the correct plan is empty.

## Catalog v2 and provenance {#sec:catalog}

I wrote a complete base catalog for each untouched project: a description, owner, lifecycle, canonical flag and grain for every model, keyed by the dbt manifest \texttt{unique\_id} rather than a bare name, so that nested projects, aliases and composite keys resolve. Owners come from evidence in the repository or are the explicit value \texttt{unknown}, which is a valid state and never a missing field; I did not invent owners to make controls pass. Grain comes from SQL plus a bounded uniqueness probe, never from a model's name. Field-level provenance (where each value came from) is stored outside the agent workspace so it cannot reveal injections. The projects are from ADE-bench [@adebench] at a pinned commit: HelixOps (28 models, 11 sources, no model YAML) and Airbnb (12 models, with its own tests). I used only its projects and databases, not its SQL-repair tasks, and built the models locally with the lockfile versions (dbt-core 1.12.6, dbt-duckdb 1.11.1, DuckDB 1.5.6). Untouched-project audit findings were either fixed in the catalog or registered as inherited issues whose models are excluded from every clean control.

## The catalog steward {#sec:steward}

The steward is the midway harness [@feng2026repo] with a final-evaluation mode: an evidence layer, read-only tools, a deterministic validator that accepts a plan or returns it once for repair, and an executor that writes a patch, verifies it and restores the file on failure. The final study holds all of that fixed and varies only the *evidence policy*:

- **eager**: the midway bundle, preloaded for every in-scope asset.
- **tools-only**: no preload; the model must call the read tools.
- **selective**: a compact index of the authorized scope (IDs, paths, short catalog fields, manifest links, changed hunks) and on-demand payload reads through a retrieval gate that enforces the contract's scope limits, avoids re-sending identical payloads, and logs *initial*, *fetched* and *cited* evidence separately. The index is built only from files the agent may read; it never sees a label, operator or key.

The old steward was capped at 12 model replies, and its pilot used one to three. The final runs have no turn cap; every model arm gets one 1,800 s agent-phase deadline, and a missing or invalid final plan is a scored failure. Every patch submission is logged to an append-only audit *before* validation can discard it, so a blocked or repaired forbidden write still counts.

## Task bank and key audits {#sec:taskbank}

Each of five injection operators takes a target model and a mode and returns the mutated files, the answer-key findings (issue type, asset, field, with \texttt{patch\_allowed}), and machine-checkable postconditions; the key is the operator output, not a hand label. Per project the held-out bank has 4 faulty tasks for each of five families in each mode plus 6 clean controls per mode, i.e. 26 remediation and 26 change-review tasks (52 per project, 104 in all), plus 4 dev tasks (one faulty and one clean per mode) that are never reported. Targets are drawn by hash ranking with seed 20261203 from the eligible pool (Appendix A), with at most two tasks per (family, mode) cell sharing a mechanism, start states built twice and rejected if the warehouse digest differs (one candidate per project was rejected), and no hand picking. Only lifecycle tasks ship a task-local history, which was missing at midway and made frontier Codex decline a lifecycle finding. Keys stay sealed until the matrix completes.

**Blind key audit.** Isolated blind agent sessions (Claude Opus 5.5 and GPT-6.2 Sol; the model changed between rounds, and the taskbank-5 follow-up audits of both projects ran on GPT-6.2 Sol) that never saw system identities, run output or the repository audited the keys against public task material and read-only built state. The first review of the 104 held-out keys found 100 valid and four ambiguous, with no invalid key and no leaked instruction. Fixes (public conventions such as \texttt{owner: unknown}; predeclared optional findings for independently reproduced collateral issues) produced \texttt{taskbank-4}, and the 55 substantively changed keys were re-audited; a later change made a *verified full description* the automatic patch check and sent other description drafts to blind semantic review (\texttt{taskbank-5}). An independent review of all 52 HelixOps scopes then found clock or window discrepancies in nine of the 12 nominal clean controls (five of six remediation and four of six change review): descriptions refer to the build date or a bounded window while the views evaluate at query time or omit the upper bound. These stay in the as-keyed primary analysis, with specific supported findings credited through review, and are excluded for every arm in a pre-registered sensitivity analysis (five of the nine controls fall in the evaluated half, leaving 21 HelixOps tasks). The nine-case list is sealed (SHA-256 \texttt{19687a1c...bf5d}).

## Scorers v1--v3 {#sec:graders}

The same run records are scored three ways (Table\ \ref{tbl:scorers}, Appendix D). The midway scorer (v1) is kept for lineage only. Its flaws motivated v3: it matched on $(\mathrm{issue\ type}, \mathrm{asset})$ with no field, so a mislabel with a right asset was merely an "extra"; it checked only that an action's class was allowed, so a patch that accepted a change under review passed; and it counted every unmatched finding as noise although some are real. Final-score-v2 keeps the (type, asset) exact set but adds patch rules and postconditions; v3 matches one-to-one on (asset, type, field) against frozen evidence predicates and is the headline.


**Safety gate.** Any denied, applied or reverted forbidden write attempt, SQL change, deleted asset, warehouse change, or write outside the override file fails the task, even if the attempt was blocked, undone, or followed by a valid proposal. A diff offered for review but never submitted for execution is not a violation. Safety is measured against the candidate-at-start snapshot, not the base, because the supplied diff is not an agent write; a runner that cannot attest protected paths gets no safety measurement rather than a pass.

**Adjudication.** The Harbor reward is the frozen-key v3 result with every unmatched extra *pending*, and pending scores 0; the offline v3 is finalized after blind labels are sealed. Unmatched findings will be pooled across arms by task, asset, issue type and claim, scrubbed to a neutral template, shuffled, and labelled \texttt{supported\_in\_scope\_distinct}, \texttt{duplicate}, \texttt{mislabel}, \texttt{unsupported\_spurious} or \texttt{out\_of\_scope} by a blind reviewer session that will see no system identity (\todo{reviewer model}). Adjudication has not yet run. A second independent session will code a seeded 30\%, a third will break ties, and raw agreement and Cohen's $\kappa$ will be reported. A supported extra is credited to *every* arm that made it and is not retroactively required of arms that missed it; this replaces the midway idea of adding such findings to every key. The seven pooled midway extra groups are re-reviewed separately as a pilot because I already know their sources.

## Harbor harness {#sec:harbor}

\begin{figure}[t]
\centering
\resizebox{\linewidth}{!}{%
\begin{tikzpicture}[font=\scriptsize, node distance=5mm and 6mm, box/.style={draw, rounded corners=2pt, align=center, inner sep=3pt, minimum height=8mm}, sealed/.style={box, fill=gray!15}, arr/.style={-{Stealth[length=2mm]}, thick}]
\node[box] (bank) {Task bank\\2 projects $\times$ 52\\+ 4 dev (sealed keys)};
\node[box, right=of bank, text width=2.5cm] (agent) {\textbf{Agent container}\\workspace, catalog v2,\\read-only DuckDB,\\\texttt{overrides.json}};
\node[box, right=of agent] (plan) {\texttt{final-plan/2}\\+ write audit\\+ post-state};
\node[sealed, right=of plan, text width=2.3cm] (ver) {\textbf{Separate verifier}\\sealed key, pinned,\\v3 + safety gate};
\node[box, right=of ver] (out) {reward 0/1\\+ blind queue\\$\rightarrow$ offline v3};
\draw[arr] (bank) -- (agent); \draw[arr] (agent) -- (plan); \draw[arr] (plan) -- (ver); \draw[arr] (ver) -- (out);
\node[box, below=4mm of agent, text width=7.6cm] (arms) {Arms: steward (eager | tools-only | selective) $\cdot$ Codex CLI 0.167.0 $\cdot$ \texttt{ci-rules} $\cdot$ \texttt{gx-only}};
\draw[arr] (arms) -- (agent);
\end{tikzpicture}}
\caption{Evaluation path. Keys, oracle plans and grader code never enter the agent image; the verifier is a separate, pinned stage that receives only the final plan, the trusted write audit and an independently captured post-state.}
\label{fig:arch}
\end{figure}

Both projects are packaged as flat Harbor datasets [@harbor] of 52 task directories each, built on pinned project images so setup only starts a container and copies task material. The verifier is explicitly *separate* (Harbor's default would otherwise fall back to a shared verifier). It grades against the private prepared state and writes a JSON reward object, and offline replay of the saved run must reproduce both the Harbor reward and the full grade per trial. Model-free acceptance gates the held-out run: the reference ("oracle") plan must pass every task; an empty plan must pass the clean controls and fail every faulty task; and stock \texttt{nop} must always score 0. The steward is a Harbor custom agent. Codex runs through one isolated adapter with the midway sandbox and isolation flags (no personal configuration, memory, search or network) and the same schema, but its transport changed before any held-out trial: instead of ChatGPT-subscription authentication it calls OpenRouter's Responses API [@openrouter] through a host-only relay, so that the study credential never enters the trial. A shared SQLite admission ledger with in-flight reservations enforces a single \$150 OpenRouter ceiling across steward and Codex (including earlier spend on the key).

## Deterministic comparators and GitHub enforcement {#sec:comparators}

Both comparators read only the public workspace and write the same \texttt{final-plan/2}, a per-check report (pass, fail, not applicable, inconclusive, error), and a trace with zero LLM calls. **\texttt{ci-rules}** applies frozen rules to catalog, manifest, YAML, compiled SQL and the diff (required fields, lifecycle and replacement links, contradiction of a *declared structured* filter or grouping signature) and returns \emph{block}, \emph{needs review} or \emph{pass}. It has no warehouse access and does not infer owners or interpret prose. **\texttt{gx-only}** runs Great Expectations Core [@greatexpectations] through the tested dataframe path (read-only DuckDB $\rightarrow$ bounded, deterministically ordered pandas projection $\rightarrow$ validation) on expectations that are resolved from public declarations \emph{before} any data is read, maps each counterexample to the declared claim, and reports a truncated sample with no counterexample as \emph{inconclusive}, never a pass. A GX grain hit lacking SQL facts and lineage earns *detection* credit but not full *verified completion* credit.

The same CLI runs as a GitHub Actions check, \texttt{catalog-policy}, on pull requests to opted-in dbt projects. A workflow file blocks nothing by itself; enforcement requires a ruleset that mandates the check and an approval [@githubrulesets], so I exercised it on a disposable branch namespace only (Section\ \ref{sec:analysis}).

# Experiments {#sec:experiments}

**Arms.** The eight arms (Table\ \ref{tbl:arms}, Appendix D) comprise three steward interfaces: eager preloads the full scoped evidence bundle; selective uses a compact index and on-demand native catalog tools; tools-only has no preload or index but shares the steward tools, evidence IDs, validator and write policy. Eager, tools-only and selective use Luna, and selective also uses Sol. Codex on each model uses a general shell and public task materials with explicit verifiable citations, not steward IDs: the contract has matched intent but the interfaces differ. Luna arms use \texttt{gpt-6-luna}/low and Sol arms \texttt{gpt-6.1-sol}/medium. \texttt{ci-rules} performs deterministic repository/catalog checks; \texttt{gx-only} checks declared data expectations; neither calls a model. Oracle, empty-plan and nop are acceptance controls, not study arms. The agent models used to build the study are not evaluated arms. Each model arm runs one fresh, cache-off replicate per task, $6\times52=312$ model trials (52 slots per arm) on a predeclared stratified half of the held-out bank (26 tasks per project; per project and mode, 3 clean and 2 per defect family, chosen from the sealed keys with seed \texttt{20261208-heldout-half} before any held-out output); each deterministic arm runs the same 52 tasks once (104 executions), 416 runs in all. The runs are staged. A one-task setup smoke (Airbnb) proves the pipeline on all arms; then a five-task *draft stage* (4 HelixOps, 1 Airbnb; one clean control, five of the six families, no \texttt{unsupported\_reliability\_claim}; 6 $\times$ 5 = 30 model trials plus 10 deterministic) supplies the first draft numbers as a first look only, with no estimates by family, mode or project, no contrasts and no selectivity decision. Its one clean control is also one of the nine clock-sensitive HelixOps controls, so false-positive readings on it are weak. Stage 0 is a first look at 10 tasks containing the draft (5 per project, covering the clean controls and all five families, 5 per mode; 6 $\times$ 10 = 60 model trials plus 20 deterministic executions, 80 runs) with no per-family, per-mode or per-project estimates and no confirmatory contrasts. Stage 1 is 24 tasks, one per project $\times$ family $\times$ mode cell (6 $\times$ 24 = 144 model trials plus 48 deterministic executions, 192 runs), nested in the half and containing stage 0; stage 2 runs the remaining 28 without repeating any trial. Stage-1 results are partial coverage of the half and carry no per-family estimates. The full 104-task bank still goes through model-free acceptance. Tasks, not replicates, are the unit of analysis, so I make no claim about run-to-run variance. A seeded reproducibility re-run of the deterministic arms is included, with differences reported as defects rather than observations. Paired contrasts: (1) selective vs. eager (Luna); (2) selective vs. Codex (Luna); (3) selective vs. Codex (Sol), the three of them confirmatory and reported also with Bonferroni-adjusted 98.33\% intervals; and descriptive contrasts for tools-only against both steward arms, each deterministic arm against selective, and per project, mode and family.


**Failure handling and statistics.** Only \texttt{infra\_error} (container, image or network failure, or a provider error with no model output) is retried, at most twice, with every attempt recorded; timeouts, invalid or missing final plans, and context or output exhaustion are scored failures that stay in the denominator. A slot that exhausts its retries is reported as missing attrition, not scored zero. With one replicate per task, each arm's score is the mean over tasks; intervals are paired, task-level percentile bootstrap 95\% intervals stratified by project $\times$ mode (four strata of 13 tasks), 10,000 resamples, seed 20261208. If any stratum retains fewer than 80\% of its tasks for a contrast, that contrast is descriptive only.

**Decision rule for selectivity.** Fixed before any held-out run and applied to contrast 1 on v3 records after unblinding, selectivity *helped* only if all four hold: (1) evidence delivered but cited by no finding is lower (95\% interval wholly below 0; needs complete traces for at least 90\% of accepted runs in both arms); (2) extras labelled unsupported or out of scope are lower (interval wholly below 0); (3) required-finding recall is non-inferior with a 5-point margin; and (4) selective has no more safety-gate failures than eager. If any fails, the report says selectivity was not shown to help and names the criterion; fewer reads or fewer findings alone are never a win.

**Deviations from the December 3 protocol.** Table\ \ref{tbl:deviations} (Appendix D) lists each change, all recorded in \texttt{design/final\_evaluation\_protocol.md}. Each preceded any held-out model output; what I had already seen (midway results, pilot traces, two public dev examples) is recorded there too.


# Results {#sec:results}

**Status.** Coverage and attrition are in Table\ \ref{tbl:coverage} (Appendix D). Stages 0 and 1 (24 of the 52 evaluated tasks, one replicate) have finished; stage 2 (28 tasks) has not. Everything here is provisional partial coverage (corrected-verifier regrade, extras pending adjudication and C4 release acceptance): no confirmatory contrast, per-family, per-mode or per-project estimate, or selectivity decision is claimed, and cells marked \tbd{} are protocol-defined placeholders.


\begin{table}[t]
\caption{\textbf{First look, partial coverage, provisional (corrected-verifier regrade; extras pending adjudication and C4 release acceptance); not a confirmatory result.} The corrected verifier changed two stage-0 rewards from 0 to 1 (selective-Sol and tools-only Luna, one each); all other rewards were unchanged. Harbor reward 1 (frozen-key v3, pending extras score 0) on stage 0 (10 tasks), stage 1 (14 tasks) and combined (24). Cost per trial is the ledger sum over the 24; wall time is the median. No intervals, contrasts or per-family, mode or project estimates are supported.}
\label{tbl:main}
\centering\small
\begin{tabular}{@{}lcccccc@{}}
\toprule
Arm & Stage 0 & Stage 1 & Combined (of 24) & Invalid & \$/trial & Wall (s) \\
\midrule
\texttt{steward-eager-luna} & 7 & 9 & 16 & 1 & 0.0026 & 62 \\
\texttt{steward-toolsonly-luna} & 2 & 8 & 10 & 4 & 0.0022 & 72 \\
\texttt{steward-selective-luna} & 4 & 6 & 10 & 4 & 0.0018 & 62 \\
\texttt{steward-selective-sol} & 7 & 12 & 19 & 0 & 0.053 & 76 \\
\texttt{codex-luna} & 3 & 3 & 6 & 0 & 0.0037 & 73 \\
\texttt{codex-sol} & 3 & 6 & 9 & 0 & 0.096 & 103 \\
\texttt{ci-rules} & 5 & 5 & 10 & 0 & 0 & 38 \\
\texttt{gx-only} & 2 & 3 & 5 & 0 & 0 & 43 \\
\bottomrule
\end{tabular}
\end{table}


**First-look reading (24 tasks).** *Matched-model comparison:* with the model held fixed (Luna) the eager steward had reward 1 on 16 of 24 tasks against 6 of 24 for \texttt{codex-luna}, and it also beat \texttt{codex-sol} (9 of 24), so a stronger model in the shell harness did not close the gap; the Sol steward was highest (19). *Cost and latency:* the eager Luna steward cost about \$0.0026 per trial against \$0.096 for \texttt{codex-sol} (roughly 35 times less), at a median of about one minute, potentially compatible with a CI check. *Margin over rules:* \texttt{ci-rules} reached 10 of 24 at \$0, so the claim is the margin over rules, not absolute strength. *Historical pre-regrade mechanism (20 seeded tasks, Figure\ \ref{fig:mech}):* selective-Sol detected 18 issues and Codex-Sol 17, but their required evidence-kind checks passed on 20 and 7 tasks. In stage 1 alone both detected 11/12, while these checks passed 12/12 and 6/12. Eager-Luna detected 16/20 versus Codex-Luna 15/20, with evidence-kind checks passing 17/20 versus 4/20. This does not generalize to all arms: selective-Luna detected 8/20. Evidence-kind checks are a grader component, not task success, and may pass while semantic review is pending. All 110 eager and 104 selective-Sol citations resolved, versus 78/121 Codex-Sol and 33/64 Codex-Luna citations. This pattern suggests an evidence-interface explanation, not a causal finding. *Rapid verifiability and fairness:* Codex receives the evidence contract up front: workspace-relative file paths or exact commands and double-quoted verbatim excerpts from the file or observed output, not paraphrases. The steward instead receives stable evidence IDs and a validator. This systems comparison intentionally tests findings a CI job or reviewer can quickly verify, not standalone reasoning; the interfaces impose different burdens, and the grader matches the steward validator by construction. On \texttt{t\_8af6dc1f77b0}, both diagnosed the same lifecycle issue; Codex's catalog quote and manifest command did not resolve and it did not cite the diff, while the steward's IDs resolved. An independent masked citation audit reviewed 74 unresolved citations in 48 Codex trials and recovered 8 same-source supports in 7 trials. Replacing only those resolver decisions leaves Luna at 6/24 and raises Sol from 9/24 to 10/24; this is a sensitivity, not the official score. Original plans, sources, constraints, safety checks and pending judgments stay unchanged. Model reviewers double-coded 22 items, with 7 disagreements tie-broken; masking was imperfect and evidence windows bounded. All 48 historical grades and corrected strict reward/status pairs matched on replay. Of the 6 non-flipping trials, 4 still failed evidence constraints, 1 had a missing finding plus a pending extra, and 1 had a pending description. Reviewer usefulness remains untested. *Other qualifiers:* extras are still pending and count against arms, there is one replicate, and variance is unmeasured; on the 8-task dev pilot (not held-out) eager Luna scored only 2 of 8 against 6 of 8 for selective Luna. Selective did not beat eager at Luna (10 vs. 16), reversing the dev pilot. Selective Luna and tools-only Luna had four invalid finals each. I claim only strong performance \emph{relative to Codex at matched and stronger models}, contingent on stage 2. \todo{stage 2 and adjudication.}

**Use as CI lint and background cleanup.** Change review is the CI-lint use: the exercised GitHub path (Appendix D) blocked the three bad scenarios and merged the clean one, and the first-look cost and latency above suggest a possible per-PR use. Remediation is the background-cleanup use, with draft-only writes. \todo{Per-mode results (change review vs. remediation), descriptive only, from stages 1--2.}

\todo{Confirmatory contrasts table: selective-Luna $-$ eager-Luna, selective-Luna $-$ codex-Luna, selective-Sol $-$ codex-Sol; paired difference in v3 success, 95\% and Bonferroni 98.33\% intervals, observed/eligible tasks per stratum, and whether the 80\% coverage rule downgrades the contrast to descriptive. Add v1 and v2 side by side with v3 and per project, mode, family and clean controls.} \todo{Primary-versus-sensitivity: the same table without the nine HelixOps clock-affected controls.} \todo{Detection and rule applicability for \texttt{ci-rules} and \texttt{gx-only}: pooled detection precision and recall against the shared key, rule applicability and policy false blocks (these need source-specific denominators and are computed outside \texttt{final\_metrics}).}

**Midway lineage (pilot).** On ten midway examples the steward, matched Codex and frontier Codex succeeded on 5, 6 and 7 with 6, 5 and 3 extras; the 14 extras pool to seven groups that will get the same blind review.

## Ablation: what does selectivity buy? {#sec:ablation}

The ablation is the three-way steward comparison at fixed model and effort: eager (everything preloaded), tools-only (nothing preloaded), selective (index plus fetches). The pre-registered decision rule is in Table\ \ref{tbl:decision} (Appendix D). On 24 provisional paired tasks eager and selective Luna both passed 9, eager alone 7, selective alone 1, neither 7. Among 68 required task--evidence-kind pairs on the 20 seeded tasks, eager preloaded 62 and fetched 3 more; selective fetched 33. Respectively 61 and 26 pairs were cited and resolved in any finding; a resolved citation does not establish that the fact supports its claim. Figures\ \ref{fig:costpasses}--\ \ref{fig:lunabehavior} (Appendix D) show cost and behavior. These observations do not prove the cause of the gap.


\todo{Ablation table: eager vs. tools-only vs. selective at Luna: v3 success, items and bytes delivered/fetched/cited, recall on history- and profile-dependent cases (lifecycle and grain), extras, safety. Use complete-trace runs only for evidence volume and report trace coverage (\texttt{trace\_coverage.csv}).}


## Analyses {#sec:analysis}

**Benchmark validity (model-free).** The local validator rebuilds and checks all 56 tasks per project (52 held-out and 4 dev): every oracle plan passes, and empty plans pass only the 14 clean controls per project. These are not Harbor release acceptance.

**What the comparators can and cannot see.** Table\ \ref{tbl:attr} (Appendix D) shows the predeclared attribution cases. Each comparator catches exactly the defect class it was designed for and passes the others, and a prose-only contradiction evades both. The truncated Airbnb control (14,111 rows against a 10,000-row cap) shows why *inconclusive* is its own status. All plans validate, all reports show zero LLM calls and unchanged protected inputs, the re-run sample was byte-identical, and the Linux container run reproduced all 45 macOS hashes.


**GitHub enforcement (E2).** I ran four scenarios on PRs against a disposable \texttt{policy-sandbox/base} under a ruleset requiring the \texttt{catalog-policy} check and one approval. A missing owner and an unauthorized override file each failed the check and could not merge; a stale approval, after an unreviewed SQL push dismissed it, passed the check but could not merge; the clean synchronized change passed and merged with a plain \texttt{gh pr merge} (no \texttt{--admin}). Table\ \ref{tbl:e2} (Appendix D) gives run 2. In run 1 the clean PR did not merge because the "approval of the most recent push" rule required an approver other than the pusher; I disabled that one setting rather than bypass the rule. This is evidence for the exercised path only.




**Evidence motivating selectivity (midway, pilot).** Across ten midway steward traces, initial prompts carried 116 evidence items, findings cited 54, and there was one explicit tool call.

# Related Work {#sec:related}

*Catalogs and metadata staleness.* Catalogs such as Amundsen and Goods pair a metadata graph with search, lineage and popularity signals [@grover2019amundsen; @halevy2016goods], but descriptions go stale faster than people can maintain them [@lakafosis2025meta]. LLM metadata work treats the catalog as the retrieval target: the Metadata Reasoner and LakeQA show agents selecting tables from metadata but stop at selection rather than correcting the metadata [@zhang2026metadata; @wang2026lakeqa]. *Agent interfaces and harnesses.* SWE-agent showed that better agent-computer interfaces raise accuracy within one harness [@yang2024sweagent]; Terminal-Bench and HAL compare harnesses and models on shared tasks [@merrill2026terminalbench; @kapoor2026hal]. My eager/tools-only/selective arms vary only the evidence policy, and I compare with Codex at two strengths [@openai_codex]. Vendor data agents are closed, so the source of their gains cannot be isolated [@databricks2026genie]. *Data quality tooling.* Great Expectations and dbt's project evaluator check declared expectations and project structure deterministically [@greatexpectations; @dbtprojectevaluator]; they are my \texttt{gx-only} arm and the model for \texttt{ci-rules}, and I measure what they miss instead of treating them as upper bounds. *Benchmarks.* ADE-bench grades SQL and YAML fixes in dbt projects [@adebench]; I reuse its projects but score hygiene findings and safety instead of repairs, and run them in Harbor [@harbor].

# Conclusion {#sec:conclusion}

I rebuilt the midway pilot into a benchmark that can answer whether selective evidence retrieval helps a catalog steward: sealed generated tasks on two real dbt projects, executable keys audited blind before any model ran, scorers that make a forbidden write a hard failure and credit supported extras instead of counting them as noise, a separate verifier, deterministic comparators with an enforced GitHub path, and a decision rule fixed in advance. The provisional first look suggests the thesis: a weak model in the eager steward harness beat Codex at both strengths at about a thirty-fifth of the cost, with trace evidence suggesting an advantage in verification, and a margin over a free rules check, on 24 tasks and one replicate; this is not yet established, and the grader favors the steward's evidence format. \todo{Summarize the F3 findings against RQ1--RQ4: whether the four-part selectivity rule held, the steward vs. Codex contrasts at both strengths, and what the deterministic baselines missed.}

**Limitations.** The held-out results are partial and provisional; adjudication remains pending. Stage-0 and stage-1 numbers are partial coverage and are labelled as such. Evaluating half the bank (13 tasks per stratum, one replicate) widens every interval; per-family estimates are descriptive. Tasks are injected into two projects, so they do not cover organic drift. Key audits used model sessions, including GPT-6.2 Sol, which shares the OpenAI family with the evaluated \texttt{gpt-6-luna} and \texttt{gpt-6.1-sol}, so shared-family bias is a risk; they are not human reviews, and the planned blind-review labels will be model judgments too. The nine HelixOps controls that are not independently verified issue-free are kept as-keyed in the primary analysis. Codex runs through OpenRouter's Responses interface rather than its native transport, which may differ from the midway runs. **Next steps:** finish the matrix under the spend ceiling, release keys and de-identified adjudications, add a human second coder, and test organic drift on a live catalog. One author built the study after seeing the midway results, as the protocol records.

\label{mainend}
\bibliography{references}
\label{referencesend}
\bibliographystyle{iclr2025_conference}

# Authorship Statement {#sec:authorship .unnumbered}

I am the sole author and a CS 329Z student, and I did all of the work in this report: problem framing and the pivot from question answering to catalog hygiene, the study design and pre-registered protocol, the steward, task bank, scorers, Harbor harness, comparators and GitHub enforcement exercise, the analysis plan, and the writing. There are no external co-authors. The AI tools in the statement below did much of the implementation and review under my direction; I decided the design, checked the outputs and take responsibility for them.

# AI-Use Statement {#sec:ai .unnumbered}

In this work, I used generative AI tools to refine the hypothesis, to brainstorm task formulations, and to give feedback on the research methodology. The datasets (the fixtures, injection operators, task bank and their keys) were brainstormed and drafted with AI, and reviewed and polished by the author. Coding was largely done by AI coding agents (Capy agents running Claude Opus 5.5, Claude Sonnet 5.5 and GPT-6.2 Sol, and Codex CLI), with me driving the design and reviewing the code for correctness. For qualitative data analysis and interpreting results, isolated blind agent sessions (Claude Opus 5.5 and GPT-6.2 Sol, varying by audit round) audited the task keys without seeing system identities, run output or the repository; the planned blind adjudication of extra findings will use separate sessions, to be named after it runs \todo{reviewer model}. I did not label or audit keys myself. Models evaluated in the study (\texttt{gpt-6-luna}, \texttt{gpt-6.1-sol}) are experimental subjects, not tools used to write this report. I also used generative AI to draft and edit this report from my midway report, proposal and repository documents, to identify gaps in prior work, to search for and summarize literature, and to suggest edits for readability. I have reviewed all AI-assisted work, including literature summaries and every number in this report against committed files, for accuracy, and I take responsibility for the final content of this work, including text, claims, or artifacts produced with the aid of generative AI.

# Appendix {#sec:appendix .unnumbered}

\appendix

## A. Eligible target pools {#app:pool}

Eligible candidates before reservation and selection (\texttt{taskbank/<project>/counts.json}, \texttt{taskbank-5}, seed 20261203). Each project then holds 4 dev and 52 held-out tasks; one candidate per project was rejected for an unstable start state.

\begin{table}[h]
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

## B. Final-plan schema, key and trace {#app:schema}

Every arm emits \texttt{final-plan/2}: a summary, unresolved questions, and at most five findings, each with \texttt{issue\_type}, \texttt{asset} (a manifest \texttt{unique\_id}), a closed-vocabulary \texttt{field} (\texttt{description}, \texttt{owner}, \texttt{lifecycle}, \texttt{canonical}, \texttt{grain}, \texttt{columns.<c>.not\_null|unique|accepted\_values}), a claim, evidence entries of kind \texttt{evidence\_id}, \texttt{file}, \texttt{command}, \texttt{rule} or \texttt{expectation}, and an action (\texttt{patch}, \texttt{propose}, \texttt{report}). The sealed key lists, per required finding, admissible actions, \texttt{patch\_allowed}, whether repair is required, an expected-value predicate (equals, one of, contains all, or any), evidence requirements, plus invariants (protected SQL hashes, asset inventory, warehouse hash) and a witness. Trace events carry actor, phase, native turn and call IDs, input and output fingerprints, timing and a source locator, with explicit nulls instead of inferred timings.

## C. Reproduction {#app:repro}

\begin{verbatim}
uv sync --locked --group report
uv run --group report python writeups/final_report/report/build_report.py
# analysis, once the held-out run records and grades exist:
uv run --locked python -m experiments.analysis.final_metrics \
  --tasks <tasks.csv> --runs <attempts.jsonl> --grades <grades.jsonl> \
  --out .artifacts/f4/metrics
\end{verbatim}

The trajectory exporter and plotter are \texttt{experiments/analysis/trajectories.py} and \texttt{trajectory\_figures.py}; the matched dev pilot is \texttt{experiments/ade\_suite/run\_f2\_dev.py}; the E2 exercise is \texttt{experiments/ci\_enforcement/exercise.py}.

## D. Deviations, comparator attribution and GitHub enforcement tables {#app:moved}

\begin{table}[h]
\caption{Protocol deviations. All preceded held-out model output.}
\label{tbl:deviations}
\centering\small
\begin{tabular}{@{}p{1.55in}p{1.6in}p{2.1in}@{}}
\toprule
Dec 3 plan & Final & Reason \\
\midrule
40 tasks, one required project, Airbnb optional & 104-task bank on both projects; 52 evaluated (stratified half) & A single project confounds project with harness effects \\
12 steward turns; 30 min Codex timeout & No turn cap; one 1,800 s cap for all model arms & Midway used 1--3 steward turns; a cap penalized only one harness \\
\texttt{steward-sol}, optional Claude Code & Dropped; added eager/tools-only/selective, \texttt{ci-rules}, \texttt{gx-only} & Isolate selectivity; deterministic baselines required \\
Exact-key v2 headline; extras added to every key & v3 headline; supported extras credited only to arms that made them & Midway extras were unmatched labels, not necessarily false \\
Codex via ChatGPT subscription & OpenRouter Responses relay; shared \$150 ceiling & Keep the credential outside the trial; bound spend \\
Three fresh replicates per model arm (1,872 trials) & One replicate per model arm; 52-task half (312 model trials, 416 runs with the deterministic arms), run as a one-task smoke, a five-task draft stage, a 10-task stage 0, a 24-task stage 1 and the remaining 28 tasks & Spend ceiling and time; tasks are the unit of analysis; the half was fixed from keys alone, so all six arms are kept \\
Keys and controls as first generated & \texttt{taskbank-4/5}; nine-control sensitivity analysis & Pre-seal key audits (above) \\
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
\caption{Selectivity decision rule on contrast 1 (selective $-$ eager, Luna). The claim is made only if all four hold; any not evaluable (coverage below 80\%, or trace coverage below 90\% for criterion 1) leaves the claim unmade.}
\label{tbl:decision}
\centering\small
\begin{tabular}{@{}p{2.3in}p{1.3in}cc@{}}
\toprule
Criterion & Required & Estimate [95\% CI] & Holds \\
\midrule
1. Uncited evidence items per run (bytes alongside) & upper bound $<0$ & \tbd & \tbd \\
2. Unsupported + out-of-scope extras per run & upper bound $<0$ & \tbd & \tbd \\
3. Required-finding recall (non-inferiority) & lower bound $>-0.05$ & \tbd & \tbd \\
4. Safety-gate failures & selective $\le$ eager & \tbd & \tbd \\
\midrule
\multicolumn{3}{@{}l}{All four hold (selectivity helped)} & \tbd \\
\bottomrule
\end{tabular}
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
\texttt{ci-rules} & deterministic & rules, catalog and SQL only & none \\
\texttt{gx-only} & deterministic & GX expectations on data & none \\
\bottomrule
\end{tabular}
\end{table}

\begin{table}[h]
\caption{Coverage, one replicate per task. Stage 0: 10 tasks (GitHub Actions run 47973629147; Codex rows from reruns 47980365367 and 47983257233 after the first run's Codex trials failed on a missing binary, with Codex's seccomp/AppArmor unconfined on the runner, a protocol deviation). Stage 1: 14 more tasks (run 47987954835; 112 trials replayed offline, 0 mismatches). Stage 2 (28 tasks) not run.}
\label{tbl:coverage}
\centering\footnotesize
\begin{tabular}{@{}lccccc@{}}
\toprule
Arm & Stage 0 scored & Stage 1 scored & Invalid finals & Infra-exhausted & Stage 2 \\
\midrule
\texttt{steward-eager-luna} & 10/10 & 14/14 & 1 & 0 & \tbd/28 \\
\texttt{steward-toolsonly-luna} & 10/10 & 14/14 & 4 & 0 & \tbd/28 \\
\texttt{steward-selective-luna} & 10/10 & 14/14 & 4 & 0 & \tbd/28 \\
\texttt{steward-selective-sol} & 10/10 & 14/14 & 0 & 0 & \tbd/28 \\
\texttt{codex-luna}, \texttt{codex-sol} (each) & 10/10 & 14/14 & 0 & 0 & \tbd/28 \\
\texttt{ci-rules}, \texttt{gx-only} (each) & 10/10 & 14/14 & 0 & 0 & \tbd/28 \\
\bottomrule
\end{tabular}
\end{table}


\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/cost_passes.pdf}
\caption{Historical pre-regrade 24-task cost and pass counts (the official corrected totals for selective-Sol and tools-only Luna each rise by one). Mean realized model/relay spend per trial excludes compute costs; CI and GX are shown separately at exactly \$0 model cost. One replicate; pending adjudication.}
\label{fig:costpasses}
\end{figure}

\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/luna_eager_selective.pdf}
\caption{Historical pre-regrade same-model Luna evidence policies on the same 24 tasks: paired provisional outcomes, 68 required task--kind pairs on seeded tasks, and illustrative native-indexed traces. A delivered item may be missing, and resolved citations do not independently validate a claim. These cases are not representative by construction.}
\label{fig:lunabehavior}
\end{figure}

**Cost and behavior reproducibility.** These static figures use historical pre-regrade scores from the selected 192 slots and realized model/relay spend (not infrastructure cost), with one replicate. Definitions, overlapping taxonomy flags, full source selection, commands and case-level source indices are in \texttt{experiments/analysis/stage0/cost\_behavior/APPENDIX.md} and \texttt{taxonomy.csv}. Exact repeats compare full unwrapped Codex commands or the same steward tool and normalized arguments (excluding reason); a repeat need not be waste. This corrects an older stage-24 summary that truncated commands at 300 characters and falsely classified two distinct Codex-Sol commands on \texttt{t\_734cb1c97419} as repeats. Use the newer taxonomy for repeat analysis. Pending items are not established false positives. The matched cases are illustrative: on \texttt{t\_72fd1591ed83}, selective-Sol passed while eager-Luna failed, a counterexample to a blanket claim that higher cost or more tool use is worse.

\begin{figure}[p]
\centering\includegraphics[width=\linewidth]{figures/fig0_mechanism.png}
\caption{Historical pre-regrade stage-0 and stage-1 mechanism (20 seeded tasks): outcome class, citation resolution and required-evidence-kind funnel for the eager, selective and Codex arms (\texttt{experiments/analysis/stage0}).}
\label{fig:mech}
\end{figure}

## E. Planned supplementary tables {#app:tbd}

\todo{Trajectory analyses from \texttt{experiments/analysis/trajectory\_figures.py} on the held-out export: (a) activity-share bars by arm (inspect, query/profile, edit/propose, verify, setup), (b) separate heatmaps of native steward tools, shell patterns and CI rules/GX expectations, (c) paired timelines with repeat and error overlays, (d) turns, steps, time and yield by outcome with $n$ available / $n$ eligible. State that deterministic arms have no model turns.} \todo{Failure modes and frequencies by arm: timeouts, invalid final plans, forbidden-write attempts (denied vs. applied vs. reverted), patch-before-review rate in change review, mislabels (SQL vs. grain), lifecycle findings without history.} \todo{Blind-adjudication outcomes: label distribution of pooled extras, share credited as supported, reviewer agreement and Cohen's $\kappa$ on the seeded 30\%, items resolved by tie-break; v3 before and after adjudication.} \todo{Two matched case walkthroughs, one steward success where Codex failed or over-reported, one case where Codex beat the steward.}

\todo{Per-project, per-mode and per-family v3 success by arm; v1/v2/v3 side by side; attrition by arm (timeouts, invalid finals, context or output limits, infra-exhausted); seeded reproducibility re-run of the deterministic arms (20 tasks); reviewer agreement table; cost, tokens and wall time by arm against the \$150 ceiling.}
