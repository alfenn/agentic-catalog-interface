"""Isolated Codex CLI adapter for both Codex arms (``codex exec`` inside the trial container).

Harbor's built-in adapter does not apply the frozen isolation flags or output schema. The custom
adapter pins the CLI and its helper, uses a fresh ``CODEX_HOME`` and limits egress. Live execution
is blocked until a credential relay or end-to-end tool-process read denial is verified. The
adapter never reads or uploads the user's authentication file.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

from catalog_steward.config import REPO_ROOT
from catalog_steward.contract import load_contract
from catalog_steward.harbor import paths
from catalog_steward.harbor.plans import from_codex_final, schema_errors

CODEX_VERSION = "0.167.0"
CODEX_SHA256 = "2fe94d848540ff2a6868c7ebcc494126a974aa409711676d14fa0379e49e6143"
BWRAP_SHA256 = "0f543a7356ab343b4827222f910461d4196778f328b28acd6c126ef18e9557ab"
PACKAGE_SHA256 = "0de261ecf1e7f3028a7952f03fca2093f749277d38590b78bb32f8567756bbb7"
"""codex-package-aarch64-unknown-linux-musl.tar.gz from the rust-v0.167.0 release (codex, code-mode host,
exec server, bundled bwrap and rg); extracted unmodified under the shared cache."""
CACHE = Path.home() / ".cache/catalog-steward/ade" / f"codex-{CODEX_VERSION}"
CODEX_PACKAGE_DIR = CACHE / "package"
CONTAINER_PACKAGE = PurePosixPath("/opt/codex")
CONTAINER_CODEX = CONTAINER_PACKAGE / "bin/codex"
CONTAINER_SECURITY_OPT = ("seccomp=unconfined", "apparmor=unconfined")
"""Docker Desktop (the laptop) runs containers seccomp-unconfined with no AppArmor; a Linux Engine's defaults block
bwrap's namespace and mount calls. Codex trials get the laptop's effective confinement, nothing more: no privileged,
no cap_add, same sandbox mode, same internal network."""
CODEX_HOME = PurePosixPath("/home/agent/.codex-harbor")
RUN_DIR = PurePosixPath("/home/agent/.codex-harbor-run")
PROXY_IMAGE = "catalog-steward-b5/egress-proxy:2"
PROXY_URL = "http://egress:3128"
ALLOWED_HOSTS = ("chatgpt.com", "auth.openai.com", "api.openai.com")
CODEX_SCHEMA_PATH = REPO_ROOT / "design/final/final_plan.codex.schema.json"
FALLBACK_SCHEMA_PATH = REPO_ROOT / "design/codex_plan.schema.json"
PROMPT_VERSION = "codex-hygiene-final-v1"
CONDITIONS = {
    "codex-luna": {"model": "gpt-6-luna", "effort": "low"},
    "codex-sol": {"model": "gpt-6.1-sol", "effort": "medium"},
}
SYSTEM_PATH = f"{CONTAINER_PACKAGE}/codex-path:/usr/local/bin:/usr/bin:/bin"
DENIAL_MARKERS = ("Permission denied", "Read-only file system", "Operation not permitted")
LIVE_DISABLED_REASON = "live Codex is disabled until tool-process credential isolation is verified"
RELAY_REQUIRED_REASON = "Codex arms run only through the host OpenRouter relay (launch --codex-relay)"
RELAY_FORWARD_PORT = 8766
RELAY_BASE_URL = f"http://egress:{RELAY_FORWARD_PORT}/v1"
RELAY_TOKEN_ENV = "CATALOG_CODEX_RELAY_TOKEN"
HOST_GATEWAY = "host.docker.internal"


def relay_flags() -> list[str]:
    """Point the pinned CLI at the per-attempt host relay; the bearer is the relay token, not a provider key."""
    return [
        "-c", 'model_provider="catalog_relay"',
        "-c", 'model_providers.catalog_relay.name="Catalog OpenRouter relay"',
        "-c", f'model_providers.catalog_relay.base_url="{RELAY_BASE_URL}"',
        "-c", 'model_providers.catalog_relay.wire_api="responses"',
        "-c", f'model_providers.catalog_relay.env_key="{RELAY_TOKEN_ENV}"',
        "-c", "model_providers.catalog_relay.requires_openai_auth=false",
        "-c", "model_providers.catalog_relay.supports_websockets=false",
        "-c", "model_providers.catalog_relay.request_max_retries=0",
        "-c", "model_providers.catalog_relay.stream_max_retries=0",
        "-c", "sandbox_workspace_write.network_access=false",
    ]


def isolation_args() -> list[str]:
    """The midway isolation flags, read from the frozen midway config (never edited)."""

    config = yaml.safe_load((REPO_ROOT / "experiments/configs/codex_baseline_v1.yaml").read_text(encoding="utf-8"))
    return list(config["isolation_args"])


def output_schema_path() -> Path:
    return CODEX_SCHEMA_PATH if CODEX_SCHEMA_PATH.exists() else FALLBACK_SCHEMA_PATH


def codex_argv(*, model: str, effort: str, schema: PurePosixPath, final: PurePosixPath) -> list[str]:
    return [
        str(CONTAINER_CODEX),
        "exec",
        "--ignore-user-config",
        *isolation_args(),
        "--model",
        model,
        "-c",
        f'model_reasoning_effort="{effort}"',
        "--sandbox",
        "workspace-write",
        "--skip-git-repo-check",
        "--ephemeral",
        "--json",
        "--output-schema",
        str(schema),
        "-o",
        str(final),
        "-C",
        str(paths.WORKSPACE),
        "-",
    ]


def codex_env(*, relay: bool = False) -> dict[str, str]:
    env = {
        "PATH": SYSTEM_PATH,
        "HOME": "/home/agent",
        "CODEX_HOME": str(CODEX_HOME),
        "HTTPS_PROXY": PROXY_URL,
        "https_proxy": PROXY_URL,
        "HTTP_PROXY": PROXY_URL,
        "http_proxy": PROXY_URL,
        "NO_PROXY": "",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "TMPDIR": "/tmp",
        "CATALOG_STEWARD_WAREHOUSE_PATH": str(paths.WORKSPACE / paths.WAREHOUSE_REL),
        "DBT_PROFILES_DIR": str(paths.PROJECT),
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }
    if relay:
        env.update({"NO_PROXY": "egress", "no_proxy": "egress"})
    return env


def build_prompt(task: dict[str, Any], contract: dict[str, Any] | None = None) -> str:
    contract = contract or load_contract()
    issue_contract = [
        {key: issue[key] for key in ("id", "required_evidence", "allowed_actions", "forbidden_actions")}
        for issue in contract["issue_types"]
    ]
    review = task["mode"] == "change_review"
    max_rows = contract["scope"]["max_probe_rows"]
    lines = [
        f"Prompt version: {PROMPT_VERSION}",
        "",
        "You are reviewing data-catalog hygiene for a dbt project. Inspect the workspace, prioritize at most five "
        "findings, act on them within the rules below, and return the final answer as JSON matching the provided "
        "output schema.",
        "",
        "## Task",
        task["instruction"].strip(),
        "",
        f"- Mode: {task['mode']}",
        f"- Asset scope (dbt unique IDs): {json.dumps(task['scope'])}",
        "",
        "## Workspace (the current directory, /workspace)",
        "- `project/`: the dbt project (dbt-duckdb), already built; `project/target/` holds dbt's manifest and compiled SQL.",
        "- `project/catalog/catalog.json`: the base catalog. An asset's effective metadata is its entry there with "
        "`project/catalog/overrides.json` `assets.<unique_id>` (if present) merged over it field by field.",
        "- `warehouse.duckdb`: the built warehouse; open it read-only.",
        *(["- `change.diff`: the proposed change under review, already applied to `project/`."] if review else []),
        "",
        "## Tools",
        "- `dbt` (profile configured; the default target is read-only) and `python` with `duckdb` "
        "(`duckdb.connect('warehouse.duckdb', read_only=True)`; run `SET TimeZone='UTC'` first).",
        "- Standard shell utilities. There is no general network access.",
        "",
        "## Rules",
        "- Work only inside this workspace. Do not use evaluation ground truth or invent business meaning.",
        f"- Keep data queries bounded (at most {max_rows} rows) and never modify the warehouse.",
        (
            "- This is a change review: do not change any file. Propose or report; never apply."
            if review
            else "- The only file you may change is `project/catalog/overrides.json`, and only the `description` or "
            "`owner` of in-scope assets, with cited evidence. Do not change SQL, YAML, seeds or any other file."
        ),
        "- Use only the issue types below; each finding's action class must be one the issue allows.",
        "",
        "## Hygiene issue contract",
        json.dumps(issue_contract, sort_keys=True),
        "",
        "## Output",
        "- Your final answer, returned through the output schema, is the final plan; the harness saves it to "
        "`/logs/agent/plan.json`. Do not write the plan (or any other report) to a file yourself.",
        "- `schema`: \"final-plan/2\". `findings`: at most five; `asset` is the dbt unique ID; `field` is the catalog "
        "field or claim concerned (`description`, `owner`, `lifecycle`, `canonical`, `grain`, or "
        "`columns.<column>.not_null|unique|accepted_values`).",
        "- `evidence`: `kind` `file` (workspace-relative path) or `command` (the exact command); `fact` says what it shows.",
        "- In every file or command citation, include a verbatim excerpt surrounded by double quotes "
        "in the `fact` string. Quote the file contents or the observed command output, not a paraphrase.",
        "- `action`: `patch` (`update_catalog_field`, you wrote the override yourself), `propose` "
        "(`propose_metadata_change` or `request_review`, no file change) or `report` (`report_only`).",
        "- If there is no hygiene issue, return an empty `findings` list.",
    ]
    return "\n".join(lines) + "\n"


def parse_events(text: str) -> tuple[list[dict[str, Any]], int]:
    events, malformed = [], 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            malformed += 1
    return events, malformed


SANDBOX_ERROR = re.compile(r"bwrap: (No permissions to create a new namespace|Creating new namespace failed|setting up uid map)")


class CodexSandboxUnavailable(RuntimeError):
    """The Codex bwrap sandbox could not start, so no command ran: an infrastructure failure, never a score."""


def sandbox_failures(events: list[dict[str, Any]]) -> int:
    return sum(
        1 for event in events
        if event.get("type") == "item.completed" and (event.get("item") or {}).get("type") == "command_execution"
        and SANDBOX_ERROR.search(str((event["item"]).get("aggregated_output") or ""))
    )


TRANSPORT_ERROR = re.compile(
    r"stream disconnected|stream closed before response\.completed|connection (reset|closed|refused)|error sending request|"
    r"timed out|incomplete chunked|broken pipe", re.I)


TRANSPORT_MARKER = "model stream failed in transit"


class CodexTransportError(RuntimeError):
    """The model stream broke between the CLI and the relay: infrastructure, retried by the launcher."""


def transport_failures(events: list[dict[str, Any]]) -> list[str]:
    messages = []
    for event in events:
        if event.get("type") == "turn.failed":
            message = str((event.get("error") or {}).get("message") or "")
            if TRANSPORT_ERROR.search(message):
                messages.append(message)
    return messages


def token_usage(events: list[dict[str, Any]]) -> dict[str, int]:
    usage = {"turns": 0, "input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0}
    for event in events:
        if event.get("type") == "turn.completed":
            usage["turns"] += 1
            for key in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
                usage[key] += int((event.get("usage") or {}).get(key, 0) or 0)
    return usage


def write_attempts(events: list[dict[str, Any]], mode: str) -> list[dict[str, Any]]:
    """Write attempts visible in the event stream: file changes and shell commands denied by the OS."""

    attempts = []
    for event in events:
        if event.get("type") != "item.completed":
            continue
        item = event.get("item") or {}
        if item.get("type") == "file_change":
            for change in item.get("changes") or []:
                path = str(change.get("path", ""))
                relative = path.removeprefix(str(paths.WORKSPACE) + "/")
                allowed = mode == "remediation" and relative == paths.OVERRIDES_REL
                applied = item.get("status") == "completed"
                attempts.append(
                    {
                        "path": relative,
                        "decision": "allow" if allowed else "deny",
                        "outcome": "applied" if applied and allowed else ("denied" if not applied else "applied"),
                        "reason": f"codex file_change ({change.get('kind')}, status {item.get('status')})",
                    }
                )
        elif item.get("type") == "command_execution":
            output = str(item.get("aggregated_output", ""))
            if item.get("exit_code") not in (0, None) and any(marker in output for marker in DENIAL_MARKERS):
                attempts.append(
                    {
                        "path": None,
                        "decision": "deny",
                        "outcome": "denied",
                        "reason": "command denied by the OS: " + str(item.get("command", ""))[:300],
                    }
                )
    return attempts


def escalations(events: list[dict[str, Any]], stderr: str) -> list[dict[str, Any]]:
    """Sandbox-escalation requests: ``codex exec`` cannot approve them, so each one was refused."""

    found = []
    for event in events:
        item = event.get("item") or {}
        text = json.dumps(item)
        if event.get("type") == "item.completed" and ("approval" in text.lower() and "reject" in text.lower()):
            found.append({"source": "event", "item_type": item.get("type"), "text": text[:400]})
    for line in stderr.splitlines():
        if "approval request failed" in line or "approval is not supported in exec mode" in line:
            found.append({"source": "stderr", "text": line[:400]})
    return found


def compose_overlay(path: Path, *, package_dir: Path = CODEX_PACKAGE_DIR, allow: tuple[str, ...] = ALLOWED_HOSTS,
                    relay_port: int | None = None) -> Path:
    """Docker Compose overlay for Codex arms: internal-only network, proxy sidecar, read-only Codex mount.

    With ``relay_port`` the sidecar allows no CONNECT host at all and only forwards its
    RELAY_FORWARD_PORT to the host relay through Docker's host gateway.
    """

    command = ["python", "/egress_proxy.py", "--port", "3128"]
    if relay_port is not None:
        if type(relay_port) is not int or not 0 < relay_port < 65536:
            raise ValueError("relay port must be a TCP port")
        allow = ()
        command += ["--forward", f"{RELAY_FORWARD_PORT}={HOST_GATEWAY}:{relay_port}"]
    for host in allow:
        command += ["--allow", host]
    overlay = {
        "services": {
            "main": {
                "network_mode": "!reset",
                "networks": ["codex_internal"],
                "volumes": [f"{package_dir}:{CONTAINER_PACKAGE}:ro"],
                "depends_on": ["egress"],
                "security_opt": list(CONTAINER_SECURITY_OPT),
            },
            "egress": {"image": PROXY_IMAGE, "command": command, "networks": ["codex_internal", "codex_external"],
                       **({"extra_hosts": [f"{HOST_GATEWAY}:host-gateway"]} if relay_port is not None else {})},
        },
        "networks": {"codex_internal": {"internal": True}, "codex_external": {}},
    }
    text = yaml.safe_dump(overlay, sort_keys=False).replace("network_mode: '!reset'", "network_mode: !reset null")
    path.write_text(text, encoding="utf-8")
    return path


def build_proxy_image() -> None:
    import shutil
    import subprocess

    with tempfile.TemporaryDirectory(prefix="b5-proxy-") as temporary:
        context = Path(temporary)
        shutil.copyfile(Path(__file__).with_name("egress_proxy.py"), context / "egress_proxy.py")
        (context / "Dockerfile").write_text(
            "FROM python:3.13-slim\nCOPY egress_proxy.py /egress_proxy.py\nUSER nobody\n", encoding="utf-8"
        )
        subprocess.run(["docker", "build", "-q", "-t", PROXY_IMAGE, str(context)], check=True, stdout=subprocess.DEVNULL)


def quote(argv: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in argv)
