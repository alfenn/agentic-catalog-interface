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
