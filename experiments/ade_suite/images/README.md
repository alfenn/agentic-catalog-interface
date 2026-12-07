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

`digests.json` records, per platform built on this host, the image IDs and sizes and the
in-container verification: model node count, resolved relations, baseline test outcomes,
frozen clock, read-only checks, `warehouse_content_digest` and tool versions. DuckDB files are
not byte-reproducible across builds; compare `warehouse_content_digest` instead.
