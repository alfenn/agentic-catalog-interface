#!/usr/bin/env bash
# Run the E4 attribution cases (ci-rules + gx-only) on Linux inside the pinned B1
# project images, using the locked dependency set (uv export --group gx).
# Usage: experiments/comparators/run_linux.sh OUT_DIR [project ...]
set -euo pipefail
out=$(cd "$1" && pwd); shift
projects=("${@:-helixops_saas airbnb}")
repo=$(cd "$(dirname "$0")/../.." && pwd)
uv export --locked --group gx --no-dev --no-hashes --no-emit-project -q --project "$repo" > "$out/requirements.txt"
for project in ${projects[@]}; do
  docker run --rm --platform linux/arm64 --network bridge \
    -v "$repo:/src:ro" -v "$out:/out" -e TZ=UTC -e GX_ANALYTICS_ENABLED=False \
    --entrypoint bash "catalog-steward-ade/${project}:1-arm64" -c "
      set -euo pipefail
      pip install -q --no-cache-dir --disable-pip-version-check --target /tmp/deps -r /out/requirements.txt
      mkdir -p /tmp/e4/builds/${project}
      cp -R /workspace/project /tmp/e4/builds/${project}/project
      cp /workspace/warehouse.duckdb /tmp/e4/builds/${project}/warehouse.duckdb
      export PYTHONPATH=/src/src:/tmp/deps
      uname -sm > /out/${project}.platform
      python -c 'import great_expectations, pandas, duckdb, platform; print(platform.platform(), great_expectations.__version__, pandas.__version__, duckdb.__version__)' >> /out/${project}.platform
      python /src/experiments/comparators/attribution.py --work /tmp/e4 --out /out/${project}.json --projects ${project}
    "
done
