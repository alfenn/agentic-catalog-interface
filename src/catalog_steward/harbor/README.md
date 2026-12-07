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

Harbor resolves command citations against the trusted collect hook's replay, not
agent logs. The hook translates the task bank's literal Python/DuckDB probe (or a
DuckDB CLI SELECT) without running the cited code or shell. It permits one
bounded SELECT from the sealed warehouse, with DuckDB external access disabled,
and the task bank's fixed history command against unchanged task history. The
verifier accepts only exact citation references from successful replays and
checks the candidate and post-run seals. Repackage tasks when the collect hook
changes; the hook is embedded in each task's `task.toml`.

The launcher writes the seeded plan, an append-only attempt log, a record per
attempt, and project/condition accounting. Maximum infra retries: two. A
scored steward job requires the approved output of
`python -m catalog_steward.matrix_budget` as `--budget-projection` and a shared
SQLite `--budget-path`. It reserves the canonical run ID before any attempt
starts; missing spend pauses new launches and refusals are reported as
missing, not failed. Held-out model jobs require `--allow-held-out` and must
not run before the release gates.

The launcher checks free space before every attempt, including retries. It
checks the output, home and temporary filesystems, plus any paths supplied by
`--disk-check-path` (use this for a separate Docker data volume). The default
floor is 12 GiB; set `--min-free-gib` higher if running more concurrent builds.
Below the floor, already-running attempts can finish, but no more are started
or charged. The launcher exits 2, logs each `missing_disk` slot and counts it
as missing in `accounting.csv`. Check the reported volume and reclaim space
before scheduling those slots again; do not re-run scored slots. The launcher
removes leftovers named for its completed trials but does not prune shared
images or BuildKit cache.

## Codex credential gate

The custom adapter pins Codex 0.167.0 and preserves the frozen flags and
schema. The Docker Desktop kernel used for development lacks
`CONFIG_NFT_FIB_INET`, so the egress overlay puts the trial on an internal
Compose network and forwards HTTPS only to allowlisted endpoints. This is
not a credential boundary. A same-UID sandboxed process may read files
outside `/workspace`; putting an auth file outside that directory and
setting mode `0600` is insufficient.

Live Codex is intentionally disabled. No host credential is read or copied
by the adapter. On the pinned Linux/arm64 CLI, a **nonsecret** local sandbox
probe confirmed that `/etc/codex/requirements.toml` with
`[permissions.filesystem] deny_read = ["/home/agent/.codex-harbor/auth.json", "/proc"]`
blocked a sandboxed shell from opening a sentinel and listing `/proc`.
An earlier named-profile probe did not block the sentinel. The managed
requirements result does not establish isolation in the authenticated
`codex exec` tool path, under merged enterprise policies, or after token
refresh. Keep live calls disabled until an independent test checks the exact
pinned `codex exec` tool path using a mock provider and only nonsecret stand-ins
for initial and refreshed credentials. Do not use an account login for that
test. Post-trial redaction is not a substitute for denying access.

### Offline exact-CLI proof

`codex_mock` prepares two containers on an internal-only Compose network, with
no published ports, login mounts, external proxy, or image pulls. The relay
accepts only `POST /v1/responses` for the selected model and serves fixed local
Responses events. Synthetic, rotated bearer stand-ins exist only inside the
relay. The CLI runs with the study's pinned binary, sandbox flags, and final
schema, plus a custom Responses provider pointing only at the mock relay.

With exclusive Docker time, an existing B4 project image and the pinned CLI package:

```sh
proof=/path/to/new/codex-proof
uv run --locked --group harbor python -m catalog_steward.harbor.codex_mock prepare \
  --out "$proof" --image catalog-steward-ade/helixops_saas:1-arm64
docker compose -p b5-codex-proof -f "$proof/compose.json" up --abort-on-container-exit --exit-code-from agent
uv run --locked --group harbor python -m catalog_steward.harbor.codex_mock verify --out "$proof"
docker compose -p b5-codex-proof -f "$proof/compose.json" down --volumes
```

`verify` requires a completed `exec_command` event and confirmation from the
separate relay. The tool must read the workspace control but fail to read the
nonsecret sentinel in `CODEX_HOME`, list `/proc`, or connect to the relay. A
non-sandboxed preflight checks that the negative controls exist and that the
relay rejects non-model routes and wrong models.

The Linux/arm64 Docker Desktop smoke passed on 2026-12-07 with Codex 0.167.0
and the bundled `bwrap` checked against their pins. The relay handled two
model requests, the CLI recorded one completed command, and all four tool
controls matched. The custom provider request did not advertise tool schemas;
the mock sent a scripted `exec_command` response anyway, and the proof checked
that the pinned CLI actually executed it. No live calls were made.

This proof does not validate a production credential flow. A custom
[Responses provider](https://developers.openai.com/codex/config-file/config-advanced)
can point at a trusted API relay that keeps an upstream API key outside the
CLI and agent container. That uses API billing, not the frozen ChatGPT
subscription arm. The documented
[ChatGPT gateway mode](https://developers.openai.com/codex/enterprise/connect-to-a-gateway)
instead has Codex obtain and send its ChatGPT token to the gateway. It does
not keep the credential out of the CLI. Do not treat the mock path or a switch
to an API-key relay as approval to run the frozen subscription arm.
