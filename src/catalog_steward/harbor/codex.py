"""Isolated Codex CLI adapter for both Codex arms (``codex exec`` inside the trial container).

Why not Harbor's built-in ``codex`` agent: it installs Codex from npm at setup (network, unpinned
unless asked), writes its own config and auth under the agent user's default ``~/.codex``, passes
the host environment's ``OPENAI_API_KEY``/auth through its own resolution, and does not apply the
midway isolation flags or the frozen output schema. Here the pinned 0.167.0 musl binary (SHA-256
checked) is mounted read-only, auth.json alone is copied into a fresh ``CODEX_HOME`` outside
``/workspace`` with an empty config.toml, the process runs as the unprivileged ``agent`` user under
``env -i`` with a minimal environment, and egress goes only through the allowlisting proxy sidecar.
"""

from __future__ import annotations

import fcntl
import json
import os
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
CODEX_HOME = PurePosixPath("/home/agent/.codex-harbor")
RUN_DIR = PurePosixPath("/home/agent/.codex-harbor-run")
PROXY_IMAGE = "catalog-steward-b5/egress-proxy:1"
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


def codex_env() -> dict[str, str]:
    return {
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


def compose_overlay(path: Path, *, package_dir: Path = CODEX_PACKAGE_DIR, allow: tuple[str, ...] = ALLOWED_HOSTS) -> Path:
    """Docker Compose overlay for Codex arms: internal-only network, proxy sidecar, read-only Codex mount."""

    command = ["python", "/egress_proxy.py", "--port", "3128"]
    for host in allow:
        command += ["--allow", host]
    overlay = {
        "services": {
            "main": {
                "network_mode": "!reset",
                "networks": ["codex_internal"],
                "volumes": [f"{package_dir}:{CONTAINER_PACKAGE}:ro"],
                "depends_on": ["egress"],
            },
            "egress": {"image": PROXY_IMAGE, "command": command, "networks": ["codex_internal", "codex_external"]},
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


def writeback_refreshed_auth(container_auth: Path, host_auth: Path) -> bool:
    """If Codex refreshed its tokens inside the container, keep the user's host login valid."""

    if not container_auth.is_file() or not host_auth.is_file():
        return False
    new, old = container_auth.read_bytes(), host_auth.read_bytes()
    if new == old:
        return False
    try:
        if json.loads(new).get("last_refresh", "") <= json.loads(old).get("last_refresh", ""):
            return False
    except (ValueError, AttributeError):
        return False
    lock = host_auth.with_suffix(".b5.lock")
    with lock.open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        temporary = host_auth.with_name(f".auth.json.b5-{os.getpid()}")
        temporary.write_bytes(new)
        temporary.chmod(0o600)
        temporary.replace(host_auth)
    return True


def quote(argv: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in argv)

