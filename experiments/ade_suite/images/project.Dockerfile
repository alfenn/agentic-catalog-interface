# syntax=docker/dockerfile:1.7
# One built ADE project: /workspace/project (compiled) and a read-only /workspace/warehouse.duckdb.
# No task material. /opt/ade keeps the raw release DB and the standalone builder so task images
# can rebuild a candidate state from the same raw snapshot.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ARG PROJECT
ARG PROFILE
ARG FROZEN_NOW
ARG EXPECTED_MODELS

COPY --chmod=0444 raw.duckdb /opt/ade/raw/${PROJECT}.duckdb
COPY --chmod=0444 project.py /opt/ade/project.py
COPY --chmod=0444 NOTICE.md LICENSE /opt/ade/

RUN --mount=type=bind,source=source,target=/tmp/ade/source \
    --mount=type=bind,source=packages,target=/tmp/ade/packages \
    set -eu; \
    packages=""; \
    for archive in /tmp/ade/packages/*.tar.gz; do \
      [ -e "$archive" ] || continue; \
      name="$(basename "$archive" | cut -d- -f1)"; \
      packages="$packages --package $name=$archive"; \
    done; \
    python /opt/ade/project.py prepare --source /tmp/ade/source --project-dir /workspace/project \
      --profile "${PROFILE}" --default-warehouse /workspace/warehouse.duckdb $packages; \
    mkdir -p /opt/ade/build; \
    python /opt/ade/project.py build-dir --project "${PROJECT}" --project-dir /workspace/project \
      --raw-database /opt/ade/raw/${PROJECT}.duckdb --warehouse /workspace/warehouse.duckdb \
      --frozen-now "${FROZEN_NOW}" --expected-model-nodes "${EXPECTED_MODELS}" \
      --record /opt/ade/build/build_record.json; \
    rm -rf /workspace/project/logs /workspace/project/target/partial_parse.msgpack; \
    chmod -R a+rX,go-w /workspace /opt/ade; \
    chmod 0444 /workspace/warehouse.duckdb

ENV ADE_PROJECT=${PROJECT}
