# Final Harbor evaluation

This is the entry point for deploying the final Airbnb and HelixOps evaluation. It contains the browsable task setups and the bundle preparation step used by [GitHub Actions](../../.github/workflows/heldout-matrix.yml).

## Browse a task

| Split | Airbnb | HelixOps SaaS |
|---|---|---|
| Evaluation | [52 tasks](tasks/heldout/airbnb/) | [52 tasks](tasks/heldout/helixops_saas/) |
| Dev | [4 tasks](tasks/dev/airbnb/) | [4 tasks](tasks/dev/helixops_saas/) |

For example, [Airbnb `t_dea81671547b`](tasks/heldout/airbnb/t_dea81671547b/) contains the task instructions, Harbor configuration, environment Dockerfile and overlay config, public task metadata, and separate verifier Dockerfile, compose config, and test entry point. Change-review tasks also have the proposed diff. These files are byte-for-byte views of the released package, not standalone build contexts. The complete release includes the inherited project files and history, task overlays, verifier inputs, and reference solutions that are not duplicated in Git.

The upstream dbt sources and data digests are pinned in [resources.yaml](../ade_suite/resources.yaml). The two [baseline catalogs](../ade_suite/catalogs/), [project image definitions](../ade_suite/images/), [task generator](../../src/catalog_steward/ade/taskbank.py), and [Harbor packager](../../src/catalog_steward/ade/harbor_pack.py) remain the build sources. The [104-task list](../ade_suite/taskbank/heldout_all104.json) specifies exact task IDs; [the arm configuration](../configs/final_steward.yaml) specifies model, effort, and context policy.

## Build and publish

1. Use the [project image build instructions](../ade_suite/images/README.md) to verify the pinned resources and build the `linux/arm64` images. Generate the task bank with `uv run python -m catalog_steward.ade.taskbank --help` as the CLI reference, then package it with `uv run python -m catalog_steward.ade.harbor_pack build --verifier-image <verified-image-tag>`. Run the [release acceptance checks](../ade_suite/GATES.md) before publishing. The [verifier rebuild and reseal tool](../ade_suite/reseal_verifier.py) handles a scoring-only update to an existing package.
2. The package has a root named `taskbank-5` with `harbor/{airbnb,helixops_saas}`, `harbor_dev/{airbnb,helixops_saas}`, a candidate seal, and a verifier mapping. Each task builds an agent environment from a pinned project image, while `tests/Dockerfile` builds the separate verifier. The verifier alone receives the key and the collected artifacts needed to score the trial.
3. The [published corrected bundle](https://github.com/alfenn/agentic-catalog-interface/releases/tag/heldout-bundle-taskbank5-c4fix2-8a63d19f) contains the task archive, pinned verifier, two project images, egress proxy, and Codex CLI archive. The [C4 publisher](../ade_suite/gha/make_c4_bundle.sh) documents the exact packaging process used for this bundle; it refuses to overwrite an existing release. For a new verifier, rebuild and pin the matching image, runtime and seal before publishing a new release. Do not use the historical publisher’s fixed verifier digest for a different image.
4. To regenerate or verify this folder's browsable task view, download the released package with the same preparation step used in CI. Run from the repo root with `uv` installed and `gh` authenticated:

   ```bash
   work=$(mktemp -d)
   export BUNDLE_REPO=alfenn/agentic-catalog-interface
   export BUNDLE_TAG=heldout-bundle-taskbank5-c4fix2-8a63d19f
   bash experiments/final_harbor_eval/prepare_bundle.sh "$work/download" "$work/heldout" false
   uv run --locked --group harbor python experiments/final_harbor_eval/tasks.py \
     view "$work/heldout/taskbank-5" experiments/final_harbor_eval/tasks --check
   ```

   The corrected bundle is checked against this directory in CI. To regenerate the view, use [`fetch_bundle.sh`](../ade_suite/gha/fetch_bundle.sh) to download `taskbank-packages.tar.gz`, run `tasks.py unpack` into an empty directory, then run `tasks.py view` without `--check` into a new destination. Review the diff before replacing the checked-in view. Use `true` instead of `false` in `prepare_bundle.sh` to also load and verify the pinned Linux ARM images on a Docker host.

## Run on GitHub

In **Actions → heldout-matrix → Run workflow**, choose the corrected `bundle_tag`, `package=taskbank-5`, a committed `task_list`, and the arms to run. Use a fresh spend projection and the matching `key_spend_usd` for paid arms, and choose a Codex canary list contained in the selected tasks. See the [wave dispatch and budget instructions](../ade_suite/gha/README.md) for the exact paid-run inputs.

For a one-task, model-free smoke on the corrected bundle:

```bash
gh workflow run heldout-matrix.yml --ref main \
  -f bundle_tag=heldout-bundle-taskbank5-c4fix2-8a63d19f \
  -f package=taskbank-5 \
  -f task_list=experiments/ade_suite/taskbank/heldout_smoke1.json \
  -f arms=oracle -f shards=1 -f concurrency=1 -f canary=false
```

The [runner setup action](../../.github/actions/heldout-setup/action.yml) installs the locked Harbor dependencies and invokes [`prepare_bundle.sh`](prepare_bundle.sh). That script fetches SHA-256-verified assets, unpacks the task bank into `/opt/heldout`, and loads the pinned images on ARM runners that execute trials. GitHub expands the selected tasks and arms into a shard plan, runs the Codex canary before the main shards when requested, then merges and replays the trials offline. The merge job publishes `heldout-combined`; the [results index](../results_final/README.md) links archived results and original run artifacts.

Historical grade changes use the separate [model-free regrade workflow](../ade_suite/gha/HISTORICAL_REGRADE.md); they do not change the task setup or require a model call.
