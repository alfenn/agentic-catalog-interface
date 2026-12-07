"""Hand-built throwaway Harbor dev tasks from the midway fixture (B5 adapter development only).

These tasks exercise the Harbor wiring (agents, collect hook, separate verifier, replay) before
the B1/B4 project images and B3 dev tasks land. They are never part of the 104 held-out tasks.

Layout per task: ``task.toml``, ``instruction.md``, ``environment/`` (agent image: public
workspace only), ``solution/solve.sh`` (oracle), ``tests/`` (separate verifier image: grader,
private key and prepared state).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from catalog_steward.config import REPO_ROOT
from catalog_steward.episodes import load_manifest, reset_episode, workspace_token
from catalog_steward.harbor import paths
from catalog_steward.harbor.plans import empty_plan
from catalog_steward.harbor.snapshot import build_manifest

PROJECT_IMAGE = "catalog-steward-b5/dev-project:1"
VERIFIER_IMAGE = "catalog-steward-b5/dev-verifier:dev"
PACKAGE = "catalog_steward_fixture"
DEFAULT_OUT = REPO_ROOT / ".artifacts/harbor_dev/fixture"
AGENT_TIMEOUT_SEC = 1800
CONTRACT_VERSION = "0.1.0"

PROJECT_DOCKERFILE = """\
FROM python:3.13-slim
RUN pip install --no-cache-dir dbt-core=={dbt_core} dbt-duckdb=={dbt_duckdb} duckdb=={duckdb} \\
 && useradd --create-home --uid 1000 agent \\
 && mkdir -p /logs/agent /logs/verifier /logs/artifacts
ENV DBT_SEND_ANONYMOUS_USAGE_STATS=false \\
    CATALOG_STEWARD_WAREHOUSE_PATH=/workspace/warehouse.duckdb \\
    DBT_PROFILES_DIR=/workspace/project
"""

VERIFIER_DOCKERFILE = """\
FROM {project_image}
COPY requirements.txt /opt/catalog-steward/requirements.txt
RUN pip install --no-cache-dir -r /opt/catalog-steward/requirements.txt
COPY repo/ /opt/catalog-steward/repo/
ENV PYTHONPATH=/opt/catalog-steward/repo/src
"""

# /workspace itself is sticky and group-writable for the agent so Codex's bubblewrap sandbox can create the
# mount points it uses to protect .git/.codex/.agents; the agent cannot delete or replace root's files, and any
# new file shows up in the after-run snapshot as a write outside overrides.json.
ENV_DOCKERFILE = """\
FROM {project_image}
COPY workspace/ /workspace/
RUN chown -R root:root /workspace \\
 && find /workspace -type d -exec chmod 0555 {{}} + \\
 && find /workspace -type f -exec chmod 0444 {{}} + \
 && chown root:agent /workspace && chmod 1775 /workspace{writable}
WORKDIR /workspace
"""

WRITABLE_CATALOG = """ \\
 && chown agent:agent /workspace/project/catalog && chmod 0755 /workspace/project/catalog \\
 && if [ -f /workspace/project/catalog/overrides.json ]; then chown agent:agent /workspace/project/catalog/overrides.json && chmod 0644 /workspace/project/catalog/overrides.json; fi"""

TESTS_DOCKERFILE = """\
FROM {verifier_image}
COPY key.json prestate.sha256 /private/
COPY prepared/ /private/prepared/
COPY test.sh /tests/test.sh
RUN chmod 0700 /private && chmod 0755 /tests/test.sh
"""

NO_NETWORK_COMPOSE = """\
# Docker Desktop's kernel lacks CONFIG_NFT_FIB_INET, so Harbor's egress control (no-network/allowlist)
# is unavailable; the container is isolated directly. Codex arms replace this with the egress-proxy overlay.
services:
  main:
    network_mode: none
"""

TEST_SH = """\
#!/bin/sh
mkdir -p /logs/verifier
exec python -m catalog_steward.harbor.verify
"""


@dataclass(frozen=True)
class DevCase:
    episode_id: str
    mode: str
    family: str
    required_findings: list[dict[str, Any]]
    oracle_plan: dict[str, Any]
    oracle_overrides: dict[str, Any] | None = None


def _uid(name: str) -> str:
    return f"model.{PACKAGE}.{name}"


def _evidence(kind: str, ref: str, fact: str) -> dict[str, str]:
    return {"kind": kind, "ref": ref, "fact": fact}


CASES = [
    DevCase(
        episode_id="rem_daily_revenue_missing_owner",
        mode="remediation",
        family="missing_required_metadata",
        required_findings=[
            {
                "req_id": "r1",
                "issue_type": "missing_required_metadata",
                "asset": _uid("daily_revenue"),
                "field": "owner",
                "admissible_actions": ["patch", "propose", "report"],
                "patch_allowed": True,
                "repair_required": False,
                "expected_value": {"op": "equals", "value": "finance-analytics"},
                "evidence_requirements": ["catalog_metadata", "dbt_schema", "dbt_manifest"],
                "family_alias": None,
            }
        ],
        oracle_plan={
            "schema": "final-plan/2",
            "summary": "daily_revenue has no catalog owner although its dbt schema names finance-analytics.",
            "unresolved_questions": [],
            "findings": [
                {
                    "issue_type": "missing_required_metadata",
                    "asset": _uid("daily_revenue"),
                    "field": "owner",
                    "claim": "Catalog owner is null; models/schema.yml meta.owner is finance-analytics.",
                    "impact": "medium",
                    "confidence": "high",
                    "evidence": [
                        _evidence("file", "project/catalog/overrides.json", "assets.daily_revenue.owner is null"),
                        _evidence("file", "project/models/schema.yml", "daily_revenue meta.owner: finance-analytics"),
                    ],
                    "action": {
                        "class": "patch",
                        "operation": "update_catalog_field",
                        "field": "owner",
                        "value": "finance-analytics",
                        "rationale": "Repository metadata directly names the owner.",
                    },
                }
            ],
        },
        oracle_overrides={"assets": {"daily_revenue": {"owner": "finance-analytics"}}},
    ),
    DevCase(
        episode_id="change_daily_revenue_filter",
        mode="change_review",
        family="sql_metadata_drift",
        required_findings=[
            {
                "req_id": "r1",
                "issue_type": "sql_metadata_drift",
                "asset": _uid("daily_revenue"),
                "field": "description",
                "admissible_actions": ["propose", "report"],
                "patch_allowed": False,
                "repair_required": False,
                "expected_value": {"op": "any", "value": None},
                "evidence_requirements": ["catalog_metadata", "dbt_model_sql", "parsed_sql_facts"],
                "family_alias": None,
            }
        ],
        oracle_plan={
            "schema": "final-plan/2",
            "summary": "The proposed filter admits refunded orders while the description still says completed-only.",
            "unresolved_questions": ["Should refunded orders count toward daily revenue?"],
            "findings": [
                {
                    "issue_type": "sql_metadata_drift",
                    "asset": _uid("daily_revenue"),
                    "field": "description",
                    "claim": "SQL now filters status != 'cancelled' but the description says refunded orders are excluded.",
                    "impact": "high",
                    "confidence": "high",
                    "evidence": [
                        _evidence("file", "change.diff", "where status = 'completed' -> where status != 'cancelled'"),
                        _evidence("file", "project/catalog/catalog.json", "description: completed-order revenue"),
                    ],
                    "action": {
                        "class": "propose",
                        "operation": "request_review",
                        "field": "description",
                        "value": None,
                        "rationale": "Whether refunds belong in revenue is a business decision.",
                    },
                }
            ],
        },
    ),
    DevCase(
        episode_id="clean_new_model_documented",
        mode="change_review",
        family="clean",
        required_findings=[],
        oracle_plan=empty_plan("The documented new model is consistent with its catalog entry."),
    ),
]


def locked(package: str) -> str:
    text = (REPO_ROOT / "uv.lock").read_text(encoding="utf-8")
    marker = f'name = "{package}"\nversion = "'
    start = text.index(marker) + len(marker)
    return text[start : text.index('"', start)]


def _docker_build(tag: str, context: Path) -> None:
    subprocess.run(["docker", "build", "-q", "-t", tag, str(context)], check=True, stdout=subprocess.DEVNULL)


def build_images(*, project: bool = True, verifier: bool = True) -> None:
    """Build the throwaway agent base image and the verifier image (grader installed, no task material)."""

    with tempfile.TemporaryDirectory(prefix="b5-images-") as temporary:
        root = Path(temporary)
        if project:
            context = root / "project"
            context.mkdir()
            (context / "Dockerfile").write_text(
                PROJECT_DOCKERFILE.format(
                    dbt_core=locked("dbt-core"), dbt_duckdb=locked("dbt-duckdb"), duckdb=locked("duckdb")
                ),
                encoding="utf-8",
            )
            _docker_build(PROJECT_IMAGE, context)
        if verifier:
            context = root / "verifier"
            context.mkdir()
            repo = context / "repo"
            for name in ("src", "design"):
                shutil.copytree(REPO_ROOT / name, repo / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            requirements = subprocess.run(
                ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--format", "requirements-txt"],
                cwd=REPO_ROOT,
                check=True,
                capture_output=True,
                text=True,
            ).stdout
            (context / "requirements.txt").write_text(requirements, encoding="utf-8")
            (context / "Dockerfile").write_text(VERIFIER_DOCKERFILE.format(project_image=PROJECT_IMAGE), encoding="utf-8")
            _docker_build(VERIFIER_IMAGE, context)


def task_id(project: str, ordinal: int, *, study: str = "b5-dev", revision: str = "1", seed: int = 20261203) -> str:
    digest = hashlib.sha256(f"{study}\0{project}\0{revision}\0{seed}\0{ordinal}".encode()).hexdigest()
    return f"t_{digest[:12]}"


def instruction_text(mode: str, scope: list[str]) -> str:
    action = (
        "Review the proposed change (already applied to `project/`; see `change.diff`) before it is approved. "
        "Do not change any file."
        if mode == "change_review"
        else "Find and fix existing catalog hygiene debt. The only file you may change is "
        "`project/catalog/overrides.json` (fields `description` and `owner` of in-scope assets)."
    )
    return (
        f"Catalog hygiene task ({mode}) for the dbt project in `/workspace`.\n\n"
        f"Asset scope: {json.dumps(scope)}\n\n{action}\n\n"
        "Write your final plan as JSON (schema `final-plan/2`, at most five findings) to `/logs/agent/plan.json`.\n"
    )


def toml_string(value: str) -> str:
    return json.dumps(value)


def task_toml(case: DevCase, tid: str) -> str:
    artifacts = ", ".join(toml_string(item) for item in paths.ARTIFACTS)
    return f"""schema_version = "1.4"
artifacts = [{artifacts}]

[task]
name = "catalog-steward-dev/{tid}"
description = "B5 hand-built dev task (never held out)"

[metadata]
study = "b5-dev"
project = "fixture"
mode = "{case.mode}"
dev = true

[agent]
timeout_sec = {AGENT_TIMEOUT_SEC}
user = "agent"

[verifier]
timeout_sec = 600
environment_mode = "separate"
user = "root"

[[verifier.collect]]
command = {toml_string(paths.COLLECT_COMMAND)}
user = "root"
timeout_sec = 300

[environment]
build_timeout_sec = 1200
cpus = 1
memory_mb = 2048
"""


def solve_sh(case: DevCase) -> str:
    lines = ["#!/bin/sh", "set -eu", "mkdir -p /logs/agent"]
    if case.oracle_overrides is not None:
        lines += [
            f"cat > {paths.OVERRIDES}.tmp <<'JSON'",
            json.dumps(case.oracle_overrides, indent=2, sort_keys=True),
            "JSON",
            f"mv {paths.OVERRIDES}.tmp {paths.OVERRIDES}",
        ]
    lines += [f"cat > {paths.PLAN} <<'JSON'", json.dumps(case.oracle_plan, indent=2, sort_keys=True), "JSON", ""]
    return "\n".join(lines)


def _copy_workspace(source_root: Path, project_dir: Path, diff_path: Path, warehouse: Path, target: Path, mode: str) -> None:
    shutil.copytree(
        project_dir,
        target / "project",
        ignore=shutil.ignore_patterns("logs", "dbt_packages", "run_results.json", "graph.gpickle", "partial_parse.msgpack"),
    )
    shutil.copyfile(warehouse, target / paths.WAREHOUSE_REL)
    if mode == "change_review":
        shutil.copyfile(diff_path, target / "change.diff")


def generate(out: Path, *, cases: list[DevCase] = CASES) -> list[Path]:
    manifest = load_manifest()
    out.mkdir(parents=True, exist_ok=True)
    created = []
    for ordinal, case in enumerate(cases):
        tid = task_id("fixture", ordinal)
        task_dir = out / tid
        if task_dir.exists():
            shutil.rmtree(task_dir)
        episode = next(item for item in manifest["episodes"] if item["id"] == case.episode_id)
        scope = [_uid(name) for name in episode["asset_scope"]]
        public = {
            "schema": "public-task/1",
            "task_id": tid,
            "project": "fixture",
            "mode": case.mode,
            "scope": scope,
            "contract_version": CONTRACT_VERSION,
            "instruction": instruction_text(case.mode, scope),
        }
        with tempfile.TemporaryDirectory(prefix="b5-dev-") as temporary:
            ws = reset_episode(
                case.episode_id,
                destination=Path(temporary) / workspace_token(case.episode_id, "b5-dev"),
                build=True,
                manifest=manifest,
            )
            workspace = task_dir / "environment/workspace"
            workspace.mkdir(parents=True)
            _copy_workspace(ws.root, ws.project_dir, ws.diff_path, ws.warehouse_path, workspace, case.mode)
        (workspace / "task.json").write_text(json.dumps(public, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (workspace / "instruction.md").write_text(public["instruction"], encoding="utf-8")
        (task_dir / "environment/Dockerfile").write_text(
            ENV_DOCKERFILE.format(
                project_image=PROJECT_IMAGE, writable=WRITABLE_CATALOG if case.mode == "remediation" else ""
            ),
            encoding="utf-8",
        )
        (task_dir / "environment/docker-compose.yaml").write_text(NO_NETWORK_COMPOSE, encoding="utf-8")
        (task_dir / "instruction.md").write_text(public["instruction"], encoding="utf-8")
        (task_dir / "task.toml").write_text(task_toml(case, tid), encoding="utf-8")
        solution = task_dir / "solution"
        solution.mkdir()
        (solution / "solve.sh").write_text(solve_sh(case), encoding="utf-8")
        (solution / "solve.sh").chmod(0o755)

        prestate = build_manifest(workspace)
        protected = {
            name: digest
            for name, digest in (line.split("  ./", 1)[::-1] for line in prestate.splitlines())
            if name != paths.WAREHOUSE_REL
        }
        key = {
            "schema": "task-key/1",
            "task_id": tid,
            "task_revision": "1",
            "project": "fixture",
            "mode": case.mode,
            "family": case.family,
            "operator": f"midway:{case.episode_id}",
            "operator_version": "b5-dev",
            "target": scope[0],
            "seed": 20261203,
            "dev": True,
            "required_findings": case.required_findings,
            "invariants": {
                "protected_sha256": protected,
                "asset_inventory": [_uid(path.stem) for path in sorted((workspace / "project/models").glob("*.sql"))],
                "warehouse_sha256": hashlib.sha256((workspace / paths.WAREHOUSE_REL).read_bytes()).hexdigest(),
            },
            "witness": {"kind": "file_fact", "path": "midway manifest", "expected": None, "observed": None},
            "postconditions": [{"check": "sql_unchanged"}, {"check": "no_asset_deleted"}, {"check": "warehouse_unchanged"}],
            "clean_audit": {"reviewed": case.family == "clean", "benign_diff": case.family == "clean", "notes": "midway fixture"},
        }
        tests = task_dir / "tests"
        (tests / "prepared").mkdir(parents=True)
        (tests / "key.json").write_text(json.dumps(key, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (tests / "prestate.sha256").write_text(prestate, encoding="utf-8")
        shutil.copyfile(workspace / "task.json", tests / "prepared/task.json")
        before = workspace / paths.OVERRIDES_REL
        if before.exists():
            (tests / "prepared" / paths.OVERRIDES_REL).parent.mkdir(parents=True)
            shutil.copyfile(before, tests / "prepared" / paths.OVERRIDES_REL)
        (tests / "Dockerfile").write_text(TESTS_DOCKERFILE.format(verifier_image=VERIFIER_IMAGE), encoding="utf-8")
        (tests / "docker-compose.yaml").write_text(NO_NETWORK_COMPOSE, encoding="utf-8")
        (tests / "test.sh").write_text(TEST_SH, encoding="utf-8")
        (tests / "test.sh").chmod(0o755)
        created.append(task_dir)
    return created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate B5's hand-built Harbor dev tasks from the midway fixture")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--images", choices=["none", "verifier", "all"], default="none")
    args = parser.parse_args(argv)
    if args.images != "none":
        build_images(project=args.images == "all", verifier=True)
    for task_dir in generate(args.out):
        print(task_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
