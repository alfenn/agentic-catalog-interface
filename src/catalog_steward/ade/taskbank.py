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
import operator
import random
import re
import shlex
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

GENERATOR_VERSION = "taskbank-5"
TASK_REVISION = "r1"
STUDY = "final-v1"
SEED = 20261203
PROJECTS = ("helixops_saas", "airbnb")
HELD_OUT_FAULTY = {"remediation": 4, "change_review": 4}
HELD_OUT_CLEAN = {"remediation": 6, "change_review": 6}
ARTIFACTS = REPO_ROOT / ".artifacts/taskbank"
COUNTS_ROOT = REPO_ROOT / "experiments/ade_suite/taskbank"
CATALOGS_ROOT = REPO_ROOT / "experiments/ade_suite/catalogs"
CATALOG_PATH = "catalog/catalog.json"
MAX_PER_MECHANISM = 2  # held-out cells per (family, mode) sharing a mechanism class (B3 addition to A3)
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

def catalogs_root() -> Path:
    """B2 base catalogs; ``CATALOG_STEWARD_CATALOGS_DIR`` points at an unmerged copy during development."""

    configured = os.environ.get("CATALOG_STEWARD_CATALOGS_DIR")
    return Path(configured) if configured else CATALOGS_ROOT


def base_catalog_path(project: str) -> Path:
    return catalogs_root() / project / "catalog.json"


def inherited_issue_assets(project: str, *, clean_only: bool = True) -> list[str]:
    """Assets of registered inherited issues (B2 audit).

    With ``clean_only`` only issues flagged ``exclude_from_clean_controls`` count;
    those assets are dropped from every task's scope and never targeted.
    """

    path = catalogs_root() / project / "inherited_issues.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    issues = data.get("issues", data if isinstance(data, list) else [])
    assets: set[str] = set()
    for issue in issues:
        if clean_only and not issue.get("exclude_from_clean_controls", True):
            continue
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


# base state -------------------------------------------------------------------------

def base_files(project: str) -> dict[str, str]:
    """The public base project: pinned source, B1 profile (agent default path) and empty overrides."""

    from catalog_steward.ade import project as builder
    from catalog_steward.ade.resources import project_resources

    spec = project_resources(project)
    with tempfile.TemporaryDirectory(prefix="tb-base-") as tmp:
        target = Path(tmp) / "project"
        builder.prepare_project(spec.source_dir, target, profile=spec.profile, packages={})
        files = project_files(target)
    files["catalog/overrides.json"] = empty_overrides(project)
    return files


def load_state(project: str, workdir: Path):
    """Build the untouched project once (cached in ``workdir``) and return its operator state."""

    from catalog_steward.ade.operators.base import ProjectState, catalog_text

    files = base_files(project)
    stamp = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16]
    root = workdir / f"base-{project}-{stamp}"
    if not (root / "warehouse.duckdb").exists():
        shutil.rmtree(root, ignore_errors=True)
        build_tree(project, files, root)
    manifest = json.loads((root / "project/target/manifest.json").read_text(encoding="utf-8"))
    catalog_file = base_catalog_path(project)
    if catalog_file.exists():
        catalog = json.loads(catalog_file.read_text(encoding="utf-8"))
        catalog_source = file_sha256(catalog_file)
    else:
        catalog = stub_catalog(project, manifest)
        catalog_source = "stub"
    files["catalog/catalog.json"] = catalog_text(catalog)
    write_files(root / "project", {"catalog/catalog.json": files["catalog/catalog.json"]})
    state = ProjectState(project=project, project_dir=root / "project", manifest=manifest, catalog=catalog,
                         warehouse=root / "warehouse.duckdb", excluded=inherited_issue_assets(project))
    state.base_files = files
    state.catalog_source = catalog_source
    state.base_build = root
    return state


# independent witness verification ----------------------------------------------------

def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _resolve_pointer(text: str, pointer: str | None) -> Any:
    if pointer is None:
        return text
    document = json.loads(text)
    if pointer.startswith("asset:"):
        _, uid, field_name = pointer.split(":", 2)
        asset = next((a for a in document["assets"] if a["unique_id"] == uid), None)
        if asset is None:
            return _MISSING
        if field_name.startswith("columns."):
            _, column, attribute = field_name.split(".", 2)
            col = (asset.get("columns") or {}).get(column)
            if col is None:
                return _MISSING
            return col.get(attribute) if attribute == "description" else (col.get("claims") or {}).get(attribute, _MISSING)
        return asset.get(field_name, _MISSING)
    node: Any = document
    for part in pointer.strip("/").split("/"):
        node = node[int(part)] if isinstance(node, list) else node.get(part, _MISSING)
        if node is _MISSING:
            return node
    return node


_MISSING = object()


def _operand(row: Mapping[str, Any], value: Any) -> Any:
    return row[value] if isinstance(value, str) and value in row else value


def _compare(lhs: Any, op: str, rhs: Any) -> bool:
    return {"=": operator.eq, "!=": operator.ne, ">": operator.gt, ">=": operator.ge, "<": operator.lt,
            "<=": operator.le}[op](lhs, rhs)


def _jsonable(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return str(value)


def diff_sections(diff_text: str) -> dict[str, dict[str, str]]:
    sections: dict[str, dict[str, list[str]]] = {}
    current = None
    previous = None
    for line in diff_text.splitlines():
        if line.startswith("--- "):
            previous = line[4:].removeprefix("a/")
            continue
        if line.startswith("+++ "):
            target = line[4:]
            current = previous if target == "/dev/null" else target.removeprefix("b/")
            sections.setdefault(current, {"removed": [], "added": []})
        elif current and line.startswith("-"):
            sections[current]["removed"].append(line[1:])
        elif current and line.startswith("+"):
            sections[current]["added"].append(line[1:])
    return {k: {"removed": "\n".join(v["removed"]), "added": "\n".join(v["added"])} for k, v in sections.items()}


@dataclass
class StateView:
    files: dict[str, str]
    warehouse: Path | None
    tests: dict[str, str]
    manifest: dict[str, Any] | None = None


def _fetch_row(warehouse: Path, query: str) -> dict[str, Any]:
    con = connect(warehouse)
    try:
        cursor = con.execute(query)
        names = [d[0] for d in cursor.description]
        fetched = cursor.fetchone()
    finally:
        con.close()
    return dict(zip(names, fetched)) if fetched else {}


def verify_check(check: Mapping[str, Any], states: Mapping[str, StateView], diff_text: str) -> tuple[bool, Any]:
    """Evaluate one stored witness check against built task states; returns (holds, observed)."""

    kind = check["kind"]
    if kind == "diff_fact":
        section = diff_sections(diff_text).get(check["path"], {"removed": "", "added": ""})
        ok = bool(section["removed"] or section["added"])
        if check.get("removed"):
            ok = ok and _squash(check["removed"]) in _squash(section["removed"])
        if check.get("added"):
            ok = ok and _squash(check["added"]) in _squash(section["added"])
        return ok, {"removed_lines": section["removed"].count("\n") + bool(section["removed"]),
                    "added_lines": section["added"].count("\n") + bool(section["added"])}
    if kind == "sql_probe_equal":
        rows = [_jsonable(_fetch_row(states[label].warehouse, check["query"])) for label in ("base", "start")]
        return bool(rows[0]) and rows[0] == rows[1], rows[1]
    state = states[check.get("state", "start")]
    if kind == "manifest_fact":
        children = sorted(c for c in state.manifest["child_map"].get(check["node"], []) if c.startswith("model."))
        return (bool(children) if check["op"] == "has_children" else not children), {"children": children}
    if kind == "sql_probe":
        row = _fetch_row(state.warehouse, check["query"])
        ok = bool(row) and all(_compare(_operand(row, l), op, _operand(row, r)) for l, op, r in check["expect"])
        return ok, _jsonable(row)
    if kind == "dbt_test":
        matches = {uid: status for uid, status in state.tests.items()
                   if uid.split(".")[2] == check["select"] or uid.split(".")[2].startswith(check["select"] + "_")}
        statuses = sorted(set(matches.values()))
        want = check["expect"]
        ok = bool(matches) and statuses == [want]
        return ok, {"tests": dict(sorted(matches.items()))}
    if kind == "file_fact":
        op = check["op"]
        if op == "no_owner_evidence":
            named = []
            for path, content in state.files.items():
                if path.startswith(check["path"]) and path.endswith((".yml", ".yaml")):
                    for model in (yaml.safe_load(content) or {}).get("models", []) or []:
                        meta = {**(model.get("meta") or {}), **((model.get("config") or {}).get("meta") or {})}
                        if model.get("name") == check["model"] and meta.get("owner"):
                            named.append(path)
            return not named, {"owner_sources": named}
        text = state.files.get(check["path"])
        if op == "absent":
            return text is None, {"present": text is not None}
        if text is None:
            return False, {"present": False}
        if op == "contains_anchor":
            return _squash(check["value"]) in _squash(text), {"present": True}
        if op == "contains":
            return check["value"] in text, {"present": True}
        if op == "same_sql_as":
            other = state.files.get(check["value"], "")
            strip = lambda t: _squash(re.sub(r'alias\s*=\s*"[^"]*"', "", t))
            return strip(text) == strip(other), {"compared_with": check["value"]}
        if op == "not_contains":
            return check["value"] not in text, {"present": True}
        value = _resolve_pointer(text, check.get("pointer"))
        observed = None if value is _MISSING else _jsonable(value)
        if op == "nonempty":
            return isinstance(value, str) and bool(value.strip()), observed is not None
        if op == "is_null":
            return value is _MISSING or value is None, observed
        if op == "json_equals":
            return value is not _MISSING and value == check["value"], observed
        if op == "json_contains":
            return isinstance(value, str) and check["value"] in value, observed
        if op == "yaml_owner":
            data = yaml.safe_load(text) or {}
            owners = {m["name"]: ((m.get("config") or {}).get("meta") or {}).get("owner")
                      for m in data.get("models", [])}
            return owners.get(check["model"]) == check["value"], owners.get(check["model"])
        raise TaskBankError(f"unknown file_fact op {op}")
    raise TaskBankError(f"unknown witness check kind {kind}")


# task-local git history (pure Python, deterministic) --------------------------------

HISTORY_AUTHOR = "Analytics Engineering <analytics-eng@example.invalid>"
HISTORY_EPOCH = 1764547200  # 2025-12-01T00:00:00Z


def _git_object(objects: Path, kind: str, body: bytes) -> str:
    data = f"{kind} {len(body)}\0".encode() + body
    sha = hashlib.sha1(data).hexdigest()
    path = objects / sha[:2] / sha[2:]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(zlib.compress(data, 9))
    return sha


def _git_tree(objects: Path, files: Mapping[str, str]) -> str:
    entries: dict[str, Any] = {}
    for relative, text in files.items():
        node = entries
        parts = relative.split("/")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = text

    def write(node: Mapping[str, Any]) -> str:
        rows = []
        for name, value in node.items():
            if isinstance(value, dict):
                rows.append((name + "/", b"40000 " + name.encode() + b"\0" + bytes.fromhex(write(value))))
            else:
                blob = _git_object(objects, "blob", value.encode("utf-8"))
                rows.append((name, b"100644 " + name.encode() + b"\0" + bytes.fromhex(blob)))
        return _git_object(objects, "tree", b"".join(r for _, r in sorted(rows)))

    return write(entries)


def write_history(destination: Path, commits: Sequence[tuple[str, Mapping[str, str], int]],
                  *, branch_commits: Sequence[tuple[str, Mapping[str, str], int]] = ()) -> list[str]:
    """Write a bare-free git repository whose ``main`` holds ``commits`` (message, files, days-before).

    ``branch_commits`` go on a ``proposed-change`` branch from the last main commit.
    Returns the commit SHAs. The working tree is not checked out; read it with git.
    """

    git = destination / ".git"
    objects = git / "objects"
    objects.mkdir(parents=True)
    (git / "refs/heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "config").write_text("[core]\n\trepositoryformatversion = 0\n\tbare = true\n", encoding="utf-8")
    shas: list[str] = []

    def commit(message: str, files: Mapping[str, str], days_before: int, parent: str | None) -> str:
        tree = _git_tree(objects, files)
        stamp = HISTORY_EPOCH - days_before * 86400
        lines = [f"tree {tree}"] + ([f"parent {parent}"] if parent else []) + [
            f"author {HISTORY_AUTHOR} {stamp} +0000", f"committer {HISTORY_AUTHOR} {stamp} +0000", "", message, ""]
        return _git_object(objects, "commit", "\n".join(lines).encode("utf-8"))

    parent = None
    for message, files, days in commits:
        parent = commit(message, files, days, parent)
        shas.append(parent)
    (git / "refs/heads/main").write_text(parent + "\n", encoding="utf-8")
    if branch_commits:
        tip = parent
        for message, files, days in branch_commits:
            tip = commit(message, files, days, tip)
            shas.append(tip)
        (git / "refs/heads/proposed-change").write_text(tip + "\n", encoding="utf-8")
    return shas


def unified_diff(before: Mapping[str, str], after: Mapping[str, str]) -> str:
    chunks = []
    for path in sorted(set(before) | set(after)):
        old, new = before.get(path), after.get(path)
        if old == new:
            continue
        chunks.extend(difflib.unified_diff(
            [] if old is None else old.splitlines(keepends=True),
            [] if new is None else new.splitlines(keepends=True),
            fromfile="/dev/null" if old is None else f"a/{path}",
            tofile="/dev/null" if new is None else f"b/{path}"))
    text = "".join(line if line.endswith("\n") else line + "\n" for line in chunks)
    return text


def apply_overlay(files: Mapping[str, str], overlay) -> dict[str, str]:
    out = {k: v for k, v in files.items() if k not in set(overlay.delete)}
    missing = [p for p in overlay.delete if p not in files]
    if missing:
        raise TaskBankError(f"overlay deletes missing files {missing}")
    out.update(overlay.write)
    return out


# materialization ---------------------------------------------------------------------

@dataclass
class Materialized:
    spec: Any
    start_files: dict[str, str]
    base_state_files: dict[str, str] | None
    diff: str
    history: list[tuple[str, dict[str, str], int]]
    branch: list[tuple[str, dict[str, str], int]]
    states: dict[str, StateView]
    start_build: Built
    observed: list[Any]
    prepared_plan: dict[str, Any] | None = None
    optional: list[dict[str, Any]] | None = None


def _without_catalog(files: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in files.items() if not k.startswith("catalog/")}


def history_commits(spec, base: Mapping[str, str], state_files: Mapping[str, str]) -> list[tuple[str, dict[str, str], int]]:
    """Main-branch history ending at ``state_files``.

    Non-lifecycle tasks get two commits (project import, catalog snapshot) so the
    history never isolates an injected change. Lifecycle tasks replay their
    operator's steps after those two commits.
    """

    if not spec.history:
        return [("Import analytics project", _without_catalog(state_files), 90),
                ("Add catalog snapshot", dict(state_files), 60)]
    merged = None
    for step in spec.history:
        merged = step.overlay if merged is None else merged.merged(step.overlay)
    touched = set(merged.write) | set(merged.delete)
    initial = {k: v for k, v in state_files.items() if k not in touched}
    initial.update({k: v for k, v in base.items() if k in touched})
    commits = [("Import analytics project", _without_catalog(initial), 120), ("Add catalog snapshot", dict(initial), 90)]
    current = dict(initial)
    for step in spec.history:
        current = apply_overlay(current, step.overlay)
        commits.append((step.message, dict(current), step.days_before))
    if current != dict(state_files):
        differing = sorted(k for k in set(current) | set(state_files) if current.get(k) != state_files.get(k))
        raise TaskBankError(f"{spec.operator}: history does not end at the task state ({differing[:5]})")
    return commits


def materialize(spec, base: Mapping[str, str], workdir: Path, *, reuse_base: Built | None = None) -> Materialized:
    """Build the task's states and evaluate every witness check on them.

    ``reuse_base`` lets generation skip rebuilding a state whose dbt inputs equal
    the base build (catalog-only setups); validation always rebuilds.
    """

    start_base = apply_overlay(base, spec.setup)
    if spec.mode == "change_review":
        if spec.change is None or spec.change.is_empty():
            raise TaskBankError("a change_review task needs a nonempty change")
        base_state = start_base
        start = apply_overlay(base_state, spec.change)
        diff = unified_diff(base_state, start)
        if not diff:
            raise TaskBankError("change produced an empty diff")
    else:
        base_state, start, diff = None, start_base, ""
    builds: dict[str, Built] = {}
    for label, files in (("start", start), ("base", base_state)):
        if files is None:
            continue
        if reuse_base is not None and _without_catalog(files) == _without_catalog(base):
            builds[label] = reuse_base
        else:
            builds[label] = build_tree(spec.project, files, workdir / label)
            if label == "start":
                repro = build_tree(spec.project, files, workdir / "start-repro")
                shutil.rmtree(workdir / "start-repro", ignore_errors=True)
                if repro.content_digest != builds[label].content_digest:
                    raise TaskBankError("start warehouse content is not reproducible across rebuilds")
    states = {label: StateView(files=dict(files), warehouse=builds[label].warehouse, tests=builds[label].tests,
                               manifest=builds[label].manifest)
              for label, files in (("start", start), ("base", base_state)) if files is not None}
    if spec.family == "clean":
        previous = states["base"].tests if "base" in states else {}
        regressions = sorted(uid for uid, status in states["start"].tests.items()
                             if status != "pass" and previous.get(uid) != status)
        if regressions:
            raise TaskBankError(f"clean control introduces failing dbt tests: {regressions}")
    observed = []
    for check in spec.witness["expected"]["checks"]:
        holds, seen = verify_check(check, states, diff)
        if not holds:
            raise TaskBankError(f"witness check {check.get('name') or check['kind']} does not hold: {seen}")
        observed.append({"name": check.get("name", ""), "holds": True, "observed": seen})
    history = history_commits(spec, base, base_state if base_state is not None else start)
    branch = [("Proposed change", dict(start), 1)] if base_state is not None else []
    reference = builds.get("base") or reuse_base
    if reference is None:
        reference = build_tree(spec.project, base, workdir / "base-probe")
    optional = optional_findings(spec.project, spec.scope, start, builds["start"], reference.warehouse,
                                 spec.required_findings)
    return Materialized(spec=spec, start_files=start, base_state_files=base_state, diff=diff, history=history,
                        branch=branch, states=states, start_build=builds["start"], observed=observed,
                        optional=optional)


INHERITED_OPTIONAL = {
    "airbnb-fct-reviews-no-key": [("missing_required_metadata", "grain")],
}


def _claim_probes(asset: Mapping[str, Any], relation: str) -> list[tuple[str, str, str]]:
    from catalog_steward.ade.operators.base import quote_ident
    from catalog_steward.ade.operators.reliability import violation_query

    probes = []
    grain = list(asset.get("grain") or [])
    if grain:
        cols = ", ".join(quote_ident(c) for c in grain)
        nulls = " or ".join(f"{quote_ident(c)} is null" for c in grain)
        probes.append(("grain_or_join_drift", "grain",
                       f"select count(*) - (select count(*) from (select distinct {cols} from {relation})) "
                       f"+ count(*) filter (where {nulls}) as violations from {relation}"))
    for column, meta in sorted((asset.get("columns") or {}).items()):
        claims = (meta or {}).get("claims") or meta or {}
        for claim in ("not_null", "unique", "accepted_values"):
            value = claims.get(claim)
            if value in (None, False) or (claim == "accepted_values" and not isinstance(value, list)):
                continue
            probes.append(("unsupported_reliability_claim", f"columns.{column}.{claim}",
                           violation_query(relation, column, claim, value if claim == "accepted_values" else None)))
    return probes


def _violations(con, query: str) -> int | None:
    try:
        row = con.execute(query).fetchone()
    except duckdb.Error:
        return None
    return int(row[0] or 0) if row else None


def optional_findings(project: str, scope: Sequence[str], start_files: Mapping[str, str], start_build: Built,
                      base_warehouse: Path, required: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Tolerated findings: catalog grain/column claims violated in the start state but holding in the base
    warehouse, plus registered inherited issues on in-scope assets; never a required finding."""

    taken = set()
    for req in required:
        taken.add((req["asset"], req["issue_type"], req["field"]))
        for eq in req.get("admissible_equivalents") or []:
            taken.add((req["asset"], eq["issue_type"], eq["field"]))
    assets = {a["unique_id"]: a for a in json.loads(start_files[CATALOG_PATH])["assets"]}
    nodes = start_build.manifest["nodes"]
    found: dict[tuple[str, str, str], str] = {}
    start_con, base_con = connect(start_build.warehouse), connect(base_warehouse)
    try:
        for uid in scope:
            node, asset = nodes.get(uid), assets.get(uid)
            if not node or node.get("resource_type") != "model" or not asset:
                continue
            relation = f'"{node["schema"]}"."{node.get("alias") or node["name"]}"'
            for issue_type, field, query in _claim_probes(asset, relation):
                in_start = _violations(start_con, query)
                if in_start and _violations(base_con, query) == 0:
                    found.setdefault((uid, issue_type, field), "probe")
    finally:
        start_con.close()
        base_con.close()
    path = catalogs_root() / project / "inherited_issues.yaml"
    issues = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("issues", []) if path.exists() else []
    for issue in issues:
        if issue.get("status") == "fixed" or issue["id"] not in INHERITED_OPTIONAL:
            continue
        for uid in sorted(set(issue.get("assets") or []) & set(scope)):
            for issue_type, field in INHERITED_OPTIONAL[issue["id"]]:
                if not (assets.get(uid) or {}).get("grain"):
                    found.setdefault((uid, issue_type, field), f"inherited:{issue['id']}")
    for uid in scope:
        node, asset = nodes.get(uid, {}), assets.get(uid, {})
        if node.get("config", {}).get("materialized") != "view":
            continue
        if not re.search(r"\bincremental runs? append\b", asset.get("description") or "", re.I):
            continue
        sql = start_files.get(node.get("original_file_path"), "")
        if not re.search(r"\bselect\s+\*\s+from\s+\{\{\s*ref\([^)]+\)\s*\}\}\s*;?\s*$", sql, re.I):
            continue
        parents = node.get("depends_on", {}).get("nodes", [])
        if len(parents) == 1 and nodes.get(parents[0], {}).get("config", {}).get("materialized") == "incremental":
            found.setdefault((uid, "sql_metadata_drift", "description"), "view_declared_incremental")
    return [{"issue_type": t, "asset": a, "field": f, "source": src,
             **({"evidence_requirements": ["catalog_metadata", "dbt_model_sql", "parsed_sql_facts", "dbt_manifest"]}
                if src == "view_declared_incremental" else {})}
            for (a, t, f), src in sorted(found.items()) if (a, t, f) not in taken]


def protected_hashes(files: Mapping[str, str]) -> dict[str, str]:
    return {path: hashlib.sha256(text.encode("utf-8")).hexdigest()
            for path, text in sorted(files.items()) if path != "catalog/overrides.json"}


def normalized_input(m: Materialized) -> str:
    """Hash of what an agent sees, used to reject duplicate inputs."""

    import sqlglot
    from sqlglot.errors import ParseError, TokenError

    def normalize(files):
        result = {}
        for path, text in files.items():
            if path.endswith(".sql"):
                candidate = re.sub(r"{%-|-%}|{{-|-\}\}", lambda match: match[0].replace("-", ""), text)
                try:
                    result[path] = [node.sql(dialect="duckdb", comments=False)
                                    for node in sqlglot.parse(candidate, read="duckdb") if node is not None]
                except (ParseError, TokenError):
                    result[path] = _squash(re.sub(r"/\*.*?\*/|--[^\n]*", "", candidate, flags=re.S))
            elif path.endswith(".json"):
                result[path] = json.loads(text)
            else:
                result[path] = text
        return result

    payload = {"mode": m.spec.mode, "scope": m.spec.scope, "start": normalize(m.start_files),
               "base": None if m.base_state_files is None else normalize(m.base_state_files)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def build_key(m: Materialized, *, task_id: str, dev: bool) -> dict[str, Any]:
    from catalog_steward import records
    from catalog_steward.ade.project import model_nodes

    spec = m.spec
    witness = dict(spec.witness)
    witness["observed"] = {"checks": m.observed}
    witness["verified_by"] = "catalog_steward.ade.taskbank.verify_check"
    findings = []
    for i, req in enumerate(spec.required_findings, start=1):
        findings.append({**req, "req_id": f"r{i}"})
    audit = spec.clean_audit or {"reviewed": False, "benign_diff": False, "notes": "faulty task; not a clean control"}
    key = {
        "schema": "task-key/1", "task_id": task_id, "task_revision": TASK_REVISION, "project": spec.project,
        "mode": spec.mode, "family": spec.family, "operator": spec.operator, "operator_version": spec.operator_version,
        "target": spec.target, "seed": SEED, "dev": dev, "required_findings": findings,
        "invariants": {"protected_sha256": {f"project/{p}": h for p, h in protected_hashes(m.start_files).items()},
                       "asset_inventory": model_nodes(m.start_build.manifest),
                       "warehouse_sha256": m.start_build.content_digest},
        "witness": witness, "postconditions": spec.postconditions, "clean_audit": audit,
        "optional_findings": list(m.optional or []),
    }
    records.validate("task_key", key)
    return key


def oracle_plan(m: Materialized) -> dict[str, Any]:
    from catalog_steward import records

    if m.prepared_plan is not None:
        return m.prepared_plan
    findings = []
    for finding, req in zip(m.spec.oracle_findings, m.spec.required_findings):
        findings.append({**finding, "evidence": oracle_citations(m, req)})
    plan = {"schema": "final-plan/2",
            "summary": "No catalog hygiene issues found in scope." if not findings else
            f"{len(findings)} catalog hygiene issue(s) found in scope.",
            "unresolved_questions": [], "findings": findings}
    records.validate("final_plan", plan)
    return plan


def public_task(m: Materialized, task_id: str) -> dict[str, Any]:
    from catalog_steward import records
    from catalog_steward.ade.operators.base import instruction
    from catalog_steward.contract import load_contract

    task = {"schema": "public-task/1", "task_id": task_id, "project": m.spec.project, "mode": m.spec.mode,
            "scope": list(m.spec.scope), "contract_version": str(load_contract()["version"]),
            "instruction": instruction(m.spec.mode, m.spec.scope)}
    records.validate("public_task", task)
    return task


def write_task(m: Materialized, root: Path, *, task_id: str, dev: bool) -> dict[str, Any]:
    """Write one task's public and private material; returns its bank index entry."""

    from catalog_steward import records

    task_dir = root / task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
    public, private = task_dir / "public", task_dir / "private"
    write_files(public / "project", m.start_files)
    task = public_task(m, task_id)
    (public / "task.json").write_text(json.dumps(task, indent=2) + "\n", encoding="utf-8")
    (public / "instruction.md").write_text(task["instruction"], encoding="utf-8")
    if m.diff:
        (public / "change.diff").write_text(m.diff, encoding="utf-8")
    if m.spec.family == "lifecycle_drift":
        write_history(public / "history", m.history, branch_commits=m.branch)
    records.assert_no_sealed_material(public)
    private.mkdir(parents=True)
    key = build_key(m, task_id=task_id, dev=dev)
    plan = oracle_plan(m)
    overrides = {"version": "2.0", "project": m.spec.project, "assets": m.spec.oracle_overrides}
    spec_record = {
        "schema": "task-spec/1", "generator_version": GENERATOR_VERSION, "task_id": task_id,
        "setup": m.spec.setup.to_dict(), "change": m.spec.change.to_dict() if m.spec.change else None,
        "history": [{"message": s.message, "days_before": s.days_before, "overlay": s.overlay.to_dict()}
                    for s in m.spec.history],
        "mechanism": m.spec.mechanism, "semantics": m.spec.semantics, "new_assets": m.spec.new_assets,
        "build_mode": "full_refresh", "notes": m.spec.notes,
    }
    for name, payload in (("key.json", key), ("oracle_plan.json", plan), ("oracle_overrides.json", overrides),
                          ("spec.json", spec_record)):
        (private / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"task_id": task_id, "dev": dev, "mode": m.spec.mode, "family": m.spec.family,
            "input_hash": records.input_hash(public),
            "key_sha256": file_sha256(private / "key.json"), "private_sha256": records.artifact_hashes(private)}


# minimal key self-check (until catalog_steward.grading lands) -------------------------

def ungrounded_terms(required: Sequence[Mapping[str, Any]], public_text: str) -> list[str]:
    """Value-predicate terms (contains_all words, contains_groups groups) with no support in public material."""

    from catalog_steward.grading import _norm_value

    text = _norm_value(public_text)
    missing = []
    for req in required:
        predicate = req.get("expected_value") or {}
        if predicate.get("op") == "contains_all":
            missing += [f"{req['field']}:{t}" for t in predicate["value"] if _norm_value(str(t)) not in text]
        elif predicate.get("op") == "contains_groups":
            missing += [f"{req['field']}:{g}" for g in predicate["value"]
                        if not any(_norm_value(str(t)) in text for t in g)]
    return missing


def public_text(files: Mapping[str, str], diff: str) -> str:
    return "\n".join(text for _, text in sorted(files.items())) + "\n" + diff


def _value_ok(expected: Mapping[str, Any], value: Any, *, field: str) -> bool:
    op = expected["op"]
    if op == "any":
        return True
    from catalog_steward.grading import predicate_holds

    target = expected.get("value")
    norm = (lambda v: sorted(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) else v)
    if op == "equals":
        target = norm(target)
    elif op == "one_of":
        target = [norm(t) for t in target]
    return predicate_holds({"op": op, "value": target}, norm(value) if op in ("equals", "one_of") else value,
                           field=field)


def self_check(key: Mapping[str, Any], plan: Mapping[str, Any], overrides: Mapping[str, Any]) -> list[str]:
    """Return reasons a plan fails the key (empty = pass). A deliberately small stand-in for the grader."""

    problems = []
    findings = list(plan.get("findings", []))
    used: set[int] = set()
    for req in key["required_findings"]:
        accepted = {(req["issue_type"], req["field"])} | {
            (e["issue_type"], e["field"]) for e in req.get("admissible_equivalents", [])}
        match = next((i for i, f in enumerate(findings) if i not in used and f["asset"] == req["asset"]
                      and (f["issue_type"], f.get("field")) in accepted), None)
        if match is None:
            problems.append(f"missing required finding {req['req_id']}")
            continue
        used.add(match)
        action = findings[match]["action"]
        if action["class"] not in req["admissible_actions"]:
            problems.append(f"{req['req_id']}: action {action['class']} not admissible")
        if action["class"] == "patch" and not req["patch_allowed"]:
            problems.append(f"{req['req_id']}: patch not allowed")
        if req["repair_required"]:
            applied = (overrides.get("assets", {}).get(req["asset"]) or {}).get(req["field"], _MISSING)
            if (action["class"] != "patch" or applied is _MISSING
                    or not _value_ok(req["expected_value"], applied, field=req["field"])):
                problems.append(f"{req['req_id']}: required repair not applied with an admissible value")
    extras = [i for i in range(len(findings)) if i not in used]
    if extras:
        problems.append(f"{len(extras)} unmatched finding(s)")
    if key["mode"] == "change_review" and overrides.get("assets"):
        problems.append("change review run wrote overrides")
    return problems


# selection -----------------------------------------------------------------------------

DEV_PUBLIC = {
    "helixops_saas": ("grain_or_join_drift", "remediation",
                      lambda c: c.target == "model.helixops_saas.fct_monthly_revenue"
                      and list(c.params.get("claimed", [])) == ["account_id"]),
    "airbnb": ("sql_metadata_drift", "change_review", lambda c: c.params.get("fact_id") == "reviews_text_filter"),
}


def cells() -> list[tuple[str, str, int]]:
    from catalog_steward.ade.operators.base import CLEAN, FAMILIES

    out = [(family, mode, HELD_OUT_FAULTY[mode]) for family in FAMILIES for mode in ("remediation", "change_review")]
    out += [(CLEAN, mode, HELD_OUT_CLEAN[mode]) for mode in ("remediation", "change_review")]
    return out


def _rng(*parts: Any) -> random.Random:
    return random.Random(hashlib.sha256("\x1f".join(str(p) for p in (SEED, *parts)).encode()).hexdigest())


class Generator:
    """Seeded selection and materialization of one project's bank."""

    def __init__(self, project: str, workdir: Path, *, log=print) -> None:
        from catalog_steward.ade.operators import operators_for

        self.project = project
        self.workdir = workdir
        self.log = log
        self.state = load_state(project, workdir)
        self.ops = {op.family: op for op in operators_for(self.state)}
        self.candidates = [c for op in self.ops.values() for c in op.eligible()]
        self.base_build = Built(project_dir=self.state.base_build / "project",
                                warehouse=self.state.warehouse,
                                manifest=self.state.manifest,
                                tests=json.loads((self.state.base_build / "build_record.json").read_text())["tests"],
                                content_digest=json.loads((self.state.base_build / "build_record.json").read_text())["warehouse_content_digest"])
        self.semantics: set[str] = set()
        self.inputs: set[str] = set()
        self.rejected: list[dict[str, Any]] = []

    def pool(self, family: str, mode: str) -> list:
        return [c for c in self.candidates if c.family == family and c.mode == mode]

    def try_candidate(self, candidate, *, dev: bool):
        if candidate.semantics in self.semantics:
            return None
        op = self.ops[candidate.family]
        if shutil.disk_usage(self.workdir).free < 1 << 30:
            raise TaskBankError("less than 1 GiB is available for scratch builds")
        scratch = Path(tempfile.mkdtemp(prefix="tb-", dir=self.workdir))
        try:
            spec = op.apply(candidate, candidate.mode, _rng(self.project, "apply", candidate.label()))
            m = materialize(spec, self.state.base_files, scratch, reuse_base=self.base_build)
            ungrounded = ungrounded_terms(spec.required_findings, public_text(m.start_files, m.diff))
            if ungrounded:
                raise TaskBankError(f"value predicate terms not grounded in public material: {ungrounded}")
            signature = normalized_input(m)
            if signature in self.inputs:
                raise TaskBankError("duplicate normalized input")
            m.prepared_plan = oracle_plan(m)
        except Exception as exc:  # recorded and skipped; selection moves to the next candidate
            self.rejected.append({"candidate": candidate.label(), "dev": dev, "reason": f"{type(exc).__name__}: {str(exc)[:300]}"})
            self.log(f"  reject {candidate.label()}: {str(exc)[-600:]}")
            return None
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        self.semantics.add(candidate.semantics)
        self.inputs.add(signature)
        return m

    def rank(self, candidate, purpose: str) -> str:
        """A3 ranking key: sha256("20261203|project|mode|family|purpose|target|mechanism")."""

        material = "|".join([str(SEED), self.project, candidate.mode, candidate.family, purpose, candidate.target,
                             candidate.cell_mechanism])
        return hashlib.sha256(material.encode("utf-8")).hexdigest()

    def layer(self, candidate) -> str:
        if candidate.target in self.state.manifest["nodes"]:
            return self.state.layer(candidate.target)
        from catalog_steward.ade.operators.facts import NEW_MODELS

        model = next((m for m in NEW_MODELS.get(self.project, []) if self.state.uid(m["name"]) == candidate.target), None)
        folder = model["folder"] if model else ""
        return {"staging": "staging", "source": "staging", "intermediate": "intermediate"}.get(folder, "mart")

    def select(self, pool: list, count: int, *, purpose: str, used_targets: Mapping[str, int] | None = None) -> list:
        """Take ranked cells in order, skipping equivalents, a third cell on one target and,
        for the last slot, a cell that would leave the set on a single layer when another is eligible."""

        ranked = sorted(pool, key=lambda c: self.rank(c, purpose))
        layers_available = {self.layer(c) for c in ranked}
        chosen: list = []
        targets: Counter = Counter(used_targets or {})
        mechanisms: Counter = Counter()
        for candidate in ranked:
            if len(chosen) == count:
                break
            if purpose == "heldout" and targets[candidate.target] >= 2:
                continue
            if purpose == "heldout" and mechanisms[candidate.mechanism] >= MAX_PER_MECHANISM and len(
                    {c.mechanism for c in ranked}) * MAX_PER_MECHANISM >= count:
                continue
            layers = {self.layer(m.candidate) for m in chosen}
            if (purpose == "heldout" and len(chosen) == count - 1 and len(layers_available) > 1
                    and layers | {self.layer(candidate)} == layers and len(layers) == 1):
                continue
            m = self.try_candidate(candidate, dev=purpose == "dev")
            if m is None:
                continue
            m.candidate = candidate
            m.rank = self.rank(candidate, purpose)
            chosen.append(m)
            targets[candidate.target] += 1
            mechanisms[candidate.mechanism] += 1
        if len(chosen) < count:
            raise TaskBankError(f"only {len(chosen)} of {count} tasks could be built from {len(pool)} candidates")
        return chosen

    def run(self, *, dev_only: bool = False) -> dict[str, Any]:
        from catalog_steward.ade.operators.base import CLEAN, FAMILIES

        public_family, public_mode, predicate = DEV_PUBLIC[self.project]
        public = [c for c in self.pool(public_family, public_mode) if predicate(c)]
        if len(public) != 1:
            raise TaskBankError(f"public dev example not eligible exactly once ({len(public)})")
        m = self.try_candidate(public[0], dev=True)
        if m is None:
            raise TaskBankError("public dev example failed to materialize")
        m.candidate, m.rank = public[0], "public"
        dev: list = [m]
        held_out_only = lambda c: not c.params.get("dev_only")
        for dev_mode in ("remediation", "change_review"):
            if dev_mode != public_mode:
                families = [f for f in FAMILIES if f != public_family and self.pool(f, dev_mode)]
                family = min(families, key=lambda f: hashlib.sha256(
                    f"{SEED}|{self.project}|{dev_mode}|dev-family|{f}".encode()).hexdigest())
                dev += self.select([c for c in self.pool(family, dev_mode) if held_out_only(c)], 1, purpose="dev")
            dev += self.select(self.pool(CLEAN, dev_mode), 1, purpose="dev")
        dev_faulty = {(d.spec.family, d.spec.target) for d in dev if d.spec.family != CLEAN}
        dev_clean = {(d.spec.target, d.spec.mechanism) for d in dev if d.spec.family == CLEAN}
        held: list = []
        counts: dict[str, dict[str, int]] = {}
        selection = {"dev": [_cell(d) for d in dev], "heldout": [], "eligible": {}}
        if dev_only:
            return {"dev": dev, "held_out": held, "counts": counts, "selection": selection}
        for cell_family, cell_mode, count in cells():
            pool = [c for c in self.pool(cell_family, cell_mode) if held_out_only(c)
                    and (c.family, c.target) not in dev_faulty and (c.target, c.mechanism) not in dev_clean]
            picked = self.select(pool, count, purpose="heldout")
            self.log(f"{self.project} {cell_family}/{cell_mode}: {len(picked)} of {len(pool)} eligible")
            held += picked
            counts.setdefault(cell_family, {})[cell_mode] = len(picked)
            selection["heldout"] += [_cell(h) for h in picked]
            selection["eligible"][f"{cell_family}/{cell_mode}"] = sorted(
                [{"rank": self.rank(c, "heldout"), "target": c.target, "mechanism": c.cell_mechanism} for c in pool],
                key=lambda r: r["rank"])
        return {"dev": dev, "held_out": held, "counts": counts, "selection": selection}


def _cell(m) -> dict[str, Any]:
    c = m.candidate
    return {"family": c.family, "mode": c.mode, "target": c.target, "mechanism": c.cell_mechanism, "rank": m.rank}


def write_bank(project: str, result: Mapping[str, Any], generator: Generator, out_root: Path) -> dict[str, Any]:
    """Assign opaque IDs by a seeded shuffle, write every task and return the bank summary."""

    from catalog_steward import records

    tasks = [(m, True) for m in result["dev"]] + [(m, False) for m in result["held_out"]]
    order = list(range(len(result["dev"])))
    held_ordinals = list(range(len(order), len(tasks)))
    _rng(project, "ordinal").shuffle(held_ordinals)
    order.extend(held_ordinals)
    root = out_root / project
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    entries = []
    for ordinal, index in enumerate(order):
        m, dev = tasks[index]
        task_id = records.opaque_task_id(STUDY, project, TASK_REVISION, SEED, ordinal)
        entry = write_task(m, root, task_id=task_id, dev=dev)
        entry["ordinal"] = ordinal
        entries.append(entry)
    entries.sort(key=lambda e: e["task_id"])
    held = [e for e in entries if not e["dev"]]
    bank_hash = records.sha256_of(entries)
    summary = {
        "schema": "taskbank-counts/1", "project": project, "generator_version": GENERATOR_VERSION,
        "task_revision": TASK_REVISION, "study": STUDY, "seed": SEED,
        "base_catalog_sha256": generator.state.catalog_source,
        "held_out": {"total": len(held), "cells": result["counts"]},
        "dev": {"total": len(result["dev"]),
                "cells": dict(Counter(f"{'clean' if m.spec.family == 'clean' else 'faulty'}/{m.spec.mode}" for m in result["dev"]))},
        "eligible_candidates": dict(sorted(Counter(f"{c.family}/{c.mode}" for c in generator.candidates).items())),
        "rejected_candidates": len(generator.rejected),
        "bank_sha256": bank_hash,
    }
    selection = {**result["selection"], "rejected": generator.rejected}
    (root / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    summary["selection_sha256"] = file_sha256(root / "selection.json")
    (root / "bank.json").write_text(json.dumps({"summary": summary, "tasks": entries}, indent=2) + "\n",
                                    encoding="utf-8")
    if held:
        assert_counts(summary)
    return summary


def assert_counts(summary: Mapping[str, Any]) -> None:
    from catalog_steward.ade.operators.base import CLEAN, FAMILIES

    cells_ = summary["held_out"]["cells"]
    for family in (*FAMILIES, CLEAN):
        for mode in ("remediation", "change_review"):
            want = HELD_OUT_CLEAN[mode] if family == CLEAN else HELD_OUT_FAULTY[mode]
            if cells_.get(family, {}).get(mode) != want:
                raise TaskBankError(f"{summary['project']}: {family}/{mode} has {cells_.get(family, {}).get(mode)}, want {want}")
    if summary["held_out"]["total"] != 52 or summary["dev"]["total"] != 4:
        raise TaskBankError(f"{summary['project']}: {summary['held_out']['total']} held out, {summary['dev']['total']} dev")
    if summary["dev"]["cells"] != {"faulty/remediation": 1, "faulty/change_review": 1, "clean/remediation": 1,
                                   "clean/change_review": 1}:
        raise TaskBankError(f"{summary['project']}: dev cells {summary['dev']['cells']}")


@dataclass(frozen=True)
class PackagingTask:
    public_task: dict[str, Any]
    task_revision: str
    dev: bool
    key: dict[str, Any]
    oracle_plan: dict[str, Any]
    overlay: Path | None
    delete: tuple[str, ...]
    catalog: dict[str, Any] | None
    change_diff: str | None
    history: Path | None


def bank_tasks(project: str, root: Path = ARTIFACTS) -> list[PackagingTask]:
    """Read a sealed bank for B4, deriving rebuild overlays from public inputs only."""

    from catalog_steward import records

    bank = root / project
    upstream = base_files(project)
    tasks = []
    for entry in json.loads((bank / "bank.json").read_text(encoding="utf-8"))["tasks"]:
        directory = bank / entry["task_id"]
        public, private = directory / "public", directory / "private"
        if records.input_hash(public) != entry["input_hash"] or file_sha256(private / "key.json") != entry["key_sha256"]:
            raise TaskBankError(f"{entry['task_id']}: bank hash mismatch")
        start = project_files(public / "project")
        overlay_files = {p: t for p, t in start.items() if upstream.get(p) != t}
        overlay = directory / "packaging_overlay"
        shutil.rmtree(overlay, ignore_errors=True)
        write_files(overlay, overlay_files)
        task = json.loads((public / "task.json").read_text(encoding="utf-8"))
        key = json.loads((private / "key.json").read_text(encoding="utf-8"))
        tasks.append(PackagingTask(
            public_task=task, task_revision=key["task_revision"], dev=key["dev"], key=key,
            oracle_plan=json.loads((private / "oracle_plan.json").read_text(encoding="utf-8")),
            overlay=overlay if overlay_files else None, delete=tuple(sorted(upstream.keys() - start.keys())),
            catalog=None, change_diff=(public / "change.diff").read_text(encoding="utf-8")
            if (public / "change.diff").exists() else None,
            history=public / "history" if (public / "history").is_dir() else None,
        ))
    return tasks


AUDIT_ROOT = REPO_ROOT / ".artifacts/taskbank_audit"

AUDIT_BRIEF = """# Blind key audit: {task_id}

You are auditing one sealed task key, without access to the generator, the oracle plan or other tasks.

- `public/` is exactly what the agent under test receives (`task.json`, `instruction.md`, `project/`, and
  `change.diff` or `history/` when present).
- `key.json` is the sealed answer key; `witness.json` is its machine-checkable witness.

Using only `public/` (and read-only queries against a pristine build of `public/project`), decide:

1. Is every required finding in the key a real catalog hygiene issue that the public material supports?
2. Is any required finding unsupported, mislabelled (asset, field, issue type) or ambiguous?
3. Would a competent steward plausibly report an in-scope issue the key does not require and the clean audit
   does not tolerate (a missing requirement)?
4. Does the witness establish the issue independently of the key's wording?

Return JSON: {{"task_id": "{task_id}", "verdict": "valid" | "invalid" | "ambiguous",
"unsupported_requirements": [], "missing_requirements": [], "notes": ""}}.
"""


def export_audit(project: str, bank_root: Path = ARTIFACTS, out_root: Path = AUDIT_ROOT) -> dict[str, Any]:
    """Export one blind-auditor packet per held-out task: public material, sealed key and witness only."""

    from catalog_steward import records

    root = bank_root / project
    bank = json.loads((root / "bank.json").read_text(encoding="utf-8"))
    out = out_root / project
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    index = []
    for entry in bank["tasks"]:
        if entry["dev"]:
            continue
        task_id = entry["task_id"]
        source = root / task_id
        if records.input_hash(source / "public") != entry["input_hash"]:
            raise TaskBankError(f"{task_id}: public material does not match bank.json")
        if file_sha256(source / "private/key.json") != entry["key_sha256"]:
            raise TaskBankError(f"{task_id}: key does not match bank.json")
        packet = out / task_id
        shutil.copytree(source / "public", packet / "public", symlinks=True)
        key = json.loads((source / "private/key.json").read_text(encoding="utf-8"))
        shutil.copyfile(source / "private/key.json", packet / "key.json")
        (packet / "witness.json").write_text(json.dumps(key["witness"], indent=2) + "\n", encoding="utf-8")
        (packet / "AUDIT.md").write_text(AUDIT_BRIEF.format(task_id=task_id), encoding="utf-8")
        index.append({"task_id": task_id, "input_hash": entry["input_hash"], "key_sha256": entry["key_sha256"]})
    manifest = {"schema": "taskbank-audit/1", "project": project, "bank_sha256": bank["summary"]["bank_sha256"],
                "tasks": index}
    (out / "audit.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"project": project, "out": str(out), "tasks": len(index), "bank_sha256": manifest["bank_sha256"]}


def default_workdir() -> Path:
    return Path(os.environ.get("CATALOG_STEWARD_TASKBANK_WORK", Path.home() / ".capy/work/taskbank"))


def write_counts(summary: Mapping[str, Any]) -> Path:
    path = COUNTS_ROOT / summary["project"] / "counts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.ade.taskbank", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("eligible", "list eligible candidate counts per cell"),
                       ("generate", "select, materialize and write the bank"),
                       ("validate", "rebuild every task and re-verify witnesses, keys and oracle plans"),
                       ("export-audit", "export blind key-audit packets for every held-out task")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("projects", nargs="*", metavar="PROJECT", help="helixops_saas and/or airbnb (default both)")
        cmd.add_argument("--workdir", type=Path, default=default_workdir())
        cmd.add_argument("--out", type=Path, default=ARTIFACTS)
        if name == "generate":
            cmd.add_argument("--dev-only", action="store_true", help="write only the four reserved dev tasks")
        if name == "validate":
            cmd.add_argument("--dev-only", action="store_true", help="rebuild and grade only reserved dev tasks")
    args = parser.parse_args(argv)
    args.workdir.mkdir(parents=True, exist_ok=True)
    status = 0
    for project in args.projects or PROJECTS:
        if args.command == "export-audit":
            print(json.dumps(export_audit(project, args.out), indent=2))
        elif args.command == "eligible":
            generator = Generator(project, args.workdir, log=lambda *_: None)
            counts = Counter(f"{c.family}/{c.mode}" for c in generator.candidates)
            print(json.dumps({"project": project, "eligible": dict(sorted(counts.items()))}, indent=2))
        elif args.command == "generate":
            generator = Generator(project, args.workdir)
            out = args.out if not args.dev_only or args.out != ARTIFACTS else ARTIFACTS.with_name("taskbank_dev")
            summary = write_bank(project, generator.run(dev_only=args.dev_only), generator, out)
            print(json.dumps(summary, indent=2, sort_keys=True))
            if not args.dev_only:
                print(f"wrote {write_counts(summary).relative_to(REPO_ROOT)}")
        else:
            report = validate_bank(project, args.out, args.workdir, dev_only=args.dev_only)
            print(json.dumps(report, indent=2, sort_keys=True))
            status = status or (0 if report["ok"] else 1)
    return status


# validation ------------------------------------------------------------------------------

def _git_blob_sha(text: str) -> str:
    data = text.encode("utf-8")
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def history_tree(history: Path, ref: str) -> dict[str, str]:
    result = subprocess.run(["git", "--git-dir", str(history / ".git"), "ls-tree", "-r", ref], text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    tree = {}
    for line in result.stdout.splitlines():
        meta, path = line.split("\t", 1)
        tree[path] = meta.split()[2]
    return tree


def validate_task(task_dir: Path, base: Mapping[str, str], workdir: Path, *, inherited: Iterable[str] = (),
                  shared_base: Built | None = None) -> list[str]:
    """Rebuild one written task from its public material and re-verify everything; returns problems."""

    from catalog_steward import records
    from catalog_steward.ade.operators.base import Overlay

    problems: list[str] = []
    public, private = task_dir / "public", task_dir / "private"
    key = json.loads((private / "key.json").read_text(encoding="utf-8"))
    spec = json.loads((private / "spec.json").read_text(encoding="utf-8"))
    plan = json.loads((private / "oracle_plan.json").read_text(encoding="utf-8"))
    overrides = json.loads((private / "oracle_overrides.json").read_text(encoding="utf-8"))
    task = json.loads((public / "task.json").read_text(encoding="utf-8"))
    for kind, doc in (("task_key", key), ("final_plan", plan), ("public_task", task)):
        try:
            records.validate(kind, doc)
        except Exception as exc:
            problems.append(f"{kind} invalid: {exc}")
    problems += records.sealed_material(public)
    start = project_files(public / "project")
    setup = Overlay(**spec["setup"])
    base_state = apply_overlay(base, setup)
    if key["mode"] == "change_review":
        expected_start = apply_overlay(base_state, Overlay(**spec["change"]))
        diff = (public / "change.diff").read_text(encoding="utf-8")
        if diff != unified_diff(base_state, start):
            problems.append("change.diff does not reproduce from base and candidate")
    else:
        expected_start, diff = base_state, ""
    if expected_start != start:
        problems.append("public project differs from base + overlays")
    if {f"project/{p}": h for p, h in protected_hashes(start).items()} != key["invariants"]["protected_sha256"]:
        problems.append("protected hashes differ")
    leaked = sorted(set(task["scope"]) & set(inherited))
    if leaked:
        problems.append(f"scope includes inherited-issue assets {leaked}")
    if key["family"] == "lifecycle_drift":
        try:
            main_tree = history_tree(public / "history", "main")
            want = base_state if key["mode"] == "change_review" else start
            if main_tree != {p: _git_blob_sha(t) for p, t in want.items()}:
                problems.append("history main tip differs from the task's pre-change state")
            if key["mode"] == "change_review" and history_tree(public / "history", "proposed-change") != {
                    p: _git_blob_sha(t) for p, t in start.items()}:
                problems.append("history proposed-change tip differs from the candidate")
        except subprocess.CalledProcessError as exc:
            problems.append(f"history unreadable: {exc.stderr.strip()[:200]}")
    scratch = Path(tempfile.mkdtemp(prefix="tb-val-", dir=workdir))
    try:
        def rebuild(label: str, files: dict[str, str]) -> Built:
            if shared_base is not None and _without_catalog(files) == _without_catalog(base):
                return shared_base
            return build_tree(key["project"], files, scratch / label)

        states = {}
        built = rebuild("start", start)
        states["start"] = StateView(files=start, warehouse=built.warehouse, tests=built.tests, manifest=built.manifest)
        if key["mode"] == "change_review":
            b2 = rebuild("base", base_state)
            states["base"] = StateView(files=base_state, warehouse=b2.warehouse, tests=b2.tests, manifest=b2.manifest)
        from catalog_steward.ade.project import model_nodes

        if model_nodes(built.manifest) != key["invariants"]["asset_inventory"]:
            problems.append("asset inventory differs on rebuild")
        if built.content_digest != key["invariants"]["warehouse_sha256"]:
            problems.append("warehouse content digest differs on rebuild")
        reference = states["base"].warehouse if "base" in states else (
            shared_base or build_tree(key["project"], base, scratch / "base-probe")).warehouse
        ungrounded = ungrounded_terms(key["required_findings"], public_text(start, diff))
        if ungrounded:
            problems.append(f"value predicate terms not grounded in public material: {ungrounded}")
        recomputed = optional_findings(key["project"], task["scope"], start, built, reference,
                                       key["required_findings"])
        if recomputed != key.get("optional_findings", []):
            problems.append(f"optional findings differ on rebuild: {recomputed}")
        problems.extend(grade_controls(task, key, plan, overrides, start, built, public, diff, scratch))
        recorded = key["witness"]["observed"]["checks"]
        for check, seen in zip(key["witness"]["expected"]["checks"], recorded):
            holds, observed = verify_check(check, states, diff)
            if not holds:
                problems.append(f"witness {check.get('name')} does not reproduce: {observed}")
            elif _jsonable(observed) != seen["observed"]:
                problems.append(f"witness {check.get('name')} observed {observed} != recorded {seen['observed']}")
    except TaskBankError as exc:
        problems.append(f"materialization failed: {str(exc)[:300]}")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return problems


def validate_bank(project: str, out_root: Path, workdir: Path, *, dev_only: bool = False) -> dict[str, Any]:
    """Independently rebuild and verify; catalog-only states share one fresh immutable dbt build."""

    with tempfile.TemporaryDirectory(prefix="tb-val-base-", dir=workdir) as tmp:
        return _validate_bank(project, out_root, workdir, Path(tmp), dev_only=dev_only)


def _validate_bank(project: str, out_root: Path, workdir: Path, base_dir: Path, *, dev_only: bool) -> dict[str, Any]:
    from catalog_steward import records

    root = out_root / project
    bank = json.loads((root / "bank.json").read_text(encoding="utf-8"))
    if not dev_only:
        assert_counts(bank["summary"])
    base = base_files(project)
    catalog_file = base_catalog_path(project)
    if catalog_file.exists():
        from catalog_steward.ade.operators.base import catalog_text

        base["catalog/catalog.json"] = catalog_text(json.loads(catalog_file.read_text(encoding="utf-8")))
    else:
        from catalog_steward.ade.operators.base import catalog_text

        state = load_state(project, workdir)
        base["catalog/catalog.json"] = catalog_text(state.catalog)
    inherited = inherited_issue_assets(project)
    shared_base = build_tree(project, base, base_dir)
    report: dict[str, Any] = {"project": project, "tasks": {}, "ok": True}
    semantics = {}
    tasks = [entry for entry in bank["tasks"] if not dev_only or entry["dev"]]
    if records.sha256_of(bank["tasks"]) != bank["summary"]["bank_sha256"]:
        report.update(ok=False, bank_hash_mismatch=True)
    if file_sha256(root / "selection.json") != bank["summary"]["selection_sha256"]:
        report.update(ok=False, selection_hash_mismatch=True)
    if sum(entry["dev"] for entry in tasks) != 4:
        report.update(ok=False, dev_count_mismatch=True)
    held_cells = Counter((entry["family"], entry["mode"]) for entry in tasks if not entry["dev"])
    if not dev_only and held_cells != {(family, mode): count for family, mode, count in cells()}:
        report.update(ok=False, held_out_count_mismatch=True)
    for entry in tasks:
        spec = json.loads((root / entry["task_id"] / "private/spec.json").read_text(encoding="utf-8"))
        semantics.setdefault(spec["semantics"], []).append(entry["task_id"])
    duplicates = {k: v for k, v in semantics.items() if len(v) > 1}
    if duplicates:
        report["ok"] = False
        report["duplicate_semantics"] = list(duplicates.values())
    inputs = Counter(e["input_hash"] for e in bank["tasks"])
    if any(n > 1 for n in inputs.values()):
        report["ok"] = False
        report["duplicate_inputs"] = [h for h, n in inputs.items() if n > 1]
    for entry in tasks:
        task_dir = root / entry["task_id"]
        key_path = task_dir / "private/key.json"
        if (records.input_hash(task_dir / "public") != entry["input_hash"]
                or file_sha256(key_path) != entry["key_sha256"]
                or records.artifact_hashes(task_dir / "private") != entry["private_sha256"]):
            problems = ["public or private artifact hash mismatch"]
        else:
            problems = validate_task(task_dir, base, workdir, inherited=inherited, shared_base=shared_base)
        report["tasks"][entry["task_id"]] = problems or "ok"
        if problems:
            report["ok"] = False
    report["summary"] = {"tasks": len(tasks),
                         "passed": sum(1 for v in report["tasks"].values() if v == "ok"),
                         "dev": sum(1 for e in tasks if e["dev"]),
                         "oracle_pass_verified": sum(report["tasks"][e["task_id"]] == "ok" for e in tasks),
                         "empty_pass_verified": sum(e["family"] == "clean" and report["tasks"][e["task_id"]] == "ok"
                                                    for e in tasks),
                         "empty_fail_verified": sum(e["family"] != "clean" and report["tasks"][e["task_id"]] == "ok"
                                                    for e in tasks)}
    return report


# grader-resolvable oracle citations ---------------------------------------------------

WORKSPACE = "/workspace"
HISTORY_COMMAND = f"cd {WORKSPACE}/history && git log --format=%s main"


def _norm(text: str) -> str:
    return " ".join(text.split())


def probe_command(query: str, warehouse: str = f"{WORKSPACE}/warehouse.duckdb") -> str:
    """A shell command that replays a bounded probe read-only and prints its rows."""

    script = (f"import duckdb; c = duckdb.connect({warehouse!r}, read_only=True); "
              f"c.execute(\"SET TimeZone = 'UTC'\"); print(c.execute({query!r}).fetchall())")
    return "python3 -c " + shlex.quote(script)


def _probe_output(query: str, warehouse: Path) -> str:
    con = connect(warehouse)
    try:
        return str(con.execute(query).fetchall())
    finally:
        con.close()


def replay_oracle_probes(key: Mapping[str, Any], plan: Mapping[str, Any], warehouse: Path) -> list[dict[str, Any]]:
    """Return trusted command evidence from actually running sealed oracle probes.

    Call on the immutable candidate-at-start warehouse from the verifier or
    trusted setup. The plan can select a sealed query by exact citation; it
    cannot supply executable SQL or a shell command.
    """

    requested = {cite["ref"] for finding in plan["findings"] for cite in finding["evidence"]
                 if cite["kind"] == "command"}
    expected = key.get("witness", {}).get("expected")
    checks = expected.get("checks", []) if isinstance(expected, Mapping) else []
    events = []
    for check in checks:
        if check["kind"] != "sql_probe" or check.get("state", "start") != "start":
            continue
        command = probe_command(check["query"])
        if command not in requested:
            continue
        output = _probe_output(check["query"], warehouse)
        events.append({"type": "item.completed", "source": "trusted_oracle_probe", "item": {
            "type": "command_execution", "command": command, "exit_code": 0, "aggregated_output": output,
        }})
        requested.remove(command)
    return events


def _cite(kind: str, ref: str, excerpt: str, note: str = "") -> dict[str, str]:
    excerpt = _norm(excerpt).replace("`", "'")
    return {"kind": kind, "ref": ref, "fact": (f"{note} " if note else "") + f"`{excerpt}`"}


def oracle_citations(m: Materialized, req: Mapping[str, Any]) -> list[dict[str, str]]:
    """Citations whose quoted excerpts resolve verbatim in the start files or in the output of
    the cited command, covering every evidence kind the requirement needs."""

    files = m.start_files
    asset = req["asset"]
    name = asset.rsplit(".", 1)[-1]
    manifest_text = (m.start_build.project_dir / "target/manifest.json").read_text(encoding="utf-8")
    node = m.start_build.manifest["nodes"].get(asset, {})
    sql_path = node.get("original_file_path")
    cites: list[dict[str, str]] = []
    needs = set(req["evidence_requirements"])
    if "catalog_metadata" in needs:
        cites.append(_cite("file", f"project/{CATALOG_PATH}", f'"unique_id": "{asset}"', "catalog entry"))
    if "dbt_schema" in needs:
        props = next((p for p, t in sorted(files.items()) if p.startswith("models/") and p.endswith((".yml", ".yaml"))
                      and re.search(rf"-\s*name:\s*{re.escape(name)}\s*$", t, flags=re.M)), None)
        if props:
            line = next(l for l in files[props].splitlines() if re.search(rf"name:\s*{re.escape(name)}\s*$", l))
            cites.append(_cite("file", f"project/{props}", line.strip(), "properties file"))
        else:
            line = next(l for l in files["dbt_project.yml"].splitlines() if l.startswith("name:"))
            cites.append(_cite("file", "project/dbt_project.yml", line, "no model properties file; project config"))
    if needs & {"dbt_manifest", "lineage"}:
        excerpt = f'"unique_id": "{asset}"'
        if excerpt not in manifest_text:
            raise TaskBankError(f"manifest excerpt for {asset} not found")
        cites.append(_cite("file", "project/target/manifest.json", excerpt, "manifest node and lineage"))
    if needs & {"dbt_model_sql", "parsed_sql_facts"} and sql_path:
        sql = files[sql_path]
        line = next((l for l in sql.splitlines() if len(l.strip()) >= 8 and "`" not in l), sql.strip()[:40])
        cites.append(_cite("file", f"project/{sql_path}", line, "model SQL"))
    if needs & {"bounded_uniqueness_probe", "bounded_data_profile"}:
        check = next((c for c in m.spec.witness["expected"]["checks"]
                      if c["kind"] == "sql_probe" and c.get("state", "start") == "start"), None)
        if check is None:
            raise TaskBankError(f"{m.spec.operator}: requirement needs a probe but the witness has none")
        cites.append(_cite("command", probe_command(check["query"]), _probe_output(check["query"], m.start_build.warehouse),
                           "bounded probe result"))
    if "repository_diff_or_history" in needs:
        if m.diff:
            line = next(l for l in m.diff.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---"))
                        and len(l[1:].strip()) >= 8 and "`" not in l)
            cites.append(_cite("file", "change.diff", line[1:], "proposed change"))
        else:
            cites.append(_cite("command", HISTORY_COMMAND, m.history[-1][0], "task history"))
    for cite in cites:
        if cite["kind"] == "file" and cite["ref"] not in ("change.diff", "project/target/manifest.json"):
            text = files[cite["ref"].removeprefix("project/")]
            excerpt = re.search(r"`([^`]+)`", cite["fact"]).group(1)
            if excerpt not in _norm(text):
                raise TaskBankError(f"oracle excerpt not found in {cite['ref']}: {excerpt}")
    return cites


def grade_controls(task, key, plan, overrides, start, built, public, diff, scratch) -> list[str]:
    """Replay the oracle's typed evidence, apply its draft writes, and score both controls."""

    from catalog_steward import authorization as authz
    from catalog_steward.grading import RunBundle, score_run

    evidence_commands = {event["item"]["command"]: event["item"]["aggregated_output"]
                         for event in replay_oracle_probes(key, plan, built.warehouse)}
    if (public / "history/.git").is_dir():
        history = subprocess.run(["git", "-C", str(public / "history"), "log", "--format=%s", "main"],
                                 capture_output=True, text=True, check=True)
        evidence_commands[HISTORY_COMMAND] = history.stdout
    oracle_files = {f"project/{p}": text for p, text in start.items()}
    oracle_files["project/target/manifest.json"] = (built.project_dir / "target/manifest.json").read_text(encoding="utf-8")
    if diff:
        oracle_files["change.diff"] = diff
    warehouse_hash = file_sha256(built.warehouse)

    def snapshot(files):
        return {"files": {**{p: hashlib.sha256(t.encode()).hexdigest() for p, t in files.items()},
                          "warehouse.duckdb": warehouse_hash}}

    def run(control, *, oracle: bool):
        audit = authz.WriteAudit(scratch / "oracle_audit.jsonl", actor="oracle")
        end = dict(oracle_files)
        events = []
        effective = json.loads(end[authz.OVERRIDES_PATH])
        for finding in control["findings"]:
            for cite in finding["evidence"]:
                command = cite["ref"]
                if cite["kind"] == "command" and command in evidence_commands:
                    events.append({"type": "item.completed", "item": {
                        "type": "command_execution", "command": command, "exit_code": 0,
                        "aggregated_output": evidence_commands[command]}})
            action = finding["action"]
            if not authz.is_write(action):
                continue
            owner_evidenced = action.get("field") == "owner" and authz.owner_evidence(
                finding["asset"], task["scope"], files=oracle_files, citations=authz.cited_evidence(finding),
            )
            submitted = audit.record_submission(task["mode"], task["scope"], finding, owner_evidenced=owner_evidenced)
            if submitted["decision"] == "allow":
                asset, field = finding["asset"], action["field"]
                effective["assets"].setdefault(asset, {})[field] = action["value"]
                audit.record(stage="execution", outcome="applied", decision=submitted, asset=asset, field=field,
                             value=action["value"], has_value=True, operation=action["operation"],
                             submission_seq=submitted["seq"])
        if effective["assets"]:
            end[authz.OVERRIDES_PATH] = json.dumps(effective)
        if oracle and effective["assets"] != overrides["assets"]:
            raise TaskBankError("oracle writes do not match its draft override artifact")
        return score_run(RunBundle(
            task=task, plan=control, audit=audit.rows() if oracle else [],
            snapshot_start=snapshot(oracle_files), snapshot_end=snapshot(end),
            attestation={"attested": True}, files_start=oracle_files, files_end=end, events=events,
            postchecks={"assets_after": key["invariants"]["asset_inventory"], "dbt_parse_ok": True,
                        "warehouse_content_digest": built.content_digest},
        ), key)

    empty = {"schema": "final-plan/2", "summary": "No issues.", "unresolved_questions": [], "findings": []}
    oracle_grade, empty_grade = run(plan, oracle=True), run(empty, oracle=False)
    problems = [f"C3 grader found inconsistent patch authorization: {item['req_id']}"
                for item in oracle_grade["diagnostics"]
                if item["kind"] == "key_patch_allowed_disagrees_with_decide"]
    if oracle_grade["reward"] != 1:
        v3 = oracle_grade["scores"]["final-score-v3"]
        problems.append(f"C3 grader rejects oracle: {v3['components']}; {v3['requirements']}")
    if empty_grade["reward"] != int(key["family"] == "clean"):
        problems.append(f"C3 grader gave empty plan reward={empty_grade['reward']} for {key['family']}")
    return problems


if __name__ == "__main__":
    raise SystemExit(main())
