#!/bin/bash
# Staged evaluation launch (8 arms, replicate 1) over TASK_LIST: heldout_smoke1.json first, then heldout_first5.json. Run only after C4 is accepted and the coordinator authorizes.
# Required env: PKG (corrected package dir), PF (dir holding <arm>/preflight.json for the six paid arms),
#   KEY_SPEND_USD (current provider-reported cumulative key use), OUT (fresh output dir), OPENROUTER_API_KEY.
#   TASK_LIST (path to the task-list JSON; slots per arm are counted from it).
# Optional: CONC (default 2), WITH_CODEX=1 (adds codex arms; needs --codex-relay and coordinator authorization).
set -euo pipefail
: "${TASK_LIST:?}" "${PKG:?}" "${PF:?}" "${KEY_SPEND_USD:?}" "${OUT:?}"
R=${R:-$HOME/.capy/work/b5/f2-runtime-652a51f}; CONC=${CONC:-2}
LIST=$TASK_LIST
SLOTS=$(python3 -c "import json,sys;print(sum(map(len,json.load(open(sys.argv[1]))['tasks'].values())))" "$LIST")
export PYTHONPATH="$R/src"; PY=${PY:-.venv/bin/python}
[ ! -e "$OUT" ] || { echo "$OUT exists"; exit 1; }; mkdir -p "$OUT"
PAID=(steward-eager-luna steward-toolsonly-luna steward-selective-luna steward-selective-sol codex-luna codex-sol)
args=(); for a in "${PAID[@]}"; do args+=(--preflight "$a=$PF/$a/preflight.json"); done
$PY -m catalog_steward.matrix_budget --slots-per-arm "$SLOTS" --key-spend-usd "$KEY_SPEND_USD" "${args[@]}" > "$OUT/projection.json"
$PY - "$OUT/projection.json" <<'PYEOF'
import json,sys; p=json.load(open(sys.argv[1])); assert p.get("allowed") is True, "projection denied"
PYEOF
common=(--dataset "$PKG/harbor/helixops_saas" --dataset "$PKG/harbor/airbnb" --task-list "$LIST" --replicates 1 --seed 20261203 --concurrency "$CONC" --min-free-gib 12)
paid=(--allow-held-out --budget-path "$OUT/ledger.sqlite" --budget-projection "$OUT/projection.json")
for a in ci-rules gx-only; do $PY -m catalog_steward.harbor.launch run "${common[@]}" --condition $a --out "$OUT/$a"; done
for a in steward-eager-luna steward-toolsonly-luna steward-selective-luna steward-selective-sol; do
  $PY -m catalog_steward.harbor.launch run "${common[@]}" "${paid[@]}" --condition $a --out "$OUT/$a"; done
if [ "${WITH_CODEX:-0}" = 1 ]; then for a in codex-luna codex-sol; do
  $PY -m catalog_steward.harbor.launch run "${common[@]}" "${paid[@]}" --codex-relay --condition $a --out "$OUT/$a"; done; fi
