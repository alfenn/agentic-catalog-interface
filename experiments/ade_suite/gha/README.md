# Evaluation stages on GitHub Actions (free public ARM runners)

Start at the [final Harbor evaluation setup](../../final_harbor_eval/README.md) for the browsable tasks and deployment overview. This page documents the workflow's dispatch and budget options.

`.github/workflows/heldout-matrix.yml` runs the Harbor launcher on `ubuntu-24.04-arm`
(arm64, matching the laptop images). Task packages, private keys and results are public by decision.

## 1. Publish the bundle (laptop, once per bundle change)

```sh
experiments/ade_suite/gha/make_bundle.sh            # add --dry-run to only print the checksums
```

Creates/updates the prerelease `heldout-bundle-taskbank5` with: `taskbank-packages.tar.gz` (taskbank-5 and
taskbank-5-optional-sql-facts), `verifier-2e23053c.tar.gz`, `egress-proxy-2.tar.gz`, `verifier-image-id.txt`,
and the project images the task Dockerfiles are `FROM` (`ade-*.tar.gz`, listed in `ade-image-ids.txt`).
The release notes hold a `sha256  asset` line per asset; every job re-verifies them. Image IDs are accepted
if they equal the laptop's recorded ID or the config digest in the tarball (the Linux runner's classic image
store reports the config digest, Docker Desktop's containerd store the manifest digest); architecture must be arm64.

The corrected C4 package is published separately as
`heldout-bundle-taskbank5-c4fix2-8a63d19f`. It contains only `taskbank-5`, not the optional SQL-facts
variant, and verifier `sha256:8a63d19f107c503e3425e6a69afd48aa69e32270226773594e4697079d826259`.
Create this new release from the laptop using `experiments/ade_suite/gha/make_c4_bundle.sh`; the script
refuses to overwrite an existing release. The original release remains available. Set `bundle_tag` on
dispatch; all setup jobs and shard jobs use the selected release. CI verifies each asset against that
release's notes and checks the verifier archive's manifest against `verifier-image-id.txt`.

For the nonduplicative deltas after the completed first 24, use
`heldout_delta_25_52.json` for 28 tasks and split `heldout_delta_53_104.json` into two disjoint
26-task waves. Run the three waves sequentially, refreshing provider-reported key usage and obtaining
an approved projection before each. Preserve the Codex 64-turn limit. Each canary list must be a subset
of its own wave; the default five-task canary is not a subset of these deltas. The wave and canary lists
are committed; approved projections remain to be prepared.
The existing `projection_stage1.json` only covers 14 tasks per arm. Under current conservative
reservations the full 52-task projection exceeds the $150 total cap, so it cannot be admitted as-is.
After the projection, wave lists and spend policy are approved, the command template for each wave is:

```sh
gh workflow run heldout-matrix.yml --ref <merged-branch> \
  -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f \
  -f package=taskbank-5 -f task_list=experiments/ade_suite/taskbank/heldout_delta_25_52.json \
  -f arms=steward-eager-luna,steward-toolsonly-luna,steward-selective-luna,codex-luna,steward-selective-sol,codex-sol,ci-rules,gx-only \
  -f canary=true -f canary_task_list=experiments/ade_suite/taskbank/heldout_canary_25_52.json \
  -f shards=20 -f concurrency=2 -f replicates=1 \
  -f key_spend_usd=<current-prior-spend> -f cap_usd=150 -f budget_projection=<approved-28-task-projection>
gh workflow run heldout-matrix.yml --ref <merged-branch> \
  -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f \
  -f package=taskbank-5 -f task_list=experiments/ade_suite/taskbank/heldout_delta_53_78.json \
  -f arms=steward-eager-luna,steward-toolsonly-luna,steward-selective-luna,codex-luna,steward-selective-sol,codex-sol,ci-rules,gx-only \
  -f canary=true -f canary_task_list=experiments/ade_suite/taskbank/heldout_canary_53_78.json \
  -f shards=20 -f concurrency=2 -f replicates=1 \
  -f key_spend_usd=<prior-after-first-wave> -f cap_usd=150 -f budget_projection=<approved-wave-two-projection>
gh workflow run heldout-matrix.yml --ref <merged-branch> \
  -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f \
  -f package=taskbank-5 -f task_list=experiments/ade_suite/taskbank/heldout_delta_79_104.json \
  -f arms=steward-eager-luna,steward-toolsonly-luna,steward-selective-luna,codex-luna,steward-selective-sol,codex-sol,ci-rules,gx-only \
  -f canary=true -f canary_task_list=experiments/ade_suite/taskbank/heldout_canary_79_104.json \
  -f shards=20 -f concurrency=2 -f replicates=1 \
  -f key_spend_usd=<prior-after-second-wave> -f cap_usd=150 -f budget_projection=<approved-wave-three-projection>
```

## 2. Dispatch

Model-free smoke (no key, no budget):

```sh
gh workflow run heldout-matrix.yml -f arms=oracle,empty-plan -f shards=5 -f concurrency=2
```

Full matrix (needs the repo secret `OPENROUTER_API_KEY` and an approved `matrix_budget` projection committed to the branch):

```sh
gh workflow run heldout-matrix.yml --ref <branch> \
  -f task_list=experiments/ade_suite/taskbank/heldout_smoke1.json \
  -f arms=steward-eager-luna,steward-toolsonly-luna,steward-selective-luna,codex-luna,steward-selective-sol,codex-sol,ci-rules,gx-only \
  -f shards=20 -f concurrency=2 -f replicates=1 \
  -f key_spend_usd=<provider-reported cumulative use> -f cap_usd=150 \
  -f budget_projection=<repo path to projection.json>
```

Inputs: `task_list`, `package` (`taskbank-5` or `taskbank-5-optional-sql-facts`), `arms`, `shards`, `concurrency`
(trials per runner), `replicates`, `key_spend_usd`, `cap_usd`, `canary`, `canary_task_list`, `budget_projection`. Any dispatch needs the workflow file on the default branch; use `--ref <branch>` to run a branch's copy. `plan` rejects a projection
that is denied or whose `cap_usd`/`prior_key_spend_usd` differ from the inputs.

## Canary and agent health

With `canary=true` (default) and any `codex-*` arm, a `canary` job first runs the Codex arms on
`canary_task_list` (default `heldout_first5.json`, nested in every larger list) across 5 shards. `canary-gate`
(`matrix.py gate`, `health.py`) then fails the workflow unless every Codex canary trial shows a working agent: status not
`infra_error`, at least 2 model turns (relay requests), at least one `command_execution` with exit code 0, and no
bwrap/sandbox error in any command output. An empty plan on a faulty task, or a model-side status such as
`invalid_final`, is a result and is only counted as informational. Codex model-stream disconnects (`turn.failed`
"stream disconnected") are classified `infra_error` and retried by the launcher; their unknown-cost turn is settled at
its padded reservation so the retry can reserve. The main `run` shards depend on the
gate and skip the canary's (arm, task) slots (`--exclude-task-list`); merge combines both sets, re-applies the health
checks to every Codex trial, and adds a per-arm table of mean turns and tool calls compared with the dev pilot
(`health_baseline.json`; arms below half the pilot are flagged). Ledger caps use `--cap-divisor`
(`shards + canary shards`), so canary and main shards together still stay under `cap_usd - key_spend_usd`.

## Codex container confinement

Codex trials get `security_opt: [seccomp=unconfined, apparmor=unconfined]` on their `main` service, the effective
confinement of Docker Desktop on the laptop. The Linux Engine's defaults block bwrap. The runner also sets
`kernel.apparmor_restrict_unprivileged_userns=0`. `check_codex.sh` runs `codex sandbox -- bash -c 'echo SANDBOX_OK'`
in the project image with the same options before any trial and fails the shard if bwrap cannot run. See
`src/catalog_steward/harbor/CODEX_RELAY.md`.

## How it works

- **plan**: `matrix.py plan` expands arms x tasks with `launch.plan_slots` (+ `--task-list`), concatenates the
  per-arm lists and deals them round-robin into shards (`launch --shard i/N --shard-offset <arm offset>`). It
  plans twice (dataset roots in opposite order) and fails on a different digest. The digest hashes
  `(condition, replicate, order, project, task, mode)` only, so the laptop can reproduce it:
  `uv run python experiments/ade_suite/gha/matrix.py plan --dataset <airbnb root> --dataset <helixops_saas root> --task-list ... --arms ... --shards N --out /tmp/plan.json`.
  Each shard job recomputes it and checks it.
- **run** (one job per non-empty shard): verified bundle, images loaded, `launch run --allow-held-out`
  per arm. Model arms use a per-shard SQLite ledger whose cap is `(cap_usd - key_spend_usd) / shards`
  (`--shard` divides the headroom), so shards cannot jointly exceed the ceiling. `--min-free-gib` is a quarter of
  the free disk after image load, clamped to 2-8 GiB. Codex arms add `--codex-relay --relay-bind <docker0 gateway>`
  (Linux Engine cannot reach 127.0.0.1 through `host-gateway`; the relay token check is the backstop).
- **Key handling**: `OPENROUTER_API_KEY` is set only on the launch step of runs that include a model arm, is
  masked, and never reaches containers, task files or logs. Before every upload `scan_secrets.sh` greps the
  artifact for the exact key and any `sk-or-v1-` token; a hit deletes the artifact and fails the job.
- **merge**: downloads all shards, checks the executed slots equal the plan, replays every graded trial offline
  (`harbor.replay`), recomputes accounting, sums the shard ledgers against the ceiling, writes the job summary
  and one artifact `heldout-combined` (`summary/{summary.json,summary.md,accounting.csv,results.json}` and `shards/`).

## Download results

```sh
gh run list --workflow heldout-matrix.yml
gh run download <run-id> -n heldout-combined -D heldout-run
cat heldout-run/summary/summary.md
```

Per-shard artifacts are `shard-<i>`; the plan is artifact `plan`. Re-running an arm's slots that landed as
`missing_*` needs a fresh dispatch; do not rerun scored slots.
