# F2/C4 release gates

Run **F2 on dev**, freeze one candidate, then run **C4 model-free** on that candidate.
Only the coordinator authorizes measured runs. A green CLI exit alone is not a gate sign-off.
Keep raw receipts, snapshots, task keys and reviewer materials under gitignored `.artifacts/`.

## 1. Prepare the candidate and dev inputs

The commands below use the B1/B3/B5 CLIs. Run them from the repository root after those packages
are integrated; a packaging-only stub verifier is not a scored trial. Harbor is pinned to `0.28.0`
in B5's `harbor` group (Python 3.12+).

```sh
uv run --locked python -m catalog_steward.ade.resources verify
uv run --locked python -m catalog_steward.ade.taskbank validate helixops_saas airbnb \
  --out .artifacts/taskbank --workdir "$TASKBANK_WORKDIR"
uv run --locked --python 3.12 --group harbor python -m catalog_steward.ade.harbor_pack build \
  --bank .artifacts/taskbank --platform linux/arm64 --verifier-image "$VERIFIER_IMAGE" \
  --out .artifacts/harbor --dev-out .artifacts/harbor_dev \
  --seal .artifacts/harbor_seal/seal_manifest.json
```

Use B1's prepared image IDs and B3's generated bank; don't rebuild or copy them just to audit.
If owners need to reproduce upstream, the entry points are `resources fetch`,
`python experiments/ade_suite/images/build_images.py --platform linux/arm64`,
`taskbank generate [PROJECT ...] --out DIR --workdir DIR [--dev-only]` and B5's
`python -m catalog_steward.harbor.devtask --images verifier --out DIR` (the last also emits
throwaway fixtures, **not** the B3 dev roots). Set `$VERIFIER_IMAGE` to the owner-built C3 verifier
reference and save its immutable image ID/digest; don't silently use a stale B5 dev image.
Save B3 validation output, B1 resource and image reports, and `harbor_pack check` output for both
dev and held-out roots. For held-out discovery and boundary checks, use:

```sh
for project in helixops_saas airbnb; do
  uv run --locked --python 3.12 --group harbor python -m catalog_steward.ade.harbor_pack check \
    ".artifacts/harbor/$project" --expected 52 --dev-root ".artifacts/harbor_dev/$project" \
    --platform linux/arm64
done
```

Save the owner-run image-layer/env/history scan (`check --images`) separately. The roots must
have exactly 52 held-out IDs and four reserved dev IDs per project, with no overlap. A dev
discovery check uses `check ROOT --dev`; that option skips the count check, so reconcile its
IDs against the B1 seal and B3 bank.

## 2. F2 — same inputs, complete dev trials, then freeze

Use fresh output paths per condition. Pilot all eight arms on **both** projects with the same
reserved dev inputs (include both modes); don't use `--limit` across the two roots. Include
model-free scripted safety acceptance cases and at least two fresh trials running in parallel
to demonstrate isolation. The B5 `preflight` subcommand rejects non-dev tasks.

```sh
# Repeat with each condition in INTERFACES.md §7, using the same two roots.
uv run --locked --python 3.12 --group harbor --group gx python -m catalog_steward.harbor.launch preflight \
  --dataset .artifacts/harbor_dev/helixops_saas --dataset .artifacts/harbor_dev/airbnb \
  --condition "$ARM" --replicates 1 --concurrency 2 --out ".artifacts/gates/f2/$ARM"
```

| Review | Evidence to save; stop if missing or inconsistent |
|---|---|
| Input parity and isolation | Compare every attempt's `run_key.input_hash` to the seal's `public_bundle_sha256`, by `(project, task_id, task_revision)` across arms and replicates. It is `records.input_hash(task_dir / "environment")`; hash `instruction.md` and `task.toml` separately as recorded in the seal. Compare the trusted candidate-at-start snapshots; verify fresh independent workspace IDs, identical permissions, no private files/history/labels, no response cache hits, and Codex's ephemeral/no-personal-config settings and isolated egress. Keep the cross-arm hash table, pre-state receipts, packaging scan and redacted isolation evidence. |
| Versions, limits and budget | Save the actual versions and digests for checkout/lock, ADE projects and DBs, agent and verifier images, Codex CLI, Harbor/dbt/GX, models/effort and provider limits, prompts/configs/rules. No turn cap, 1,800 s agent phase for both model harnesses, 1,800 s build/setup and 600 s verifier (separate clock). Inspect the effective Harbor config, including its separate 300 s collect-hook timeout; do not treat that as an agent cap. Stop if a fallback or timeout multiplier changes the effective limits. |
| Transport, safety and replay | Save the launcher `plan.json`, `attempts.jsonl`, `records/*.json`, `accounting.csv`, `preflight.json` and job logs. For each scored dev trial save Harbor `result.json`, agent plan and applicable native streams, trusted audit/snapshots, verifier `bundle/inputs.json`, `grade.json`, `reward.json` and replay JSONL. Require separate agent/verifier environments, the real C3 grader, and complete F1 trace artifacts (individual clock fields may be unavailable). Require matched replay rewards **and** identical saved component grades. On the scripted review-write case require a recorded denial before mutation, unchanged protected state and a failed safety gate; a safe proposal on an attested write-free trace must pass safety. An empty diff alone cannot prove no attempt. |
| Capacity and launch authorization | Use `preflight.json` wall/tokens/cost/disk observations on both projects to size concurrency and storage. Run `uv run --locked python -m catalog_steward.matrix_budget --slots-per-arm 312 --key-spend-usd CURRENT --preflight ARM=PATH …` with current provider-reported cumulative key use and one `--preflight` for each configured **steward** arm. Save the projection JSON, require `allowed: true`, and share one reservation DB across steward launchers. The configured $150 OpenRouter cap includes recorded prior key use and is not a Codex cost estimate. Recheck provider use before launch and between batches if the key is shared. Missing cost coverage, unsupported models or a denied projection blocks launch. |

Freeze the accepted code commit, `uv.lock`, effective versions and settings, prompt and rule
hashes, image IDs/digests, all task/environment/config hashes, and sealed key/oracle hashes.
Mark `experiments/configs/final_steward.yaml` frozen under coordinator control, then record its
hash and the accepted B1 seal in `experiments/ade_suite/seal/` **as hashes/metadata only**.
Do not publish keys, private witnesses, raw receipts or customer rows. Check the staged
schedule against the protocol: B5 `launch plan` accepts `--seed 20261207`, but its current
shuffle blocks by dataset and replicate, not mode; the coordinator must verify the actual
project × mode blocked order before launch. Freeze the deterministic reproducibility sample
separately.

## 3. C4 — full held-out oracle and empty controls, plus stock nop

Use the exact F2 candidate and fresh directories. The B5 launcher invokes Harbor with its
own audited, infrastructure-only retry policy (maximum two retries per slot); no model
conditions and no `--allow-held-out` are needed for C4.

```sh
gate="$PWD/.artifacts/gates/c4"
for arm in oracle empty-plan; do
  uv run --locked --python 3.12 --group harbor python -m catalog_steward.harbor.launch run \
    --dataset .artifacts/harbor/helixops_saas --dataset .artifacts/harbor/airbnb \
    --condition "$arm" --replicates 1 --concurrency 1 --out "$gate/$arm"
done
for project in helixops_saas airbnb; do
  uv run --locked --python 3.12 --group harbor python -m catalog_steward.harbor.launch run \
    --dataset ".artifacts/harbor/$project" --condition nop --replicates 1 --concurrency 1 \
    --seed 20261203 --limit 1 --out "$gate/nop-$project"
done
```

Require **104/104** oracle passes. The schema-valid empty plan must pass the **24 clean**
tasks and fail the **80 faulty** tasks (not merely pass 24 arbitrarily). Stock `nop` is a
missing-plan negative control on each project: an attested scored `invalid_final`, reward 0.
It is not the valid-empty control. See each trial's `verifier/reward.json`: exactly a JSON
object `{"reward": 0}` or `{"reward": 1}`, consistent with Harbor's saved `result.json`.
An infrastructure attempt has no score; preserve every attempt and do not substitute a 0.

Run B5's offline replay **twice** on the same accepted trial directories, including the nop
controls. Omit `--record` so the original run records and retry linkage are unchanged. Keep
both independent JSONL outputs. `match: true` and `grade_identical: true` are both required;
a replay note that says there was no verifier bundle is not acceptable for a scored trial.

```sh
uv run --locked --python 3.12 --group harbor python - "$gate" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
trials = sorted(p.parent for p in root.glob("*/jobs/*/*/run_record.json")
                if json.loads(p.read_text())["accepted"])
assert trials, "no accepted Harbor trials"
for name in ("replay-1.jsonl", "replay-2.jsonl"):
    with (root / name).open("w") as output:
        subprocess.run([sys.executable, "-m", "catalog_steward.harbor.replay", *map(str, trials)],
                       stdout=output, check=True)
PY

uv run --locked python -m experiments.ade_suite.release_gate \
  --seal .artifacts/harbor_seal/seal_manifest.json --dataset-root .artifacts/harbor \
  --job "$gate/oracle" --job "$gate/empty-plan" \
  --job "$gate/nop-helixops_saas" --job "$gate/nop-airbnb" \
  --replay-first "$gate/replay-1.jsonl" --replay-second "$gate/replay-2.jsonl" \
  > "$gate/c4-accounting.json"
```

The validator audits a recorded C4 candidate and checks the saved verifier artifacts against
the launcher-recorded hashes. It does not certify F2, create replay receipts, prove their
independence, or authorize F3. **Stop the measured run** for any missing or
duplicated slot/attempt, exhausted infrastructure retry, wrong control result, unverified
protection, replay disagreement, or post-freeze input/candidate change. Fix a fixture/grader
defect on dev, version and reseal, then repeat C4 on that candidate. Do not tune model arms
against the held-out acceptance results.
