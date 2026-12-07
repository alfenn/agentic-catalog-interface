"""Build, select, materialize and validate the final-evaluation task bank.

The bank holds, per project, 52 held-out tasks (5 families x (4 remediation +
4 change review) + 6 + 6 clean controls) and 4 dev tasks. Each task is written
to `.artifacts/taskbank/<project>/<task_id>/` with `public/` material (what the
agent environment may contain) and `private/` key and oracle plan. Only the
per-cell counts and the bank hash are committed (`experiments/ade_suite/taskbank/`).

Witnesses are re-checked by :func:`verify_witness`, which reads only the stored check
specifications and the built task state; it never imports operator code.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import duckdb
import yaml

from catalog_steward.config import REPO_ROOT

GENERATOR_VERSION = "taskbank-1"
TASK_REVISION = "r1"
STUDY = "final-v1"
SEED = 20261203
PROJECTS = ("helixops_saas", "airbnb")
ADE_COMMIT = "c305600ebf17e7e7c4550bd401b6ddb530beb7c8"
RAW_SHA256 = {
    "helixops_saas": "911dc733f778bd3bf832a069369852b91eb5a4bcf2c2df17335714e73adfc24c",
    "airbnb": "29b83129330bedb5d81a0de76868615f96b90e6373ebc68bfba6d3202ed174ab",
}
HELD_OUT_FAULTY = {"remediation": 4, "change_review": 4}
HELD_OUT_CLEAN = {"remediation": 6, "change_review": 6}
ARTIFACTS = REPO_ROOT / ".artifacts/taskbank"
COUNTS_ROOT = REPO_ROOT / "experiments/ade_suite/taskbank"
CATALOGS_ROOT = REPO_ROOT / "experiments/ade_suite/catalogs"
SKIP_PARTS = {"target", "dbt_packages", "logs", ".user.yml"}


class TaskBankError(RuntimeError):
    pass


# building ------------------------------------------------------------------------

def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def project_source(project: str) -> Path:
    from catalog_steward.ade.resources import project_resources

    return project_resources(project).source_dir


def copy_tree(source: Path, destination: Path) -> None:
    def ignore(directory: str, names: list[str]) -> list[str]:
        return [n for n in names if n in SKIP_PARTS or n.endswith((".duckdb", ".duckdb.wal")) or n == ".git"]

    shutil.copytree(source, destination, ignore=ignore)


def project_files(root: Path) -> dict[str, str]:
    """Text files of a project tree, excluding build output, packages and warehouses."""

    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_dir() or set(relative.parts) & SKIP_PARTS or relative.parts[0] == ".git":
            continue
        if path.suffix in {".duckdb", ".wal"} or path.name == ".DS_Store":
            continue
        files[relative.as_posix()] = path.read_text(encoding="utf-8")
    return files


def write_files(root: Path, files: Mapping[str, str]) -> None:
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@dataclass(frozen=True)
class Built:
    project_dir: Path
    warehouse: Path
    manifest: dict[str, Any]
    tests: dict[str, str]
    content_digest: str


def build_tree(project: str, files: Mapping[str, str], destination: Path) -> Built:
    """Build one task state (a full project file map) with the B1 builder.

    The builder runs a full-refresh ``dbt run`` and then ``dbt test``; failing
    data tests are recorded, not fatal. Afterwards the incremental branch is
    compiled against the existing (read-only) relations so both branches are
    known to compile.
    """

    from catalog_steward.ade import project as builder
    from catalog_steward.ade.resources import load_resources, project_resources

    resources = load_resources()
    spec = project_resources(project, resources)
    destination.mkdir(parents=True, exist_ok=True)
    project_dir = destination / "project"
    warehouse = destination / "warehouse.duckdb"
    builder.prepare_project(spec.source_dir, project_dir, profile=spec.profile, packages=spec.packages,
                            default_warehouse=str(warehouse.resolve()), threads=int(resources["build"]["threads"]))
    for path in list(project_files(project_dir)):
        if path != "profiles.yml":
            (project_dir / path).unlink()
    write_files(project_dir, {k: v for k, v in files.items() if k != "profiles.yml"})
    try:
        record = builder.build_dir(project=project, project_dir=project_dir, raw_database=spec.raw_database,
                                   warehouse=warehouse, frozen_now=spec.frozen_now,
                                   record_path=destination / builder.BUILD_RECORD)
    except builder.BuildError as exc:
        log = destination / "dbt_build.log"
        tail = log.read_text(encoding="utf-8")[-3000:] if log.exists() else ""
        raise TaskBankError(f"{exc}\n{tail}") from exc
    result = subprocess.run([builder._dbt_executable(), "compile", "--no-use-colors"], cwd=project_dir,
                            env=builder.dbt_environment(project_dir, warehouse), text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if result.returncode != 0:
        raise TaskBankError(f"incremental-branch compile failed in {project_dir}:\n{result.stdout[-3000:]}")
    shutil.rmtree(project_dir / "logs", ignore_errors=True)
    manifest = builder.load_manifest(project_dir)
    return Built(project_dir=project_dir, warehouse=warehouse, manifest=manifest, tests=dict(record.tests),
                 content_digest=record.warehouse_content_digest)


def connect(warehouse: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(warehouse), read_only=True)
    con.execute("SET TimeZone = 'UTC'")
    return con


# base catalog ---------------------------------------------------------------------

def base_catalog_path(project: str) -> Path:
    return CATALOGS_ROOT / project / "catalog.json"


def inherited_issue_assets(project: str) -> list[str]:
    path = CATALOGS_ROOT / project / "inherited_issues.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    issues = data.get("issues", data if isinstance(data, list) else [])
    assets: set[str] = set()
    for issue in issues:
        for key in ("asset", "assets", "affected_assets"):
            value = issue.get(key)
            if isinstance(value, str):
                assets.add(value)
            elif isinstance(value, list):
                assets.update(value)
    return sorted(assets)


def empty_overrides(project: str) -> str:
    return json.dumps({"version": "2.0", "project": project, "assets": {}}, indent=2) + "\n"


# Interim grain table for the stub catalog, used only until the B2 base catalog
# (experiments/ade_suite/catalogs/<project>/catalog.json) exists. Each grain was
# checked against the SQL and a uniqueness probe on the base build.
_STUB_GRAINS = {
    "helixops_saas": {
        "stg_accounts": ["account_id"], "stg_invoice_line_items": ["line_item_id"], "stg_invoices": ["invoice_id"],
        "stg_payments": ["payment_id"], "stg_plans": ["plan_id"], "stg_subscriptions": ["subscription_id"],
        "stg_support_tickets": ["ticket_id"], "stg_users": ["user_id"], "stg_workspace_memberships": ["membership_id"],
        "stg_workspace_usage_daily": ["usage_id"], "stg_workspaces": ["workspace_id"],
        "int_account_billing_snapshot": ["account_id"], "int_account_daily_usage": ["account_id", "usage_date"],
        "int_account_engagement": ["account_id"], "int_account_users": ["user_id"],
        "int_account_workspaces": ["account_id"], "int_invoice_finance": ["invoice_id"],
        "int_monthly_revenue_prep": ["account_id", "invoice_month"], "int_subscription_history": ["subscription_id"],
        "int_support_sla": ["ticket_id"], "int_workspace_daily_metrics": ["usage_id"],
        "int_workspace_roster": ["membership_id"], "dim_accounts": ["account_id"],
        "fct_daily_account_usage": ["account_id", "usage_date"], "fct_monthly_revenue": ["account_id", "invoice_month"],
        "fct_support_tickets": ["ticket_id"], "mart_account_360": ["account_id"], "mart_account_health": ["account_id"],
    },
    "airbnb": {
        "src_hosts": ["HOST_ID"], "src_listings": ["LISTING_ID"], "src_reviews": [], "dim_hosts": ["HOST_ID"],
        "dim_listings": ["LISTING_ID"], "dim_listings_hosts": ["LISTING_HOST_ID"], "dim_dates": ["DATE_ID"],
        "fct_reviews": [], "daily_agg_reviews": ["REVIEW_DATE", "REVIEW_SENTIMENT"],
        "mom_agg_reviews": ["AGGREGATION_DATE", "REVIEW_SENTIMENT"],
        "wow_agg_reviews": ["AGGREGATION_DATE", "REVIEW_SENTIMENT"],
        "monthly_agg_reviews": ["YEAR", "MONTH", "REVIEW_SENTIMENT"],
    },
}


def stub_catalog(project: str, manifest: dict[str, Any]) -> dict[str, Any]:
    """Interim catalog v2 derived from the manifest (YAML descriptions and declared tests).

    Owners are ``unknown`` (no repository evidence); models without YAML get a
    neutral structural description. Replaced by the B2 catalog once it lands.
    """

    from catalog_steward.ade.project import model_nodes

    tests: dict[str, dict[str, dict[str, Any]]] = {}
    for node in manifest["nodes"].values():
        meta = node.get("test_metadata") or {}
        column = node.get("column_name")
        if node["resource_type"] != "test" or not column or meta.get("name") not in {"not_null", "unique", "accepted_values"}:
            continue
        model = next((d for d in node["depends_on"]["nodes"] if d.startswith("model.")), None)
        claim = True if meta["name"] != "accepted_values" else sorted((meta.get("kwargs", {}).get("arguments") or meta.get("kwargs", {})).get("values", []))
        tests.setdefault(model, {}).setdefault(column, {})[meta["name"]] = claim
    assets = []
    for uid in model_nodes(manifest):
        node = manifest["nodes"][uid]
        name = node["name"]
        parents = sorted(p.rsplit(".", 1)[-1] for p in node["depends_on"]["nodes"])
        description = (node.get("description") or "").strip() or (
            f"{name} model in {Path(node['original_file_path']).parent.name}, built from {', '.join(parents)}.")
        columns = {}
        for column, spec in sorted(node.get("columns", {}).items()):
            columns[column] = {"description": spec.get("description") or None,
                               "claims": {"not_null": None, "unique": None, "accepted_values": None}}
        for column, claims in tests.get(uid, {}).items():
            entry = columns.setdefault(column, {"description": None,
                                                "claims": {"not_null": None, "unique": None, "accepted_values": None}})
            entry["claims"].update(claims)
        assets.append({"unique_id": uid, "name": name, "type": "model", "description": description,
                       "owner": "unknown", "lifecycle": "active", "canonical": True, "replaced_by": None,
                       "replaces": None, "grain": list(_STUB_GRAINS[project].get(name, [])), "columns": columns})
    return {"version": "2.0", "project": project, "assets": assets}
