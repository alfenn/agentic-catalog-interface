# Agentic catalog interface

Code, data and results for the CS 329Z final project **Effective Harness Design for Agentic Data-Catalog Hygiene**. The project asks whether a purpose-built catalog steward agent keeps dbt catalog metadata more correct and safer than a general coding agent (OpenAI's Codex CLI) given the same access, and whether fetching evidence selectively, instead of preloading it, helps.

- **Paper:** [writeups/final_report/report/report.pdf](writeups/final_report/report/report.pdf) (source [report.md](writeups/final_report/report/report.md))
- **Final demo slides:** [writeups/final_report/demo/final_demo_slides.pdf](writeups/final_report/demo/final_demo_slides.pdf) (earlier LaTeX deck: [slides.pdf](writeups/final_report/demo/slides.pdf), with its script in [DEMO_NOTES.md](writeups/final_report/demo/DEMO_NOTES.md))
- **Evaluation protocol and deviations:** [design/final_evaluation_protocol.md](design/final_evaluation_protocol.md)
- **Results:** [experiments/results_final/](experiments/results_final/README.md), with the 104-task summary in [full104/](experiments/results_final/full104/README.md)

## What is in the repository

| Path | Contents |
|---|---|
| [src/catalog_steward/](src/catalog_steward/) | The steward agent ([final_steward.py](src/catalog_steward/final_steward.py)), its tools and validator, the grader ([grading.py](src/catalog_steward/grading.py)), the task generator ([ade/](src/catalog_steward/ade/)), the deterministic comparators, and the Harbor launcher and Codex relay ([harbor/](src/catalog_steward/harbor/)) |
| [experiments/ade_suite/](experiments/ade_suite/) | The two ADE-bench dbt projects (Airbnb, HelixOps SaaS): pinned sources, baseline catalogs, project images, task lists, and the GitHub Actions wave scripts and spend projections |
| [experiments/final_harbor_eval/](experiments/final_harbor_eval/README.md) | Browsable view of the 104 evaluation tasks and 8 development tasks, and the bundle preparation used in CI |
| [experiments/results_final/](experiments/results_final/README.md) | Every evaluation run: summaries, matrix plans, and each accepted trial's run record, final plan, trajectory and grade |
| [experiments/analysis/](experiments/analysis/) | Scripts that turn the run records into the paper's tables and figures |
| [experiments/configs/](experiments/configs/) | Frozen agent configurations ([final_steward.yaml](experiments/configs/final_steward.yaml) for the final arms) |
| [design/](design/) | Evaluation protocol, schemas, comparator rules and the hygiene contract |
| [writeups/](writeups/) | Proposal, midway report, final report and demo |
| [tests/](tests/) | Unit and regression tests ([tests/final/](tests/final/) covers the final evaluation) |
| [docs/midpoint.md](docs/midpoint.md) | The midpoint prototype (ten local episodes) and its commands, kept for the midway report |

## Setup

Prerequisites:

- [uv](https://docs.astral.sh/uv/) and `make`. `uv` installs Python and every locked dependency, including dbt Core and dbt-duckdb.
- Python 3.12 or newer for the Harbor group (`uv` downloads it if needed); the core package needs 3.11.
- To run evaluations: Docker (Docker Desktop on macOS, or Docker Engine on Linux arm64) and the GitHub CLI (`gh`), signed in.
- To build the paper and slides: a TeX distribution with `latexmk` (for example MacTeX or TeX Live).
- For paid model runs: an OpenRouter API key. Nothing else in this README needs one.

From the repository root:

```sh
make setup                      # copies .env.example to .env if missing, then uv sync
uv sync --locked --all-groups   # adds the harbor, gx and report dependency groups
make doctor                     # checks the non-live configuration
make test                       # deterministic tests (no network, no model calls)
```

Put credentials in `.env` (ignored by Git) or in the environment, never in a commit. `OPENROUTER_API_KEY` is read only for live calls. The other settings in [.env.example](.env.example) have working defaults.

## Reproduce the paper from the committed results

No network, Docker or model calls are needed. Each step reads only committed files.

```sh
# 104-task, eight-arm summary, subgroup statistics and paired contrasts
uv run python -m experiments.analysis.full104.summarize
uv run python -m experiments.analysis.full104.stats
# Preregistered selectivity decision (selective vs. eager Luna)
uv run --locked python -m experiments.analysis.full104.selectivity
# Sol context ablation (eager-, selective- and tools-only-Sol)
uv run python -m experiments.analysis.full104.sol_ablation
# Tool use, returned volume and resend-aware cost
PYTHONPATH=. uv run --group report python -m experiments.analysis.full104.tool_usage
PYTHONPATH=. uv run --group report python -m experiments.analysis.full104.resend_cost
# Codex per-tool-result cost from the telemetry rerun
uv run --group report python experiments/analysis/codex_telemetry/tool_cost.py
# Figures, then the paper (prints the page where the main text ends)
uv run --group report python writeups/final_report/report/make_figures_full104.py
uv run --group report python writeups/final_report/report/make_figures_tokens.py
uv run --group report python writeups/final_report/report/build_report.py
```

Each output folder's README lists its files and the command that regenerates them. `git diff` after a rerun should show no changes. The paper source is `report.md`; `report.tex` and `report.pdf` are generated from it.

The final demo slides are a PDF export from Google Slides, so they have no build step. The earlier LaTeX deck builds with:

```sh
latexmk -pdf -cd -quiet -interaction=nonstopmode writeups/final_report/demo/slides.tex
```

## Run the evaluation

All 104 evaluation tasks run on GitHub Actions (free arm64 runners) through [heldout-matrix.yml](.github/workflows/heldout-matrix.yml). The task bundle, the pinned verifier and the project images are published as the release [heldout-bundle-taskbank5-c4fix2-8a63d19f](https://github.com/alfenn/agentic-catalog-interface/releases/tag/heldout-bundle-taskbank5-c4fix2-8a63d19f), and every job checks them against their SHA-256 digests.

1. **Model-free smoke** (no key, no spend):

   ```sh
   gh workflow run heldout-matrix.yml --ref main \
     -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f -f package=taskbank-5 \
     -f task_list=experiments/ade_suite/taskbank/heldout_smoke1.json \
     -f arms=oracle -f shards=1 -f concurrency=1 -f canary=false
   ```

2. **Paid arms.** Set the repository secret `OPENROUTER_API_KEY`. Commit a spend projection for the wave, following the `experiments/ade_suite/gha/projection_*.json` files: `prior_key_spend_usd` must be at least the key's current usage, and the projected maximum must fit under the $150 cap. Then dispatch with the matching `key_spend_usd`. For example, the Codex telemetry rerun's first wave was:

   ```sh
   gh workflow run heldout-matrix.yml --ref main \
     -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f -f package=taskbank-5 \
     -f task_list=experiments/ade_suite/taskbank/heldout_first24.json \
     -f arms=codex-luna,codex-sol -f canary=true \
     -f canary_task_list=experiments/ade_suite/taskbank/heldout_canary_11_24.json \
     -f shards=20 -f concurrency=2 -f replicates=1 \
     -f key_spend_usd=38 -f cap_usd=150 \
     -f budget_projection=experiments/ade_suite/gha/projection_codex_telemetry_w1_1_24.json
   ```

   The workflow refuses to start if provider usage is above `key_spend_usd`. It runs a Codex canary first when one is selected, then the shards, then a merge job that replays every trial offline and writes the `heldout-combined` artifact. Arms: `steward-{eager,selective,toolsonly}-luna`, `steward-{eager,selective,toolsonly}-sol`, `codex-luna`, `codex-sol`, `ci-rules`, `gx-only`, plus the controls `oracle`, `empty-plan` and `nop`. Waves run one at a time because each needs the updated key spend. See [experiments/ade_suite/gha/README.md](experiments/ade_suite/gha/README.md) for the inputs and budget rules.

3. **Archive a run.** Download the artifact (`gh run download <run-id> -n heldout-combined`), copy the summaries and each accepted trial's records into `experiments/results_final/<name>_gha_<run-id>/` in the same layout as the existing run folders, and add the run to [experiments/results_final/README.md](experiments/results_final/README.md).

To run a single condition locally with Docker instead, prepare the bundle as in [experiments/final_harbor_eval/README.md](experiments/final_harbor_eval/README.md) and use the launcher, for example on the dev tasks:

```sh
uv run --group harbor --group gx python -m catalog_steward.harbor.launch run \
  --dataset <bundle>/taskbank-5/harbor_dev/airbnb --condition ci-rules --out .runs/dev-ci-rules
```

Model arms also need `--budget-path` and `--budget-projection`, Codex arms need `--codex-relay`, and the evaluation tasks need `--allow-held-out` (`launch run --help` lists every option). The Codex relay and its telemetry (per-turn cost, token usage, and each tool result sent to the model) are documented in [CODEX_RELAY.md](src/catalog_steward/harbor/CODEX_RELAY.md).

## Rebuild the tasks and images

The task bank is generated from the two pinned ADE-bench projects:

```sh
make ade-resources                              # fetch and verify the pinned projects and databases
make ade-images PLATFORMS="linux/arm64"         # build and check the project images
uv run python -m catalog_steward.ade.taskbank --help
uv run python -m catalog_steward.ade.harbor_pack --help
```

[experiments/ade_suite/images/README.md](experiments/ade_suite/images/README.md) and [experiments/final_harbor_eval/README.md](experiments/final_harbor_eval/README.md) give the full build, packaging and release steps. Released bundles are never overwritten; a new bundle gets a new tag.

## Notes

- Results are provisional: unmatched extra findings score 0 until blind review, which has not run. Each model arm ran once per task.
- The Codex telemetry rerun ([codex_telemetry/](experiments/results_final/codex_telemetry/README.md)) is a second Codex sample for measuring per-tool-result cost; the paper's Codex pass rates come from the original runs.
- The catalog-policy GitHub check ([catalog-policy.yml](.github/workflows/catalog-policy.yml), [experiments/ci_enforcement/](experiments/ci_enforcement/README.md)) runs the `ci-rules` comparator on opted-in dbt projects in pull requests.
