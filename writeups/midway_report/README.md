# Midway report

**Is the Gap an Interface Gap? Agent Tool Interfaces for Data Catalogs**

- **Report:** [report.pdf](report.pdf), with an [appendix](appendix.pdf)
- **Demo slides:** [demo/slides.pdf](demo/slides.pdf)
- **Feedback:** [feedback.md](feedback.md)

## Summary

The midway report presents the first catalog steward prototype and compares it with OpenAI's Codex CLI on ten hand-built examples from one small dbt project. Each condition ran once.

| Condition | Successes | Precision | Recall |
|---|---|---|---|
| Steward (small model) | 5/10 | 0.60 | 0.90 |
| Codex, same model | 6/10 | 0.58 | 0.70 |
| Codex, stronger model | 7/10 | 0.73 | 0.80 |

The steward missed the fewest problems but raised the most false alarms. The [final report](../final_report/README.md) follows up with a larger benchmark and a redesigned steward.

## Contents

| Path | Contents |
|---|---|
| [report.md](report.md), [appendix.md](appendix.md) | Editable text of the report and appendix |
| [figures/](figures/) | Report figures and results table |
| [demo/](demo/) | Demo slides, script and commands |
| [requirements/](requirements/) | Course requirements for the report, demo and video |

To rebuild the report and appendix, run `make report` from the repository root. The prototype is described in [docs/midpoint.md](../../docs/midpoint.md).
