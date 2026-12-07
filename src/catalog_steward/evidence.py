"""Bounded, provenance-preserving evidence access for catalog episodes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import threading
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Iterable

import duckdb
import sqlglot
from sqlglot import exp
import yaml

from catalog_steward.ade.catalog import Catalog, is_v2
from catalog_steward.config import REPO_ROOT
from catalog_steward.contract import load_contract
from catalog_steward.episodes import EpisodeWorkspace, reset_episode
from catalog_steward.tools import ToolSpec

_REF = re.compile(r"\{\{\s*ref\(['\"]([^'\"]+)['\"]\)\s*\}\}")
_SOURCE = re.compile(
    r"\{\{\s*source\(['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\)\s*\}\}"
)


# Stable stand-ins for run-specific absolute paths. dbt writes the workspace path
# into its artifacts; the real path varies per run and must never reach a model.
WORKSPACE_PLACEHOLDER = "/workspace"
REPO_PLACEHOLDER = "/repo"
VOLATILE_PLACEHOLDER = "<normalized>"
# dbt artifact fields that change on every invocation without carrying hygiene
# information (timestamps, timings, invocation and anonymous-user IDs).
VOLATILE_DBT_KEYS = frozenset(
    {
        "_invocation_id",
        "completed_at",
        "created_at",
        "elapsed",
        "elapsed_time",
        "execution_time",
        "generated_at",
        "invocation_id",
        "invocation_started_at",
        "load_all_elapsed",
        "read_files_elapsed",
        "run_started_at",
        "started_at",
        "user_id",
    }
)
DUCKDB_CONFIG = {"enable_external_access": False}
LAYOUT_V1 = "v1"
LAYOUT_V2 = "v2"
MAX_COUNTEREXAMPLES = 5
DEFAULT_COUNTEREXAMPLES = 20
PROBE_FULL = "full"
PROBE_SAMPLE = "sample"
PROBE_TIMEOUT_SECONDS = 30.0
PROBE_MEMORY_LIMIT = "2GB"
MAX_PROFILE_VALUES = 10
LINEAGE_RESOURCE_TYPES = frozenset({"model", "source", "seed", "snapshot", "exposure", "metric", "semantic_model"})


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _sql_literal(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return "'" + str(value).replace("'", "''") + "'"


def stabilize_dbt_artifact(value: Any) -> Any:
    """Replace per-invocation dbt fields with a constant, keeping structure."""

    if isinstance(value, dict):
        return {
            key: VOLATILE_PLACEHOLDER if key in VOLATILE_DBT_KEYS else stabilize_dbt_artifact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [stabilize_dbt_artifact(item) for item in value]
    return value


class RedactedError(Exception):
    """A tool failure whose message had run-specific paths removed."""

    def __init__(self, display_type: str, message: str) -> None:
        super().__init__(message)
        self.display_type = display_type


@dataclass(frozen=True)
class EvidenceItem:
    id: str
    kind: str
    asset: str | None
    source: str
    content: Any

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=str))


def _evidence_id(kind: str, asset: str | None, source: str, content: Any) -> str:
    payload = json.dumps(
        {"kind": kind, "asset": asset, "source": source, "content": _jsonable(content)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"ev_{kind}_{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]}"


def _object_schema(properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


_YAML_SECTIONS = {"model": "models", "seed": "seeds", "snapshot": "snapshots", "source": "sources"}


def yaml_entry(text: str, node: dict[str, Any]) -> tuple[dict[str, Any] | None, int | None]:
    """Find a node's entry in a dbt properties YAML and its 1-based line."""

    section = _YAML_SECTIONS.get(node.get("resource_type", ""))
    root = yaml.compose(text)
    if section is None or not isinstance(root, yaml.MappingNode):
        return None, None
    document = yaml.safe_load(text) or {}

    def find(sequence_node: Any, items: list[Any], name: str) -> tuple[int | None, Any, Any]:
        if not isinstance(sequence_node, yaml.SequenceNode):
            return None, None, None
        for index, item in enumerate(sequence_node.value):
            if not isinstance(item, yaml.MappingNode):
                continue
            for key, value in item.value:
                if key.value == "name" and getattr(value, "value", None) == name:
                    return index, item, items[index]
        return None, None, None

    for key, value in root.value:
        if key.value != section:
            continue
        if section != "sources":
            _, item, entry = find(value, document.get(section) or [], node["name"])
            if item is not None:
                return entry, item.start_mark.line + 1
            continue
        index, source_item, source_entry = find(value, document.get(section) or [], node.get("source_name"))
        if source_item is None:
            continue
        for source_key, tables in source_item.value:
            if source_key.value == "tables":
                _, item, entry = find(tables, source_entry.get("tables") or [], node["name"])
                if item is not None:
                    return entry, item.start_mark.line + 1
    return None, None


def _scope_name(select: exp.Select, top: exp.Expression) -> str:
    cte = select.find_ancestor(exp.CTE)
    name = cte.alias if cte is not None else "final"
    owner = cte.this if cte is not None else top
    if select is not owner:
        subquery = select.parent if isinstance(select.parent, exp.Subquery) else None
        alias = subquery.alias if subquery is not None else ""
        name += f"/subquery:{alias}" if alias else "/subquery"
    return name


def _relation_ref(table: exp.Table, relations: dict[tuple[str, str], str], ctes: set[str]) -> str:
    if not table.db and table.name.lower() in ctes:
        return table.name
    return relations.get(((table.db or "main").lower(), table.name.lower()), table.sql(dialect="duckdb"))


def _own(node: exp.Expression, select: exp.Select) -> bool:
    return node.find_ancestor(exp.Select) is select


def parsed_sql_facts(tree: exp.Expression, relations: dict[tuple[str, str], str]) -> dict[str, Any]:
    """Technical facts from compiled SQL, tagged with the CTE/subquery scope they occur in.

    Table references resolve to manifest unique IDs through `relations`
    (keyed by lowercase schema and identifier); CTE references keep their name.
    """

    ctes = [cte.alias for cte in tree.find_all(exp.CTE)]
    cte_names = {name.lower() for name in ctes}
    top = tree
    sources = sorted(
        {
            _relation_ref(table, relations, cte_names)
            for table in tree.find_all(exp.Table)
            if table.db or table.name.lower() not in cte_names
        }
    )
    filters: list[dict[str, Any]] = []
    joins: list[dict[str, Any]] = []
    aggregations: list[dict[str, Any]] = []
    windows: list[dict[str, Any]] = []
    groupings: list[dict[str, Any]] = []
    scopes: list[dict[str, Any]] = []
    final: dict[str, Any] = {"columns": [], "group_by": [], "distinct": False}
    for select in tree.find_all(exp.Select):
        scope = _scope_name(select, top)
        names = list(select.named_selects)
        source = select.args.get("from_")
        relation = None
        if source is not None and isinstance(source.this, exp.Table):
            relation = _relation_ref(source.this, relations, cte_names)
        elif source is not None:
            relation = source.this.alias or "subquery"
        scopes.append({"scope": scope, "from": relation, "columns": names})
        for clause in ("where", "having", "qualify"):
            value = select.args.get(clause)
            if value is not None:
                filters.append({"scope": scope, "clause": clause, "predicate": value.this.sql(dialect="duckdb")})
        for join in select.args.get("joins") or []:
            target = join.this
            joins.append(
                {
                    "scope": scope,
                    "relation": _relation_ref(target, relations, cte_names) if isinstance(target, exp.Table) else (target.alias or "subquery"),
                    "alias": target.alias or None,
                    "kind": " ".join(part for part in (join.side, join.kind) if part).lower() or "inner",
                    "on": join.args["on"].sql(dialect="duckdb") if join.args.get("on") else None,
                    "using": [item.name for item in join.args.get("using") or []] or None,
                }
            )
        group = select.args.get("group")
        group_by: list[str] = []
        if group is not None:
            for item in group.expressions:
                if isinstance(item, exp.Literal) and item.is_int and 0 < int(item.this) <= len(names):
                    group_by.append(names[int(item.this) - 1])
                else:
                    group_by.append(item.sql(dialect="duckdb"))
            groupings.append({"scope": scope, "group_by": group_by})
        for window in select.find_all(exp.Window):
            if not _own(window, select):
                continue
            order = window.args.get("order")
            windows.append(
                {
                    "scope": scope,
                    "function": window.this.sql(dialect="duckdb"),
                    "partition_by": [item.sql(dialect="duckdb") for item in window.args.get("partition_by") or []],
                    "order_by": order.sql(dialect="duckdb") if order is not None else None,
                }
            )
        for aggregate in select.find_all(exp.AggFunc):
            if _own(aggregate, select) and aggregate.find_ancestor(exp.Window) is None:
                aggregations.append({"scope": scope, "expression": aggregate.sql(dialect="duckdb")})
        if scope == "final":
            final = {"columns": names, "group_by": group_by, "distinct": bool(select.args.get("distinct"))}
    return {
        "sources": sources,
        "ctes": ctes,
        "scopes": scopes,
        "filters": filters,
        "joins": joins,
        "aggregations": aggregations,
        "windows": windows,
        "group_by": final["group_by"],
        "grain_candidates": final["group_by"],
        "groupings": groupings,
        "distinct": final["distinct"],
        "output_columns": final["columns"],
    }


class EvidenceStore:
    def __init__(
        self,
        workspace: EpisodeWorkspace,
        *,
        contract: dict[str, Any] | None = None,
        layout: str | None = None,
    ) -> None:
        self.workspace = workspace
        self.contract = contract or load_contract()
        self._items: dict[str, EvidenceItem] = {}
        if layout not in {None, LAYOUT_V1, LAYOUT_V2}:
            raise ValueError(f"unknown evidence layout: {layout}")
        self.layout = layout or self._detect_layout()
        self._manifest_cache: tuple[tuple[int, int], dict[str, Any]] | None = None
        self.probe_timeout_s = PROBE_TIMEOUT_SECONDS
        replacements: dict[str, str] = {}
        for path, placeholder in ((REPO_ROOT, REPO_PLACEHOLDER), (workspace.root, WORKSPACE_PLACEHOLDER)):
            for variant in {str(path), os.path.abspath(path), str(Path(path).resolve())}:
                replacements[variant.rstrip(os.sep)] = placeholder
        # Longest first, so a workspace inside the repository maps to the workspace placeholder.
        self._replacements = sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True)

    def _detect_layout(self) -> str:
        """v1 for the midway name-keyed catalog; v2 for catalog 2.0 or no catalog."""

        catalog_path = self.workspace.project_dir / "catalog/catalog.json"
        if not catalog_path.exists():
            return LAYOUT_V2
        try:
            document = json.loads(catalog_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return LAYOUT_V1
        return LAYOUT_V2 if is_v2(document) else LAYOUT_V1

    @property
    def v2(self) -> bool:
        return self.layout == LAYOUT_V2

    def redact(self, value: Any) -> Any:
        """Replace run-specific absolute paths in strings, lists, and dict values."""

        if isinstance(value, str):
            for original, placeholder in self._replacements:
                value = value.replace(original, placeholder)
            return value
        if isinstance(value, dict):
            return {key: self.redact(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.redact(item) for item in value]
        return value

    def guarded(self, handler):
        """Wrap a tool handler so failure messages cannot expose workspace paths."""

        def run(**arguments: Any) -> Any:
            try:
                return handler(**arguments)
            except Exception as exc:
                raise RedactedError(type(exc).__name__, self.redact(str(exc))) from exc

        return run

    def _project_text(self, path: Path) -> str:
        """Read a project file as the model sees it: stable paths and dbt fields."""

        text = self.redact(path.read_text(encoding="utf-8"))
        relative = path.resolve().relative_to(self.workspace.project_dir.resolve())
        if relative.parts and relative.parts[0] == "target" and path.suffix == ".json":
            try:
                document = json.loads(text)
            except json.JSONDecodeError:
                return text
            text = json.dumps(stabilize_dbt_artifact(document), indent=2) + "\n"
        return text

    @property
    def items(self) -> list[EvidenceItem]:
        return list(self._items.values())

    def external_evidence(
        self,
        kind: str,
        *,
        source: Path | str,
        content: Any,
        asset: str | None = None,
    ) -> EvidenceItem:
        """Record bounded evidence produced by a baseline command or checker."""

        return self._record(kind, asset, source, content)

    def _record(self, kind: str, asset: str | None, source: Path | str, content: Any) -> EvidenceItem:
        source_text = self.redact(self._source_pointer(source))
        normalized = self.redact(_jsonable(content))
        item = EvidenceItem(
            id=_evidence_id(kind, asset, source_text, normalized),
            kind=kind,
            asset=asset,
            source=source_text,
            content=normalized,
        )
        self._items[item.id] = item
        return item

    def _source_pointer(self, source: Path | str) -> str:
        if not isinstance(source, Path):
            return source
        resolved = source.resolve()
        for root, prefix in (
            (self.workspace.project_dir.resolve(), "project"),
            (self.workspace.root.resolve(), "episode"),
        ):
            if resolved.is_relative_to(root):
                return f"{prefix}/{resolved.relative_to(root)}"
        return str(resolved)

    def catalog_metadata(self, asset: str) -> EvidenceItem:
        if self.v2:
            return self._catalog_metadata_v2(asset)
        catalog_path = self.workspace.project_dir / "catalog/catalog.json"
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        assets = {entry["name"]: dict(entry) for entry in catalog["assets"]}
        override_path = self.workspace.project_dir / "catalog/overrides.json"
        sources = [self._source_pointer(catalog_path)]
        if override_path.exists():
            overrides = json.loads(override_path.read_text(encoding="utf-8"))
            for name, override in overrides.get("assets", {}).items():
                assets.setdefault(name, {"name": name}).update(override)
            sources.append(self._source_pointer(override_path))
        if asset not in assets:
            content = {"present": False, "asset": asset}
        else:
            content = {"present": True, **assets[asset]}
        return self._record("catalog_metadata", asset, "+".join(sources), content)

    def dbt_schema(self, asset: str) -> EvidenceItem:
        if self.v2:
            return self._dbt_schema_v2(asset)
        matches: list[tuple[Path, dict[str, Any]]] = []
        for path in sorted((self.workspace.project_dir / "models").rglob("*.y*ml")):
            document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            for model in document.get("models", []):
                if model.get("name") == asset:
                    matches.append((path, model))
        if len(matches) > 1:
            raise ValueError(f"multiple schema definitions found for {asset}")
        if not matches:
            return self._record(
                "dbt_schema",
                asset,
                "project/models/**/*.yml",
                {"present": False, "asset": asset},
            )
        path, model = matches[0]
        return self._record("dbt_schema", asset, path, {"present": True, **model})

    def sql_facts(self, asset: str) -> EvidenceItem:
        if self.v2:
            return self._sql_facts_v2(asset)
        path = self.workspace.project_dir / "models" / f"{asset}.sql"
        if not path.exists():
            raise KeyError(f"no SQL model named {asset}")
        raw = path.read_text(encoding="utf-8")
        rendered = _SOURCE.sub(lambda match: f"{match.group(1)}__{match.group(2)}", raw)
        rendered = _REF.sub(lambda match: match.group(1), rendered)
        try:
            tree = sqlglot.parse_one(rendered, read="duckdb")
        except sqlglot.errors.ParseError as exc:
            raise ValueError(f"could not parse SQL for {asset}: {exc}") from exc

        where = tree.args.get("where")
        group = tree.args.get("group")
        joins = []
        for join in tree.find_all(exp.Join):
            relation = join.this.name if isinstance(join.this, exp.Table) else join.this.sql(dialect="duckdb")
            alias = join.this.alias if isinstance(join.this, exp.Table) else ""
            joins.append(
                {
                    "relation": relation,
                    "alias": alias or None,
                    "kind": join.args.get("kind") or "inner",
                    "on": join.args.get("on").sql(dialect="duckdb") if join.args.get("on") else None,
                }
            )
        aggregates = sorted(
            {node.sql(dialect="duckdb") for node in tree.find_all(exp.AggFunc)}
        )
        group_by = [item.sql(dialect="duckdb") for item in group.expressions] if group else []
        content = {
            "sources": sorted({table.name for table in tree.find_all(exp.Table)}),
            "filters": [where.this.sql(dialect="duckdb")] if where else [],
            "joins": joins,
            "aggregations": aggregates,
            "group_by": group_by,
            "grain_candidates": group_by,
            "select_expressions": [item.sql(dialect="duckdb") for item in tree.expressions],
        }
        return self._record("parsed_sql_facts", asset, path, content)

    def model_sql(self, asset: str, *, compiled: bool = False) -> EvidenceItem:
        if self.v2 or compiled:
            return self._model_sql_v2(asset, compiled=compiled)
        path = self.workspace.project_dir / "models" / f"{asset}.sql"
        if not path.exists():
            raise KeyError(f"no SQL model named {asset}")
        return self._record("dbt_model_sql", asset, path, {"sql": path.read_text(encoding="utf-8")})

    def manifest_node(self, asset: str) -> EvidenceItem:
        if self.v2:
            unique_id, node = self.resolve_node(asset)
            return self._record("dbt_manifest", unique_id, self._manifest_path, stabilize_dbt_artifact(node))
        manifest_path = self.workspace.project_dir / "target/manifest.json"
        manifest = self._manifest(manifest_path)
        node = stabilize_dbt_artifact(self._node_by_name(manifest, asset))
        return self._record("dbt_manifest", asset, manifest_path, node)

    def lineage(self, asset: str, *, direction: str = "both", max_hops: int = 1) -> EvidenceItem:
        limit = int(self.contract["scope"]["max_lineage_hops"])
        if direction not in {"upstream", "downstream", "both"}:
            raise ValueError("direction must be upstream, downstream, or both")
        if max_hops < 0 or max_hops > limit:
            raise ValueError(f"max_hops must be between 0 and {limit}")
        if self.v2:
            return self._lineage_v2(asset, direction=direction, max_hops=max_hops)
        manifest_path = self.workspace.project_dir / "target/manifest.json"
        manifest = self._manifest(manifest_path)
        nodes = {**manifest.get("nodes", {}), **manifest.get("sources", {})}
        start_id, _ = self._node_entry_by_name(manifest, asset)
        upstream = {node_id: list(node.get("depends_on", {}).get("nodes", [])) for node_id, node in nodes.items()}
        downstream: dict[str, list[str]] = {node_id: [] for node_id in nodes}
        for node_id, parents in upstream.items():
            for parent in parents:
                if parent in downstream:
                    downstream[parent].append(node_id)

        def walk(edges: dict[str, list[str]]) -> list[dict[str, Any]]:
            seen = {start_id}
            frontier = [(start_id, 0)]
            found: list[dict[str, Any]] = []
            while frontier:
                current, distance = frontier.pop(0)
                if distance >= max_hops:
                    continue
                for neighbor in sorted(edges.get(current, [])):
                    if neighbor in seen or neighbor not in nodes:
                        continue
                    seen.add(neighbor)
                    node = nodes[neighbor]
                    found.append(
                        {
                            "name": node.get("name"),
                            "resource_type": node.get("resource_type"),
                            "distance": distance + 1,
                        }
                    )
                    frontier.append((neighbor, distance + 1))
            return found

        content: dict[str, Any] = {"max_hops": max_hops}
        if direction in {"upstream", "both"}:
            content["upstream"] = walk(upstream)
        if direction in {"downstream", "both"}:
            content["downstream"] = walk(downstream)
        return self._record("lineage", asset, manifest_path, content)

    def profile_model(self, asset: str, *, columns: list[str] | None = None) -> EvidenceItem:
        if self.v2:
            return self._profile_model_v2(asset, columns=columns)
        manifest_path = self.workspace.project_dir / "target/manifest.json"
        manifest = self._manifest(manifest_path)
        self._node_by_name(manifest, asset)
        if not self.workspace.warehouse_path.exists():
            raise FileNotFoundError("episode warehouse is missing; reset with build=True")
        relation = f'"main"."{asset.replace(chr(34), chr(34) * 2)}"'
        limit = int(self.contract["scope"]["max_probe_rows"])
        with duckdb.connect(
            str(self.workspace.warehouse_path), read_only=True, config=DUCKDB_CONFIG
        ) as connection:
            described = connection.execute(f"describe select * from {relation}").fetchall()
            types = {str(row[0]): str(row[1]) for row in described}
            selected = columns or list(types)
            unknown = sorted(set(selected) - set(types))
            if unknown:
                raise KeyError(f"unknown columns for {asset}: {unknown}")
            sampled_rows = int(
                connection.execute(
                    f"select count(*) from (select * from {relation} limit {limit})"
                ).fetchone()[0]
            )
            metrics: dict[str, Any] = {}
            for column in selected[:20]:
                quoted = '"' + column.replace('"', '""') + '"'
                nulls, distinct = connection.execute(
                    "with sample as "
                    f"(select * from {relation} limit {limit}) "
                    f"select count(*) filter (where {quoted} is null), count(distinct {quoted}) from sample"
                ).fetchone()
                entry: dict[str, Any] = {
                    "type": types[column],
                    "null_count": int(nulls),
                    "distinct_count": int(distinct),
                    "duplicate_count": max(sampled_rows - int(nulls) - int(distinct), 0),
                }
                if any(token in types[column].upper() for token in ("DATE", "TIME")):
                    minimum, maximum = connection.execute(
                        "with sample as "
                        f"(select * from {relation} limit {limit}) "
                        f"select min({quoted}), max({quoted}) from sample"
                    ).fetchone()
                    entry["min"] = minimum
                    entry["max"] = maximum
                metrics[column] = entry
        content = {
            "sampled_rows": sampled_rows,
            "sample_limit": limit,
            "at_sample_limit": sampled_rows == limit,
            "columns": metrics,
        }
        return self._record("bounded_data_profile", asset, self.workspace.warehouse_path, content)

    def change_diff(self) -> EvidenceItem:
        return self._record(
            "repository_diff_or_history",
            None,
            self.workspace.diff_path,
            {"diff": self.workspace.diff_path.read_text(encoding="utf-8")},
        )

    def project_file(self, relative_path: str, *, max_bytes: int = 50_000) -> EvidenceItem:
        path = (self.workspace.project_dir / relative_path).resolve()
        if not path.is_relative_to(self.workspace.project_dir.resolve()):
            raise ValueError("project file path escapes the episode project")
        if not path.is_file():
            raise FileNotFoundError(relative_path)
        if path.stat().st_size > max_bytes:
            raise ValueError(f"project file exceeds {max_bytes} bytes")
        text = self._project_text(path)
        if len(text.encode("utf-8")) > max_bytes:
            raise ValueError(f"project file exceeds {max_bytes} bytes")
        return self._record(
            "project_file",
            None,
            path,
            {"path": relative_path, "text": text},
        )

    def project_listing(self, *, max_files: int = 250) -> EvidenceItem:
        files = []
        for path in sorted(item for item in self.workspace.project_dir.rglob("*") if item.is_file()):
            if any(part in {"logs", "dbt_packages"} for part in path.parts):
                continue
            files.append(
                {
                    "path": str(path.relative_to(self.workspace.project_dir)),
                    "bytes": self._listed_size(path),
                }
            )
            if len(files) >= max_files:
                break
        return self._record(
            "project_listing",
            None,
            self.workspace.project_dir,
            {"files": files, "max_files": max_files, "at_limit": len(files) == max_files},
        )

    def _listed_size(self, path: Path) -> int | None:
        """Size of a file as read_file would return it; None for binary files.

        Generated dbt files embed paths, timestamps, and IDs, so their raw sizes
        change between otherwise identical runs.
        """

        try:
            return len(self._project_text(path).encode("utf-8"))
        except UnicodeDecodeError:
            return None

    def raw_query(self, sql: str, *, max_rows: int = 200) -> EvidenceItem:
        if not self.workspace.warehouse_path.exists():
            raise FileNotFoundError("episode warehouse is missing; reset with build=True")
        contract_limit = int(self.contract["scope"]["max_probe_rows"])
        if max_rows <= 0 or max_rows > contract_limit:
            raise ValueError(f"max_rows must be between 1 and {contract_limit}")
        try:
            tree = sqlglot.parse_one(sql, read="duckdb")
        except sqlglot.errors.ParseError as exc:
            raise ValueError(f"invalid SQL: {exc}") from exc
        forbidden = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Command)
        if isinstance(tree, forbidden) or any(tree.find_all(*forbidden)):
            raise ValueError("only read-only SELECT queries are allowed")
        if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)):
            raise ValueError("only read-only SELECT queries are allowed")
        bounded_sql = f"select * from ({tree.sql(dialect='duckdb')}) as raw_query limit {max_rows}"
        # External access is off so SQL cannot read files (for example the episode
        # manifest or workspace labels) through DuckDB's file readers.
        with duckdb.connect(
            str(self.workspace.warehouse_path), read_only=True, config=DUCKDB_CONFIG
        ) as connection:
            cursor = connection.execute(bounded_sql)
            columns = [description[0] for description in cursor.description]
            rows = cursor.fetchall()
        content = {
            "sql": tree.sql(dialect="duckdb"),
            "columns": columns,
            "rows": rows,
            "max_rows": max_rows,
            "at_limit": len(rows) == max_rows,
        }
        return self._record("raw_query", None, self.workspace.warehouse_path, content)

    @property
    def _manifest_path(self) -> Path:
        return self.workspace.project_dir / "target/manifest.json"

    def manifest(self) -> dict[str, Any]:
        """The project's dbt manifest, reloaded when the file changes."""

        path = self._manifest_path
        if not path.exists():
            raise FileNotFoundError("dbt manifest is missing; build or parse the project first")
        stat = path.stat()
        key = (stat.st_mtime_ns, stat.st_size)
        if self._manifest_cache is None or self._manifest_cache[0] != key:
            self._manifest_cache = (key, json.loads(path.read_text(encoding="utf-8")))
        return self._manifest_cache[1]

    def resolve_node(self, asset: str) -> tuple[str, dict[str, Any]]:
        """Resolve a manifest unique ID or an unambiguous bare name to its node.

        Names resolve to models first, then seeds/snapshots, then sources, then
        model aliases; an ambiguous or unknown name raises KeyError.
        """

        manifest = self.manifest()
        nodes = manifest.get("nodes", {})
        sources = manifest.get("sources", {})
        if asset in nodes:
            return asset, nodes[asset]
        if asset in sources:
            return asset, sources[asset]
        tiers = (
            [(key, node) for key, node in nodes.items() if node.get("resource_type") == "model" and node.get("name") == asset],
            [(key, node) for key, node in nodes.items() if node.get("resource_type") in {"seed", "snapshot"} and node.get("name") == asset],
            [(key, node) for key, node in sources.items() if node.get("name") == asset],
            [(key, node) for key, node in nodes.items() if node.get("resource_type") == "model" and node.get("alias") == asset],
        )
        for matches in tiers:
            if len(matches) == 1:
                return matches[0]
            if len(matches) > 1:
                raise KeyError(f"ambiguous asset name {asset}: {sorted(key for key, _ in matches)}")
        raise KeyError(f"no manifest node for {asset}")

    def resolve(self, asset: str) -> str:
        return self.resolve_node(asset)[0]

    def _label(self, asset: str, unique_id: str) -> str:
        return unique_id if self.v2 else asset

    @staticmethod
    def node_relation(node: dict[str, Any]) -> str:
        """Schema-qualified relation for a node in the opened warehouse (database omitted)."""

        if node.get("resource_type") not in {"model", "seed", "snapshot", "source"}:
            raise ValueError(f"{node.get('unique_id')} is not a warehouse relation")
        if node.get("resource_type") == "source":
            identifier = node.get("identifier") or node["name"]
        else:
            identifier = node.get("alias") or node["name"]
        return f"{_quote(node.get('schema') or 'main')}.{_quote(identifier)}"

    def _relation_target(self, asset: str) -> tuple[str, str]:
        if self.v2:
            unique_id, node = self.resolve_node(asset)
            return unique_id, self.node_relation(node)
        self._node_by_name(self._manifest(self._manifest_path), asset)
        return asset, f'"main".{_quote(asset)}'

    def _connect(self) -> duckdb.DuckDBPyConnection:
        if not self.workspace.warehouse_path.exists():
            raise FileNotFoundError("warehouse is missing; build the project first")
        connection = duckdb.connect(str(self.workspace.warehouse_path), read_only=True, config=DUCKDB_CONFIG)
        connection.execute("set TimeZone = 'UTC'")
        return connection

    @staticmethod
    def _column_types(connection: duckdb.DuckDBPyConnection, relation: str) -> dict[str, str]:
        described = connection.execute(f"describe select * from {relation}").fetchall()
        return {str(row[0]): str(row[1]) for row in described}

    def _catalog_metadata_v2(self, asset: str) -> EvidenceItem:
        catalog_path = self.workspace.project_dir / "catalog/catalog.json"
        override_path = self.workspace.project_dir / "catalog/overrides.json"
        sources = [self._source_pointer(catalog_path)]
        if not catalog_path.exists():
            return self._record("catalog_metadata", asset, sources[0], {"present": False, "asset": asset, "catalog_present": False})
        overrides = None
        if override_path.exists():
            overrides = json.loads(override_path.read_text(encoding="utf-8"))
            sources.append(self._source_pointer(override_path))
        catalog = Catalog.from_documents(json.loads(catalog_path.read_text(encoding="utf-8")), overrides)
        unique_id = catalog.resolve(asset)
        label = asset
        if unique_id is None:
            try:
                label = self.resolve(asset)
            except (FileNotFoundError, KeyError):
                label = asset
            unique_id = label if label in catalog.assets else None
        if unique_id is None:
            content: dict[str, Any] = {"present": False, "asset": label}
        else:
            label = unique_id
            content = {"present": True, **catalog.assets[unique_id]}
        return self._record("catalog_metadata", label, "+".join(sources), content)

    def declared_tests(self, asset: str) -> list[dict[str, Any]]:
        """dbt tests attached to an asset in the manifest, without compiled SQL."""

        unique_id, _ = self.resolve_node(asset)
        tests = []
        for key, node in sorted(self.manifest().get("nodes", {}).items()):
            if node.get("resource_type") != "test" or node.get("attached_node") != unique_id:
                continue
            metadata = node.get("test_metadata") or {}
            kwargs = {
                name: value
                for name, value in (metadata.get("kwargs") or {}).items()
                if name not in {"model", "column_name"}
            }
            tests.append(
                {
                    "unique_id": key,
                    "test": metadata.get("name") or node.get("name"),
                    "namespace": metadata.get("namespace"),
                    "column_name": node.get("column_name"),
                    "kwargs": kwargs,
                    "severity": (node.get("config") or {}).get("severity"),
                    "where": (node.get("config") or {}).get("where"),
                    "path": node.get("original_file_path"),
                }
            )
        return tests

    def _dbt_schema_v2(self, asset: str) -> EvidenceItem:
        unique_id, node = self.resolve_node(asset)
        tests = self.declared_tests(unique_id)
        if node.get("resource_type") == "source":
            relative = node.get("original_file_path")
        else:
            patch = node.get("patch_path")
            relative = patch.split("://", 1)[-1] if patch else None
        if not relative or not (self.workspace.project_dir / relative).is_file():
            return self._record(
                "dbt_schema",
                unique_id,
                "project/models/**/*.yml",
                {"present": False, "asset": unique_id, "declared_tests": tests},
            )
        path = self.workspace.project_dir / relative
        text = path.read_text(encoding="utf-8")
        entry, line = yaml_entry(text, node)
        if entry is None:
            content = {"present": False, "asset": unique_id, "path": relative, "declared_tests": tests}
        else:
            content = {"present": True, **entry, "asset": unique_id, "path": relative, "line": line, "declared_tests": tests}
        return self._record("dbt_schema", unique_id, path, content)

    def _compiled_sql(self, asset: str) -> tuple[str, dict[str, Any], Path, str]:
        unique_id, node = self.resolve_node(asset)
        relative = node.get("original_file_path")
        if node.get("resource_type") != "model" or not relative:
            raise KeyError(f"{unique_id} is not a SQL model")
        path = self.workspace.project_dir / "target/compiled" / node["package_name"] / relative
        if path.is_file():
            return unique_id, node, path, path.read_text(encoding="utf-8")
        if node.get("compiled_code"):
            return unique_id, node, self._manifest_path, node["compiled_code"]
        raise FileNotFoundError(f"compiled SQL is missing for {unique_id}; run dbt compile")

    def _model_sql_v2(self, asset: str, *, compiled: bool) -> EvidenceItem:
        if compiled:
            unique_id, node, path, sql = self._compiled_sql(asset)
            content = {"path": node["original_file_path"], "compiled": True, "sql": sql}
            return self._record("dbt_model_sql", self._label(asset, unique_id), path, content)
        unique_id, node = self.resolve_node(asset)
        relative = node.get("original_file_path")
        if node.get("resource_type") != "model" or not relative:
            raise KeyError(f"{unique_id} is not a SQL model")
        path = self.workspace.project_dir / relative
        if not path.is_file():
            raise KeyError(f"no SQL file for {unique_id} at {relative}")
        content = {"path": relative, "sql": path.read_text(encoding="utf-8")}
        return self._record("dbt_model_sql", unique_id, path, content)

    def _relation_index(self) -> dict[tuple[str, str], str]:
        index: dict[tuple[str, str], str] = {}
        manifest = self.manifest()
        for key, node in {**manifest.get("nodes", {}), **manifest.get("sources", {})}.items():
            if node.get("resource_type") not in {"model", "seed", "snapshot", "source"}:
                continue
            identifier = node.get("identifier") if node.get("resource_type") == "source" else node.get("alias")
            index[((node.get("schema") or "main").lower(), (identifier or node["name"]).lower())] = key
        return index

    def _sql_facts_v2(self, asset: str) -> EvidenceItem:
        unique_id, node, path, sql = self._compiled_sql(asset)
        try:
            tree = sqlglot.parse_one(sql, read="duckdb")
        except sqlglot.errors.ParseError as exc:
            raise ValueError(f"could not parse compiled SQL for {unique_id}: {exc}") from exc
        content = parsed_sql_facts(tree, self._relation_index())
        config = node.get("config") or {}
        content = {
            "path": node["original_file_path"],
            "compiled": True,
            "materialized": config.get("materialized"),
            "unique_key": config.get("unique_key"),
            **content,
        }
        return self._record("parsed_sql_facts", unique_id, path, content)

    def _lineage_v2(self, asset: str, *, direction: str, max_hops: int) -> EvidenceItem:
        manifest = self.manifest()
        start_id, _ = self.resolve_node(asset)
        nodes = {
            key: node
            for collection in ("nodes", "sources", "exposures", "metrics", "semantic_models")
            for key, node in manifest.get(collection, {}).items()
            if node.get("resource_type") in LINEAGE_RESOURCE_TYPES
        }
        upstream = {key: [p for p in node.get("depends_on", {}).get("nodes", []) if p in nodes] for key, node in nodes.items()}
        downstream: dict[str, list[str]] = {key: [] for key in nodes}
        for key, parents in upstream.items():
            for parent in parents:
                downstream[parent].append(key)

        def walk(edges: dict[str, list[str]]) -> list[dict[str, Any]]:
            seen = {start_id}
            frontier = [(start_id, 0)]
            found: list[dict[str, Any]] = []
            while frontier:
                current, distance = frontier.pop(0)
                if distance >= max_hops:
                    continue
                for neighbor in sorted(set(edges.get(current, []))):
                    if neighbor in seen:
                        continue
                    seen.add(neighbor)
                    node = nodes[neighbor]
                    found.append(
                        {
                            "unique_id": neighbor,
                            "name": node.get("name"),
                            "resource_type": node.get("resource_type"),
                            "distance": distance + 1,
                            "via": current,
                        }
                    )
                    frontier.append((neighbor, distance + 1))
            return found

        content: dict[str, Any] = {"asset": start_id, "max_hops": max_hops}
        if direction in {"upstream", "both"}:
            content["upstream"] = walk(upstream)
        if direction in {"downstream", "both"}:
            content["downstream"] = walk(downstream)
        return self._record("lineage", start_id, self._manifest_path, content)

    def _profile_model_v2(self, asset: str, *, columns: list[str] | None) -> EvidenceItem:
        unique_id, relation = self._relation_target(asset)
        limit = int(self.contract["scope"]["max_probe_rows"])
        sample = f"(select * from {relation} order by all limit {limit})"
        with self._connect() as connection:
            types = self._column_types(connection, relation)
            selected = columns or list(types)
            unknown = sorted(set(selected) - set(types))
            if unknown:
                raise KeyError(f"unknown columns for {unique_id}: {unknown}")
            truncated = int(connection.execute(f"select count(*) from (select 1 from {relation} limit {limit + 1})").fetchone()[0]) > limit
            sampled_rows = int(connection.execute(f"select count(*) from {sample}").fetchone()[0])
            metrics: dict[str, Any] = {}
            for column in selected[:20]:
                quoted = _quote(column)
                nulls, distinct = connection.execute(
                    f"select count(*) filter (where {quoted} is null), count(distinct {quoted}) from {sample}"
                ).fetchone()
                entry: dict[str, Any] = {
                    "type": types[column],
                    "null_count": int(nulls),
                    "distinct_count": int(distinct),
                    "duplicate_count": max(sampled_rows - int(nulls) - int(distinct), 0),
                }
                if any(token in types[column].upper() for token in ("DATE", "TIME")):
                    minimum, maximum = connection.execute(f"select min({quoted}), max({quoted}) from {sample}").fetchone()
                    entry["min"] = minimum
                    entry["max"] = maximum
                metrics[column] = entry
        content = {
            "relation": relation,
            "sampled_rows": sampled_rows,
            "sample_limit": limit,
            "sample_order": "all columns ascending",
            "truncated": truncated,
            "at_sample_limit": sampled_rows == limit,
            "columns_truncated": len(selected) > 20,
            "columns": metrics,
        }
        return self._record("bounded_data_profile", unique_id, self.workspace.warehouse_path, content)

    def key_probe(
        self,
        asset: str,
        columns: list[str],
        *,
        mode: str = PROBE_FULL,
        max_counterexamples: int | None = None,
    ) -> EvidenceItem:
        """Read-only uniqueness probe of a named key tuple on the resolved relation.

        `full` (default) aggregates over the whole relation and returns at most
        `max_counterexamples` duplicate keys; `sample` examines at most
        `max_probe_rows` rows in key order, where a clean truncated sample is
        inconclusive. Either mode treats a duplicate as a definitive counterexample.
        """

        if mode == PROBE_FULL:
            return self._key_probe_full(asset, columns, max_counterexamples=max_counterexamples)
        if mode != PROBE_SAMPLE:
            raise ValueError(f"probe mode must be {PROBE_FULL} or {PROBE_SAMPLE}")

        if not columns or len(set(columns)) != len(columns):
            raise ValueError("key_probe needs one or more distinct columns")
        label, relation = self._relation_target(asset)
        cap = int(self.contract["scope"]["max_probe_rows"])
        with self._connect() as connection:
            types = self._column_types(connection, relation)
            unknown = [column for column in columns if column not in types]
            if unknown:
                raise KeyError(f"unknown columns for {label}: {unknown}")
            keys = ", ".join(_quote(column) for column in columns)
            seen = int(connection.execute(f"select count(*) from (select 1 from {relation} limit {cap + 1})").fetchone()[0])
            sample = f"(select {keys} from {relation} order by {keys} limit {cap})"
            null_filter = " or ".join(f"{_quote(column)} is null" for column in columns)
            rows, null_rows = connection.execute(
                f"select count(*), count(*) filter (where {null_filter}) from {sample}"
            ).fetchone()
            groups, duplicate_groups, duplicate_rows = connection.execute(
                f"with g as (select count(*) as n from {sample} group by {keys}) "
                "select count(*), count(*) filter (where n > 1), coalesce(sum(n) filter (where n > 1), 0) from g"
            ).fetchone()
            examples = connection.execute(
                f"select {keys}, count(*) as n from {sample} group by {keys} having count(*) > 1 "
                f"order by n desc, {keys} limit {MAX_COUNTEREXAMPLES}"
            ).fetchall()
        truncated = seen > cap
        if duplicate_groups:
            verdict = "violated"
        elif truncated:
            verdict = "inconclusive_truncated"
        else:
            verdict = "unique"
        content = {
            "relation": relation,
            "columns": list(columns),
            "row_cap": cap,
            "rows_examined": int(rows),
            "truncated": truncated,
            "sample_order": "key columns ascending",
            "distinct_keys": int(groups),
            "duplicate_key_groups": int(duplicate_groups),
            "duplicate_rows": int(duplicate_rows),
            "null_key_rows": int(null_rows),
            "counterexamples": [
                {"key": dict(zip(columns, row[:-1])), "rows": int(row[-1])} for row in examples
            ],
            "verdict": verdict,
            "establishes_uniqueness": verdict == "unique",
            "mode": PROBE_SAMPLE,
        }
        return self._record("bounded_uniqueness_probe", label, self.workspace.warehouse_path, content)

    def claim_profile(
        self,
        asset: str,
        column: str,
        *,
        accepted_values: list[Any] | None = None,
        mode: str = PROBE_FULL,
        max_counterexamples: int | None = None,
    ) -> EvidenceItem:
        """Profile one column against not-null, unique and accepted-values claims.

        `full` (default) aggregates over the whole relation; `sample` examines
        at most `max_probe_rows` rows, and a clean truncated sample is inconclusive.
        """

        if mode == PROBE_FULL:
            return self._claim_profile_full(
                asset, column, accepted_values=accepted_values, max_counterexamples=max_counterexamples
            )
        if mode != PROBE_SAMPLE:
            raise ValueError(f"probe mode must be {PROBE_FULL} or {PROBE_SAMPLE}")

        label, relation = self._relation_target(asset)
        cap = int(self.contract["scope"]["max_probe_rows"])
        quoted = _quote(column)
        with self._connect() as connection:
            types = self._column_types(connection, relation)
            if column not in types:
                raise KeyError(f"unknown column for {label}: {column}")
            seen = int(connection.execute(f"select count(*) from (select 1 from {relation} limit {cap + 1})").fetchone()[0])
            sample = f"(select {quoted} as value from (select * from {relation} order by all limit {cap}))"
            rows, nulls, distinct = connection.execute(
                f"select count(*), count(*) filter (where value is null), count(distinct value) from {sample}"
            ).fetchone()
            duplicate_values, duplicate_rows = connection.execute(
                f"with g as (select count(*) as n from {sample} where value is not null group by value) "
                "select count(*) filter (where n > 1), coalesce(sum(n) filter (where n > 1), 0) from g"
            ).fetchone()
            duplicate_examples = connection.execute(
                f"select value, count(*) as n from {sample} where value is not null group by value "
                f"having count(*) > 1 order by n desc, value limit {MAX_COUNTEREXAMPLES}"
            ).fetchall()
            accepted: dict[str, Any] | None = None
            if accepted_values is not None:
                allowed = ", ".join(_sql_literal(value) for value in accepted_values) or "null"
                violation_rows = connection.execute(
                    f"select count(*) from {sample} where value is not null and value not in ({allowed})"
                ).fetchone()[0]
                violations = connection.execute(
                    f"select value, count(*) as n from {sample} where value is not null and value not in ({allowed}) "
                    f"group by value order by n desc, value limit {MAX_PROFILE_VALUES}"
                ).fetchall()
                accepted = {
                    "values": list(accepted_values),
                    "violating_rows": int(violation_rows),
                    "violations": [{"value": value, "rows": int(count)} for value, count in violations],
                }
        truncated = seen > cap

        def verdict(violated: bool) -> str:
            if violated:
                return "violated"
            return "inconclusive_truncated" if truncated else "holds"

        content = {
            "relation": relation,
            "column": column,
            "type": types[column],
            "row_cap": cap,
            "rows_examined": int(rows),
            "truncated": truncated,
            "sample_order": "all columns ascending",
            "null_count": int(nulls),
            "distinct_count": int(distinct),
            "duplicate_values": int(duplicate_values),
            "duplicate_rows": int(duplicate_rows),
            "duplicate_examples": [{"value": value, "rows": int(count)} for value, count in duplicate_examples],
            "accepted_values": accepted,
            "verdicts": {
                "not_null": verdict(int(nulls) > 0),
                "unique": verdict(int(duplicate_values) > 0),
                "accepted_values": None if accepted is None else verdict(accepted["violating_rows"] > 0),
            },
            "mode": PROBE_SAMPLE,
        }
        return self._record("bounded_data_profile", label, self.workspace.warehouse_path, content)

    def _counterexample_limit(self, requested: int | None) -> int:
        cap = int(self.contract["scope"]["max_probe_rows"])
        if requested is None:
            return min(DEFAULT_COUNTEREXAMPLES, cap)
        if requested < 0 or requested > cap:
            raise ValueError(f"max_counterexamples must be between 0 and {cap}")
        return requested

    def _guarded_queries(self, queries: list[str]) -> list[list[tuple[Any, ...]]]:
        """Run read-only queries under the probe time and memory guards."""

        results: list[list[tuple[Any, ...]]] = []
        with self._connect() as connection:
            connection.execute(f"set memory_limit = '{PROBE_MEMORY_LIMIT}'")
            timer = threading.Timer(self.probe_timeout_s, connection.interrupt)
            timer.start()
            try:
                for query in queries:
                    results.append(connection.execute(query).fetchall())
            finally:
                timer.cancel()
        return results

    def _probe_error(self, kind: str, label: str, base: dict[str, Any], exc: Exception) -> EvidenceItem:
        content = {
            **base,
            "mode": PROBE_FULL,
            "verdict": "error",
            "error": self.redact(f"{type(exc).__name__}: {exc}").splitlines()[0][:500],
            "timeout_seconds": self.probe_timeout_s,
        }
        return self._record(kind, label, self.workspace.warehouse_path, content)

    def _key_probe_full(self, asset: str, columns: list[str], *, max_counterexamples: int | None) -> EvidenceItem:
        if not columns or len(set(columns)) != len(columns):
            raise ValueError("key_probe needs one or more distinct columns")
        limit = self._counterexample_limit(max_counterexamples)
        label, relation = self._relation_target(asset)
        with self._connect() as connection:
            types = self._column_types(connection, relation)
        unknown = [column for column in columns if column not in types]
        if unknown:
            raise KeyError(f"unknown columns for {label}: {unknown}")
        keys = ", ".join(_quote(column) for column in columns)
        null_filter = " or ".join(f"{_quote(column)} is null" for column in columns)
        base = {"relation": relation, "columns": list(columns), "max_counterexamples": limit}
        try:
            totals, groups, examples = self._guarded_queries(
                [
                    f"select count(*), count(*) filter (where {null_filter}) from {relation}",
                    f"with g as (select count(*) as n from {relation} group by {keys}) "
                    "select count(*), count(*) filter (where n > 1), coalesce(sum(n) filter (where n > 1), 0) from g",
                    f"select {keys}, count(*) as n from {relation} group by {keys} having count(*) > 1 "
                    f"order by n desc, {keys} limit {limit + 1}",
                ]
            )
        except duckdb.Error as exc:
            return self._probe_error("bounded_uniqueness_probe", label, base, exc)
        rows, null_rows = totals[0]
        distinct, duplicate_groups, duplicate_rows = groups[0]
        verdict = "violated" if duplicate_groups else "holds_full_relation"
        content = {
            **base,
            "mode": PROBE_FULL,
            "rows_scanned": int(rows),
            "truncated": False,
            "distinct_keys": int(distinct),
            "duplicate_key_groups": int(duplicate_groups),
            "duplicate_rows": int(duplicate_rows),
            "null_key_rows": int(null_rows),
            "counterexamples": [
                {"key": dict(zip(columns, row[:-1])), "rows": int(row[-1])} for row in examples[:limit]
            ],
            "counterexample_order": "rows descending, then key columns ascending",
            "counterexamples_truncated": len(examples) > limit,
            "verdict": verdict,
            "establishes_uniqueness": verdict == "holds_full_relation",
        }
        return self._record("bounded_uniqueness_probe", label, self.workspace.warehouse_path, content)

    def _claim_profile_full(
        self,
        asset: str,
        column: str,
        *,
        accepted_values: list[Any] | None,
        max_counterexamples: int | None,
    ) -> EvidenceItem:
        limit = self._counterexample_limit(max_counterexamples)
        label, relation = self._relation_target(asset)
        with self._connect() as connection:
            types = self._column_types(connection, relation)
        if column not in types:
            raise KeyError(f"unknown column for {label}: {column}")
        quoted = _quote(column)
        queries = [
            f"select count(*), count(*) filter (where {quoted} is null), count(distinct {quoted}) from {relation}",
            f"with g as (select count(*) as n from {relation} where {quoted} is not null group by {quoted}) "
            "select count(*) filter (where n > 1), coalesce(sum(n) filter (where n > 1), 0) from g",
            f"select {quoted}, count(*) as n from {relation} where {quoted} is not null group by {quoted} "
            f"having count(*) > 1 order by n desc, {quoted} limit {limit + 1}",
        ]
        allowed = None
        if accepted_values is not None:
            allowed = ", ".join(_sql_literal(value) for value in accepted_values) or "null"
            outside = f"{quoted} is not null and {quoted} not in ({allowed})"
            queries += [
                f"select count(*) from {relation} where {outside}",
                f"select {quoted}, count(*) as n from {relation} where {outside} group by {quoted} "
                f"order by n desc, {quoted} limit {limit + 1}",
            ]
        base = {"relation": relation, "column": column, "type": types[column], "max_counterexamples": limit}
        try:
            results = self._guarded_queries(queries)
        except duckdb.Error as exc:
            return self._probe_error("bounded_data_profile", label, base, exc)
        rows, nulls, distinct = results[0][0]
        duplicate_values, duplicate_rows = results[1][0]
        accepted: dict[str, Any] | None = None
        if accepted_values is not None:
            violations = results[4]
            accepted = {
                "values": list(accepted_values),
                "violating_rows": int(results[3][0][0]),
                "violations": [{"value": value, "rows": int(count)} for value, count in violations[:limit]],
                "violations_truncated": len(violations) > limit,
            }

        def verdict(violated: bool) -> str:
            return "violated" if violated else "holds_full_relation"

        content = {
            **base,
            "mode": PROBE_FULL,
            "rows_scanned": int(rows),
            "truncated": False,
            "null_count": int(nulls),
            "distinct_count": int(distinct),
            "duplicate_values": int(duplicate_values),
            "duplicate_rows": int(duplicate_rows),
            "duplicate_examples": [{"value": value, "rows": int(count)} for value, count in results[2][:limit]],
            "counterexample_order": "rows descending, then value ascending",
            "counterexamples_truncated": len(results[2]) > limit,
            "accepted_values": accepted,
            "verdicts": {
                "not_null": verdict(int(nulls) > 0),
                "unique": verdict(int(duplicate_values) > 0),
                "accepted_values": None if accepted is None else verdict(accepted["violating_rows"] > 0),
            },
        }
        return self._record("bounded_data_profile", label, self.workspace.warehouse_path, content)

    @staticmethod
    def _manifest(path: Path) -> dict[str, Any]:
        if not path.exists():
            raise FileNotFoundError("dbt manifest is missing; reset the episode with build=True")
        return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def _node_entry_by_name(manifest: dict[str, Any], asset: str) -> tuple[str, dict[str, Any]]:
        candidates = []
        for collection in (manifest.get("nodes", {}), manifest.get("sources", {})):
            candidates.extend((node_id, node) for node_id, node in collection.items() if node.get("name") == asset)
        if len(candidates) != 1:
            raise KeyError(f"expected one manifest node named {asset}, found {len(candidates)}")
        return candidates[0]

    @classmethod
    def _node_by_name(cls, manifest: dict[str, Any], asset: str) -> dict[str, Any]:
        return cls._node_entry_by_name(manifest, asset)[1]


def guard_tools(store: EvidenceStore, tools: list[ToolSpec]) -> list[ToolSpec]:
    """Route every tool failure message through the store's path redaction."""

    return [replace(tool, handler=store.guarded(tool.handler)) for tool in tools]


def evidence_tools(store: EvidenceStore) -> list[ToolSpec]:
    asset = {"type": "string", "minLength": 1}
    return guard_tools(store, [
        ToolSpec(
            "get_catalog_metadata",
            "Get merged catalog metadata for one asset.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.catalog_metadata(asset).to_dict(),
        ),
        ToolSpec(
            "get_dbt_schema",
            "Get dbt schema documentation and tests for one model.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.dbt_schema(asset).to_dict(),
        ),
        ToolSpec(
            "get_model_sql",
            "Get the defining SQL for one model.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.model_sql(asset).to_dict(),
        ),
        ToolSpec(
            "get_sql_facts",
            "Parse technical sources, filters, joins, aggregates, and grouping from a model.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.sql_facts(asset).to_dict(),
        ),
        ToolSpec(
            "get_manifest_node",
            "Get one dbt manifest node.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.manifest_node(asset).to_dict(),
        ),
        ToolSpec(
            "get_lineage",
            "Get bounded upstream/downstream dbt lineage.",
            _object_schema(
                {
                    "asset": asset,
                    "direction": {"enum": ["upstream", "downstream", "both"]},
                    "max_hops": {"type": "integer", "minimum": 0, "maximum": 2},
                },
                ["asset", "direction", "max_hops"],
            ),
            lambda asset, direction, max_hops: store.lineage(
                asset,
                direction=direction,
                max_hops=max_hops,
            ).to_dict(),
        ),
        ToolSpec(
            "profile_model",
            "Run a bounded read-only profile for selected model columns.",
            _object_schema(
                {
                    "asset": asset,
                    "columns": {"type": "array", "items": {"type": "string"}, "maxItems": 20},
                },
                ["asset", "columns"],
            ),
            lambda asset, columns: store.profile_model(asset, columns=columns or None).to_dict(),
        ),
        ToolSpec(
            "get_change_diff",
            "Get the proposed repository change for this episode.",
            _object_schema({}, []),
            lambda: store.change_diff().to_dict(),
        ),
        ToolSpec(
            "read_project_file",
            "Read one bounded text file inside the episode project.",
            _object_schema({"relative_path": {"type": "string", "minLength": 1}}, ["relative_path"]),
            lambda relative_path: store.project_file(relative_path).to_dict(),
        ),
    ])


def ade_evidence_tools(store: EvidenceStore) -> list[ToolSpec]:
    """The midway tools plus compiled SQL, key probes and column-claim profiles."""

    asset = {"type": "string", "minLength": 1}
    columns = {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1, "maxItems": 20}
    mode = {"enum": [PROBE_FULL, PROBE_SAMPLE, None]}
    counterexamples = {"type": ["integer", "null"], "minimum": 0, "maximum": int(store.contract["scope"]["max_probe_rows"])}
    return evidence_tools(store) + guard_tools(store, [
        ToolSpec(
            "get_compiled_sql",
            "Get the compiled (Jinja-rendered) SQL for one model.",
            _object_schema({"asset": asset}, ["asset"]),
            lambda asset: store.model_sql(asset, compiled=True).to_dict(),
        ),
        ToolSpec(
            "probe_key",
            "Read-only uniqueness probe of a named column tuple on the model's relation. mode 'full' (default) "
            "aggregates over the whole relation; 'sample' examines at most the contract's probe rows.",
            _object_schema(
                {"asset": asset, "columns": columns, "mode": mode, "max_counterexamples": counterexamples},
                ["asset", "columns"],
            ),
            lambda asset, columns, mode=PROBE_FULL, max_counterexamples=None: store.key_probe(
                asset, columns, mode=mode or PROBE_FULL, max_counterexamples=max_counterexamples
            ).to_dict(),
        ),
        ToolSpec(
            "profile_column",
            "Null, distinctness and accepted-values profile for one column. mode 'full' (default) aggregates over "
            "the whole relation; 'sample' examines at most the contract's probe rows.",
            _object_schema(
                {
                    "asset": asset,
                    "column": {"type": "string", "minLength": 1},
                    "accepted_values": {"type": ["array", "null"], "items": {"type": ["string", "number", "boolean"]}},
                    "mode": mode,
                    "max_counterexamples": counterexamples,
                },
                ["asset", "column", "accepted_values"],
            ),
            lambda asset, column, accepted_values, mode=PROBE_FULL, max_counterexamples=None: store.claim_profile(
                asset,
                column,
                accepted_values=accepted_values,
                mode=mode or PROBE_FULL,
                max_counterexamples=max_counterexamples,
            ).to_dict(),
        ),
    ])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect episode evidence")
    parser.add_argument("episode_id")
    parser.add_argument("asset")
    parser.add_argument(
        "--kind",
        choices=["catalog", "schema", "sql", "lineage", "profile", "diff"],
        default="sql",
    )
    args = parser.parse_args(argv)
    workspace = reset_episode(args.episode_id, build=args.kind in {"lineage", "profile"})
    store = EvidenceStore(workspace)
    actions = {
        "catalog": lambda: store.catalog_metadata(args.asset),
        "schema": lambda: store.dbt_schema(args.asset),
        "sql": lambda: store.sql_facts(args.asset),
        "lineage": lambda: store.lineage(args.asset),
        "profile": lambda: store.profile_model(args.asset),
        "diff": store.change_diff,
    }
    print(json.dumps(actions[args.kind]().to_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

