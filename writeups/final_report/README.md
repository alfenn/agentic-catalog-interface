# Final report and demo

**Is the Gap an Interface Gap? Effective Harness Design for Agentic Data-Catalog Hygiene**

- **Paper:** [report.pdf](report/report.pdf)
- **Demo slides:** [final_demo_slides.pdf](demo/final_demo_slides.pdf)
- **Feedback:** [feedback.md](feedback.md)

## Summary

The project builds a benchmark of 104 data-hygiene tasks on two dbt projects and a *catalog steward* agent designed for them. It compares the steward with OpenAI's Codex CLI on the same models, and with two rule-based checks.

| Model | Steward (selective) passed | Codex passed | Steward cost per task | Codex cost per task |
|---|---|---|---|---|
| Large (Sol) | 78/104 (75%) | 44/104 (42%) | $0.055 | $0.095 |
| Small (Luna) | 52/104 (50%) | 30/104 (29%) | $0.0016 | $0.0042 |

The rule-based checks passed 39/104 (`ci-rules`) and 29/104 (`gx-only`).

These results are provisional. Each configuration ran once per task, and extra findings score 0 until a blind review that has not run. The grader also shares the steward's evidence format, so the gap is a system-level result on this grader. Full results are in [experiments/results_final/full104/](../../experiments/results_final/full104/README.md).

## Contents

| Path | Contents |
|---|---|
| [report/](report/) | The paper, its figures and its build scripts |
| [demo/](demo/) | The demo slides, speaker notes and figures |
| [PLAN.md](PLAN.md), [CHECKLIST.md](CHECKLIST.md) | Implementation plan and checklist for the final evaluation |
| [old_TODO.md](old_TODO.md) | The December 3 to-do list, kept for history |
| [final_report_spec_edit.pdf](final_report_spec_edit.pdf), [final_demo_spec.pdf](final_demo_spec.pdf) | Course requirements for the report and demo |

To rebuild the paper, see [Reproduce the paper](../../README.md#reproduce-the-paper-from-the-committed-results) in the main README.
