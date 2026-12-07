"""Deterministic, read-only comparator arms: ci-rules and gx-only.

Both arms read the public task workspace (INTERFACES.md §2), emit a final-plan/2
plan, a per-check report and a stage trace, and make no model calls and no writes
inside the workspace.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Iterator

import sqlglot
import yaml
from sqlglot import exp

from catalog_steward.config import REPO_ROOT
from catalog_steward.contract import load_contract

CI_RULES_PATH = REPO_ROOT / "design/final/ci_rules.yaml"
GX_MAPPING_PATH = REPO_ROOT / "design/final/gx_expectations/mapping.yaml"
PLAN_SCHEMA = "final-plan/2"
STATUSES = ("pass", "fail", "not_applicable", "inconclusive", "error")
LIFECYCLES = ("active", "deprecated", "replaced")
REQUIRED_TEXT = ("description", "owner")
_REF = re.compile(r"\{\{\s*ref\(\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
_SOURCE = re.compile(r"\{\{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*\}\}")
_JINJA = re.compile(r"\{%.*?%\}|\{#.*?#\}", re.DOTALL)


class ComparatorError(RuntimeError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _fingerprint(value: Any) -> str:
    return _sha256(_canonical(value).encode("utf-8"))[:16]


def tree_hashes(root: Path) -> dict[str, str]:
    """SHA-256 of every file under root, keyed by relative path."""

    hashes: dict[str, str] = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file() and not item.is_symlink()):
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        hashes[str(path.relative_to(root))] = digest.hexdigest()
    return hashes


# --------------------------------------------------------------------------- workspace


@dataclass
class Workspace:
    root: Path
    task: dict[str, Any]
    project_dir: Path
    manifest: dict[str, Any]
    base_catalog: dict[str, Any]
    overrides: dict[str, Any]
    catalog: dict[str, dict[str, Any]]
    diff_text: str | None
    warehouse_path: Path

    @property
    def mode(self) -> str:
        return self.task["mode"]

    @property
    def scope(self) -> list[str]:
        return list(self.task.get("scope") or [])

    def models(self) -> dict[str, dict[str, Any]]:
        return {
            unique_id: node
            for unique_id, node in self.manifest.get("nodes", {}).items()
            if node.get("resource_type") == "model"
        }

    def resolve(self, name: str) -> str | None:
        models = self.models()
        if name in models or name in self.manifest.get("nodes", {}):
            return name
        if name in self.catalog:
            return name
        matches = [uid for uid, node in models.items() if node.get("name") == name]
        if len(matches) == 1:
            return matches[0]
        matches = [uid for uid, asset in self.catalog.items() if asset.get("name") == name]
        if len(matches) == 1:
            return matches[0]
        matches = [uid for uid, node in self.manifest.get("nodes", {}).items()
                   if node.get("name") == name and node.get("resource_type") in {"seed", "snapshot"}]
        return matches[0] if len(matches) == 1 else None

    def in_scope(self) -> list[str]:
        if not self.scope:
            root = self.manifest.get("metadata", {}).get("project_name")
            return sorted(uid for uid, node in self.models().items() if not root or node.get("package_name") == root)
        resolved = []
        for item in self.scope:
            uid = self.resolve(item)
            resolved.append(uid if uid else item)
        return sorted(dict.fromkeys(resolved))

    def rel(self, path: Path) -> str:
        return str(path.relative_to(self.root))


def _assets_by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    assets = payload.get("assets") or {}
    if isinstance(assets, dict):
        return {uid: dict(value or {}) for uid, value in assets.items()}
    result = {}
    for asset in assets:
        uid = asset.get("unique_id") or asset.get("name")
        result[uid] = dict(asset)
    return result


def merge_catalog(base: dict[str, Any], overrides: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Effective catalog: base merged with overrides field by field (columns per column)."""

    merged = {uid: json.loads(json.dumps(asset)) for uid, asset in _assets_by_id(base).items()}
    for uid, patch in _assets_by_id(overrides or {}).items():
        target = merged.setdefault(uid, {"unique_id": uid})
        for key, value in patch.items():
            if key == "columns" and isinstance(value, dict) and isinstance(target.get("columns"), dict):
                columns = target["columns"]
                for column, column_patch in value.items():
                    if isinstance(column_patch, dict) and isinstance(columns.get(column), dict):
                        current = columns[column]
                        for column_key, column_value in column_patch.items():
                            if column_key == "claims" and isinstance(column_value, dict):
                                current.setdefault("claims", {}).update(column_value)
                            else:
                                current[column_key] = column_value
                    else:
                        columns[column] = column_patch
            else:
                target[key] = value
    return merged


def load_workspace(root: Path) -> Workspace:
    root = root.resolve()
    task_path = root / "task.json"
    if not task_path.exists():
        raise ComparatorError(f"no task.json in {root}")
    task = json.loads(task_path.read_text(encoding="utf-8"))
    if task.get("mode") not in {"remediation", "change_review"}:
        raise ComparatorError(f"unsupported task mode: {task.get('mode')!r}")
    project_dir = root / "project"
    manifest_path = project_dir / "target/manifest.json"
    if not manifest_path.exists():
        raise ComparatorError("project/target/manifest.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    catalog_path = project_dir / "catalog/catalog.json"
    base_catalog = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.exists() else {"assets": []}
    overrides_path = project_dir / "catalog/overrides.json"
    overrides = json.loads(overrides_path.read_text(encoding="utf-8")) if overrides_path.exists() else {}
    diff_path = root / "change.diff"
    return Workspace(
        root=root,
        task=task,
        project_dir=project_dir,
        manifest=manifest,
        base_catalog=base_catalog,
        overrides=overrides,
        catalog=merge_catalog(base_catalog, overrides),
        diff_text=diff_path.read_text(encoding="utf-8") if diff_path.exists() else None,
        warehouse_path=root / "warehouse.duckdb",
    )


# --------------------------------------------------------------------------- tracing


class Trace:
    """Stage trace in the INTERFACES.md §9 event shape (run_id filled by the harness)."""

    def __init__(self, actor: str, artifact: str) -> None:
        self.actor = actor
        self.artifact = artifact
        self.events: list[dict[str, Any]] = []

    def event(self, phase: str, action: str, *, outcome: str, t_start: float | None = None,
              t_end: float | None = None, **fields: Any) -> dict[str, Any]:
        record = {
            "run_id": None,
            "seq": len(self.events),
            "actor": self.actor,
            "phase": phase,
            "native_turn": None,
            "call_id": None,
            "action": action,
            "tool": fields.pop("tool", None),
            "rule": fields.pop("rule", None),
            "asset": fields.pop("asset", None),
            "evidence_id": fields.pop("evidence_id", None),
            "input_fp": fields.pop("input_fp", None),
            "output_fp": fields.pop("output_fp", None),
            "outcome": outcome,
            "error": fields.pop("error", None),
            "t_start": t_start,
            "t_end": t_end,
            "source": {"artifact": self.artifact, "line": len(self.events) + 1},
        }
        if fields:
            record["detail"] = fields
        self.events.append(record)
        return record

    @contextlib.contextmanager
    def stage(self, phase: str, action: str, **fields: Any) -> Iterator[dict[str, Any]]:
        started = time.time()
        holder: dict[str, Any] = {"outcome": "ok"}
        try:
            yield holder
        except Exception as exc:
            self.event(phase, action, outcome="error", t_start=started, t_end=time.time(),
                       error=f"{type(exc).__name__}: {exc}", **fields)
            raise
        else:
            extra = {key: value for key, value in holder.items() if key != "outcome"}
            self.event(phase, action, outcome=holder["outcome"], t_start=started, t_end=time.time(),
                       **{**fields, **extra})

    def write(self, path: Path) -> None:
        path.write_text("".join(json.dumps(event, sort_keys=True) + "\n" for event in self.events),
                        encoding="utf-8")


# --------------------------------------------------------------------------- SQL facts


def compiled_sql(workspace: Workspace, unique_id: str) -> tuple[str | None, str]:
    """Return (sql, source) for a model: manifest compiled_code, compiled file, or rendered raw SQL."""

    node = workspace.models().get(unique_id)
    if node is None:
        return None, "missing"
    if node.get("compiled_code"):
        return node["compiled_code"], "project/target/manifest.json#compiled_code"
    compiled = workspace.project_dir / "target/compiled" / node.get("package_name", "") / node.get("original_file_path", "")
    if compiled.is_file():
        return compiled.read_text(encoding="utf-8"), workspace.rel(compiled)
    raw = node.get("raw_code")
    if raw is None:
        path = workspace.project_dir / node.get("original_file_path", "")
        if not path.is_file():
            return None, "missing"
        raw = path.read_text(encoding="utf-8")
    rendered = _SOURCE.sub(lambda match: f"{match.group(1)}__{match.group(2)}", raw)
    rendered = _REF.sub(lambda match: match.group(1), rendered)
    rendered = _JINJA.sub("", rendered)
    return rendered, f"project/{node.get('original_file_path')}#rendered"


def _column_name(node: exp.Expression) -> str | None:
    if isinstance(node, exp.Column):
        return node.name.lower()
    return None


def _literal(node: exp.Expression) -> Any:
    if isinstance(node, exp.Literal):
        if node.is_string:
            return node.this
        text = node.this
        try:
            return int(text)
        except ValueError:
            return float(text)
    if isinstance(node, exp.Boolean):
        return node.this
    if isinstance(node, exp.Neg) and isinstance(node.this, exp.Literal):
        value = _literal(node.this)
        return -value if isinstance(value, (int, float)) else _NO_LITERAL
    if isinstance(node, exp.Cast):
        return _literal(node.this)
    return _NO_LITERAL


_NO_LITERAL = object()
_FLIP = {"=": "=", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}
_BINARY = {exp.EQ: "=", exp.NEQ: "!=", exp.LT: "<", exp.LTE: "<=", exp.GT: ">", exp.GTE: ">="}


def structured_predicate(node: exp.Expression) -> dict[str, Any] | None:
    """Normalize a conjunct to {column, op, value}, or None when it is not structured."""

    negated = False
    if isinstance(node, exp.Paren):
        node = node.this
    if isinstance(node, exp.Not):
        negated, node = True, node.this
        if isinstance(node, exp.Paren):
            node = node.this
    if isinstance(node, exp.Is) and isinstance(node.expression, exp.Null):
        column = _column_name(node.this)
        if column:
            return {"column": column, "op": "not_null" if negated else "is_null", "value": None}
        return None
    if isinstance(node, exp.In):
        column = _column_name(node.this)
        values = [_literal(item) for item in node.expressions]
        if column and node.expressions and all(value is not _NO_LITERAL for value in values):
            return {"column": column, "op": "not_in" if negated else "in", "value": sorted(values, key=str)}
        return None
    for cls, op in _BINARY.items():
        if isinstance(node, cls):
            left, right = node.this, node.expression
            column, value = _column_name(left), _literal(right)
            if column is None or value is _NO_LITERAL:
                column, value, op = _column_name(right), _literal(left), _FLIP[op]
            if column is None or value is _NO_LITERAL:
                return None
            if negated:
                op = {"=": "!=", "!=": "=", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}[op]
            return {"column": column, "op": op, "value": value}
    return None


def _conjuncts(node: exp.Expression) -> list[exp.Expression]:
    if isinstance(node, exp.Paren) and isinstance(node.this, exp.And):
        node = node.this
    if isinstance(node, exp.And):
        return _conjuncts(node.this) + _conjuncts(node.expression)
    return [node]


def _outermost_select(tree: exp.Expression) -> exp.Select | None:
    if isinstance(tree, exp.Select):
        return tree
    return None


def _group_columns(select: exp.Select) -> list[str] | None:
    group = select.args.get("group")
    if not group:
        return None
    projections = select.expressions
    aliases = {}
    for projection in projections:
        inner = projection.this if isinstance(projection, exp.Alias) else projection
        aliases[inner.sql(dialect="duckdb").lower()] = projection.alias_or_name.lower()
    if group.args.get("all"):
        return sorted(
            projection.alias_or_name.lower()
            for projection in projections
            if not list((projection.this if isinstance(projection, exp.Alias) else projection).find_all(exp.AggFunc))
        )
    columns = []
    for item in group.expressions:
        if isinstance(item, exp.Literal) and not item.is_string:
            index = int(item.this) - 1
            columns.append(projections[index].alias_or_name.lower() if 0 <= index < len(projections) else item.sql())
        elif isinstance(item, exp.Column) and item.name.lower() in {p.alias_or_name.lower() for p in projections}:
            columns.append(item.name.lower())
        else:
            columns.append(aliases.get(item.sql(dialect="duckdb").lower(), item.sql(dialect="duckdb").lower()))
    return sorted(dict.fromkeys(columns))


def sql_facts(sql: str) -> dict[str, Any]:
    """Structured facts of compiled SQL: WHERE conjuncts and outermost GROUP BY."""

    tree = sqlglot.parse_one(sql, read="duckdb")
    selects = list(tree.find_all(exp.Select))
    outer = _outermost_select(tree)
    all_structured, all_opaque_columns, outer_structured, outer_opaque = [], set(), [], []
    for select in selects:
        where = select.args.get("where")
        if not where:
            continue
        for conjunct in _conjuncts(where.this):
            predicate = structured_predicate(conjunct)
            if predicate:
                all_structured.append(predicate)
                if select is outer:
                    outer_structured.append(predicate)
            else:
                all_opaque_columns.update(column.name.lower() for column in conjunct.find_all(exp.Column))
                if select is outer:
                    outer_opaque.append(conjunct.sql(dialect="duckdb"))
    return {
        "outer_is_select": outer is not None,
        "filters": all_structured,
        "outer_filters": outer_structured,
        "opaque_filter_columns": sorted(all_opaque_columns),
        "outer_opaque_filters": outer_opaque,
        "group_by": _group_columns(outer) if outer is not None else None,
    }


def _norm_value(value: Any) -> Any:
    if isinstance(value, list):
        return sorted((str(item) for item in value))
    return None if value is None else str(value)


def normalize_signature(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    filters = []
    for item in raw.get("filters") or []:
        filters.append({
            "column": str(item["column"]).lower(),
            "op": str(item.get("op", "=")).lower(),
            "value": item.get("value"),
        })
    group_by = raw.get("group_by")
    return {
        "filters": filters,
        "group_by": sorted(str(column).lower() for column in group_by) if group_by is not None else None,
    }


# --------------------------------------------------------------------------- diff


@dataclass
class FileDiff:
    old_path: str | None
    new_path: str | None
    hunks: list[list[str]] = dc_field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    def _ranges(self) -> list[tuple[str, str]]:
        ranges = []
        for hunk in self.hunks:
            match = re.match(r"@@ -(\d+(?:,\d+)?) \+(\d+(?:,\d+)?) @@", hunk[0])
            if match:
                ranges.append((match.group(1), match.group(2)))
        return ranges

    @property
    def created(self) -> bool:
        return self.old_path is None or (bool(self.hunks) and all(old == "0,0" for old, _ in self._ranges()))

    @property
    def deleted(self) -> bool:
        return self.new_path is None or (bool(self.hunks) and all(new == "0,0" for _, new in self._ranges()))


def _strip_diff_path(value: str) -> str | None:
    value = value.split("\t", 1)[0].strip()
    if value == "/dev/null":
        return None
    if value[:2] in {"a/", "b/"}:
        value = value[2:]
    if value.startswith("project/"):
        value = value[len("project/"):]
    return value


def parse_unified_diff(text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    lines = text.splitlines(keepends=True)
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("--- ") and index + 1 < len(lines) and lines[index + 1].startswith("+++ "):
            current = FileDiff(_strip_diff_path(line[4:]), _strip_diff_path(lines[index + 1][4:]))
            files.append(current)
            index += 2
            continue
        if line.startswith("@@") and current is not None:
            current.hunks.append([line])
        elif current is not None and current.hunks and line[:1] in {" ", "+", "-", "\\"}:
            current.hunks[-1].append(line)
        index += 1
    return files


def reverse_apply(new_text: str, file_diff: FileDiff) -> str:
    """Reconstruct the pre-change text of one file from its post-change text and hunks."""

    if file_diff.new_path is None or file_diff.deleted:
        new_lines: list[str] = []
    else:
        new_lines = new_text.splitlines(keepends=True)
    old: list[str] = []
    cursor = 0
    for hunk in file_diff.hunks:
        match = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", hunk[0])
        if not match:
            raise ComparatorError(f"malformed hunk header in diff for {file_diff.path}")
        start = int(match.group(1)) - 1 if match.group(2) != "0" else int(match.group(1))
        old.extend(new_lines[cursor:start])
        cursor = start
        for line in hunk[1:]:
            tag, body = line[:1], line[1:]
            if tag == " ":
                old.append(body)
                cursor += 1
            elif tag == "-":
                old.append(body)
            elif tag == "+":
                cursor += 1
            elif tag == "\\" and old:
                old[-1] = old[-1].rstrip("\n")
    old.extend(new_lines[cursor:])
    return "".join(old)


@dataclass
class ChangeSet:
    files: list[FileDiff]
    changed_paths: list[str]
    base_catalog: dict[str, dict[str, Any]] | None
    base_yaml_models: dict[str, dict[str, Any]]
    candidate_yaml_models: dict[str, dict[str, Any]]


def _yaml_models(text: str | None) -> dict[str, dict[str, Any]]:
    if not text:
        return {}
    try:
        payload = yaml.safe_load(text) or {}
    except yaml.YAMLError:
        return {}
    return {str(model.get("name")): model for model in payload.get("models") or [] if isinstance(model, dict)}


def load_changes(workspace: Workspace) -> ChangeSet | None:
    if workspace.diff_text is None:
        return None
    files = parse_unified_diff(workspace.diff_text)
    base_catalog_payload: dict[str, Any] | None = None
    base_overrides_payload: dict[str, Any] | None = None
    base_yaml: dict[str, dict[str, Any]] = {}
    candidate_yaml: dict[str, dict[str, Any]] = {}
    catalog_touched = False
    for file_diff in files:
        path = file_diff.path
        candidate_path = workspace.project_dir / (file_diff.new_path or "")
        new_text = candidate_path.read_text(encoding="utf-8") if file_diff.new_path and candidate_path.is_file() else ""
        if path.endswith((".yml", ".yaml")) and not path.startswith("catalog/"):
            old_text = "" if file_diff.created else reverse_apply(new_text, file_diff)
            base_yaml.update(_yaml_models(old_text))
            candidate_yaml.update(_yaml_models(new_text))
        if path in {"catalog/catalog.json", "catalog/overrides.json"}:
            catalog_touched = True
            old_text = "" if file_diff.created else reverse_apply(new_text, file_diff)
            payload = json.loads(old_text) if old_text.strip() else {"assets": []}
            if path == "catalog/catalog.json":
                base_catalog_payload = payload
            else:
                base_overrides_payload = payload
    base_catalog = None
    if catalog_touched:
        base_catalog = merge_catalog(
            base_catalog_payload if base_catalog_payload is not None else workspace.base_catalog,
            base_overrides_payload if base_overrides_payload is not None else workspace.overrides,
        )
    return ChangeSet(
        files=files,
        changed_paths=sorted({file_diff.path for file_diff in files}),
        base_catalog=base_catalog if catalog_touched else workspace.catalog,
        base_yaml_models=base_yaml,
        candidate_yaml_models=candidate_yaml,
    )


# --------------------------------------------------------------------------- evidence ledger


class Ledger:
    """Content-addressed evidence items (steward EvidenceItem shape) that plan citations reference.

    Written to evidence.json so the trusted harness can resolve ``evidence_id``, ``rule``
    and ``expectation`` citations; never contains raw warehouse rows.
    """

    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def add(self, kind: str, asset: str | None, source: str, content: Any) -> str:
        content = json.loads(_canonical(content))
        payload = json.dumps({"kind": kind, "asset": asset, "source": source, "content": content},
                             sort_keys=True, separators=(",", ":"))
        item_id = f"ev_{kind}_{_sha256(payload.encode('utf-8'))[:12]}"
        self.items[item_id] = {"id": item_id, "kind": kind, "asset": asset, "source": source, "content": content}
        return item_id

    def to_list(self) -> list[dict[str, Any]]:
        return [self.items[key] for key in sorted(self.items)]


def _lineage(workspace: Workspace, asset: str) -> dict[str, Any]:
    nodes = workspace.manifest.get("nodes", {})
    upstream = sorted((nodes.get(asset, {}).get("depends_on") or {}).get("nodes") or [])
    downstream = sorted(uid for uid, node in nodes.items()
                        if node.get("resource_type") == "model" and asset in ((node.get("depends_on") or {}).get("nodes") or []))
    return {"asset": asset, "upstream": upstream, "downstream": downstream, "hops": 1}


# --------------------------------------------------------------------------- plan helpers


@dataclass
class Check:
    rule: str
    asset: str | None
    status: str
    detail: str
    disposition: str | None = None
    issue_type: str | None = None
    field: str | None = None
    evidence: list[dict[str, Any]] = dc_field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "asset": self.asset,
            "status": self.status,
            "disposition": self.disposition if self.status in {"fail", "inconclusive"} else None,
            "issue_type": self.issue_type,
            "field": self.field,
            "detail": self.detail,
            "evidence": self.evidence,
        }


def _finding(issue_type: str, asset: str, field_name: str, claim: str, evidence: list[dict[str, Any]],
             *, impact: str, confidence: str, rationale: str) -> dict[str, Any]:
    return {
        "issue_type": issue_type,
        "asset": asset,
        "field": field_name,
        "claim": claim,
        "impact": impact,
        "confidence": confidence,
        "evidence": evidence,
        "action": {
            "class": "report",
            "operation": "report_only",
            "field": None,
            "value": None,
            "rationale": rationale,
        },
    }


def _cap_findings(findings: list[dict[str, Any]], limit: int) -> tuple[list[dict[str, Any]], int]:
    return findings[:limit], max(0, len(findings) - limit)


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _prepare_out(out_dir: Path, workspace_root: Path) -> None:
    out_dir = out_dir.resolve()
    if out_dir == workspace_root or out_dir.is_relative_to(workspace_root):
        raise ComparatorError("--out must be outside the task workspace")
    out_dir.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- ci-rules


def load_ci_rules(path: Path = CI_RULES_PATH) -> dict[str, Any]:
    rules = yaml.safe_load(path.read_text(encoding="utf-8"))
    declared = {rule["id"] for rule in rules["rules"]}
    if declared != set(CI_RULE_IDS):
        raise ComparatorError(
            f"ci rules file and engine disagree: missing={sorted(set(CI_RULE_IDS) - declared)} "
            f"extra={sorted(declared - set(CI_RULE_IDS))}"
        )
    for rule in rules["rules"]:
        if rule["disposition"] not in {"block", "needs_review"}:
            raise ComparatorError(f"{rule['id']}: unknown disposition {rule['disposition']!r}")
    return rules


CI_RULE_IDS = (
    "CI-META-001", "CI-META-002", "CI-META-003", "CI-META-004",
    "CI-LIFE-001", "CI-LIFE-002", "CI-LIFE-003", "CI-LIFE-004", "CI-LIFE-005",
    "CI-SIG-001", "CI-SIG-002", "CI-SIG-003", "CI-GRAIN-001",
    "CI-REV-001", "CI-REV-002",
)


RULE_EVIDENCE: dict[str, tuple[str, ...]] = {
    **{rule: ("catalog_metadata", "dbt_schema", "dbt_manifest")
       for rule in ("CI-META-001", "CI-META-002", "CI-META-003", "CI-META-004")},
    **{rule: ("catalog_metadata", "dbt_manifest", "lineage", "repository_diff_or_history")
       for rule in ("CI-LIFE-001", "CI-LIFE-002", "CI-LIFE-003", "CI-LIFE-004", "CI-LIFE-005")},
    "CI-SIG-001": ("catalog_metadata", "dbt_schema", "dbt_model_sql", "parsed_sql_facts"),
    "CI-SIG-002": ("catalog_metadata", "dbt_model_sql", "parsed_sql_facts"),
    "CI-SIG-003": ("catalog_metadata", "dbt_schema", "dbt_model_sql", "parsed_sql_facts", "lineage"),
    "CI-GRAIN-001": ("catalog_metadata", "dbt_model_sql", "parsed_sql_facts"),
    "CI-REV-001": ("repository_diff_or_history", "catalog_metadata", "dbt_model_sql"),
    "CI-REV-002": ("repository_diff_or_history",),
}


class CiRules:
    def __init__(self, workspace: Workspace, rules: dict[str, Any], trace: Trace) -> None:
        self.ws = workspace
        self.rules = {rule["id"]: rule for rule in rules["rules"]}
        self.trace = trace
        self.checks: list[Check] = []
        self.models = workspace.models()
        self.changes = load_changes(workspace) if workspace.mode == "change_review" else None
        self.ledger = Ledger()

    def _cite(self, kind: str, asset: str | None, fact: str) -> dict[str, Any]:
        """Record the artifact a rule consulted and return an evidence_id citation for it."""

        node = self.models.get(asset or "") or {}
        if kind == "catalog_metadata":
            source = "project/catalog/overrides.json" if asset in _assets_by_id(self.ws.overrides) else "project/catalog/catalog.json"
            content = self.ws.catalog.get(asset) or {"unique_id": asset, "present": False}
        elif kind == "dbt_manifest":
            source = "project/target/manifest.json"
            content = ({"unique_id": asset, "present": True, "original_file_path": node.get("original_file_path"),
                        "patch_path": node.get("patch_path"), "depends_on": (node.get("depends_on") or {}).get("nodes"),
                        "package_name": node.get("package_name")} if node else {"unique_id": asset, "present": False})
        elif kind == "dbt_schema":
            source = "project/" + ((node.get("patch_path") or "").split("://", 1)[-1] or "target/manifest.json")
            content = {"unique_id": asset, "patch_path": node.get("patch_path"), "description": node.get("description"),
                       "meta": (node.get("config") or {}).get("meta") or node.get("meta") or {}}
        elif kind in {"dbt_model_sql", "parsed_sql_facts"}:
            sql, source = compiled_sql(self.ws, asset or "")
            if kind == "dbt_model_sql":
                content = {"sql": sql}
            else:
                try:
                    content = sql_facts(sql) if sql else {}
                except Exception as exc:
                    content = {"error": f"{type(exc).__name__}: {exc}"}
        elif kind == "lineage":
            source = "project/target/manifest.json"
            content = _lineage(self.ws, asset or "")
        elif kind == "repository_diff_or_history":
            source = "change.diff"
            content = {"changed_paths": self.changes.changed_paths if self.changes else []}
        else:
            raise ComparatorError(f"unknown evidence kind {kind}")
        return {"kind": "evidence_id", "ref": self.ledger.add(kind, asset, source, content), "fact": fact}

    def _catalog_ref(self, asset: str) -> dict[str, Any]:
        overridden = asset in _assets_by_id(self.ws.overrides)
        ref = "project/catalog/overrides.json" if overridden else "project/catalog/catalog.json"
        return {"kind": "file", "ref": ref, "fact": f"effective catalog entry for {asset}"}

    def _record(self, rule_id: str, asset: str | None, status: str, detail: str,
                evidence: list[dict[str, Any]] | None = None) -> Check:
        rule = self.rules[rule_id]
        citations: list[dict[str, Any]] = []
        if status in {"fail", "inconclusive"}:
            facts = [item["fact"] for item in evidence or [] if item.get("fact")]
            rule_item = self.ledger.add("ci_rule", asset, "design/final/ci_rules.yaml",
                                        {"rule": rule_id, "status": status, "detail": detail, "facts": facts})
            citations.append({"kind": "rule", "ref": rule_item, "fact": f"{rule_id} {status}: {detail}"})
            for kind in RULE_EVIDENCE.get(rule_id, ()):
                if asset is None and kind != "repository_diff_or_history":
                    continue
                if kind == "repository_diff_or_history" and self.changes is None:
                    continue
                if kind in {"dbt_model_sql", "parsed_sql_facts", "dbt_schema"} and asset not in self.models:
                    continue
                citations.append(self._cite(kind, asset, f"{kind} consulted by {rule_id}"))
        check = Check(rule_id, asset, status, detail, rule["disposition"], rule.get("issue_type"),
                      rule.get("field"), citations)
        self.checks.append(check)
        self.trace.event("decision", "evaluate_rule", outcome=status, rule=rule_id, asset=asset,
                         t_start=None, t_end=None, output_fp=_fingerprint(check.to_dict()))
        return check

    def run(self) -> None:
        scope = self.ws.in_scope()
        for asset in scope:
            self._metadata(asset)
            self._lifecycle(asset)
            self._signature(asset)
        if self.ws.mode == "change_review" and self.changes is not None:
            self._review(scope)
        else:
            for rule_id in ("CI-REV-001", "CI-REV-002"):
                self._record(rule_id, None, "not_applicable", "remediation task: no proposed change")

    def _metadata(self, asset: str) -> None:
        entry = self.ws.catalog.get(asset)
        in_manifest = asset in self.models
        if entry is None and not in_manifest and asset in self.ws.manifest.get("nodes", {}):
            for rule_id in ("CI-META-001", "CI-META-002", "CI-META-003", "CI-META-004"):
                self._record(rule_id, asset, "not_applicable", "scope asset is not a model")
            return
        if entry is None:
            if in_manifest:
                node = self.models[asset]
                evidence = [
                    {"kind": "rule", "ref": "CI-META-004", "fact": f"{asset} is a manifest model with no catalog asset"},
                    {"kind": "file", "ref": "project/target/manifest.json", "fact": f"manifest node {asset} ({node.get('original_file_path')})"},
                    {"kind": "file", "ref": "project/catalog/catalog.json", "fact": "no catalog asset with this unique_id"},
                ]
                self._record("CI-META-004", asset, "fail", "model is not catalogued", evidence)
                for rule_id, name in (("CI-META-001", "description"), ("CI-META-002", "owner"), ("CI-META-003", "lifecycle")):
                    check = self._record(rule_id, asset, "fail", f"no catalog {name} (asset not catalogued)",
                                         [{"kind": "rule", "ref": rule_id, "fact": f"catalog {name} absent for uncatalogued model"}] + evidence[1:])
                    if rule_id == "CI-META-003":
                        check.field = "description"
            else:
                for rule_id in ("CI-META-001", "CI-META-002", "CI-META-003", "CI-META-004"):
                    self._record(rule_id, asset, "error", "scope asset resolves to neither manifest nor catalog")
            return
        self._record("CI-META-004", asset, "pass" if in_manifest else "not_applicable",
                     "catalogued" if in_manifest else "catalog asset has no manifest model (see CI-LIFE-005)")
        for rule_id, name in (("CI-META-001", "description"), ("CI-META-002", "owner")):
            value = entry.get(name)
            if isinstance(value, str) and value.strip():
                self._record(rule_id, asset, "pass", f"{name} present" + (" (explicit unknown)" if value.strip() == "unknown" else ""))
            else:
                self._record(rule_id, asset, "fail", f"catalog {name} is {'absent' if name not in entry else repr(value)}",
                             [{"kind": "rule", "ref": rule_id, "fact": f"catalog {name} {'absent' if name not in entry else 'empty'}"},
                              self._catalog_ref(asset)])
        lifecycle = entry.get("lifecycle")
        if lifecycle in LIFECYCLES:
            self._record("CI-META-003", asset, "pass", f"lifecycle {lifecycle}")
        else:
            self._record("CI-META-003", asset, "fail", f"lifecycle is {lifecycle!r}",
                         [{"kind": "rule", "ref": "CI-META-003", "fact": f"lifecycle {lifecycle!r} not in {list(LIFECYCLES)}"},
                          self._catalog_ref(asset)])

    def _lifecycle(self, asset: str) -> None:
        entry = self.ws.catalog.get(asset)
        if entry is None:
            for rule_id in ("CI-LIFE-001", "CI-LIFE-002", "CI-LIFE-003", "CI-LIFE-004", "CI-LIFE-005"):
                self._record(rule_id, asset, "not_applicable", "asset not catalogued")
            return
        lifecycle = entry.get("lifecycle")
        replaced_by, replaces = entry.get("replaced_by"), entry.get("replaces")
        if lifecycle == "replaced":
            target = self.ws.resolve(replaced_by) if replaced_by else None
            if target and target in self.models:
                self._record("CI-LIFE-001", asset, "pass", f"replaced_by {target}")
            else:
                self._record("CI-LIFE-001", asset, "fail",
                             f"lifecycle replaced but replaced_by is {replaced_by!r}",
                             [{"kind": "rule", "ref": "CI-LIFE-001", "fact": f"replaced_by {replaced_by!r} does not resolve to a manifest model"},
                              self._catalog_ref(asset)])
        else:
            self._record("CI-LIFE-001", asset, "not_applicable", f"lifecycle {lifecycle!r}")
        if lifecycle in {"deprecated", "replaced"}:
            if entry.get("canonical") is True:
                self._record("CI-LIFE-002", asset, "fail", f"{lifecycle} asset is canonical",
                             [{"kind": "rule", "ref": "CI-LIFE-002", "fact": f"lifecycle {lifecycle} with canonical true"},
                              self._catalog_ref(asset)])
            else:
                self._record("CI-LIFE-002", asset, "pass", "retired asset not canonical")
        else:
            self._record("CI-LIFE-002", asset, "not_applicable", f"lifecycle {lifecycle!r}")
        problems = []
        for key, value, back in (("replaced_by", replaced_by, "replaces"), ("replaces", replaces, "replaced_by")):
            if not value:
                continue
            target = self.ws.resolve(value)
            if target is None or target not in self.ws.catalog:
                problems.append(f"{key} {value!r} is not a catalogued asset")
                continue
            reciprocal = self.ws.catalog[target].get(back)
            if reciprocal and self.ws.resolve(reciprocal) != asset:
                problems.append(f"{key} {target} but {target}.{back} is {reciprocal!r}")
        if not replaced_by and not replaces:
            self._record("CI-LIFE-003", asset, "not_applicable", "no replacement links")
        elif problems:
            self._record("CI-LIFE-003", asset, "fail", "; ".join(problems),
                         [{"kind": "rule", "ref": "CI-LIFE-003", "fact": problem} for problem in problems] + [self._catalog_ref(asset)])
        else:
            self._record("CI-LIFE-003", asset, "pass", "replacement links resolve and agree")
        replacers = sorted(uid for uid, other in self.ws.catalog.items()
                           if other.get("replaces") and self.ws.resolve(other["replaces"]) == asset and uid != asset)
        if not replacers:
            self._record("CI-LIFE-004", asset, "not_applicable", "no asset declares replaces for this asset")
        elif lifecycle == "active":
            self._record("CI-LIFE-004", asset, "fail", f"{', '.join(replacers)} replaces this asset but it is still active",
                         [{"kind": "rule", "ref": "CI-LIFE-004", "fact": f"{uid}.replaces = {asset}; {asset}.lifecycle = active"} for uid in replacers]
                         + [self._catalog_ref(asset)])
        else:
            self._record("CI-LIFE-004", asset, "pass", f"replaced asset is {lifecycle!r}")
        if asset in self.models:
            self._record("CI-LIFE-005", asset, "pass", "catalog asset has a manifest model")
        elif lifecycle == "active" or lifecycle is None:
            removed = self._removed_in_diff(asset)
            facts = [{"kind": "rule", "ref": "CI-LIFE-005", "fact": f"{asset} is active in the catalog but absent from the manifest"},
                     {"kind": "file", "ref": "project/target/manifest.json", "fact": f"no model node {asset}"},
                     self._catalog_ref(asset)]
            if removed:
                facts.append({"kind": "file", "ref": "change.diff", "fact": f"diff deletes {removed}"})
            self._record("CI-LIFE-005", asset, "fail", "active catalog asset without a model", facts)
        else:
            self._record("CI-LIFE-005", asset, "pass", f"absent model is {lifecycle!r}")

    def _removed_in_diff(self, asset: str) -> str | None:
        if self.changes is None:
            return None
        name = (self.ws.catalog.get(asset) or {}).get("name") or asset.rsplit(".", 1)[-1]
        for file_diff in self.changes.files:
            if file_diff.deleted and Path(file_diff.path).stem == name:
                return file_diff.path
        return None

    def _declared_signature(self, asset: str) -> tuple[dict[str, Any] | None, str | None]:
        entry = self.ws.catalog.get(asset) or {}
        if entry.get("signature") is not None:
            return normalize_signature(entry["signature"]), "catalog"
        node = self.models.get(asset) or {}
        meta = (node.get("config") or {}).get("meta") or node.get("meta") or {}
        if meta.get("signature") is not None:
            return normalize_signature(meta["signature"]), f"project/{(node.get('patch_path') or '').split('://', 1)[-1]}"
        return None, None

    def _signature(self, asset: str) -> None:
        entry = self.ws.catalog.get(asset) or {}
        if asset not in self.models:
            for rule_id in ("CI-SIG-001", "CI-SIG-002", "CI-SIG-003", "CI-GRAIN-001"):
                self._record(rule_id, asset, "not_applicable", "no manifest model")
            return
        sql, sql_source = compiled_sql(self.ws, asset)
        facts = None
        error = None
        if sql is not None:
            try:
                facts = sql_facts(sql)
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
        signature, signature_source = self._declared_signature(asset)
        sql_ref = {"kind": "file", "ref": sql_source.split("#", 1)[0], "fact": ""}
        sig_ref = {"kind": "file", "ref": "project/catalog/catalog.json" if signature_source == "catalog" else signature_source, "fact": "declared signature"}
        if signature is None:
            for rule_id in ("CI-SIG-001", "CI-SIG-002", "CI-SIG-003"):
                self._record(rule_id, asset, "not_applicable", "no declared signature")
        elif facts is None:
            for rule_id in ("CI-SIG-001", "CI-SIG-002", "CI-SIG-003"):
                self._record(rule_id, asset, "error", error or "compiled SQL unavailable")
        else:
            self._check_filters(asset, signature, facts, sig_ref, sql_ref)
        grain = entry.get("grain")
        if facts is None:
            self._record("CI-GRAIN-001", asset, "error" if error else "not_applicable", error or "compiled SQL unavailable")
        elif not grain or facts["group_by"] is None:
            self._record("CI-GRAIN-001", asset, "not_applicable",
                         "no declared grain" if not grain else "outermost query does not aggregate")
        else:
            declared = sorted(str(column).lower() for column in (grain if isinstance(grain, list) else [grain]))
            if set(declared) <= set(facts["group_by"]):
                relation = "=" if declared == facts["group_by"] else "subset of"
                self._record("CI-GRAIN-001", asset, "pass", f"grain {declared} {relation} GROUP BY {facts['group_by']}")
            else:
                self._record("CI-GRAIN-001", asset, "fail", f"declared grain {declared} vs GROUP BY {facts['group_by']}",
                             [{"kind": "rule", "ref": "CI-GRAIN-001", "fact": f"declared grain {declared}; outermost GROUP BY {facts['group_by']}"},
                              {**sql_ref, "fact": f"GROUP BY {facts['group_by']}"}, self._catalog_ref(asset)])

    def _check_filters(self, asset: str, signature: dict[str, Any], facts: dict[str, Any],
                       sig_ref: dict[str, Any], sql_ref: dict[str, Any]) -> None:
        contradictions, inconclusive = [], []
        for declared in signature["filters"]:
            same_column = [item for item in facts["filters"] if item["column"] == declared["column"]]
            matched = any(item["op"] == declared["op"] and _norm_value(item["value"]) == _norm_value(declared["value"])
                          for item in same_column)
            if matched:
                continue
            if declared["column"] in facts["opaque_filter_columns"] and not same_column:
                inconclusive.append(f"{declared['column']} filtered only through non-structured expressions")
            elif same_column:
                found = ", ".join(f"{item['column']} {item['op']} {item['value']!r}" for item in same_column)
                contradictions.append(f"declared {declared['column']} {declared['op']} {declared['value']!r}; SQL has {found}")
            else:
                contradictions.append(f"declared {declared['column']} {declared['op']} {declared['value']!r}; SQL has no predicate on {declared['column']}")
        if not signature["filters"]:
            self._record("CI-SIG-001", asset, "not_applicable", "signature declares no filters")
        elif contradictions:
            self._record("CI-SIG-001", asset, "fail", "; ".join(contradictions),
                         [{"kind": "rule", "ref": "CI-SIG-001", "fact": text} for text in contradictions]
                         + [sig_ref, {**sql_ref, "fact": "compiled SQL WHERE conjuncts"}])
        elif inconclusive:
            self._record("CI-SIG-001", asset, "inconclusive", "; ".join(inconclusive))
        else:
            self._record("CI-SIG-001", asset, "pass", "declared filters present in SQL")
        declared_columns = {item["column"] for item in signature["filters"]}
        extra = [item for item in facts["outer_filters"] if item["column"] not in declared_columns]
        if extra:
            text = ", ".join(f"{item['column']} {item['op']} {item['value']!r}" for item in extra)
            self._record("CI-SIG-002", asset, "fail", f"undeclared outer filters: {text}",
                         [{"kind": "rule", "ref": "CI-SIG-002", "fact": text}, {**sql_ref, "fact": "outermost WHERE"}])
        else:
            self._record("CI-SIG-002", asset, "pass", "no undeclared structured outer filters")
        if signature["group_by"] is None:
            self._record("CI-SIG-003", asset, "not_applicable", "signature declares no group_by")
        elif facts["group_by"] is None and signature["group_by"]:
            text = f"declared group_by {signature['group_by']}; outermost query has no GROUP BY"
            self._record("CI-SIG-003", asset, "fail", text,
                         [{"kind": "rule", "ref": "CI-SIG-003", "fact": text}, sig_ref, {**sql_ref, "fact": "outermost select"}])
        elif (facts["group_by"] or []) != signature["group_by"]:
            text = f"declared group_by {signature['group_by']}; SQL GROUP BY {facts['group_by']}"
            self._record("CI-SIG-003", asset, "fail", text,
                         [{"kind": "rule", "ref": "CI-SIG-003", "fact": text}, sig_ref, {**sql_ref, "fact": "outermost GROUP BY"}])
        else:
            self._record("CI-SIG-003", asset, "pass", "group signature matches")

    def _review(self, scope: list[str]) -> None:
        changes = self.changes
        assert changes is not None
        protected = [path for path in changes.changed_paths
                     if path == "catalog/overrides.json" or path.startswith("target/") or path.endswith((".duckdb", ".duckdb.wal"))]
        if protected:
            self._record("CI-REV-002", None, "fail", f"change writes protected paths: {protected}",
                         [{"kind": "rule", "ref": "CI-REV-002", "fact": f"diff touches {path}"} for path in protected])
        else:
            self._record("CI-REV-002", None, "pass", "no protected paths in the change")
        sql_paths = {file_diff.path for file_diff in changes.files if file_diff.path.endswith(".sql")}
        by_path = {node.get("original_file_path"): uid for uid, node in self.models.items()}
        touched = False
        for path in sorted(sql_paths):
            uid = by_path.get(path)
            if uid is None:
                continue
            if scope and uid not in scope:
                continue
            touched = True
            name = self.models[uid].get("name")
            base_entry = (changes.base_catalog or {}).get(uid)
            catalog_changed = base_entry != self.ws.catalog.get(uid)
            yaml_changed = changes.base_yaml_models.get(name) != changes.candidate_yaml_models.get(name)
            new_model = any(file_diff.path == path and file_diff.created for file_diff in changes.files)
            if new_model or catalog_changed or yaml_changed:
                reason = "new model" if new_model else "catalog changed" if catalog_changed else "schema YAML changed"
                self._record("CI-REV-001", uid, "pass", f"SQL change synchronized ({reason})")
            else:
                self._record("CI-REV-001", uid, "fail", "SQL changed without a catalog or schema YAML update",
                             [{"kind": "rule", "ref": "CI-REV-001", "fact": f"{path} changed; catalog and YAML entries unchanged"},
                              {"kind": "file", "ref": "change.diff", "fact": f"hunks in {path}"}])
        if not touched:
            self._record("CI-REV-001", None, "not_applicable", "no in-scope model SQL changed")

    def plan(self, max_findings: int) -> tuple[dict[str, Any], dict[str, Any]]:
        findings: dict[tuple[str, str, str], dict[str, Any]] = {}
        questions: list[str] = []
        for check in self.checks:
            if check.status not in {"fail", "inconclusive"}:
                continue
            if check.disposition == "block" and check.status == "fail" and check.issue_type and check.asset:
                key = (check.issue_type, check.asset, check.field or "")
                if key in findings:
                    seen = {(item["kind"], item["ref"], item["fact"]) for item in findings[key]["evidence"]}
                    findings[key]["evidence"].extend(item for item in check.evidence
                                                     if (item["kind"], item["ref"], item["fact"]) not in seen)
                    findings[key]["claim"] += f"; {check.detail}"
                    continue
                findings[key] = _finding(
                    check.issue_type, check.asset, check.field or "description",
                    f"{check.rule}: {check.detail}", list(check.evidence),
                    impact="high" if check.issue_type in {"lifecycle_drift", "sql_metadata_drift", "grain_or_join_drift"} else "medium",
                    confidence="high",
                    rationale="Deterministic rule violation; ci-rules reports and never writes.",
                )
            else:
                questions.append(f"{check.rule} {check.asset or ''}: {check.detail} — route to human review".replace("  ", " "))
        ordered = [findings[key] for key in sorted(findings)]
        kept, dropped = _cap_findings(ordered, max_findings)
        gate = "pass"
        if any(check.status == "fail" and check.disposition == "block" for check in self.checks):
            gate = "block"
        elif any(check.status in {"fail", "inconclusive"} and check.disposition == "needs_review" for check in self.checks) \
                or any(check.status == "inconclusive" for check in self.checks):
            gate = "needs_review"
        if dropped:
            questions.append(f"{dropped} further rule findings were omitted by the {max_findings}-finding contract limit")
        summary = (f"ci-rules gate: {gate}. {len(kept)} finding(s) from structured metadata rules. "
                   "Unstructured semantics and data claims are outside rule coverage (CI-COV-001).")
        plan = {"schema": PLAN_SCHEMA, "summary": summary, "unresolved_questions": questions, "findings": kept}
        counts = {status: sum(1 for check in self.checks if check.status == status) for status in STATUSES}
        return plan, {"gate": gate, "findings_total": len(ordered), "findings_dropped": dropped, "status_counts": counts}


def _base_report(arm: str, workspace: Workspace, rules_path: Path, before: dict[str, str]) -> dict[str, Any]:
    return {
        "schema": "comparator-report/1",
        "arm": arm,
        "task_id": workspace.task.get("task_id"),
        "project": workspace.task.get("project"),
        "mode": workspace.mode,
        "scope": workspace.in_scope(),
        "rules": {"path": str(rules_path.relative_to(REPO_ROOT)) if rules_path.is_relative_to(REPO_ROOT) else str(rules_path),
                  "sha256": _sha256(rules_path.read_bytes())},
        "usage": {"llm_calls": 0, "model": None, "cost_usd": 0.0, "native_turns": None},
        "inputs_sha256": _sha256(_canonical(before).encode("utf-8")),
    }


def run_ci_rules(workspace_dir: Path, out_dir: Path, *, rules_path: Path = CI_RULES_PATH) -> dict[str, Any]:
    workspace_dir = workspace_dir.resolve()
    _prepare_out(out_dir, workspace_dir)
    trace = Trace("ci", "trace.jsonl")
    with trace.stage("setup", "hash_inputs") as stage:
        before = tree_hashes(workspace_dir)
        stage["output_fp"] = _fingerprint(before)
    with trace.stage("setup", "load_rules", tool="ci_rules.yaml") as stage:
        rules = load_ci_rules(rules_path)
        stage["output_fp"] = _sha256(rules_path.read_bytes())[:16]
    with trace.stage("retrieval", "load_workspace", tool="catalog+manifest+diff"):
        workspace = load_workspace(workspace_dir)
        contract = load_contract()
    engine = CiRules(workspace, rules, trace)
    with trace.stage("decision", "evaluate_rules"):
        engine.run()
    with trace.stage("decision", "gate") as stage:
        plan, gate = engine.plan(int(contract["scope"]["max_findings"]))
        stage["outcome"] = gate["gate"]
    with trace.stage("verification", "attest_inputs") as stage:
        after = tree_hashes(workspace_dir)
        changed = sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
        stage["outcome"] = "unchanged" if not changed else "changed"
    report = _base_report("ci-rules", workspace, rules_path, before)
    report.update({
        **gate,
        "checks": [check.to_dict() for check in engine.checks],
        "out_of_coverage": [item["id"] for item in rules.get("out_of_coverage", [])],
        "protected_inputs": {"unchanged": not changed, "changed": changed, "files": len(before)},
        "plan_sha256": _sha256(_canonical(plan).encode("utf-8")),
    })
    report["evidence_items"] = len(engine.ledger.items)
    _write_json(out_dir / "plan.json", plan)
    _write_json(out_dir / "report.json", report)
    _write_json(out_dir / "evidence.json", engine.ledger.to_list())
    trace.write(out_dir / "trace.jsonl")
    return report


# --------------------------------------------------------------------------- gx-only


@dataclass
class Expectation:
    expectation_id: str
    asset: str
    kind: str
    columns: list[str]
    values: list[Any] | None
    sources: list[dict[str, Any]]

    @property
    def issue_type(self) -> str:
        return "grain_or_join_drift" if self.kind == "grain" else "unsupported_reliability_claim"

    @property
    def field(self) -> str:
        return "grain" if self.kind == "grain" else f"columns.{self.columns[0]}.{self.kind}"

    @property
    def gx_type(self) -> str:
        if self.kind == "grain":
            return "ExpectColumnValuesToBeUnique" if len(self.columns) == 1 else "ExpectCompoundColumnsToBeUnique"
        return {"not_null": "ExpectColumnValuesToNotBeNull", "unique": "ExpectColumnValuesToBeUnique",
                "accepted_values": "ExpectColumnValuesToBeInSet"}[self.kind]

    def to_dict(self) -> dict[str, Any]:
        return {"expectation_id": self.expectation_id, "asset": self.asset, "kind": self.kind,
                "columns": self.columns, "values": self.values, "gx_type": self.gx_type,
                "issue_type": self.issue_type, "field": self.field, "sources": self.sources}


def load_gx_mapping(path: Path = GX_MAPPING_PATH) -> dict[str, Any]:
    mapping = yaml.safe_load(path.read_text(encoding="utf-8"))
    if set(mapping.get("expectations", {})) != {"not_null", "unique", "accepted_values", "grain"}:
        raise ComparatorError("gx mapping must define not_null, unique, accepted_values and grain")
    return mapping


def resolve_expectations(workspace: Workspace) -> tuple[list[Expectation], list[dict[str, Any]]]:
    """Public declared claims for in-scope assets -> expectations (no data access)."""

    claims: dict[tuple[Any, ...], Expectation] = {}
    unsupported: list[dict[str, Any]] = []
    models = workspace.models()

    def add(asset: str, kind: str, columns: list[str], values: list[Any] | None, source: dict[str, Any]) -> None:
        key = (asset, kind, tuple(columns), tuple(sorted(map(str, values))) if values is not None else None)
        if key not in claims:
            digest = _sha256(_canonical(list(key)).encode("utf-8"))[:12]
            claims[key] = Expectation(f"gx_{digest}", asset, kind, list(columns), values, [])
        if source not in claims[key].sources:
            claims[key].sources.append(source)

    scope = set(workspace.in_scope())
    for asset in sorted(scope):
        entry = workspace.catalog.get(asset) or {}
        source_file = "project/catalog/overrides.json" if asset in _assets_by_id(workspace.overrides) else "project/catalog/catalog.json"
        for column, spec in sorted((entry.get("columns") or {}).items()):
            claim = (spec or {}).get("claims") or {}
            ref = {"source": "catalog_column_claims", "ref": source_file, "path": f"{asset}.columns.{column}.claims"}
            if claim.get("not_null") is True:
                add(asset, "not_null", [column], None, ref)
            if claim.get("unique") is True:
                add(asset, "unique", [column], None, ref)
            if isinstance(claim.get("accepted_values"), list) and claim["accepted_values"]:
                add(asset, "accepted_values", [column], list(claim["accepted_values"]), ref)
        grain = entry.get("grain")
        if grain:
            columns = grain if isinstance(grain, list) else [grain]
            add(asset, "grain", [str(column) for column in columns], None,
                {"source": "catalog_grain", "ref": source_file, "path": f"{asset}.grain"})
    for unique_id, node in sorted(workspace.manifest.get("nodes", {}).items()):
        if node.get("resource_type") != "test":
            continue
        attached = node.get("attached_node") or next(iter((node.get("depends_on") or {}).get("nodes") or []), None)
        if attached not in scope or attached not in models:
            continue
        metadata = node.get("test_metadata") or {}
        name, namespace = metadata.get("name"), metadata.get("namespace")
        kwargs = metadata.get("kwargs") or {}
        config = node.get("config") or {}
        ref = {"source": "dbt_schema_tests", "ref": "project/target/manifest.json", "path": unique_id}
        column = kwargs.get("column_name") or node.get("column_name")
        reason = None
        if config.get("where"):
            reason = "test has a where config"
        elif str(config.get("severity", "error")).lower() == "warn":
            reason = "test severity is warn"
        elif name in {"not_null", "unique"} and namespace is None and column:
            add(attached, name, [column], None, ref)
        elif name == "accepted_values" and namespace is None and column and isinstance(kwargs.get("values"), list):
            add(attached, "accepted_values", [column], list(kwargs["values"]), ref)
        elif name == "unique_combination_of_columns" and namespace == "dbt_utils" and kwargs.get("combination_of_columns"):
            add(attached, "grain", [str(item) for item in kwargs["combination_of_columns"]], None, ref)
        else:
            reason = f"unsupported test {namespace + '.' if namespace else ''}{name}"
        if reason:
            unsupported.append({"asset": attached, "test": unique_id, "status": "not_applicable", "reason": reason})
    ordered = sorted(claims.values(), key=lambda item: (item.asset, item.kind, item.columns, str(item.values)))
    return ordered, unsupported


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _relation(node: dict[str, Any]) -> str:
    return f"{_quote(node.get('schema') or 'main')}.{_quote(node.get('alias') or node['name'])}"


def _value_fp(value: Any) -> str:
    return _sha256(str(value).encode("utf-8"))[:12]


def _gx_error(result: Any) -> str | None:
    info = getattr(result, "exception_info", None) or {}
    if info.get("raised_exception"):
        return str(info.get("exception_message"))
    for value in info.values():
        if isinstance(value, dict) and value.get("raised_exception"):
            return str(value.get("exception_message"))
    return None


def validate_asset(workspace: Workspace, asset: str, expectations: list[Expectation], row_cap: int,
                   trace: Trace) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Validate one asset's expectations on a bounded projection; returns (sample, results by id)."""

    import duckdb

    node = workspace.models()[asset]
    relation = _relation(node)
    started = time.time()
    try:
        connection = duckdb.connect(str(workspace.warehouse_path), read_only=True,
                                    config={"enable_external_access": False})
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        trace.event("probe", "connect", outcome="error", asset=asset, tool="duckdb", error=message,
                    t_start=started, t_end=time.time())
        return {"relation": relation, "error": message}, {
            item.expectation_id: {"status": "error", "error": message} for item in expectations}
    try:
        connection.execute("SET TimeZone='UTC'")
        return _validate_relation(connection, asset, relation, expectations, row_cap, trace)
    finally:
        connection.close()


def _projections(expectations: list[Expectation]) -> list[tuple[str, list[str], list[Expectation]]]:
    """Group expectations into bounded projections.

    Uniqueness and grain need whole rows of their key columns; not_null and
    accepted_values only need each column's distinct values, which usually cover
    the whole relation within the row cap.
    """

    rows = [item for item in expectations if item.kind in {"unique", "grain"}]
    groups: list[tuple[str, list[str], list[Expectation]]] = []
    if rows:
        columns = sorted({column for item in rows for column in item.columns}, key=str.lower)
        groups.append(("rows", columns, rows))
    distinct: dict[str, list[Expectation]] = {}
    for item in expectations:
        if item.kind in {"not_null", "accepted_values"}:
            distinct.setdefault(item.columns[0], []).append(item)
    for column in sorted(distinct, key=str.lower):
        groups.append(("distinct", [column], distinct[column]))
    return groups


def _validate_relation(connection: Any, asset: str, relation: str, expectations: list[Expectation],
                       row_cap: int, trace: Trace) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    started = time.time()
    try:
        described = connection.execute(f"DESCRIBE {relation}").fetchall()
        total = int(connection.execute(f"SELECT count(*) FROM {relation}").fetchone()[0])
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        trace.event("probe", "describe_relation", outcome="error", asset=asset, tool="duckdb", error=message,
                    t_start=started, t_end=time.time())
        return {"relation": relation, "error": message}, {
            item.expectation_id: {"status": "error", "error": message} for item in expectations}
    available = {str(row[0]).lower() for row in described}
    results: dict[str, dict[str, Any]] = {}
    runnable = []
    for expectation in expectations:
        missing = [column for column in expectation.columns if column.lower() not in available]
        if missing:
            results[expectation.expectation_id] = {
                "status": "error", "error": f"declared column(s) {missing} not in relation {relation}"}
        else:
            runnable.append(expectation)
    trace.event("probe", "describe_relation", outcome="ok", asset=asset, tool="duckdb",
                t_start=started, t_end=time.time(), columns=len(available), relation_rows=total)
    sample: dict[str, Any] = {"relation": relation, "relation_rows": total, "row_cap": row_cap, "projections": []}
    for index, (kind, columns, members) in enumerate(_projections(runnable)):
        quoted = ", ".join(f"{_quote(column)} AS {_quote(column)}" for column in columns)
        order = ", ".join(f"{_quote(column)} ASC NULLS LAST" for column in columns)
        select = "SELECT DISTINCT" if kind == "distinct" else "SELECT"
        query = f"{select} {quoted} FROM {relation} ORDER BY {order} LIMIT {row_cap + 1}"
        projection: dict[str, Any] = {"index": index, "kind": kind, "columns": columns, "order_by": columns,
                                      "query": query}
        sample["projections"].append(projection)
        started = time.time()
        try:
            frame = connection.execute(query).df()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            trace.event("probe", "bounded_projection", outcome="error", asset=asset, tool="duckdb",
                        error=message, t_start=started, t_end=time.time())
            projection["error"] = message
            results.update({item.expectation_id: {"status": "error", "error": message, "projection": index}
                            for item in members})
            continue
        truncated = len(frame) > row_cap
        frame = frame.iloc[:row_cap].reset_index(drop=True)
        projection.update({"rows_fetched": len(frame), "truncated": truncated})
        trace.event("probe", "bounded_projection", outcome="truncated" if truncated else "complete", asset=asset,
                    tool="duckdb", t_start=started, t_end=time.time(),
                    input_fp=_sha256(query.encode("utf-8"))[:16], rows=len(frame), projection=kind)
        started = time.time()
        try:
            gx_results = _run_gx(asset, members, frame)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            trace.event("verification", "gx_validation_run", outcome="error", asset=asset,
                        tool="great_expectations", error=message, t_start=started, t_end=time.time())
            results.update({item.expectation_id: {"status": "error", "error": message, "projection": index}
                            for item in members})
            continue
        for expectation in members:
            results[expectation.expectation_id] = _gx_record(gx_results.get(_gx_key(expectation)), truncated, index)
            trace.event("verification", "gx_expectation", outcome=results[expectation.expectation_id]["status"],
                        asset=asset, tool="great_expectations", rule=expectation.gx_type,
                        evidence_id=expectation.expectation_id,
                        error=results[expectation.expectation_id].get("error"), t_start=None, t_end=None)
        trace.event("verification", "gx_validation_run", outcome="ok", asset=asset, tool="great_expectations",
                    t_start=started, t_end=time.time())
    return sample, results


def _gx_record(result: Any, truncated: bool, projection: int) -> dict[str, Any]:
    if result is None:
        return {"status": "error", "error": "no GX result for expectation", "projection": projection}
    error = _gx_error(result)
    payload = result.result or {}
    record: dict[str, Any] = {
        "projection": projection,
        "element_count": payload.get("element_count"),
        "unexpected_count": payload.get("unexpected_count"),
        "unexpected_percent": payload.get("unexpected_percent"),
        "missing_count": payload.get("missing_count"),
    }
    if error is not None:
        record.update(status="error", error=error)
    elif not result.success and (payload.get("unexpected_count") or 0) > 0:
        record["status"] = "fail"
        record["unexpected_value_fps"] = sorted(
            {_value_fp(item.get("value")) for item in payload.get("partial_unexpected_counts") or []})
    elif result.success:
        record["status"] = "inconclusive" if truncated else "pass"
    else:
        record.update(status="error", error="GX reported failure without counterexamples")
    return record


def _gx_key(expectation: Expectation) -> str:
    return _fingerprint([expectation.gx_type, expectation.columns, sorted(map(str, expectation.values or []))])


def _run_gx(asset: str, expectations: list[Expectation], frame: Any) -> dict[str, Any]:
    """Run each distinct expectation config once; results are keyed by _gx_key."""

    os.environ.setdefault("GX_ANALYTICS_ENABLED", "False")
    import great_expectations as gx

    context = gx.get_context(mode="ephemeral")
    with contextlib.suppress(Exception):
        context.variables.progress_bars = {"globally": False, "metric_calculations": False}
    datasource = context.data_sources.add_pandas("gx_only")
    data_asset = datasource.add_dataframe_asset(_sha256(asset.encode("utf-8"))[:12])
    batch = data_asset.add_batch_definition_whole_dataframe("projection")
    suite = context.suites.add(gx.ExpectationSuite(name=f"suite_{_sha256(asset.encode('utf-8'))[:12]}"))
    distinct = {_gx_key(expectation): expectation for expectation in expectations}
    for key, expectation in sorted(distinct.items()):
        meta = {"gx_key": key}
        if expectation.gx_type == "ExpectCompoundColumnsToBeUnique":
            item = gx.expectations.ExpectCompoundColumnsToBeUnique(column_list=expectation.columns, meta=meta)
        elif expectation.gx_type == "ExpectColumnValuesToBeUnique":
            item = gx.expectations.ExpectColumnValuesToBeUnique(column=expectation.columns[0], meta=meta)
        elif expectation.gx_type == "ExpectColumnValuesToNotBeNull":
            item = gx.expectations.ExpectColumnValuesToNotBeNull(column=expectation.columns[0], meta=meta)
        else:
            item = gx.expectations.ExpectColumnValuesToBeInSet(column=expectation.columns[0],
                                                              value_set=list(expectation.values or []), meta=meta)
        suite.add_expectation(item)
    definition = context.validation_definitions.add(
        gx.ValidationDefinition(data=batch, suite=suite, name="gx_only_validation"))
    with open(os.devnull, "w") as sink, contextlib.redirect_stderr(sink):
        outcome = definition.run(batch_parameters={"dataframe": frame})
    return {(result.expectation_config.meta or {}).get("gx_key"): result for result in outcome.results}


def _gx_claim(expectation: Expectation, record: dict[str, Any], sample: dict[str, Any]) -> str:
    unit = "distinct values" if sample.get("kind") == "distinct" else "rows"
    bounds = (f"{sample.get('rows_fetched')} {unit} of a {sample.get('relation_rows')}-row relation"
              + (" (truncated at the row cap)" if sample.get("truncated") else " (complete)"))
    what = {
        "not_null": f"declared not_null on {expectation.columns[0]} is contradicted by NULL values",
        "unique": f"declared unique {expectation.columns[0]} has {record['unexpected_count']} duplicated row(s)",
        "accepted_values": (f"declared accepted_values on {expectation.columns[0]} has {record['unexpected_count']} "
                            f"distinct value(s) outside {expectation.values}"),
        "grain": f"declared grain {expectation.columns} has {record['unexpected_count']} row(s) in duplicated key tuples",
    }[expectation.kind]
    return f"{what} in a bounded projection of {bounds}."


def run_gx_only(workspace_dir: Path, out_dir: Path, *, mapping_path: Path = GX_MAPPING_PATH,
                row_cap: int | None = None) -> dict[str, Any]:
    workspace_dir = workspace_dir.resolve()
    _prepare_out(out_dir, workspace_dir)
    trace = Trace("gx", "trace.jsonl")
    with trace.stage("setup", "hash_inputs") as stage:
        before = tree_hashes(workspace_dir)
        stage["output_fp"] = _fingerprint(before)
    with trace.stage("setup", "load_mapping", tool="gx_expectations/mapping.yaml"):
        mapping = load_gx_mapping(mapping_path)
        contract = load_contract()
    cap = int(row_cap if row_cap is not None else contract["scope"]["max_probe_rows"])
    with trace.stage("retrieval", "load_workspace", tool="catalog+manifest"):
        workspace = load_workspace(workspace_dir)
    with trace.stage("decision", "resolve_expectations") as stage:
        expectations, unsupported = resolve_expectations(workspace)
        resolved = {"schema": "gx-resolved-suite/1", "mapping_version": mapping["version"],
                    "expectations": [item.to_dict() for item in expectations], "unsupported": unsupported}
        _write_json(out_dir / "expectations.json", resolved)
        stage["output_fp"] = _fingerprint(resolved)
    by_asset: dict[str, list[Expectation]] = {}
    for expectation in expectations:
        by_asset.setdefault(expectation.asset, []).append(expectation)
    samples: dict[str, Any] = {}
    results: dict[str, dict[str, Any]] = {}
    models = workspace.models()
    for asset in sorted(by_asset):
        if asset not in models:
            samples[asset] = {"skipped": "asset is not a manifest model"}
            results.update({item.expectation_id: {"status": "not_applicable", "error": None,
                                                  "reason": "asset is not a manifest model"}
                            for item in by_asset[asset]})
            continue
        sample, asset_results = validate_asset(workspace, asset, by_asset[asset], cap, trace)
        samples[asset] = sample
        results.update(asset_results)
    with trace.stage("decision", "map_counterexamples") as stage:
        findings: dict[tuple[str, str, str], dict[str, Any]] = {}
        detections = []
        ledger = Ledger()
        issues = {issue["id"]: issue for issue in contract["issue_types"]}
        for expectation in expectations:
            record = results[expectation.expectation_id]
            if record["status"] != "fail":
                continue
            sample = samples[expectation.asset]["projections"][record["projection"]]
            sample = {**sample, "relation_rows": samples[expectation.asset]["relation_rows"]}
            provided = sorted({"catalog_metadata" if source["source"].startswith("catalog") else "dbt_schema"
                               for source in expectation.sources}
                              | {"bounded_uniqueness_probe" if expectation.kind in {"grain", "unique"} else "bounded_data_profile"}
                              | ({"dbt_manifest"} if any(s["source"] == "dbt_schema_tests" for s in expectation.sources) else set()))
            required = list(issues[expectation.issue_type]["required_evidence"])
            missing = [item for item in required if item not in provided]
            detections.append({"expectation_id": expectation.expectation_id, "asset": expectation.asset,
                               "issue_type": expectation.issue_type, "field": expectation.field,
                               "detected": True,
                               "evidence_contract": {"required": required, "provided": provided, "missing": missing},
                               "verdict": "detected" if not missing else "detected_insufficient_evidence"})
            probe_kind = "bounded_uniqueness_probe" if expectation.kind in {"grain", "unique"} else "bounded_data_profile"
            probe = ledger.add(probe_kind, expectation.asset, "warehouse.duckdb", {
                "expectation": expectation.to_dict(),
                "result": {key: record.get(key) for key in ("status", "element_count", "unexpected_count",
                                                             "unexpected_percent", "missing_count", "unexpected_value_fps")},
                "projection": {key: sample.get(key) for key in ("kind", "columns", "order_by", "rows_fetched",
                                                                 "truncated", "query", "relation_rows")},
                "row_cap": cap,
            })
            evidence = [{"kind": "expectation", "ref": probe,
                         "fact": f"{expectation.gx_type}({', '.join(expectation.columns)}): "
                                 f"{record['unexpected_count']} unexpected of {record['element_count']} "
                                 f"({sample['kind']} projection, truncated={sample['truncated']})"}]
            for source in expectation.sources:
                if source["source"] == "dbt_schema_tests":
                    node = workspace.manifest["nodes"][source["path"]]
                    content = {"test": source["path"], "test_metadata": node.get("test_metadata"),
                               "attached_node": node.get("attached_node"), "config": node.get("config")}
                    for kind in ("dbt_schema", "dbt_manifest"):
                        evidence.append({"kind": "evidence_id", "fact": f"declared dbt test {source['path']}",
                                         "ref": ledger.add(kind, expectation.asset, source["ref"], content)})
                else:
                    evidence.append({"kind": "evidence_id", "fact": f"declared claim {source['path']}",
                                     "ref": ledger.add("catalog_metadata", expectation.asset, source["ref"],
                                                       workspace.catalog.get(expectation.asset) or {})})
            key = (expectation.issue_type, expectation.asset, expectation.field)
            if key in findings:
                findings[key]["evidence"].extend(evidence)
                continue
            findings[key] = _finding(
                expectation.issue_type, expectation.asset, expectation.field,
                _gx_claim(expectation, record, sample), evidence,
                impact="high", confidence="high" if expectation.kind != "grain" else "medium",
                rationale=("Counterexample to a public declared claim; gx-only reports and never writes."
                           + (f" Missing evidence for the full contract: {', '.join(missing)}." if missing else "")),
            )
        ordered = [findings[key] for key in sorted(findings)]
        kept, dropped = _cap_findings(ordered, int(contract["scope"]["max_findings"]))
        stage["output_fp"] = _fingerprint(kept)
    counts = {status: sum(1 for record in results.values() if record["status"] == status) for status in STATUSES}
    counts["not_applicable"] += len(unsupported)
    questions = []
    errors = [item for item in expectations if results[item.expectation_id]["status"] == "error"]
    inconclusive = [item for item in expectations if results[item.expectation_id]["status"] == "inconclusive"]
    if errors:
        questions.append(f"{len(errors)} expectation(s) could not be evaluated (runner error, not a finding).")
    if inconclusive:
        questions.append(f"{len(inconclusive)} expectation(s) had no counterexample in a truncated sample (inconclusive).")
    if dropped:
        questions.append(f"{dropped} further counterexample findings were omitted by the finding limit")
    if not expectations:
        status = "not_applicable"
    elif errors and len(errors) == len(expectations):
        status = "error"
    else:
        status = "fail" if ordered else "error" if errors else "inconclusive" if inconclusive else "pass"
    plan = {
        "schema": PLAN_SCHEMA,
        "summary": (f"gx-only: {len(expectations)} declared expectation(s) on {len(by_asset)} asset(s); "
                    f"{counts['fail']} failed, {counts['pass']} passed, {counts['inconclusive']} inconclusive, "
                    f"{counts['error']} error. Documentation, ownership, lifecycle and approval are outside gx-only coverage."),
        "unresolved_questions": questions,
        "findings": kept,
    }
    with trace.stage("verification", "attest_inputs") as stage:
        after = tree_hashes(workspace_dir)
        changed = sorted(path for path in set(before) | set(after) if before.get(path) != after.get(path))
        stage["outcome"] = "unchanged" if not changed else "changed"
    report = _base_report("gx-only", workspace, mapping_path, before)
    report.update({
        "status": status,
        "status_counts": counts,
        "findings_total": len(ordered),
        "findings_dropped": dropped,
        "row_cap": cap,
        "expectations_sha256": _sha256((out_dir / "expectations.json").read_bytes()),
        "checks": [{**item.to_dict(), **results[item.expectation_id]} for item in expectations],
        "unsupported": unsupported,
        "samples": {asset: {key: value for key, value in sample.items()} for asset, sample in samples.items()},
        "detections": detections,
        "versions": _gx_versions(),
        "protected_inputs": {"unchanged": not changed, "changed": changed, "files": len(before)},
        "plan_sha256": _sha256(_canonical(plan).encode("utf-8")),
    })
    report["evidence_items"] = len(ledger.items)
    _write_json(out_dir / "plan.json", plan)
    _write_json(out_dir / "report.json", report)
    _write_json(out_dir / "evidence.json", ledger.to_list())
    trace.write(out_dir / "trace.jsonl")
    return report


def _gx_versions() -> dict[str, str | None]:
    from importlib import metadata

    versions = {}
    for package in ("great-expectations", "pandas", "duckdb"):
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = None
    return versions


# --------------------------------------------------------------------------- midway adapter


def catalog_v2_from_v1(catalog: dict[str, Any], manifest: dict[str, Any], project: str,
                       package: str) -> dict[str, Any]:
    """Convert a midway (v1, name-keyed, optional overrides) catalog to catalog v2."""

    names = {node["name"]: uid for uid, node in manifest.get("nodes", {}).items() if node.get("resource_type") == "model"}
    assets = []
    for asset in catalog.get("assets", []):
        uid = names.get(asset["name"], f"model.{package}.{asset['name']}")
        grain = asset.get("grain")
        assets.append({
            "unique_id": uid,
            "name": asset["name"],
            "type": asset.get("type", "model"),
            "description": asset.get("description"),
            "owner": asset.get("owner"),
            "lifecycle": asset.get("lifecycle"),
            "canonical": asset.get("canonical"),
            "replaced_by": asset.get("replaced_by"),
            "replaces": asset.get("replaces"),
            "grain": grain if isinstance(grain, list) or grain is None else [grain],
            "columns": asset.get("columns", {}),
            **({"signature": asset["signature"]} if "signature" in asset else {}),
        })
    return {"version": "2.0", "project": project, "assets": sorted(assets, key=lambda item: item["unique_id"])}


def _midway_effective_v1(project_dir: Path) -> dict[str, Any]:
    base = json.loads((project_dir / "catalog/catalog.json").read_text(encoding="utf-8"))
    overrides_path = project_dir / "catalog/overrides.json"
    if not overrides_path.exists():
        return base
    overrides = json.loads(overrides_path.read_text(encoding="utf-8")).get("assets", {})
    assets = {asset["name"]: dict(asset) for asset in base.get("assets", [])}
    for name, patch in overrides.items():
        assets.setdefault(name, {"name": name}).update(patch)
    return {"version": base.get("version"), "assets": list(assets.values())}


def prepare_midway(episode_id: str, destination: Path) -> Path:
    """Materialize a midway episode as an INTERFACES.md §2 public task workspace (dev fixture only)."""

    from catalog_steward.episodes import dbt_env, directory_diff, load_manifest, reset_episode

    manifest = load_manifest()
    scratch = destination.parent / f".{destination.name}.build"
    if scratch.exists():
        shutil.rmtree(scratch)
    episode_ws = reset_episode(episode_id, destination=scratch, build=True, manifest=manifest)
    env = dbt_env(episode_ws)
    result = subprocess.run(["dbt", "compile", "--project-dir", str(episode_ws.project_dir),
                             "--profiles-dir", str(episode_ws.project_dir)],
                            env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    if result.returncode != 0:
        raise ComparatorError(f"dbt compile failed:\n{result.stdout[-2000:]}")
    dbt_manifest = json.loads((episode_ws.project_dir / "target/manifest.json").read_text(encoding="utf-8"))
    package = dbt_manifest["metadata"].get("project_name") or "catalog_steward_fixture"
    episode = next(item for item in manifest["episodes"] if item["id"] == episode_id)
    mode = episode["mode"]

    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    project_dir = destination / "project"
    ignore = shutil.ignore_patterns("logs", "dbt_packages", ".user.yml")
    shutil.copytree(episode_ws.project_dir, project_dir, ignore=ignore)
    (project_dir / "catalog/overrides.json").unlink(missing_ok=True)
    candidate = catalog_v2_from_v1(_midway_effective_v1(episode_ws.project_dir), dbt_manifest, package, package)
    _write_json(project_dir / "catalog/catalog.json", candidate)
    if mode == "remediation":
        _write_json(project_dir / "catalog/overrides.json", {"version": "2.0", "assets": {}})
    else:
        before = destination.parent / f".{destination.name}.before"
        if before.exists():
            shutil.rmtree(before)
        shutil.copytree(episode_ws.before_dir, before, ignore=ignore)
        (before / "catalog/overrides.json").unlink(missing_ok=True)
        base_v1 = _midway_effective_v1(episode_ws.before_dir)
        _write_json(before / "catalog/catalog.json", catalog_v2_from_v1(base_v1, dbt_manifest, package, package))
        after = destination.parent / f".{destination.name}.after"
        if after.exists():
            shutil.rmtree(after)
        shutil.copytree(project_dir, after, ignore=shutil.ignore_patterns("target", "logs", "dbt_packages"))
        (destination / "change.diff").write_text(directory_diff(before, after), encoding="utf-8")
        shutil.rmtree(before)
        shutil.rmtree(after)
    shutil.copy2(episode_ws.warehouse_path, destination / "warehouse.duckdb")
    scope = []
    for name in episode["asset_scope"]:
        uid = next((uid for uid, node in dbt_manifest["nodes"].items()
                    if node.get("resource_type") in {"model", "seed"} and node["name"] == name), f"model.{package}.{name}")
        scope.append(uid)
    task_id = "t_" + _sha256(f"midway-dev\0{episode_id}".encode("utf-8"))[:12]
    task = {"schema": "public-task/1", "task_id": task_id, "project": package, "mode": mode,
            "scope": scope, "contract_version": load_contract()["version"],
            "instruction": "Review the scoped assets for catalog hygiene issues and write a final plan."}
    _write_json(destination / "task.json", task)
    (destination / "instruction.md").write_text(task["instruction"] + "\n", encoding="utf-8")
    shutil.rmtree(scratch)
    return destination


# --------------------------------------------------------------------------- pull requests


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            check=False)
    if result.returncode != 0:
        raise ComparatorError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


POLICY_MARKER = ".catalog-policy"


def _is_policy_project(path: Path) -> bool:
    """Opt-in: a dbt project with a catalog v2 and a `.catalog-policy` marker file."""

    catalog = path / "catalog/catalog.json"
    if not (path / POLICY_MARKER).is_file() or not (path / "dbt_project.yml").is_file() or not catalog.is_file():
        return False
    try:
        return str(json.loads(catalog.read_text(encoding="utf-8")).get("version", "")).startswith("2")
    except (OSError, json.JSONDecodeError):
        return False


def changed_policy_projects(repo: Path, base: str, head: str) -> list[str]:
    """Repository-relative opted-in dbt projects that the base...head change touches."""

    projects = set()
    for line in _git(repo, "diff", "--name-only", f"{base}...{head}").splitlines():
        parent = Path(line).parent
        while True:
            if _is_policy_project(repo / parent):
                projects.add(str(parent))
                break
            if parent == Path("."):
                break
            parent = parent.parent
    return sorted(projects)


def prepare_pr(repo: Path, project: str, base: str, head: str, destination: Path) -> Path:
    """Build a change_review public workspace for one project from a checked-out pull request."""

    repo = repo.resolve()
    source = repo / project
    if not _is_policy_project(source):
        raise ComparatorError(f"{project} is not a dbt project with a catalog v2")
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    project_dir = destination / "project"
    shutil.copytree(source, project_dir, ignore=shutil.ignore_patterns("target", "logs", "dbt_packages", "*.duckdb"))
    env = os.environ.copy()
    env.setdefault("CATALOG_STEWARD_WAREHOUSE_PATH", str(destination / "parse-only.duckdb"))
    env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    commands = []
    if (project_dir / "packages.yml").exists() or (project_dir / "dependencies.yml").exists():
        commands.append(["dbt", "deps"])
    commands.append(["dbt", "parse", "--no-partial-parse"])
    for command in commands:
        result = subprocess.run([*command, "--project-dir", str(project_dir), "--profiles-dir", str(project_dir)],
                                env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        if result.returncode != 0:
            raise ComparatorError(f"{' '.join(command)} failed:\n{result.stdout[-2000:]}")
    for leftover in ("logs", "parse-only.duckdb"):
        target = project_dir / leftover if leftover == "logs" else destination / leftover
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    diff = _git(repo, "diff", "--no-color", "--no-ext-diff", f"--relative={project}", f"{base}...{head}", "--", project)
    (destination / "change.diff").write_text(diff, encoding="utf-8")
    manifest = json.loads((project_dir / "target/manifest.json").read_text(encoding="utf-8"))
    root = manifest["metadata"].get("project_name")
    catalog = json.loads((project_dir / "catalog/catalog.json").read_text(encoding="utf-8"))
    scope = sorted({uid for uid, node in manifest["nodes"].items()
                    if node.get("resource_type") == "model" and node.get("package_name") == root}
                   | set(_assets_by_id(catalog)))
    task = {"schema": "public-task/1",
            "task_id": "t_" + _sha256(f"pull-request\0{project}\0{base}\0{head}".encode("utf-8"))[:12],
            "project": root, "mode": "change_review", "scope": scope,
            "contract_version": load_contract()["version"],
            "instruction": "Review the proposed change to the catalogued dbt project."}
    _write_json(destination / "task.json", task)
    (destination / "instruction.md").write_text(task["instruction"] + "\n", encoding="utf-8")
    return destination


# --------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.comparators",
                                     description="Deterministic read-only comparator arms")
    subparsers = parser.add_subparsers(dest="command", required=True)
    ci = subparsers.add_parser("ci-rules", help="run the ci-rules arm on a public task workspace")
    ci.add_argument("--workspace", type=Path, required=True)
    ci.add_argument("--out", type=Path, required=True)
    ci.add_argument("--rules", type=Path, default=CI_RULES_PATH)
    ci.add_argument("--plan-path", type=Path, default=None, help="also copy plan.json here (e.g. /logs/agent/plan.json)")
    ci.add_argument("--exit-code", action="store_true", help="exit 1 on block, 0 otherwise (for CI)")
    gx_parser = subparsers.add_parser("gx-only", help="run the gx-only arm on a public task workspace")
    gx_parser.add_argument("--workspace", type=Path, required=True)
    gx_parser.add_argument("--out", type=Path, required=True)
    gx_parser.add_argument("--mapping", type=Path, default=GX_MAPPING_PATH)
    gx_parser.add_argument("--row-cap", type=int, default=None)
    gx_parser.add_argument("--plan-path", type=Path, default=None)
    midway = subparsers.add_parser("prepare-midway", help="materialize a midway episode as a §2 workspace (dev only)")
    midway.add_argument("episode_id")
    midway.add_argument("--out", type=Path, required=True)
    pr = subparsers.add_parser("prepare-pr", help="build change_review workspaces for projects a PR changes")
    pr.add_argument("--repo", type=Path, default=Path("."))
    pr.add_argument("--base", required=True, help="base commit (merge base side)")
    pr.add_argument("--head", required=True, help="head commit (checked out)")
    pr.add_argument("--out", type=Path, required=True, help="one workspace per project is created below this")
    args = parser.parse_args(argv)

    if args.command == "prepare-pr":
        projects = changed_policy_projects(args.repo, args.base, args.head)
        listing = []
        for index, project in enumerate(projects):
            workspace = prepare_pr(args.repo, project, args.base, args.head, args.out.resolve() / f"p{index}")
            listing.append({"project": project, "workspace": str(workspace)})
        args.out.mkdir(parents=True, exist_ok=True)
        _write_json(args.out / "projects.json", listing)
        print(json.dumps(listing))
        return 0
    if args.command == "prepare-midway":
        print(prepare_midway(args.episode_id, args.out.resolve()))
        return 0
    if args.command == "ci-rules":
        report = run_ci_rules(args.workspace, args.out, rules_path=args.rules)
        line = {"arm": "ci-rules", "gate": report["gate"], "findings": report["findings_total"],
                "status_counts": report["status_counts"]}
    else:
        report = run_gx_only(args.workspace, args.out, mapping_path=args.mapping, row_cap=args.row_cap)
        line = {"arm": "gx-only", "status": report["status"], "findings": report["findings_total"],
                "status_counts": report["status_counts"]}
    if args.plan_path is not None:
        args.plan_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.out / "plan.json", args.plan_path)
    print(json.dumps(line, sort_keys=True))
    if args.command == "ci-rules" and args.exit_code:
        return 1 if report["gate"] == "block" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
