# ADE project images

`make ade-images PLATFORMS="linux/arm64 linux/amd64"` (or
`uv run python experiments/ade_suite/images/build_images.py [--platform ...] [--no-cache]`)
fetches and verifies the pinned resources (`../resources.yaml`), stages build contexts in a
temporary directory outside the repository, builds, verifies each image inside a container
running as the `agent` user with networking disabled, and rewrites `digests.json`.

| Image | Contents |
|---|---|
| `catalog-steward-ade/base:1-<arch>` | `python:3.11-slim-bookworm` (pinned by index digest), Debian packages `git tmux ca-certificates` from snapshot.debian.org `20261123T000000Z`, Python runtime dependencies from `uv export --frozen --no-dev` installed with `--require-hashes` (dbt-core 1.12.6, dbt-duckdb 1.11.1, duckdb 1.5.6), Node 22 from `node:22-bookworm-slim` (pinned digest), `@openai/codex@0.167.0`, user `agent` (uid 1000). |
| `catalog-steward-ade/<project>:1-<arch>` | base + `/workspace/project` (compiled, `target/manifest.json`, vendored `dbt_packages`), read-only `/workspace/warehouse.duckdb` (root-owned, 0444), raw release DB at `/opt/ade/raw/<project>.duckdb`, the standalone builder `/opt/ade/project.py`, build record `/opt/ade/build/build_record.json`. No task material. |

Image environment: `TZ=UTC`, `DBT_PROFILES_DIR=DBT_PROJECT_DIR=/workspace/project`,
`DBT_TARGET_PATH=/tmp/dbt/target`, `DBT_LOG_PATH=/tmp/dbt/logs` (so the agent user can run
`dbt compile` without writing to the project), `CATALOG_STEWARD_WAREHOUSE_PATH=/workspace/warehouse.duckdb`.
The default dbt target opens DuckDB with `access_mode: READ_ONLY`.

Task images rebuild a candidate state from the same raw snapshot with
`python /opt/ade/project.py rebuild --overlay ... [--delete ...]` (see `harbor_pack.py`).
The final compilation uses `dbt compile --full-refresh`, so the manifest and compiled
SQL show the same branch of incremental models that populated the warehouse.

## Harbor packaging

After B3 generates `.artifacts/taskbank/<project>/`, run:

```sh
uv run python -m catalog_steward.ade.harbor_pack build
uv run python -m catalog_steward.ade.harbor_pack check .artifacts/harbor/airbnb \
  --dev-root .artifacts/harbor_dev/airbnb --images
uv run python -m catalog_steward.ade.harbor_pack check .artifacts/harbor/helixops_saas \
  --dev-root .artifacts/harbor_dev/helixops_saas --images
```

The task Dockerfiles start from a local content tag; `check --images` verifies the
tag against the actual project image ID. A local-only image `name@sha256:...` is
not consistently resolved by Docker Desktop's BuildKit. The full project image ID
is recorded in `.artifacts/harbor_seal/seal_manifest.json`.

Without `--verifier-image`, `build` packages stub verifiers for discovery and
boundary checks. To run a scored task, first build B5's verifier image (with B5's
trusted-state `taskfiles` helpers available), then package and run:

```sh
uv run python -m catalog_steward.ade.harbor_pack build \
  --verifier-image catalog-steward-b5/dev-verifier:dev
uvx --from harbor==0.28.0 harbor run -p .artifacts/harbor_dev/airbnb -a oracle -k 1
```

The task image seals the workspace before the agent can run. Harbor transfers the
trusted start and end states to the separate verifier; the key and grader are
not in the agent context or image. The stub verifier's zero is not a graded
task result. The seal manifest is staged under `.artifacts/harbor_seal/`; F2
copies the final hash-only manifest into `experiments/ade_suite/seal/`.
The packer records the verifier image ID and creates a separate
`catalog-steward-b4/verifier:sha256-…` tag. Keep that tag through the last trial;
rebuilding or removing the original B5 tag does not change the packaged verifier.

`digests.json` records, per platform built on this host, the image IDs and sizes and the
in-container verification: model node count, resolved relations, baseline test outcomes,
frozen clock, read-only checks, `warehouse_content_digest` and tool versions. DuckDB files are
not byte-reproducible across builds; compare `warehouse_content_digest` instead.
