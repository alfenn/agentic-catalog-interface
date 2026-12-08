# Codex through the host OpenRouter relay

Run: `OPENROUTER_API_KEY=… python -m catalog_steward.harbor.launch run --codex-relay --condition codex-luna …`
with a `--budget-projection` produced from per-turn dev preflights (`launch preflight --codex-relay`).

- **Key:** read only from the launcher process environment, per forwarded request
  (`codex_openrouter.host_key`). It is stripped from the `harbor run` subprocess environment and never
  written to the compose overlay, task files, logs or records. The container gets a per-attempt relay
  token (`CATALOG_CODEX_RELAY_TOKEN`) that the relay checks and that is worthless upstream.
- **Path:** Codex (internal network only) → `http://egress:8766/v1` → egress sidecar `--forward` →
  `host.docker.internal:<ephemeral relay port>` → host relay → TLS `openrouter.ai`. The sidecar allows
  no CONNECT hosts in relay mode, so the container cannot reach OpenRouter or anything else directly.
- **Bind:** default `127.0.0.1`. Docker Desktop for Mac proxies `host.docker.internal` traffic to
  host loopback listeners, so loopback is expected to work there; it does not on Linux Docker Engine.
  **Not yet verified with Docker** (the mock run is the next step). If loopback is unreachable, bind
  the narrowest working address with `--relay-bind <addr>`; a wildcard bind (`0.0.0.0`) is refused
  by `loopback_server` unless the relay token check is on (it always is for launcher attempts).
- **Ledger:** each relayed request is the row `<run_id>/turn-NN` in the shared `MatrixBudget`, reserved
  at the arm's padded per-turn maximum and settled with OpenRouter's `usage.cost`, or `None`
  (unknown: blocks further reservations). A unknown turn is settled later with
  `python -m catalog_steward.matrix_budget reconcile --ledger … --cap-usd … --attempt <run_id> --usd <key-usage delta>`.
- **Projection:** a preflight that reports `turn_cost_usd` projects per-turn reserve × padded max turns per attempt.
