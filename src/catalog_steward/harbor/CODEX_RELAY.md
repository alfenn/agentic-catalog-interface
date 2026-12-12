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
- **Bind:** default `127.0.0.1`. Verified on Docker Desktop for Mac (27.4.0): the container reaches a
  loopback-only listener through `host.docker.internal` via the sidecar forward; it will not on Linux
  Docker Engine. If loopback is unreachable elsewhere, bind
  the narrowest working address with `--relay-bind <addr>`; a wildcard bind (`0.0.0.0`) is refused
  by `loopback_server` unless the relay token check is on (it always is for launcher attempts).
- **Ledger:** each relayed request is the row `<run_id>/turn-NN` in the shared `MatrixBudget`, reserved
  at the arm's padded per-turn maximum and settled with OpenRouter's `usage.cost`, or `None`
  (unknown: blocks further reservations). A unknown turn is settled later with
  `python -m catalog_steward.matrix_budget reconcile --ledger … --cap-usd … --attempt <run_id> --usd <key-usage delta>`.
- **Context observability:** every forwarded turn's receipt (`row["relay"]["turns"][i]` in `results.json`) carries
  `usage` (provider `input_tokens`, `cached_input_tokens`, `output_tokens`, `reasoning_output_tokens`) and `context`:
  the request size, and each tool result (`function_call_output` / `custom_tool_call_output`) on the first turn that
  carries it, keyed by `call_id` with its producing call's name and input size, output characters, UTF-8 bytes and
  SHA-256, plus the characters of results resent from earlier turns. The launcher also writes the exact forwarded
  input items to `jobs/<slot>__a<attempt>.model_inputs.jsonl` (turn 1 in full, then only appended items, with
  `prefix_items_kept`; the relay token redacted), so per-result tokens and cost can be computed offline. Code Mode
  can combine several nested commands into one `exec` result, so per-command attribution still needs the script.
- **Projection:** a preflight that reports `turn_cost_usd` projects per-turn reserve × padded max turns per attempt.

- **Request shape (observed, Codex 0.167.0):** `gpt-6-luna` and `gpt-6.1-sol` are `use_responses_lite` /
  `code_mode_only` in the bundled catalog (`--disable` feature flags do not change this). Codex sends
  no `tools` array: tools arrive as an `additional_tools` input item (namespaces `functions`, `clock`,
  `collaboration`; a custom Lark-grammar `exec` tool), plus `reasoning.context`, `client_metadata` and
  `prompt_cache_key` (the last two are dropped before forwarding). Bodies are plain JSON (no
  `content-encoding`); the `view_image` tool is not advertised. OpenRouter accepted this shape live.
- **Cost:** OpenRouter returned `usage.cost` on every `response.completed`; the sum of relay receipts
  matches the key-usage delta once the key counter catches up (it lags by seconds).

## Container confinement on Linux runners

Codex runs its own bwrap sandbox (`--sandbox workspace-write`) inside the trial container. bwrap needs namespace
and mount calls that a Linux Docker Engine's default seccomp and AppArmor (`docker-default`) profiles refuse
("bwrap: No permissions to create a new namespace"), even with `kernel.apparmor_restrict_unprivileged_userns=0`.
Docker Desktop (the laptop) runs containers **seccomp-unconfined with no AppArmor**, so the compose overlay gives the
Codex `main` service `security_opt: [seccomp=unconfined, apparmor=unconfined]` (`codex.CONTAINER_SECURITY_OPT`):
the same effective confinement as the laptop. There is no `privileged`, no `cap_add`, no change of sandbox mode,
and the internal-network isolation is unchanged. Steward and deterministic arms keep the Engine defaults.
`harbor.codex.sandbox_failures` marks any trial whose command output carries the bwrap namespace error as
`infra_error`, never a scored completion.
