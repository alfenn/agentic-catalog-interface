"""Final-evaluation test helpers: final-layout workspaces from midway fixtures, scripted replies."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from catalog_steward.episodes import episode_by_id, load_manifest, reset_episode
from catalog_steward.protocol import format_final, format_tool_call

PACKAGE = "catalog_steward_fixture"
_BUILT: dict[str, Path] = {}


def uid(name: str) -> str:
    return f"model.{PACKAGE}.{name}" if not name.startswith("raw_") else f"seed.{PACKAGE}.{name}"


def built_episode(episode_id: str, cache_root: Path) -> Path:
    """Build a midway episode once per test session (dbt seed/run/parse)."""

    if episode_id not in _BUILT:
        destination = cache_root / episode_id
        reset_episode(episode_id, destination=destination, build=True)
        _BUILT[episode_id] = destination
    return _BUILT[episode_id]


def final_workspace(
    episode_id: str,
    cache_root: Path,
    destination: Path,
    *,
    scope: list[str] | None = None,
    history: list[tuple[str, dict[str, str]]] | None = None,
) -> Path:
    """Lay out a built midway episode as an INTERFACES.md §2 workspace."""

    source = built_episode(episode_id, cache_root)
    episode = episode_by_id(load_manifest(), episode_id)
    destination.mkdir(parents=True)
    shutil.copytree(source / "project", destination / "project")
    shutil.copy2(source / "warehouse.duckdb", destination / "warehouse.duckdb")
    if episode["mode"] == "change_review":
        shutil.copy2(source / "input.diff", destination / "change.diff")
    task = {
        "schema": "public-task/1",
        "task_id": "t_000000000000",
        "project": PACKAGE,
        "mode": episode["mode"],
        "scope": scope or [uid(name) for name in episode["asset_scope"]],
        "contract_version": "0.1.0",
        "instruction": "Review the scoped assets for catalog hygiene issues.",
    }
    (destination / "task.json").write_text(json.dumps(task), encoding="utf-8")
    if history is not None:
        repo = destination / "history"
        repo.mkdir()
        env = {
            "GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z",
            "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(destination),
        }
        subprocess.run(["git", "init", "-q", str(repo)], check=True, env=env)
        for message, files in history:
            for relative, text in files.items():
                path = repo / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
            subprocess.run(
                ["git", "-C", str(repo), "-c", "commit.gpgsign=false", "commit", "-q", "-m", message],
                check=True, env=env,
            )
    return destination


def tool_results(messages: list[dict[str, str]]) -> list[tuple[str, str, Any]]:
    """(tool, status, parsed content) for each tool result the model has seen."""

    found = []
    for message in messages:
        if message["role"] != "user" or not message["content"].startswith("TOOL_RESULT "):
            continue
        header, _, body = message["content"].partition("\n")
        match = re.match(r"TOOL_RESULT (\S+) \[(\w+)\]", header)
        try:
            content = json.loads(body)
        except json.JSONDecodeError:
            content = body
        found.append((match.group(1), match.group(2), content))
    return found


def evidence_ids(messages: list[dict[str, str]], kind: str | None = None) -> list[str]:
    ids = []
    for _, status, content in tool_results(messages):
        if status == "ok" and isinstance(content, dict) and "id" in content:
            if kind is None or content.get("kind") == kind:
                ids.append(content["id"])
    return ids


def initial_ids(messages: list[dict[str, str]], kind: str | None = None) -> list[str]:
    first = messages[1]["content"]
    payload = json.loads(first.split("\n", 1)[1])
    items = list(payload.get("evidence", []))
    if "scope_index" in payload:
        items.append(payload["scope_index"])
    return [item["id"] for item in items if kind is None or item["kind"] == kind]


def call(name: str, **arguments: Any) -> str:
    return format_tool_call(name, arguments)


def final(plan_factory: Callable[[list[dict[str, str]]], dict[str, Any]]) -> Callable[[list[dict[str, str]]], str]:
    return lambda messages: format_final(json.dumps(plan_factory(messages)))


def finding(
    *,
    issue_type: str,
    asset: str,
    field: str,
    refs: list[str],
    claim: str = "Catalog metadata disagrees with technical evidence.",
    action_class: str = "report",
    operation: str = "report_only",
    confidence: str = "medium",
    value: Any = None,
    action_field: str | None = None,
) -> dict[str, Any]:
    return {
        "issue_type": issue_type,
        "asset": asset,
        "field": field,
        "claim": claim,
        "impact": "high",
        "confidence": confidence,
        "evidence": [{"kind": "evidence_id", "ref": ref, "fact": "cited"} for ref in refs],
        "action": {
            "class": action_class,
            "operation": operation,
            "field": action_field,
            "value": value,
            "rationale": "Evidence supports review.",
        },
    }


def plan(findings: list[dict[str, Any]], questions: list[str] | None = None) -> dict[str, Any]:
    return {
        "schema": "final-plan/2",
        "summary": "Prioritized evidence-backed hygiene work.",
        "unresolved_questions": questions or [],
        "findings": findings,
    }
