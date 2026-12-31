# Final demo notes (Wed Dec 9, 3:30pm PT)

Format (from `writeups/final_report/final_demo_spec.pdf`): **7 minutes** presentation, then **3 minutes** Q&A (at least one staff question). All team members are encouraged to speak. The rubric scores clarity (define terms, motivate before solving), craft (one idea per slide, figures over prose) and substance (show results and artifacts, not a narrated timeline).

**Final deck:** `writeups/final_report/demo/final_demo_slides.pdf` (24 slides, exported from Google Slides). The notes below, including all slide numbers, were written for the earlier LaTeX deck.

Earlier LaTeX deck: `writeups/final_report/demo/slides.pdf` (14 main slides + 5 backup). Build from repo root:

```bash
latexmk -pdf -cd -quiet -interaction=nonstopmode writeups/final_report/demo/slides.tex
latexmk -c -cd -quiet -e '$clean_ext="nav snm vrb"' writeups/final_report/demo/slides.tex
```

**Coverage.** All 104 evaluation tasks (52 per project, one replicate per arm) have completed: 832 accepted slots across eight arms. The first 24 were fingerprint-linked and regraded; the following waves of 28, 26 and 26 ran on the corrected verifier, and all three passed offline parity. Provisional full-study passes /104 (invalid finals): selective-sol 78 (1), selective-luna 52 (9), eager-luna 51 (6), codex-sol 44 (0), ci-rules 39 (0), toolsonly-luna 37 (16), codex-luna 30 (0), gx-only 29 (0); by task range 1-24/25-52/53-78/79-104 on slide 12. Pending extras and description reviews score 0. First 24 use the corrected-verifier regrade (2 rewards 0 to 1, both `t_b669ba690b34`); fingerprint exceptions apply; telemetry differs by arm. Cost, latency, safety and matched metrics will come from Subagent 22's `fe/full104-results` summary; until then slide 13 cost/latency figures are a 24-task historical subset. Blind adjudication and the preregistered selectivity decision remain pending.

**Historical 24-task subset on slides 10–12** combine `experiments/results_final/stage0_gha_47973629147/` and `stage1_gha_47987954835/`; stage-0 Codex results come from `stage0_gha_codex_47980365367/`, except `t_33e43a00a706__codex-luna__r1` from `stage0_gha_codex_47983257233/`. See `experiments/results_final/README.md`. Pass is v3 Harbor reward with extras pending; all results remain provisional.

**Placeholders.** Red `[TBD F3: ...]` marks results awaiting the remaining evaluation matrix or adjudication. Fill from `experiments/analysis/final_metrics` output (`arm_summary.csv`, `paired_estimates.csv`, `selectivity_rule.csv`, `coverage`). If F3 is partial, report completed/planned and label it partial; never fill from pilot or dev. Search `\todo` in `slides.tex`. Every other number is from a committed file (sources below).

## Through-line (user directive, updated with stage 1)

In the historical 24-task subset, eager-Luna passed more tasks than Codex at the same model and at the stronger Sol model. This is not a full-study verdict; corrected aggregation is pending. **Historical pre-fix mechanism snapshot** (`experiments/analysis/stage0/ANALYSIS.md`, cumulative 24 tasks): on 20 seeded tasks selective-Sol detected 18 vs Codex Sol 17; required evidence-kind checks passed 20 vs 7. On stage 1 alone both detected 11/12, with checks passing 12 vs 6. Eager-Luna detected 16/20 vs Codex Luna 15/20; checks passed 17/20 vs 4/20. Selective-Luna detected only 8/20 vs Codex Luna 15/20, so do not generalize detection parity across arms. Evidence-kind checks are a verifier component, not verified task passes, and can include pending reviews. Evidence IDs and validation are a plausible mechanism, not a causal finding: the grader and steward validator share the evidence contract.

**What the comparison measures.** Codex receives the evidence contract up front (`src/catalog_steward/harbor/codex.py`): cite an exact command or workspace-relative file path and include a double-quoted verbatim excerpt from the file or observed output, not a paraphrase. The steward instead receives stable evidence IDs and a validator. This is an intentional systems comparison of findings a CI job or reviewer can quickly verify, not a standalone reasoning test; the interfaces impose different burdens. In `t_8af6dc1f77b0`, both diagnose the same lifecycle issue, but Codex's catalog quote and manifest command do not resolve and it does not cite the diff. An independent masked citation-only audit recovered 8 same-source supports across 7 trials among 74 unresolved citations in 48 Codex trials. Corrected strict versus sensitivity: Luna 6/24 → 6/24, Sol 9/24 → 10/24. These are not official scores: original schema-valid plans and all safety, pending and source constraints remain unchanged. The audit used model reviewers and bounded evidence windows; masking was imperfect. Of 74 cases, 22 were double-coded, with 7 disagreements tie-broken. Historical full-grade parity and corrected strict reward/status parity each held for 48 trials. The remaining 6 nonflips comprised 4 evidence-constraint failures, 1 missing finding plus pending extra and 1 pending description.

Evidence (provisional, 24 evaluation tasks = stage 0 + stage 1, one replicate, regraded but pending adjudication; passes): selective-sol 19/24, eager-luna 16/24 (7+9), ci-rules 10, selective-luna 10, codex-sol 9 (3+6), toolsonly-luna 10, codex-luna 6 (3+3), gx-only 5. Mean cost per run eager-luna $0.0026 vs codex-sol $0.0956 (about 37x; stage 0 alone was about 33x); median wall 63 s vs 103 s. Stage 1 landed from `experiments/results_final/stage1_gha_47987954835` (112 trials replayed, 0 mismatches). Qualifiers: `ci-rules` passes 10/24 at $0, so the claim is the margin over rules; selective-sol is top overall; eager vs selective flipped from the dev pilot (`experiments/results_final/dev_pilot/`: eager-luna 2/8 with 1 invalid final, selective-luna 6/8, toolsonly 5/8, selective-sol 7/8, codex-luna 4/8, codex-sol 5/8; dev, not evaluation tasks); selective-luna and toolsonly-luna each have 4 invalid finals; "extremely strong" is not supported; contingent on stage 2 holding the ordering. Per-mode results descriptive only. CI evidence: E2 run 2 (ruleset blocked the 3 bad scenarios, merged the clean one).

## Evaluation-arm definitions

- **Steward eager Luna:** full scoped evidence preload; steward evidence IDs and validator; GPT-6 Luna, low effort.
- **Steward selective Luna and Sol:** compact index plus on-demand native catalog tools; GPT-6 Luna/low or GPT-6.1 Sol/medium.
- **Steward tools-only Luna:** no preload or index, but the same steward tools, evidence IDs, validator and write policy; GPT-6 Luna/low. This is not Simple-SWE-Agent.
- **Codex Luna and Sol:** general shell harness and task materials, with explicit verifiable citations rather than steward IDs; GPT-6 Luna/low or GPT-6.1 Sol/medium. Citation intent is matched, interfaces differ.
- **CI rules / GX-only:** deterministic repository/catalog policy checks / declared data expectations; neither calls a model.
- **Oracle / empty-plan / no-op:** acceptance controls, not main arms. Evaluated models are distinct from any Capy driver or subagent models.

## Script and timings (7:00)

| Time | Slide | Say |
|---|---|---|
| 0:00 | 1 Title | "I built an agent that keeps a data catalog honest, and I tested whether showing it less evidence makes it quieter without missing defects." |
| 0:20 | 2 Drift | Define *catalog* and *steward*. Example: SQL now counts refunded orders, description still says they are excluded. |
| 0:55 | 3 Prior work | Rules are cheap but can't read prose; data tests need hand-written expectations; coding agents read freely and can write the catalog. Open question: does showing less help? |
| 1:30 | 4 Architecture | Walk left to right: trigger, evidence, plan, validate, act. Everything cited; steward only writes a draft override. |
| 2:00 | 5 Why selective | Midway traces: 116 items shown, 54 cited, 1 tool call. Both Codex runs on the refund case rewrote the catalog and still passed. Three design decisions. |
| 2:40 | 6 Midway pilot | 5/6/7 of 10; extras 6/5/3; call it a pilot (many extras are unmatched labels, one clean control disputed). |
| 3:10 | 7 Benchmark | Two projects, 52 tasks each, eight arms, one replicate: 624 model trials and 208 deterministic executions, 832 accepted slots. The first 24 were regraded; later waves used the corrected verifier. Full-study scores are pending aggregation. |
| 3:50 | 8 **Live demo** | Run the `ci-rules` command (below), about 40 s including narration. Show `needs_review`, zero model calls. |
| 4:30 | 9 Enforcement | Ruleset blocks owner deletion and review-time write, stale approval, merges the clean change. |
| 5:00 | 10 Same Luna model | Eager 16/24 vs selective 10/24; paired: both 9, eager only 7, selective only 1, neither 7. The 68 task–kind pairs are a common denominator; preloaded or fetched does not mean independently verified support. Illustrative miss and counterexample, not causal proof. |
| 5:20 | 11 Mechanism (fig0, cumulative 24) | Codex gets the citation contract up front; steward gets stable IDs and validation. This tests rapid verifiability, not reasoning alone. Both diagnose `t_8af6dc1f77b0`, but Codex's quote and command do not resolve and the diff is uncited. The masked citation-only audit changes Codex Sol 9/24 to 10/24 and Luna stays 6/24; sensitivity only, not official. State the shared-contract fairness caveat. |
| 5:20 | 12 Full 104 passes | Selective-Sol 78/104 leads; Luna steward arms (52, 51) beat both Codex arms (44, 30); ci-rules 39; tools-only Luna 37 with 16 invalid finals. All provisional, no selectivity decision. |
| 5:30 | 13-14 Cost and matched pairs (full 104) | Mean USD/trial: selective-Sol 0.0554, Codex Sol 0.0948, eager-Luna 0.0027, selective-Luna 0.0016, Codex Luna 0.0042 (all 104 tasks). Matched pairs (both/first only/second only/neither): sel-Sol vs Codex Sol 37/41/7/19; eager-Luna vs Codex Luna 17/34/13/40; eager vs selective Luna 32/19/20/33 (tied); sel-Luna vs Codex Luna 22/30/8/44. Seeded/clean: sel-Sol 56/80, 22/24; eager 40/80, 11/24 (36 pending-extra trials). Safety: 2 denied owner-patch attempts on `t_4d4bbef72d5e`, 0 applied. Provisional. |
| 6:10 | 15 Paired contrasts | sel-Luna vs eager-Luna +0.010 [-0.106,+0.125] p=1.0 (tied); sel-Luna vs Codex Luna +0.211 [+0.106,+0.317] p=0.00047; eager-Luna vs Codex Luna +0.202 [+0.077,+0.327] p=0.0031; sel-Sol vs Codex Sol +0.327 [+0.211,+0.442] p~1e-6; sel-Luna vs tools-only +0.144 [+0.038,+0.250] p=0.017; eager vs tools-only +0.135 [+0.010,+0.269] p=0.059 borderline. Provisional, pending adjudication. No timeouts. Say aloud: selectivity did not beat eager at Luna; no selectivity decision; HelixOps clock-control sensitivity pending because the sealed nine-case list is unavailable (do not guess the list). Source `experiments/results_final/full104/stats.md`. |
| 6:40 | 14 Next | Pending status, release plan, open questions. Stop at 7:00. |

Suggested split if presenting with others: slides 1-5 / 6-10 / 11-13 (but the repo has one listed author; adjust).

## Live demo (model-free, offline, no secrets)

Do once beforehand (needs network only for first `uv sync`):

```bash
uv sync --locked
rm -rf /tmp/demo-ws
```

On stage, from the repo root (about 12 s for the first command, a few seconds for the second):

```bash
uv run python -m catalog_steward.comparators prepare-midway change_daily_revenue_filter --out /tmp/demo-ws/ws
uv run python -m catalog_steward.comparators ci-rules --workspace /tmp/demo-ws/ws --out /tmp/demo-ws/out
```

Expected last line (verified locally):

```
{"arm": "ci-rules", "findings": 0, "gate": "needs_review", "status_counts": {"error": 0, "fail": 1, "inconclusive": 0, "not_applicable": 7, "pass": 7}}
```

Then show `ls /tmp/demo-ws/out` (`plan.json report.json evidence.json trace.jsonl`) and `cat /tmp/demo-ws/ws/change.diff`.

Optional extras (all offline):

```bash
uv run python experiments/ci_enforcement/exercise.py simulate        # 4 scenarios, about 35 s; expect failure/failure/success/success
uv run python -m catalog_steward.demo codex --example change_daily_revenue_filter   # saved Codex run, shows its catalog write
open writeups/final_report/demo/assets/steward_input_trace.html                              # midway trace viewer (copy; page loads Google fonts, falls back without network)
```

## Fallback plan

1. **Command errors or is slow:** run `exercise.py simulate` or the saved-Codex command instead; both are offline.
2. **Terminal fails entirely:** show the expected output above on the slide 8 terminal block, and `writeups/final_report/demo/assets/steward_input_trace.html` / `experiments/ci_enforcement/evidence/enforcement_20261207T202328+0000.json` in a browser or editor.
3. **No laptop display:** present from `writeups/final_report/demo/slides.pdf` alone (slide 8 already shows the commands and result). Keep a copy on a USB stick and in the repo.
4. Do **not** run a live steward or Codex model call on stage (needs a key, costs money, slow).

## Likely Q&A

- **Is the steward better than Codex?** Answer from F3 only. Midway was 5 vs. 6 vs. 7 of 10, one run each, so no claim.
- **Why block on a write attempt?** Both midway Codex runs rewrote the catalog on the refund case and passed the old scorer; a correct diagnosis shouldn't excuse an unapproved write.
- **Are extras false positives?** Not necessarily: extras are judged blind by reviewers who don't know the system; supported distinct extras are not penalized as false.
- **Why two projects, and why one replicate?** Two projects avoid single-project overfitting. The evaluated set is a predeclared stratified half (52 of 104); per-family estimates are descriptive only, and a sensitivity analysis covers HelixOps clock controls (5 of 9 are in the half, leaving 21 HelixOps tasks). Oracle/empty-plan acceptance (C4) covers all 104 [TBD C4: confirm it ran]. The matrix uses one replicate per model arm (protocol deviation 2026-12-08), so there is no across-run variance or agreement claim; intervals are task-level bootstrap only, and run-to-run noise is a stated limitation.
- **CI enforcement caveat:** sandbox had one human reviewer, so run 1 could not merge the clean case; run 2 relaxed `require_last_push_approval` and does not test that protection.

## Sources of numbers

| Claim | File |
|---|---|
| 5/6/7 of 10, extras 6/5/3, 9/6/1 etc. | `writeups/midway_report/figures/results_table.tex` |
| 116 items, 54 cited, 1 tool call, Codex wrote catalog | `design/final_evaluation_protocol.md` (What had already been seen) |
| 104-task bank; 52 evaluated (26/project), 6 x 52 = 312 model trials / 104 deterministic / 416 total (one replicate; Deviations 2026-12-08 and 2026-12-08 (later)); half list, seed `20261208-heldout-half` | `design/final_evaluation_protocol.md`, `experiments/ade_suite/taskbank/heldout_half.json`, `heldout_first24.json` (stage 1) and `heldout_first10.json` (stage 0), `heldout_first5.json` and `heldout_smoke1.json` (Deviations "first-run stage of 24 tasks", "ten-task stage 0", "one-task setup smoke and five-task draft stage"), `experiments/ade_suite/taskbank/*/counts.json` |
| 28 / 12 models | `writeups/final_report/PLAN.md` |
| Enforcement table | `experiments/ci_enforcement/README.md`, `evidence/enforcement_20261207T202328+0000.json` |
| Comparator cases | `experiments/comparators/README.md` |
| Selectivity rule, bootstrap 10,000 / seed 20261208 | `experiments/analysis/FINAL_METRICS.md`, protocol Coverage section |

## Graphics reproducibility and interpretation

The two slide graphics are copies from `experiments/analysis/stage0/cost_behavior/`. See `APPENDIX.md`, `taxonomy.csv`, and the commands there. The graphics are historical 24-task pre-fix snapshots; regraded scores remain provisional pending adjudication. One replicate per task. Model/relay $0 excludes compute. Delivered items can be marked missing; resolved citations do not independently establish support. The full-command repeat audit corrects an older 300-character-prefix truncation: `t_734cb1c97419` / codex-sol commands [16] and [21] differ after the prefix and are not exact repeats. Do not infer that repeated calls or longer traces are waste. The citation-only audit is complete as a sensitivity analysis, not an official regrade.

## Full-104 figures

`writeups/final_report/demo/scripts/make_full104_figs.py` regenerates `figures/full104_*.png` from `experiments/results_final/full104/summary.json` (`uv run --group report python writeups/final_report/demo/scripts/make_full104_figs.py` from repo root). The 24-task trajectory/Luna graphics remain labeled historical snapshots.
