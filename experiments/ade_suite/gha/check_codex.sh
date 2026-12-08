#!/usr/bin/env bash
# check_codex.sh [IMAGE]  Fail fast unless the pinned Codex package is in place and runs (host, and in IMAGE if given).
# Pins come from harbor/codex.py so there is one source of truth.
set -euo pipefail
eval "$(uv run --locked --group harbor python -I -c '
from catalog_steward.harbor import codex
print("secopt=(" + " ".join(f"--security-opt {o}" for o in codex.CONTAINER_SECURITY_OPT) + ")")
print(f"pkg={codex.CODEX_PACKAGE_DIR}\nversion={codex.CODEX_VERSION}\ncodex_sha={codex.CODEX_SHA256}\nbwrap_sha={codex.BWRAP_SHA256}")')"
printf '%s  %s\n%s  %s\n' "$codex_sha" "$pkg/bin/codex" "$bwrap_sha" "$pkg/codex-resources/bwrap" | sha256sum -c -
"$pkg/bin/codex" --version | grep -qx "codex-cli $version"
echo "codex $version verified on the host at $pkg"
if [ $# -ge 1 ]; then
  out=$(docker run --rm --entrypoint sh -v "$pkg:/opt/codex:ro" "$1" -c \
    '/opt/codex/bin/codex --version && sha256sum /opt/codex/bin/codex /opt/codex/codex-resources/bwrap')
  for want in "codex-cli $version" "$codex_sha" "$bwrap_sha"; do
    printf '%s\n' "$out" | grep -qF "$want" || { echo "Codex not usable inside $1: $out" >&2; exit 1; }
  done
  echo "codex $version verified inside $1"
  # Same container security as a Codex trial (the overlay's security_opt, no extra privileges), same user, a command run through Codex's own bwrap sandbox.
  box=$(docker run --rm --user agent "${secopt[@]}" --entrypoint sh -v "$pkg:/opt/codex:ro" "$1" -c \
    'cd /workspace && export HOME=/home/agent CODEX_HOME=/home/agent/.codex-check && mkdir -p "$CODEX_HOME" &&
     /opt/codex/bin/codex sandbox -- /bin/bash -c "echo SANDBOX_OK" 2>&1' || true)
  if printf '%s\n' "$box" | grep -q 'bwrap: ' || ! printf '%s\n' "$box" | grep -qx SANDBOX_OK; then
    echo "Codex sandbox (bwrap) cannot run commands inside $1: $box" >&2
    exit 1
  fi
  echo "Codex bwrap sandbox runs commands inside $1"
fi
