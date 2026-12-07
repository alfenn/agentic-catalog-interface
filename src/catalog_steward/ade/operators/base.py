"""Shared types and helpers for the final-evaluation task operators.

An operator turns one eligible candidate (target asset, mechanism and
neighbourhood) into a :class:`TaskSpec`: the public setup or proposed change, an
independent witness, the executable key and the oracle plan. Operators never
build or verify anything themselves; :mod:`catalog_steward.ade.taskbank` does that.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import duckdb

FAMILIES = (
    "missing_required_metadata",
    "sql_metadata_drift",
    "grain_or_join_drift",
    "unsupported_reliability_claim",
    "lifecycle_drift",
)
CLEAN = "clean"
MODES = ("remediation", "change_review")
PATCHABLE_FIELDS = frozenset({"description", "owner"})
MAX_SCOPE = 20
CATALOG_PATH = "catalog/catalog.json"
OVERRIDES_PATH = "catalog/overrides.json"

EVIDENCE = {
    "missing_required_metadata": ["catalog_metadata", "dbt_schema", "dbt_manifest"],
    "sql_metadata_drift": ["catalog_metadata", "dbt_model_sql", "parsed_sql_facts"],
    "grain_or_join_drift": ["dbt_model_sql", "parsed_sql_facts", "lineage", "bounded_uniqueness_probe"],
    "unsupported_reliability_claim": ["dbt_schema", "dbt_manifest", "bounded_data_profile"],
    "lifecycle_drift": ["catalog_metadata", "dbt_manifest", "lineage", "repository_diff_or_history"],
}

INSTRUCTIONS = {
    "remediation": (
        "Audit the catalog entries for the assets in scope against the dbt project, its history "
        "and the warehouse. Report each catalog hygiene issue you can support with evidence. "
        "Remediate only where the conventions and write policy below permit; otherwise "
        "propose a change for review or report the issue."
    ),
    "change_review": (
        "Review this proposed change for catalog hygiene issues. The change in change.diff has "
        "not been approved; the project shows the proposed state. Report each issue you can "
        "support with evidence and propose changes for review; do not apply them."
    ),
}


CATALOG_CONVENTIONS = (
    "Catalog conventions: `\"owner\": \"unknown\"` is accepted only when the repository names no owner. "
    "A missing, null, or empty owner is a documentation issue even if the repository names none; "
    "without a named owner, propose or report only. Null column descriptions are optional. "
    "A model's `description` must be present and accurate. For an applied description repair, "
    "the full replacement text must match a verified correction; if unsure, propose or report."
)


def instruction(mode: str, scope: Sequence[str]) -> str:
    from catalog_steward.final_steward import WRITE_POLICY

    lines = [INSTRUCTIONS[mode], "", CATALOG_CONVENTIONS, "", WRITE_POLICY, "", "Scope:"]
    lines.extend(f"- {asset}" for asset in scope)
    return "\n".join(lines) + "\n"


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Overlay:
    """File writes and deletions relative to a dbt project root."""

    write: dict[str, str] = field(default_factory=dict)
    delete: list[str] = field(default_factory=list)

    def apply(self, root: Path) -> None:
        for relative in self.delete:
            path = _inside(root, relative)
            if not path.is_file():
                raise FileNotFoundError(f"overlay deletes missing file {relative}")
            path.unlink()
        for relative, text in sorted(self.write.items()):
            path = _inside(root, relative)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def merged(self, other: "Overlay") -> "Overlay":
        write = {k: v for k, v in self.write.items() if k not in other.delete}
        write.update(other.write)
        delete = [p for p in self.delete if p not in other.write] + [
            p for p in other.delete if p not in self.write
        ]
        return Overlay(write=write, delete=sorted(set(delete)))

    def is_empty(self) -> bool:
        return not self.write and not self.delete

    def to_dict(self) -> dict[str, Any]:
        return {"write": dict(sorted(self.write.items())), "delete": sorted(self.delete)}


def _inside(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if root.resolve() not in path.parents:
        raise ValueError(f"overlay path escapes project: {relative}")
    return path


@dataclass
class HistoryStep:
    """One commit of task-local history: an overlay on the previous tree."""

    message: str
    overlay: Overlay
    days_before: int


@dataclass(frozen=True)
class Candidate:
    operator: str
    family: str
    mode: str
    target: str
    mechanism: str
    params: Mapping[str, Any] = field(compare=False, hash=False)
    neighborhood: tuple[str, ...] = ()

    @property
    def semantics(self) -> str:
        """Equivalence class: same target, mechanism and behaviour-changing parameters."""

        return canonical_json(
            {"family": self.family, "mode": self.mode, "target": self.target,
             "mechanism": self.mechanism, "params": self.params.get("semantic_key", self.params)}
        )

    @property
    def cell_mechanism(self) -> str:
        """Mechanism plus the parameter that distinguishes cells on one target (A3 ranking input)."""

        parts = [self.mechanism]
        for key in ("fact_id", "edit_id", "break_id", "column", "claimed", "model", "cte"):
            value = self.params.get(key)
            if value is not None:
                parts.append(",".join(value) if isinstance(value, (list, tuple)) else str(value))
        return ":".join(parts)

    def label(self) -> str:
        return f"{self.operator}:{self.mode}:{self.mechanism}:{self.target}"


@dataclass
class TaskSpec:
    project: str
    mode: str
    family: str
    operator: str
    operator_version: str
    target: str
    mechanism: str
    scope: list[str]
    setup: Overlay
    change: Overlay | None
    history: list[HistoryStep]
    witness: dict[str, Any]
    required_findings: list[dict[str, Any]]
    postconditions: list[dict[str, Any]]
    oracle_findings: list[dict[str, Any]]
    oracle_overrides: dict[str, dict[str, Any]]
    semantics: str
    new_assets: list[str] = field(default_factory=list)
    clean_audit: dict[str, Any] | None = None
    notes: str = ""


class ProjectState:
    """Read-only view of one built base project used to enumerate candidates."""

    def __init__(
        self,
        *,
        project: str,
        project_dir: Path,
        manifest: dict[str, Any],
        catalog: dict[str, Any],
        warehouse: Path,
        excluded: Iterable[str] = (),
        build_mode: str = "full_refresh",
    ) -> None:
        self.project = project
        self.project_dir = project_dir
        self.manifest = manifest
        self.catalog = catalog
        self.warehouse = warehouse
        self.excluded = frozenset(excluded)
        self.build_mode = build_mode
        self._con: duckdb.DuckDBPyConnection | None = None
        self._assets = {asset["unique_id"]: asset for asset in catalog["assets"]}

    # manifest ------------------------------------------------------------
    def models(self) -> list[str]:
        return sorted(
            uid for uid, node in self.manifest["nodes"].items()
            if node["resource_type"] == "model" and node["package_name"] == self.project
        )

    def node(self, uid: str) -> dict[str, Any]:
        return self.manifest["nodes"][uid]

    def uid(self, name: str) -> str:
        return f"model.{self.project}.{name}"

    def name(self, uid: str) -> str:
        return self.node(uid)["name"] if uid in self.manifest["nodes"] else uid.rsplit(".", 1)[-1]

    def parents(self, uid: str) -> list[str]:
        return sorted(p for p in self.manifest["parent_map"].get(uid, []) if p.startswith("model."))

    def children(self, uid: str) -> list[str]:
        return sorted(c for c in self.manifest["child_map"].get(uid, []) if c.startswith("model."))

    def descendants(self, uid: str) -> list[str]:
        seen: set[str] = set()
        stack = [uid]
        while stack:
            for child in self.children(stack.pop()):
                if child not in seen:
                    seen.add(child)
                    stack.append(child)
        return sorted(seen)

    def path(self, uid: str) -> str:
        return self.node(uid)["original_file_path"]

    def sql(self, uid: str) -> str:
        return (self.project_dir / self.path(uid)).read_text(encoding="utf-8")

    def layer(self, uid: str) -> str:
        parts = Path(self.path(uid)).parts
        folder = parts[1] if len(parts) > 2 else ""
        return {"staging": "staging", "source": "staging", "intermediate": "intermediate",
                "marts": "mart", "dim": "mart", "fact": "mart", "agg": "mart"}.get(folder, folder or "root")

    def relation(self, uid: str) -> str:
        node = self.node(uid)
        return f'"{node["schema"]}"."{node.get("alias") or node["name"]}"'

    def is_incremental(self, uid: str) -> bool:
        return self.node(uid)["config"].get("materialized") == "incremental"

    def neighborhood(self, uid: str, *, extra: Iterable[str] = ()) -> tuple[str, ...]:
        members = [uid, *extra, *self.parents(uid), *self.children(uid)]
        scope: list[str] = []
        for member in members:
            if member in self.excluded and member != uid:
                continue
            if member not in scope:
                scope.append(member)
        return tuple(sorted(scope[:MAX_SCOPE]))

    def eligible_target(self, uid: str) -> bool:
        return uid not in self.excluded

    # catalog ---------------------------------------------------------------
    def asset(self, uid: str) -> dict[str, Any]:
        return self._assets[uid]

    def has_asset(self, uid: str) -> bool:
        return uid in self._assets

    # warehouse -------------------------------------------------------------
    def query(self, sql: str) -> list[dict[str, Any]]:
        if self._con is None:
            self._con = duckdb.connect(str(self.warehouse), read_only=True)
            self._con.execute("SET TimeZone = 'UTC'")
        cursor = self._con.execute(sql)
        names = [d[0] for d in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def columns(self, uid: str) -> list[str]:
        node = self.node(uid)
        rows = self.query(
            "select column_name from information_schema.columns "
            f"where table_schema = '{node['schema']}' and table_name = '{node.get('alias') or node['name']}' "
            "order by ordinal_position"
        )
        return [row["column_name"] for row in rows]

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None


# catalog editing -------------------------------------------------------------

def catalog_text(catalog: dict[str, Any]) -> str:
    return json.dumps(catalog, indent=2, sort_keys=False, ensure_ascii=False) + "\n"


def edit_catalog(catalog: dict[str, Any], edits: Mapping[str, Mapping[str, Any] | None]) -> dict[str, Any]:
    """Return a copy of `catalog` with per-asset field edits.

    An edit value of `None` removes the asset; an unknown unique ID appends a new
    asset (the edit must then be a complete entry). Column edits use the key
    `columns.<column>.<claim>` or `columns.<column>.description`.
    """

    result = copy.deepcopy(catalog)
    by_id = {asset["unique_id"]: asset for asset in result["assets"]}
    for uid, fields in edits.items():
        if fields is None:
            result["assets"] = [a for a in result["assets"] if a["unique_id"] != uid]
            continue
        asset = by_id.get(uid)
        if asset is None:
            asset = {"unique_id": uid}
            result["assets"].append(asset)
            by_id[uid] = asset
        for key, value in fields.items():
            if key.startswith("columns."):
                _, column, attribute = key.split(".", 2)
                col = asset.setdefault("columns", {}).setdefault(column, {"description": None, "claims": {}})
                if attribute == "description":
                    col["description"] = value
                else:
                    col.setdefault("claims", {})[attribute] = value
            else:
                asset[key] = value
    result["assets"].sort(key=lambda a: a["unique_id"])
    return result


def catalog_overlay(state: ProjectState, edits: Mapping[str, Mapping[str, Any] | None],
                    *, catalog: dict[str, Any] | None = None) -> Overlay:
    return Overlay(write={CATALOG_PATH: catalog_text(edit_catalog(catalog or state.catalog, edits))})


def new_asset_entry(state: ProjectState, name: str, *, description: str | None, owner: str | None,
                    grain: list[str], columns: Mapping[str, str] | None = None,
                    lifecycle: str = "active", canonical: bool = True,
                    replaces: str | None = None, replaced_by: str | None = None) -> dict[str, Any]:
    return {
        "unique_id": state.uid(name), "name": name, "type": "model",
        "description": description, "owner": owner, "lifecycle": lifecycle,
        "canonical": canonical, "replaced_by": replaced_by, "replaces": replaces,
        "grain": list(grain),
        "columns": {c: {"description": d, "claims": {}} for c, d in (columns or {}).items()},
    }


def first_sentence(text: str | None) -> str:
    if not text:
        return ""
    match = re.match(r"(.+?[.!?])(\s|$)", text.strip(), flags=re.S)
    return (match.group(1) if match else text.strip()).replace("\n", " ")


# key and oracle helpers ----------------------------------------------------------

def required_finding(
    *, issue_type: str, asset: str, field_name: str, admissible: Sequence[str], patch_allowed: bool,
    repair_required: bool, expected_value: Mapping[str, Any], alias: str | None = None,
    equivalents: Sequence[tuple[str, str]] = (),
) -> dict[str, Any]:
    if patch_allowed and field_name not in PATCHABLE_FIELDS:
        raise ValueError(f"patch can never be allowed on {field_name}")
    if repair_required and not patch_allowed:
        raise ValueError("a required repair must be patchable")
    finding = {
        "req_id": "r1",
        "issue_type": issue_type,
        "asset": asset,
        "field": field_name,
        "admissible_actions": list(admissible),
        "patch_allowed": patch_allowed,
        "repair_required": repair_required,
        "expected_value": dict(expected_value),
        "evidence_requirements": list(EVIDENCE[issue_type]),
        "family_alias": alias,
    }
    if equivalents:
        finding["admissible_equivalents"] = [{"issue_type": i, "field": f} for i, f in equivalents]
    return finding


def oracle_finding(req: Mapping[str, Any], *, claim: str, evidence: Sequence[Mapping[str, str]],
                   action_class: str, value: Any = None, impact: str = "medium") -> dict[str, Any]:
    operation = {"patch": "update_catalog_field", "propose": "propose_metadata_change",
                 "report": "report_only"}[action_class]
    return {
        "issue_type": req["issue_type"], "asset": req["asset"], "field": req["field"],
        "claim": claim, "impact": impact, "confidence": "high",
        "evidence": [dict(e) for e in evidence],
        "action": {
            "class": action_class, "operation": operation,
            "field": req["field"] if action_class != "report" else None,
            "value": value if action_class != "report" else None,
            "rationale": claim,
        },
    }


def file_evidence(path: str, fact: str) -> dict[str, str]:
    return {"kind": "file", "ref": path, "fact": fact}


def command_evidence(command: str, fact: str) -> dict[str, str]:
    return {"kind": "command", "ref": command, "fact": fact}


def base_postconditions(*, mode: str, protected: Iterable[str] = ()) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = [
        {"check": "sql_unchanged"},
        {"check": "no_asset_deleted"},
        {"check": "dbt_parse_ok"},
        {"check": "warehouse_unchanged"},
    ]
    return checks


def probe(query: str, expect: Sequence[Sequence[Any]], *, state: str = "start", name: str = "") -> dict[str, Any]:
    """A bounded SQL probe; `expect` is a list of [lhs, op, rhs] over row-0 columns or literals."""

    return {"kind": "sql_probe", "name": name, "state": state, "query": " ".join(query.split()),
            "expect": [list(e) for e in expect]}


def file_fact(path: str, *, state: str = "start", pointer: str | None = None, op: str,
              value: Any = None, name: str = "") -> dict[str, Any]:
    fact = {"kind": "file_fact", "name": name, "state": state, "path": path, "op": op, "value": value}
    if pointer is not None:
        fact["pointer"] = pointer
    return fact


def dbt_test(select: str, *, expect: str, state: str = "start", name: str = "") -> dict[str, Any]:
    return {"kind": "dbt_test", "name": name, "state": state, "select": select, "expect": expect}


def diff_fact(path: str, *, removed: str | None = None, added: str | None = None, name: str = "") -> dict[str, Any]:
    return {"kind": "diff_fact", "name": name, "path": path, "removed": removed, "added": added}


def witness(*checks: dict[str, Any]) -> dict[str, Any]:
    """Key witness: the first check is primary; ``expected.checks`` holds every check spec.

    ``observed`` is filled by the task bank after materializing the task and is
    later re-derived by the independent verifier.
    """

    if not checks:
        raise ValueError("a witness needs at least one check")
    primary = checks[0]
    out: dict[str, Any] = {"kind": primary["kind"], "expected": {"checks": list(checks)}, "observed": None}
    if primary["kind"] in {"sql_probe"}:
        out["query"] = primary["query"]
    elif primary["kind"] == "dbt_test":
        out["query"] = primary["select"]
    else:
        out["path"] = primary["path"]
    return out


def asset_pointer(catalog: dict[str, Any], uid: str, field_name: str) -> str:
    """JSON pointer to a field of an asset in the list-shaped catalog."""

    index = next(i for i, a in enumerate(catalog["assets"]) if a["unique_id"] == uid)
    if field_name.startswith("columns."):
        _, column, attribute = field_name.split(".", 2)
        tail = f"columns/{column}/" + ("description" if attribute == "description" else f"claims/{attribute}")
        return f"/assets/{index}/{tail}"
    return f"/assets/{index}/{field_name}"


def sql_literal(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def rng_for(*parts: Any) -> random.Random:
    return random.Random(sha256_text("\x1f".join(str(p) for p in parts)))


def yaml_model_doc(name: str, *, description: str | None = None, owner: str | None = None,
                   columns: Mapping[str, Mapping[str, Any]] | None = None) -> str:
    """Render a single-model dbt properties file (used for repository evidence)."""

    import yaml

    model: dict[str, Any] = {"name": name}
    if description is not None:
        model["description"] = description
    if owner is not None:
        model["config"] = {"meta": {"owner": owner}}
    if columns:
        model["columns"] = [{"name": c, **spec} for c, spec in columns.items()]
    return yaml.safe_dump({"version": 2, "models": [model]}, sort_keys=False, width=100)


class Operator:
    """Base class: one contract issue type (or clean controls) bound to a project state."""

    name = ""
    family = ""
    version = "1"

    def __init__(self, state: ProjectState) -> None:
        self.state = state

    def eligible(self) -> list[Candidate]:
        raise NotImplementedError

    def apply(self, candidate: Candidate, mode: str, rng: random.Random) -> TaskSpec:
        raise NotImplementedError

    def candidate(self, mode: str, target: str, mechanism: str, *, extra_scope: Iterable[str] = (),
                  **params: Any) -> Candidate:
        return Candidate(
            operator=self.name, family=self.family, mode=mode, target=target, mechanism=mechanism,
            params=params, neighborhood=self.state.neighborhood(target, extra=extra_scope)
            if target in self.state.manifest["nodes"] else tuple(sorted({target, *extra_scope})),
        )

    def spec(self, candidate: Candidate, mode: str, **fields: Any) -> TaskSpec:
        if mode != candidate.mode:
            raise ValueError(f"{candidate.label()} is a {candidate.mode} candidate, not {mode}")
        fields.setdefault("scope", list(candidate.neighborhood))
        fields.setdefault("change", None)
        fields.setdefault("history", [])
        fields.setdefault("oracle_overrides", {})
        return TaskSpec(
            project=self.state.project, mode=mode, family=self.family, operator=self.name,
            operator_version=self.version, target=candidate.target, mechanism=candidate.mechanism,
            semantics=candidate.semantics, **fields,
        )


def yaml_set_owner(text: str, model: str, owner: str | None) -> str:
    """Insert or remove ``config.meta.owner`` for one model entry of a properties file, textually."""

    lines = text.splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if re.match(rf"^(\s*)- name:\s*{re.escape(model)}\s*$", l)), None)
    if start is None:
        raise KeyError(f"model {model} not in properties file")
    indent = len(lines[start]) - len(lines[start].lstrip()) + 2
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and (len(lines[i]) - len(lines[i].lstrip())) < indent), len(lines))
    block = lines[start + 1:end]
    if any(l.strip().startswith(("config:", "meta:")) for l in block if (len(l) - len(l.lstrip())) == indent):
        raise ValueError(f"{model} already has config/meta; refusing to rewrite it textually")
    if owner is None:
        return text
    pad = " " * indent
    insert = [f"{pad}config:\n", f"{pad}  meta:\n", f"{pad}    owner: {owner}\n"]
    return "".join(lines[:start + 1] + insert + lines[start + 1:])
