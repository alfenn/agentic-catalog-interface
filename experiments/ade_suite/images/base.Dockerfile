# syntax=docker/dockerfile:1.7
# Shared base for the ADE project images: Python 3.11 + locked dbt/DuckDB, git, Node and Codex CLI.
ARG PYTHON_IMAGE=python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1
ARG NODE_IMAGE=node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.4@sha256:9f130421e930bfbdc563c00740466603f8723158e90297d07957c2294640262b
ARG CODEX_VERSION=0.167.0

FROM ${UV_IMAGE} AS uv

FROM ${NODE_IMAGE} AS codex
ARG CODEX_VERSION
RUN npm install --global --no-audit --no-fund "@openai/codex@${CODEX_VERSION}" \
 && npm cache clean --force

FROM ${PYTHON_IMAGE}
ARG DEBIAN_SNAPSHOT=20261123T000000Z
RUN printf '%s\n' \
      "Types: deb" "URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}" \
      "Suites: bookworm bookworm-updates" "Components: main" \
      "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg" "" \
      "Types: deb" "URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}" \
      "Suites: bookworm-security" "Components: main" \
      "Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg" \
      > /etc/apt/sources.list.d/debian.sources \
 && apt-get -o Acquire::Check-Valid-Until=false update \
 && apt-get install -y --no-install-recommends git tmux ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY --from=codex /usr/local/bin/node /usr/local/bin/node
COPY --from=codex /usr/local/lib/node_modules/@openai /usr/local/lib/node_modules/@openai
RUN ln -s ../lib/node_modules/@openai/codex/bin/codex.js /usr/local/bin/codex

RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv \
    --mount=type=bind,source=requirements.txt,target=/tmp/requirements.txt \
    uv pip install --system --no-deps --require-hashes --no-cache -r /tmp/requirements.txt

RUN useradd --create-home --uid 1000 --shell /bin/bash agent \
 && mkdir -p /workspace /logs/agent /logs/verifier /opt/ade \
 && chmod 0777 /logs/agent /logs/verifier

ENV TZ=UTC \
    PYTHONDONTWRITEBYTECODE=1 \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    DBT_PROFILES_DIR=/workspace/project \
    DBT_PROJECT_DIR=/workspace/project \
    DBT_TARGET_PATH=/tmp/dbt/target \
    DBT_LOG_PATH=/tmp/dbt/logs \
    CATALOG_STEWARD_WAREHOUSE_PATH=/workspace/warehouse.duckdb
WORKDIR /workspace
CMD ["bash"]
