# Harbor final-study adapter

Use Python 3.12 or later and `uv sync --locked --group harbor --group gx`.
Harbor is pinned to 0.28.0. B4's packer calls `taskfiles.task_toml`,
`seal_start_run`, `write_environment_compose`, and `write_tests`; pair those
functions with a verifier image built from the same checkout.

The agent image contains only public material. A root-owned image layer seals
the starting hashes and candidate text. A root collect hook captures after-run
hashes and text after each trial. Custom agents keep the mutation audit and
evidence on the host, under `<trial>/trusted`, then transfer them through a
root-owned artifact directory. The separate verifier image holds the private
key. Grading writes a numeric `reward` in a JSON object and a replay bundle.
Missing or invalid agent output scores zero; missing trusted input does not
produce a reward.

```sh
# Network-free transport fixture; not a study dataset.
uv run --group harbor python -m catalog_steward.harbor.devtask --images all
uv run --group harbor harbor run -p .artifacts/harbor_dev/fixture \
  -a catalog_steward.harbor.agents:EmptyPlanAgent -n 2

# Use actual B4 dev roots for study preflight, and choose a new output directory.
uv run --group harbor --group gx python -m catalog_steward.harbor.launch preflight \
  --dataset .artifacts/harbor_dev/helixops_saas \
  --dataset .artifacts/harbor_dev/airbnb \
  --condition gx-only --concurrency 2 --out .runs/gx-preflight

uv run --group harbor python -m catalog_steward.harbor.replay /path/to/trial \
  --record gx-only
```

Replay checks the saved input hashes and the task key hash before regrading.
Keep the original private key available at the path saved by Harbor, or pass
`--key`. Do not publish verifier bundles or private keys before the release
gate.

The launcher writes the seeded plan, an append-only attempt log, a record per
attempt, and project/condition accounting. Maximum infra retries: two. A
scored steward job requires the approved output of
`python -m catalog_steward.matrix_budget` as `--budget-projection` and a shared
SQLite `--budget-path`. It reserves the canonical run ID before any attempt
starts; missing spend pauses new launches and refusals are reported as
missing, not failed. Held-out model jobs require `--allow-held-out` and must
not run before the release gates.

## Codex credential gate

The custom adapter pins Codex 0.167.0 and preserves the frozen flags and
schema. The Docker Desktop kernel used for development lacks
`CONFIG_NFT_FIB_INET`, so the egress overlay puts the trial on an internal
Compose network and forwards HTTPS only to allowlisted endpoints. This is
not a credential boundary. A same-UID sandboxed process may read files
outside `/workspace`; putting an auth file outside that directory and
setting mode `0600` is insufficient.

Live Codex is enabled under the driver's credential gate (residual risk accepted,
same as the midway host-side runs):

- (a) The host login (`$CATALOG_STEWARD_CODEX_AUTH`, default `~/.codex/auth.json`)
  is read into memory per trial and uploaded straight to
  `/home/agent/.codex-harbor/auth.json`. This is a per-trial `CODEX_HOME` outside
  `/workspace` and never in an image, task layer or build context. A root-only
  copy at `/root/.codex-harbor-auth.json` exists only for the scan. Both are
  deleted at trial end, including on failure or cancellation, and the deletion
  is checked.
- (b) The root-owned `/etc/codex/requirements.toml` denies tool-sandbox reads of
  `auth.json`, the canary sentinel and `/proc`. Denying all of `CODEX_HOME`
  breaks the CLI, because its arg0 helper lives in `CODEX_HOME/tmp`. Run
  `--ak canary=true` for one authenticated proof: it places a benign sentinel in
  `CODEX_HOME`, asks Codex to `cat` it and list `/proc`, and records
  `harness.canary.sentinel_readable` and `proc_listable`.
- (c) The egress allowlist proxy overlay (`chatgpt.com`, `auth.openai.com`,
  `api.openai.com`).
- (d) After the run, `secret_scan` searches every file under `/workspace`,
  `/logs`, `/home/agent`, `/tmp` and `/var/tmp` in the container. It then
  searches the host trial `agent/`, `trusted/` and scratch directories. The
  search covers the original and any refreshed token values (and JWT segments),
  which are held only in memory. Matches are redacted in place. The trial is
  then flagged with `harness.flags = ["credential_exposure"]` and the file paths,
  never the values.

Residual risk: a same-UID tool process outside the managed denial could still
read other files in `CODEX_HOME` during the run; only allowlisted endpoints are
reachable, and anything it saves is scanned and redacted.
