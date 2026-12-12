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

## Disk budget for F2, C4 and F3

Use the existing images and generated banks for static checks. An image scan
builds a container image but does not run an evaluation agent. Keep static
discovery and the image audit as separate evidence. `check --images` stops
before starting the next build if the home or temporary-file volume has less
than 8 GiB free. This is a stop line, not a claim that 8 GiB is enough to
complete a root. Check Docker Desktop's disk-image limit separately.

The taskbank-3 roots measured **4,643,813 bytes** of regular file contents
for all 112 generated task directories, excluding the seal. Disk pressure
comes from builds and receipts, not the contexts:

| Task image change | HelixOps added MB | Airbnb added MB |
| --- | ---: | ---: |
| Catalog only | 4.4 | 6.9 |
| Metadata recompile | 7.4 | 9.8 |
| SQL rebuild | 13.2–13.3 | 344–346 |

These are sampled arm64 `docker history` layer sizes, not total image sizes or
hard maxima. Catalog-only and metadata-only images share the warehouse
layer; the latter check the warehouse hash after compilation. An Airbnb SQL
candidate that changes the built state includes a new ~334 MB DuckDB file.
In the packaged banks, 24/52 Airbnb and 22/52 HelixOps evaluation tasks rebuild;
the dev roots add three and two rebuilds, respectively. Keeping one image per
task would add an estimated **9.0 GB** for evaluation tasks or **10.0 GB** for evaluation
plus dev, before verifier images, BuildKit cache, and retained receipts.

For F3, the full plan is 1,872 model trials + 208 deterministic trials +
40 reproducibility repeats = **2,120 trials before retries**, not including
F2/C4. There are **480 Airbnb SQL rebuild opportunities in the core matrix**,
plus the sampled repeats. If every core trial misses its build cache, repeated
task layers alone total about **179 GB of build churn**, not retained disk.
One observed Airbnb rebuild left roughly 0.6 GB of BuildKit cache and grew
host usage by about 1.8 GB during the build window. At 480 misses that is a
stress scenario of ~288 GB of cache churn and ~864 GB of host allocation
pressure if not reused or reclaimed; neither is a peak-space estimate.
An actual HelixOps oracle dev receipt used ~4 MB on disk, including replay
artifacts; at that rate alone 2,120 receipts use ~8.5 GB. Measure
model-arm logs and artifacts during F2; oracle receipts are not a model-arm
estimate. Preserve all receipts until replay and freeze.

**Operate in bounded windows.** After the owner confirms the Docker daemon is
responsive and approves builds, start at one concurrent trial or image scan,
not parallel project roots. Budget at least ~2 GB of observed headroom per
active Airbnb rebuild above the stop line. Keep Harbor `--delete`: v0.28.0
removes its local trial images and volumes on normal teardown, but does not
clear BuildKit cache. Record host free space and Docker image/cache usage
before and after an exclusive dev batch; use those measurements before sizing
C4 or F3. Do not trim retained job artifacts to make room for more trials.

For cleanup, let active runs finish or cancel them through the launcher first.
Remove only confirmed stopped trial resources and exact scan/trial tags owned
by this evaluation. Keep the project tags, content tags, and B4 verifier pin.
On an idle, exclusive builder `check --images --prune` prunes matching new
scan records in small batches, preserving records present before the scan.
Use standalone `prune-cache` only on an isolated builder whose matching
records are all owned by this evaluation. It classifies records by Dockerfile
steps and ancestry, not by an ownership label. If sharing the builder, instead
inventory BuildKit IDs before and after an exclusive batch and prune only
reviewed IDs from that batch, children before parents, using individual
`docker buildx prune --filter id=<id>` calls. Never run a global prune on the
user's Docker Desktop. Logical reclaim may not return physical host space
from Docker.raw immediately. If the daemon hangs or free space keeps dropping,
stop; restart or storage changes require the owner's approval.

The scanner currently inspects the shared project image layers, the task's
merged agent-visible filesystem and image metadata/history. The merged scan
does **not** inspect a file deleted by a later task layer, or attest actual
runtime mounts or adapter environment. Verify those separately before signing
the B4/F2 boundary; a discovery check or dev-only scan is not an evaluation-task pass.
