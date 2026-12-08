# Held-out stages on GitHub Actions (free public ARM runners)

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

## 2. Dispatch

Model-free smoke (no key, no budget):

```sh
gh workflow run heldout-matrix.yml -f arms=oracle,empty-plan -f shards=5 -f concurrency=2
```

Full matrix (needs the repo secret `OPENROUTER_API_KEY` and an approved `matrix_budget` projection committed to the branch):

```sh
gh workflow run heldout-matrix.yml --ref <branch> \
  -f task_list=experiments/ade_suite/taskbank/heldout_first10.json \
  -f arms=steward-eager-luna,steward-toolsonly-luna,steward-selective-luna,codex-luna,steward-selective-sol,codex-sol,ci-rules,gx-only \
  -f shards=20 -f concurrency=2 -f replicates=1 \
  -f key_spend_usd=<provider-reported cumulative use> -f cap_usd=150 \
  -f budget_projection=<repo path to projection.json>
```

Inputs: `task_list`, `package` (`taskbank-5` or `taskbank-5-optional-sql-facts`), `arms`, `shards`, `concurrency`
(trials per runner), `replicates`, `key_spend_usd`, `cap_usd`, `budget_projection`. `plan` rejects a projection
that is denied or whose `cap_usd`/`prior_key_spend_usd` differ from the inputs.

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
