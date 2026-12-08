#!/usr/bin/env bash
# run_shard.sh  Run one shard's (arm, offset) work items through the launcher. All inputs come from env:
# SHARD SHARDS CAP_DIVISOR WORK(json) TASK_LIST [CANARY_LIST] PACKAGE REPLICATES CONCURRENCY OUT [BUDGET_PROJECTION]. OPENROUTER_API_KEY is
# present only when a model arm is planned, and only in this host process (the launcher strips it from Codex trials).
set -uo pipefail
data=/opt/heldout/$PACKAGE/harbor
free=$(df --output=avail -BG / | tail -1 | tr -dc 0-9)
min_free=$(( free / 4 )); [ "$min_free" -lt 2 ] && min_free=2; [ "$min_free" -gt 8 ] && min_free=8
gateway=$(docker network inspect bridge -f '{{(index .IPAM.Config 0).Gateway}}')
echo "free=${free}GiB min-free=${min_free}GiB bridge-gateway=${gateway}"
mkdir -p "$OUT"
rc=0
for row in $(echo "$WORK" | jq -c '.[]'); do
  arm=$(echo "$row" | jq -r .arm); offset=$(echo "$row" | jq -r .offset)
  extra=()
  case "$arm" in
    steward-*|codex-*)
      extra+=(--budget-path "$OUT/ledger.sqlite" --budget-projection "$BUDGET_PROJECTION") ;;
  esac
  if [ "$(echo "$row" | jq -r '.exclude // false')" = true ]; then extra+=(--exclude-task-list "$CANARY_LIST"); fi
  case "$arm" in codex-*) extra+=(--codex-relay --relay-bind "$gateway") ;; esac
  echo "::group::$arm shard $SHARD/$SHARDS"
  uv run --locked --group harbor --group gx python -m catalog_steward.harbor.launch run \
    --dataset "$data/airbnb" --dataset "$data/helixops_saas" --condition "$arm" \
    --task-list "$TASK_LIST" --replicates "$REPLICATES" --concurrency "$CONCURRENCY" --allow-held-out \
    --shard "$SHARD/$SHARDS" --cap-divisor "$CAP_DIVISOR" --shard-offset "$offset" --min-free-gib "$min_free" \
    --out "$OUT/$arm" "${extra[@]}" | tail -n 60
  code=${PIPESTATUS[0]}
  echo "::endgroup::"
  [ "$code" = 0 ] || { echo "::error::$arm exited $code"; rc=1; }
done
exit "$rc"
