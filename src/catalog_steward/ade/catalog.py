"""Catalog v2 for the ADE-bench projects: reader, base-catalog builder and blind audit.

The base catalog (`catalog/catalog.json`) lists assets keyed by dbt manifest
`unique_id`; trial-local `catalog/overrides.json` holds only overridden fields.
Field-level provenance stays outside agent workspaces under
`experiments/ade_suite/catalogs/<project>/`.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from catalog_steward.config import REPO_ROOT

CATALOG_VERSION = "2.0"
PROJECTS = ("helixops_saas", "airbnb")
CATALOGS_DIR = REPO_ROOT / "experiments/ade_suite/catalogs"
ASSET_FIELDS = (
    "unique_id",
    "name",
    "type",
    "description",
    "owner",
    "lifecycle",
    "canonical",
    "replaced_by",
    "replaces",
    "grain",
    "columns",
)
UNKNOWN_OWNER = "unknown"
LIFECYCLE_STATES = ("active", "deprecated", "replaced")


def is_v2(document: dict[str, Any]) -> bool:
    return str(document.get("version", "")).startswith("2")


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _override_entries(overrides: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    assets = overrides.get("assets", {})
    if isinstance(assets, dict):
        return [(str(key), dict(value)) for key, value in assets.items()]
    return [(str(entry.get("unique_id") or entry.get("name")), dict(entry)) for entry in assets]


@dataclass
class Catalog:
    """An effective v2 catalog: base assets merged field by field with overrides."""

    project: str | None
    assets: dict[str, dict[str, Any]]
    overridden: dict[str, list[str]] = field(default_factory=dict)
    unresolved_overrides: list[str] = field(default_factory=list)

    @classmethod
    def from_documents(cls, base: dict[str, Any], overrides: dict[str, Any] | None = None) -> "Catalog":
        if not is_v2(base):
            raise ValueError(f"expected catalog version {CATALOG_VERSION}, found {base.get('version')!r}")
        assets: dict[str, dict[str, Any]] = {}
        for entry in base.get("assets", []):
            unique_id = entry["unique_id"]
            if unique_id in assets:
                raise ValueError(f"duplicate catalog asset {unique_id}")
            assets[unique_id] = copy.deepcopy(entry)
        catalog = cls(project=base.get("project"), assets=assets)
        for key, override in _override_entries(overrides or {}):
            unique_id = catalog.resolve(key)
            if unique_id is None:
                catalog.unresolved_overrides.append(key)
                continue
            fields = {name: value for name, value in override.items() if name not in {"unique_id", "name"}}
            catalog.assets[unique_id] = _deep_merge(catalog.assets[unique_id], fields)
            catalog.overridden[unique_id] = sorted(fields)
        return catalog

    @property
    def by_name(self) -> dict[str, list[str]]:
        names: dict[str, list[str]] = {}
        for unique_id, entry in self.assets.items():
            names.setdefault(entry.get("name", ""), []).append(unique_id)
        return names

    def resolve(self, asset: str) -> str | None:
        """Return the unique ID for a unique ID or an unambiguous bare name."""

        if asset in self.assets:
            return asset
        matches = self.by_name.get(asset, [])
        return matches[0] if len(matches) == 1 else None

    def get(self, asset: str) -> dict[str, Any] | None:
        unique_id = self.resolve(asset)
        return None if unique_id is None else self.assets[unique_id]

    def to_document(self) -> dict[str, Any]:
        return {
            "version": CATALOG_VERSION,
            "project": self.project,
            "assets": [self.assets[key] for key in sorted(self.assets)],
        }


def load_catalog(project_dir: Path) -> Catalog:
    """Load `catalog/catalog.json` merged with `catalog/overrides.json` when present."""

    base = json.loads((project_dir / "catalog/catalog.json").read_text(encoding="utf-8"))
    override_path = project_dir / "catalog/overrides.json"
    overrides = json.loads(override_path.read_text(encoding="utf-8")) if override_path.exists() else None
    return Catalog.from_documents(base, overrides)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_json(value: Any) -> str:
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


ADE_BENCH_COMMIT = "c305600ebf17e7e7c4550bd401b6ddb530beb7c8"
PROVENANCE_VERSION = "1.0"
OWNER_KEYS = ("owner", "owners", "maintainer", "team")
STRONG_GRAIN_BASES = frozenset({"dbt_config_unique_key", "final_group_by", "row_number_dedup", "inherited_from_parent"})
CLAIM_TESTS = {"not_null": "not_null", "unique": "unique", "accepted_values": "accepted_values"}


def value_sha256(value: Any) -> str:
    return sha256_bytes(json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8"))


def _scope_map(facts: dict[str, Any]) -> dict[str, dict[str, Any]]:
    scopes: dict[str, dict[str, Any]] = {}
    for scope in facts.get("scopes", []):
        scopes.setdefault(scope["scope"], dict(scope))
    for grouping in facts.get("groupings", []):
        scopes.get(grouping["scope"], {})["group_by"] = grouping["group_by"]
    for window in facts.get("windows", []):
        scopes.get(window["scope"], {}).setdefault("windows", []).append(window)
    for item in facts.get("filters", []):
        scopes.get(item["scope"], {}).setdefault("filters", []).append(item)
    for join in facts.get("joins", []):
        scopes.get(join["scope"], {}).setdefault("joins", []).append(join)
    return scopes


def _rank_partition(scope_name: str, scope: dict[str, Any], scopes: dict[str, dict[str, Any]]) -> list[str] | None:
    """Partition columns when a scope keeps `rn = 1` of a row_number() ranking."""

    for item in scope.get("filters", []):
        predicate = item["predicate"].replace(" ", "").lower()
        if not predicate.endswith("=1"):
            continue
        column = predicate[: -len("=1")]
        candidates = [scope_name + "/subquery:" + str(scope.get("from")), str(scope.get("from"))]
        for name in candidates:
            for window in scopes.get(name, {}).get("windows", []):
                if window["function"].upper().startswith("ROW_NUMBER") and column in [c.lower() for c in scopes[name]["columns"]]:
                    return [part.split(".")[-1] for part in window["partition_by"]]
    return None


def sql_grain(facts: dict[str, Any], parent_grains: dict[str, list[str] | None]) -> tuple[list[str] | None, str, list[str]]:
    """Grain implied by compiled-SQL facts: (columns, basis, trace of scopes followed)."""

    outputs = [column.lower() for column in facts.get("output_columns", [])]
    if facts.get("unique_key"):
        key = facts["unique_key"]
        return ([key] if isinstance(key, str) else list(key)), "dbt_config_unique_key", ["config"]
    if facts.get("group_by") and all(column.lower() in outputs for column in facts["group_by"]):
        return list(facts["group_by"]), "final_group_by", ["final"]
    scopes = _scope_map(facts)
    trace: list[str] = []
    current = "final"
    while current in scopes and current not in trace:
        trace.append(current)
        scope = scopes[current]
        if current != "final" and scope.get("group_by"):
            columns = [column.split(".")[-1] for column in scope["group_by"]]
            return (columns, "inherited_from_parent", trace) if _passes(columns, outputs) else (None, "group_columns_not_projected", trace)
        partition = _rank_partition(current, scope, scopes)
        if partition:
            return (partition, "row_number_dedup", trace) if _passes(partition, outputs) else (None, "rank_columns_not_projected", trace)
        source = str(scope.get("from"))
        if source in parent_grains:
            grain = parent_grains[source]
            trace.append(source)
            if grain and _passes(grain, outputs):
                return list(grain), "inherited_from_parent", trace
            if _pure_projection(facts) and outputs[0] != "*":
                return [facts["output_columns"][0]], "first_output_column", trace
            return None, "parent_grain_unknown", trace
        nested = f"{current}/subquery:{source}"
        current = nested if nested in scopes else source
    final = scopes.get("final", {})
    if outputs and outputs[0] != "*" and not final.get("joins") and not facts.get("group_by"):
        return [facts["output_columns"][0]], "first_output_column", trace
    return None, "no_sql_grain", trace


def _pure_projection(facts: dict[str, Any]) -> bool:
    """No joins, grouping, aggregation, windows or DISTINCT in any scope."""

    return bool(facts.get("output_columns")) and not (
        facts.get("joins") or facts.get("groupings") or facts.get("aggregations") or facts.get("windows") or facts.get("distinct")
    )


def _passes(columns: list[str], outputs: list[str]) -> bool:
    return "*" in outputs or all(column.lower() in outputs for column in columns)


def _topological(models: dict[str, dict[str, Any]]) -> list[str]:
    order: list[str] = []
    seen: set[str] = set()

    def visit(unique_id: str) -> None:
        if unique_id in seen:
            return
        seen.add(unique_id)
        for parent in sorted(models[unique_id].get("depends_on", {}).get("nodes", [])):
            if parent in models:
                visit(parent)
        order.append(unique_id)

    for unique_id in sorted(models):
        visit(unique_id)
    return order


def _owner_evidence(node: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """An owner explicitly declared in the repository for this node, if any."""

    checked = []
    for label, mapping in (
        ("meta", node.get("meta") or {}),
        ("config.meta", (node.get("config") or {}).get("meta") or {}),
    ):
        for key in OWNER_KEYS:
            checked.append(f"{label}.{key}")
            if mapping.get(key):
                return str(mapping[key]), {"kind": "dbt_meta_owner", "field": f"{label}.{key}"}
    checked.append("group")
    if node.get("group"):
        return None, {"kind": "explicit_unknown", "checked": checked, "note": f"group {node['group']} has no owner"}
    return None, {"kind": "explicit_unknown", "checked": checked}


def _test_results(project_dir: Path) -> dict[str, dict[str, Any]]:
    path = project_dir / "target/run_results.json"
    if not path.exists():
        return {}
    document = json.loads(path.read_text(encoding="utf-8"))
    return {
        result["unique_id"]: {"status": result.get("status"), "failures": result.get("failures")}
        for result in document.get("results", [])
    }


@dataclass
class BuiltCatalog:
    catalog: dict[str, Any]
    provenance: dict[str, Any]


def build_base_catalog(
    project: str,
    project_dir: Path,
    warehouse_path: Path,
    *,
    descriptions: dict[str, str] | None = None,
    inputs: dict[str, Any] | None = None,
    test_results: dict[str, dict[str, Any]] | None = None,
) -> BuiltCatalog:
    """Build the provenance-backed base catalog for one built ADE project.

    Descriptions come from the project's schema YAML verbatim (trailing
    whitespace removed) or from `descriptions` (written from the SQL). Owners
    come only from explicit repository metadata, otherwise "unknown". Grain is
    taken from SQL and checked with a bounded key probe; declared tests and
    complete probes back column claims.
    """

    from catalog_steward.episodes import project_workspace
    from catalog_steward.evidence import EvidenceStore

    descriptions = descriptions or {}
    store = EvidenceStore(project_workspace(project_dir, warehouse_path), layout="v2")
    manifest = store.manifest()
    results = test_results if test_results is not None else _test_results(project_dir)
    models = {
        key: node
        for key, node in manifest["nodes"].items()
        if node.get("resource_type") == "model" and node.get("package_name") == project
    }
    sources = {key: None for key in manifest.get("sources", {})}
    grains: dict[str, list[str] | None] = dict(sources)
    assets: list[dict[str, Any]] = []
    provenance_assets: dict[str, Any] = {}
    unused = sorted(set(descriptions) - {node["name"] for node in models.values()})
    if unused:
        raise ValueError(f"descriptions for unknown models: {unused}")
    for unique_id in _topological(models):
        node = models[unique_id]
        sql_path = project_dir / node["original_file_path"]
        sql_sha = sha256_file(sql_path)
        facts_item = store.sql_facts(unique_id)
        facts = facts_item.content
        field_provenance: dict[str, Any] = {}

        schema_item = store.dbt_schema(unique_id)
        schema = schema_item.content
        yaml_ref = {"path": schema.get("path"), "line": schema.get("line")} if schema.get("present") else None
        yaml_sha = sha256_file(project_dir / schema["path"]) if schema.get("present") else None
        yaml_description = (schema.get("description") or "").rstrip() if schema.get("present") else ""
        if yaml_description:
            description = yaml_description
            field_provenance["description"] = {
                "kind": f"{project}_schema_yaml",
                **yaml_ref,
                "file_sha256": yaml_sha,
                "transform": "rstrip",
            }
        elif node["name"] in descriptions:
            description = descriptions[node["name"]].strip()
            field_provenance["description"] = {
                "kind": "derived_from_sql",
                "path": node["original_file_path"],
                "sql_sha256": sql_sha,
                "facts_evidence_id": facts_item.id,
                "text_source": f"experiments/ade_suite/catalogs/{project}/descriptions.yaml",
                "author": "B2 reading of the model SQL",
            }
        else:
            raise ValueError(f"no description source for {unique_id}")

        owner, owner_source = _owner_evidence(node)
        field_provenance["owner"] = {**owner_source, "manifest_path": "target/manifest.json"}

        with store._connect() as connection:
            schema_name, identifier = node.get("schema") or "main", node.get("alias") or node["name"]
            materialized = bool(
                connection.execute(
                    "select count(*) from information_schema.tables where table_schema = ? and table_name = ?",
                    [schema_name, identifier],
                ).fetchone()[0]
            )
        lifecycle_source = {
            "kind": "dbt_manifest",
            "facts": {
                "enabled": (node.get("config") or {}).get("enabled", True),
                "deprecation_date": node.get("deprecation_date"),
                "relation_in_warehouse": materialized,
                "latest_version": node.get("latest_version"),
            },
            "note": "no deprecation, version or replacement metadata in the repository",
        }
        field_provenance["lifecycle"] = lifecycle_source
        field_provenance["canonical"] = {**lifecycle_source, "note": "single definition; no duplicate or replacement declared"}

        candidate, basis, trace = sql_grain(facts, grains)
        tests = schema.get("declared_tests", [])
        grain, grain_source = _decide_grain(store, unique_id, candidate, basis, trace, tests, results, sql_sha, facts_item.id)
        grains[unique_id] = grain
        field_provenance["grain"] = grain_source

        columns, column_provenance = _column_claims(store, unique_id, schema, tests, results, grain, grain_source, yaml_ref, yaml_sha)
        field_provenance.update(column_provenance)

        entry = {
            "unique_id": unique_id,
            "name": node["name"],
            "type": "model",
            "description": description,
            "owner": owner or UNKNOWN_OWNER,
            "lifecycle": "active",
            "canonical": True,
            "replaced_by": None,
            "replaces": None,
            "grain": grain,
            "columns": columns,
        }
        assets.append(entry)
        for name, source in field_provenance.items():
            value = _field_value(entry, name)
            source["value_sha256"] = value_sha256(value)
        provenance_assets[unique_id] = {
            "path": node["original_file_path"],
            "sql_sha256": sql_sha,
            "relation": store.node_relation(node),
            "fields": dict(sorted(field_provenance.items())),
        }
    catalog = {"version": CATALOG_VERSION, "project": project, "assets": sorted(assets, key=lambda item: item["unique_id"])}
    provenance = {
        "version": PROVENANCE_VERSION,
        "project": project,
        "generator": "catalog_steward.ade.catalog",
        "inputs": inputs or {"manifest_nodes_sha256": manifest_nodes_sha256(manifest)},
        "catalog_sha256": sha256_bytes(canonical_json(catalog).encode("utf-8")),
        "assets": dict(sorted(provenance_assets.items())),
    }
    return BuiltCatalog(catalog=catalog, provenance=provenance)


def _field_value(entry: dict[str, Any], name: str) -> Any:
    if name.startswith("columns."):
        _, column, claim = name.split(".", 2)
        return entry["columns"][column] if claim == "description" else entry["columns"][column]["claims"][claim]
    return entry[name]


def _passing_tests(tests: list[dict[str, Any]], results: dict[str, dict[str, Any]], test: str, column: str) -> list[dict[str, Any]]:
    return [
        {"test_unique_id": item["unique_id"], "status": results.get(item["unique_id"], {}).get("status")}
        for item in tests
        if item["test"] == test and (item.get("column_name") or "").lower() == column.lower()
    ]


def _decide_grain(store, unique_id, candidate, basis, trace, tests, results, sql_sha, facts_id):
    source: dict[str, Any] = {
        "sql": {"basis": basis, "candidate": candidate, "scopes_followed": trace, "sql_sha256": sql_sha, "facts_evidence_id": facts_id}
    }
    if not candidate:
        source["kind"] = "explicit_unknown"
        source["note"] = "the SQL does not imply a key"
        return None, source
    probe = store.key_probe(unique_id, candidate)
    content = probe.content
    source["key_probe"] = {
        "evidence_id": probe.id,
        "query": {"relation": content["relation"], "columns": candidate, "mode": content["mode"], "max_counterexamples": content["max_counterexamples"]},
        "rows_scanned": content.get("rows_scanned"),
        "duplicate_key_groups": content["duplicate_key_groups"],
        "null_key_rows": content["null_key_rows"],
        "verdict": content["verdict"],
    }
    declared = []
    if len(candidate) == 1:
        declared = _passing_tests(tests, results, "unique", candidate[0])
    source["declared_tests"] = declared
    if content["verdict"] == "error":
        source["kind"] = "explicit_unknown"
        source["note"] = "the key probe failed"
        return None, source
    if content["verdict"] == "violated" or content["null_key_rows"]:
        source["kind"] = "explicit_unknown"
        source["note"] = "the SQL-implied key is contradicted by the bounded probe"
        return None, source
    if content["verdict"] == "holds_full_relation":
        source["kind"] = "derived_from_sql+key_probe"
        reduced = _minimal_key(store, unique_id, candidate) if len(candidate) > 1 else None
        if reduced and reduced[0] != list(candidate):
            source["reduced_from"] = list(candidate)
            source["reduction_probe_evidence_id"] = reduced[1]
            source["note"] = "smallest subset of the SQL key that the complete probe shows unique"
            return reduced[0], source
        return list(candidate), source
    if any(item["status"] == "pass" for item in declared):
        source["kind"] = "derived_from_sql+dbt_test"
        source["note"] = "probe truncated; a declared unique test passed on the full relation at build"
        return list(candidate), source
    if basis in STRONG_GRAIN_BASES:
        source["kind"] = "derived_from_sql"
        source["note"] = "probe truncated without a counterexample; uniqueness is supported by SQL but not established by data"
        return list(candidate), source
    source["kind"] = "explicit_unknown"
    source["note"] = "weak SQL basis and a truncated probe"
    return None, source


def _minimal_key(store, unique_id: str, candidate: list[str]) -> tuple[list[str], str] | None:
    """Smallest subset of a SQL key (in key order) that a complete, untruncated probe shows unique."""

    from itertools import combinations

    for size in range(1, len(candidate)):
        for subset in combinations(candidate, size):
            probe = store.key_probe(unique_id, list(subset))
            if probe.content["verdict"] == "holds_full_relation" and not probe.content["null_key_rows"]:
                return list(subset), probe.id
    return None


def _column_claims(store, unique_id, schema, tests, results, grain, grain_source, yaml_ref, yaml_sha):
    columns: dict[str, Any] = {}
    provenance: dict[str, Any] = {}
    declared_columns = {}
    if schema.get("present"):
        for column in schema.get("columns") or []:
            declared_columns[column["name"]] = column
    tested = {item.get("column_name") for item in tests if item.get("column_name")}
    with store._connect() as connection:
        relation_columns = {column.lower(): column for column in store._column_types(connection, store.node_relation(store.resolve_node(unique_id)[1]))}
    for declared in sorted(set(declared_columns) | tested, key=str.lower):
        yaml_column = declared_columns.get(declared, {})
        name = relation_columns.get(declared.lower(), declared)
        claims: dict[str, Any] = {"not_null": None, "unique": None, "accepted_values": None}
        for item in tests:
            if (item.get("column_name") or "") != declared or item["test"] not in CLAIM_TESTS:
                continue
            claim = CLAIM_TESTS[item["test"]]
            claims[claim] = item["kwargs"].get("values") if claim == "accepted_values" else True
            provenance[f"columns.{name}.{claim}"] = {
                "kind": "dbt_schema_test",
                "test_unique_id": item["unique_id"],
                "path": item.get("path"),
                "build_status": results.get(item["unique_id"], {}).get("status"),
                "failures": results.get(item["unique_id"], {}).get("failures"),
            }
        description = (yaml_column.get("description") or "").rstrip() or None
        columns[name] = {"description": description, "claims": claims}
        if description:
            provenance[f"columns.{name}.description"] = {"kind": "schema_yaml", **(yaml_ref or {}), "file_sha256": yaml_sha, "transform": "rstrip"}
            if name != declared:
                provenance[f"columns.{name}.description"]["yaml_column_name"] = declared
    if grain and len(grain) == 1 and grain_source.get("kind") == "derived_from_sql+key_probe":
        key = grain[0]
        existing = next((name for name in columns if name.lower() == key.lower()), None)
        if existing is None:
            columns[key] = {"description": None, "claims": {"not_null": None, "unique": None, "accepted_values": None}}
            existing = key
        profile = store.claim_profile(unique_id, key)
        verdicts = profile.content["verdicts"]
        for claim in ("not_null", "unique"):
            if columns[existing]["claims"][claim] is None and verdicts[claim] == "holds_full_relation":
                columns[existing]["claims"][claim] = True
                provenance[f"columns.{existing}.{claim}"] = {
                    "kind": "claim_profile",
                    "evidence_id": profile.id,
                    "mode": profile.content["mode"],
                    "rows_scanned": profile.content["rows_scanned"],
                    "verdict": verdicts[claim],
                }
    return dict(sorted(columns.items(), key=lambda item: item[0].lower())), provenance


BUILD_RECORD = "build_record.json"


def _load_descriptions(project: str, out_dir: Path) -> dict[str, str]:
    import yaml

    path = out_dir / project / "descriptions.yaml"
    return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}) if path.exists() else {}


def manifest_nodes_sha256(manifest: dict[str, Any]) -> str:
    """Hash of the manifest's nodes and sources without per-invocation fields or absolute paths."""

    from catalog_steward.evidence import stabilize_dbt_artifact

    def strip(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: strip(item) for key, item in value.items() if key not in {"root_path", "created_at"}}
        if isinstance(value, list):
            return [strip(item) for item in value]
        return value

    return value_sha256(strip(stabilize_dbt_artifact({"nodes": manifest.get("nodes", {}), "sources": manifest.get("sources", {})})))


def write_base_catalog(project: str, build_dir: Path, out_dir: Path = CATALOGS_DIR) -> BuiltCatalog:
    """Write catalog.json and provenance.json for a build made by `catalog_steward.ade.project build`."""

    record = json.loads((build_dir / BUILD_RECORD).read_text(encoding="utf-8"))
    project_dir = build_dir / "project"
    manifest = json.loads((project_dir / "target/manifest.json").read_text(encoding="utf-8"))
    inputs = {
        "ade_bench_commit": ADE_BENCH_COMMIT,
        "raw_database_sha256": record.get("raw_database_sha256"),
        "frozen_now": record.get("frozen_now"),
        "timezone": record.get("timezone"),
        "mode": record.get("mode"),
        "dbt_version": record.get("dbt_version"),
        "duckdb_version": record.get("duckdb_version"),
        "warehouse_content_digest": record.get("warehouse_content_digest"),
        "manifest_nodes_sha256": manifest_nodes_sha256(manifest),
    }
    built = build_base_catalog(
        project,
        project_dir,
        build_dir / "warehouse.duckdb",
        descriptions=_load_descriptions(project, out_dir),
        inputs=inputs,
        test_results={key: {"status": value} for key, value in (record.get("tests") or {}).items()},
    )
    target = out_dir / project
    target.mkdir(parents=True, exist_ok=True)
    (target / "catalog.json").write_text(canonical_json(built.catalog), encoding="utf-8")
    (target / "provenance.json").write_text(canonical_json(built.provenance), encoding="utf-8")
    return built


TIME_FUNCTIONS = ("now()", "current_date", "current_timestamp", "get_current_timestamp", "today()")
LIVE_AUDIT_COMMANDS = {
    "steward": "uv run python -m catalog_steward.harbor ... (B5/D: untouched-project audit run, steward arm, 1 run per project)",
    "codex": "uv run python -m catalog_steward.harbor ... (B5: untouched-project audit run, codex arm, 1 run per project)",
}


def load_issues(project: str, out_dir: Path = CATALOGS_DIR) -> list[dict[str, Any]]:
    import yaml

    path = out_dir / project / "inherited_issues.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(document.get("issues") or [])


def _neighbors(manifest: dict[str, Any], unique_id: str) -> set[str]:
    models = {key for key, node in manifest["nodes"].items() if node.get("resource_type") == "model"}
    parents = set(manifest["nodes"].get(unique_id, {}).get("depends_on", {}).get("nodes", []))
    children = {key for key in models if unique_id in manifest["nodes"][key].get("depends_on", {}).get("nodes", [])}
    return (parents | children) & models


def excluded_targets(manifest: dict[str, Any], issues: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Targets whose scope (target plus direct parents and children) contains an excluded issue asset."""

    excluded: dict[str, set[str]] = {}
    for issue in issues:
        if not issue.get("exclude_from_clean_controls"):
            continue
        for asset in issue.get("assets") or []:
            for target in {asset} | _neighbors(manifest, asset):
                excluded.setdefault(target, set()).add(issue["id"])
    return {key: sorted(value) for key, value in sorted(excluded.items())}


def _jsonable_rows(rows: list[tuple[Any, ...]]) -> list[list[Any]]:
    return json.loads(json.dumps([list(row) for row in rows], default=str))


def audit_project(project: str, build_dir: Path, out_dir: Path = CATALOGS_DIR) -> dict[str, Any]:
    """Deterministic blind audit of an untouched build against its base catalog.

    Bounded probes are what an agent could see; the full-relation checks are
    trusted offline queries used only to classify inherited defects.
    """

    import duckdb

    from catalog_steward.episodes import project_workspace
    from catalog_steward.evidence import EvidenceStore

    project_dir = build_dir / "project"
    warehouse = build_dir / "warehouse.duckdb"
    record = json.loads((build_dir / BUILD_RECORD).read_text(encoding="utf-8"))
    tests = record.get("tests") or {}
    catalog = json.loads((out_dir / project / "catalog.json").read_text(encoding="utf-8"))
    store = EvidenceStore(project_workspace(project_dir, warehouse), layout="v2")
    manifest = store.manifest()
    issues = load_issues(project, out_dir)
    connection = duckdb.connect(str(warehouse), read_only=True, config={"enable_external_access": False})
    connection.execute("set TimeZone = 'UTC'")
    rows: list[dict[str, Any]] = []
    for entry in catalog["assets"]:
        unique_id = entry["unique_id"]
        node = manifest["nodes"][unique_id]
        relation = store.node_relation(node)
        compiled = store.model_sql(unique_id, compiled=True).content["sql"].lower()
        types = store._column_types(connection, relation)
        lowered = {column.lower() for column in types}
        row: dict[str, Any] = {
            "asset": unique_id,
            "rows": int(connection.execute(f"select count(*) from {relation}").fetchone()[0]),
            "description_present": bool(entry.get("description")),
            "owner": entry.get("owner"),
            "lifecycle": entry.get("lifecycle"),
            "grain": entry.get("grain"),
            "time_functions": sorted(name for name in TIME_FUNCTIONS if name in compiled),
            "catalog_columns_missing_from_relation": sorted(name for name in entry.get("columns", {}) if name.lower() not in lowered),
        }
        schema = store.dbt_schema(unique_id).content
        row["yaml_columns_missing_from_relation"] = sorted(
            column["name"] for column in schema.get("columns") or [] if column["name"].lower() not in lowered
        ) if schema.get("present") else []
        row["yaml_column_case_mismatch"] = sorted(
            column["name"] for column in schema.get("columns") or [] if column["name"].lower() in lowered and column["name"] not in types
        ) if schema.get("present") else []
        if entry.get("grain"):
            keys = ", ".join('"' + column.replace('"', '""') + '"' for column in entry["grain"])
            probe = store.key_probe(unique_id, entry["grain"]).content
            row["grain_sample_probe"] = store.key_probe(unique_id, entry["grain"], mode="sample").content["verdict"]
            total, distinct = connection.execute(f"select count(*), count(distinct ({keys})) from {relation}").fetchone()
            row["grain_probe"] = probe["verdict"]
            row["grain_full_relation"] = "unique" if int(total) == int(distinct) else f"violated ({int(total) - int(distinct)} extra rows)"
        claims = []
        for column, spec in entry.get("columns", {}).items():
            for claim, value in spec["claims"].items():
                if value is None:
                    continue
                quoted = '"' + column.replace('"', '""') + '"'
                if claim == "not_null":
                    bad = connection.execute(f"select count(*) from {relation} where {quoted} is null").fetchone()[0]
                elif claim == "unique":
                    bad = connection.execute(
                        f"select coalesce(sum(n - 1), 0) from (select count(*) n from {relation} where {quoted} is not null group by {quoted} having count(*) > 1)"
                    ).fetchone()[0]
                else:
                    allowed = ", ".join("'" + str(item).replace("'", "''") + "'" for item in value)
                    bad = connection.execute(f"select count(*) from {relation} where {quoted} is not null and {quoted} not in ({allowed})").fetchone()[0]
                profile = store.claim_profile(unique_id, column, accepted_values=value if claim == "accepted_values" else None).content
                sample = store.claim_profile(
                    unique_id, column, accepted_values=value if claim == "accepted_values" else None, mode="sample"
                ).content
                claims.append(
                    {
                        "column": column,
                        "claim": claim,
                        "probe": profile["verdicts"][claim],
                        "sample_probe": sample["verdicts"][claim],
                        "full_relation_violations": int(bad),
                    }
                )
        row["claims"] = claims
        row["failing_tests"] = sorted(key for key, status in tests.items() if status != "pass" and manifest["nodes"].get(key, {}).get("attached_node") == unique_id)
        rows.append(row)
    outputs = {
        entry["unique_id"]: {column.lower() for column in store.sql_facts(entry["unique_id"]).content["output_columns"]}
        for entry in catalog["assets"]
    }
    duplicates = []
    names = sorted(outputs)
    for index, left in enumerate(names):
        for right in names[index + 1:]:
            union = outputs[left] | outputs[right]
            if "*" in union or not union:
                continue
            overlap = len(outputs[left] & outputs[right]) / len(union)
            same_grain = catalog_grain(catalog, left) == catalog_grain(catalog, right) and catalog_grain(catalog, left) is not None
            if overlap >= 0.6 and same_grain:
                duplicates.append({"pair": [left, right], "column_jaccard": round(overlap, 3), "same_grain": same_grain})
    issue_results = []
    for issue in issues:
        check = issue.get("check")
        if not check:
            issue_results.append({"id": issue["id"], "reproduced": None})
            continue
        observed = _jsonable_rows(connection.execute(check["sql"]).fetchall())
        issue_results.append({"id": issue["id"], "reproduced": observed == check["expect"], "observed": observed})
    connection.close()
    return {
        "project": project,
        "catalog_sha256": sha256_bytes(canonical_json(catalog).encode("utf-8")),
        "warehouse_content_digest": record.get("warehouse_content_digest"),
        "frozen_now": record.get("frozen_now"),
        "assets": rows,
        "duplicate_candidates": duplicates,
        "issues": issue_results,
        "excluded_targets": excluded_targets(manifest, issues),
    }


def catalog_grain(catalog: dict[str, Any], unique_id: str) -> list[str] | None:
    for entry in catalog["assets"]:
        if entry["unique_id"] == unique_id:
            return entry.get("grain")
    return None


def render_audit(result: dict[str, Any], issues: list[dict[str, Any]], notes: str = "") -> str:
    lines = [
        f"# Blind audit: {result['project']} (untouched base)",
        "",
        "Generated by `uv run python -m catalog_steward.ade.catalog audit " + result["project"] + " --build-dir DIR`; do not edit by hand.",
        "",
        f"- Catalog sha256: `{result['catalog_sha256']}`",
        f"- Warehouse content digest: `{result['warehouse_content_digest']}`; pinned clock `{result['frozen_now']}`",
        "- Probe columns are the agent tools' verdicts: `full` (default) aggregates over the whole relation and returns at most 20 counterexamples; `sample` examines at most 10,000 rows. The `full check` columns are independent trusted offline queries.",
        "",
        "## Per-asset checks",
        "",
        "| asset | rows | owner | grain | grain probe (full / sample) | grain full check | claims (full / sample / full-check violations) | YAML/catalog column issues | now()-dependent | failing tests |",
        "|---|---:|---|---|---|---|---|---|---|---|",
    ]
    for row in result["assets"]:
        claims = "; ".join(
            f"{item['column']}.{item['claim']}: {item['probe']} / {item['sample_probe']} / {item['full_relation_violations']}" for item in row["claims"]
        ) or "-"
        column_issues = ", ".join(
            [f"missing: {name}" for name in row["yaml_columns_missing_from_relation"] + row["catalog_columns_missing_from_relation"]]
            + [f"case: {name}" for name in row["yaml_column_case_mismatch"]]
        ) or "-"
        grain = ", ".join(row["grain"]) if row["grain"] else "unknown"
        lines.append(
            f"| `{row['asset'].split('.')[-1]}` | {row['rows']} | {row['owner']} | {grain} | {row.get('grain_probe', '-')} / {row.get('grain_sample_probe', '-')} | {row.get('grain_full_relation', '-')} "
            f"| {claims} | {column_issues} | {', '.join(row['time_functions']) or '-'} | {', '.join(row['failing_tests']) or '-'} |"
        )
    lines += ["", "## Lifecycle duplicate candidates", ""]
    if result["duplicate_candidates"]:
        lines += [f"- {item['pair'][0]} / {item['pair'][1]}: column Jaccard {item['column_jaccard']}, same grain" for item in result["duplicate_candidates"]]
    else:
        lines.append("None: no two models share a grain with output-column Jaccard >= 0.6; no deprecation, version or replacement metadata exists.")
    lines += ["", "## Inherited issues", "", "| id | side | status | excluded from clean controls | reproduced | observed |", "|---|---|---|---|---|---|"]
    by_id = {item["id"]: item for item in result["issues"]}
    for issue in issues:
        outcome = by_id[issue["id"]]
        lines.append(
            f"| `{issue['id']}` | {issue['side']} | {issue['status']} | {'yes' if issue.get('exclude_from_clean_controls') else 'no'} "
            f"| {outcome['reproduced'] if outcome['reproduced'] is not None else 'n/a'} | {json.dumps(outcome.get('observed')) if outcome.get('observed') is not None else '-'} |"
        )
    lines += ["", "Details for each issue are in `inherited_issues.yaml`.", "", "## Targets excluded from clean controls", ""]
    if result["excluded_targets"]:
        lines += [f"- `{key}` ({', '.join(value)})" for key, value in result["excluded_targets"].items()]
    else:
        lines.append("None.")
    if notes:
        lines += ["", notes.rstrip()]
    lines += [
        "",
        "## Live untouched-project audit runs (pending)",
        "",
        "The protocol also asks for one steward and one Codex audit run on each untouched project. They are not run here",
        "(no model keys). Run them on the laptop once the Harbor agents exist, with the untouched build as the task state",
        "and every model in scope, then add each run's supported findings to `inherited_issues.yaml` and re-run this audit:",
        "",
        "```",
        f"uv run python -m catalog_steward.ade.project build {result['project']} --out .artifacts/audit/{result['project']}",
        f"uv run python -m catalog_steward.ade.catalog audit {result['project']} --build-dir .artifacts/audit/{result['project']}",
        "# steward and Codex: one live run each over the untouched build (B5/D entry points; see design/final_evaluation_protocol.md)",
        "```",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and inspect ADE-project catalogs (v2)")
    subparsers = parser.add_subparsers(dest="command", required=True)
    build = subparsers.add_parser("build", help="write catalog.json and provenance.json from a project build dir")
    build.add_argument("project", choices=PROJECTS)
    build.add_argument("--build-dir", type=Path, required=True, help="output of `python -m catalog_steward.ade.project build`")
    build.add_argument("--out", type=Path, default=CATALOGS_DIR)
    audit = subparsers.add_parser("audit", help="run the blind audit and write audit.md")
    audit.add_argument("project", choices=PROJECTS)
    audit.add_argument("--build-dir", type=Path, required=True)
    audit.add_argument("--out", type=Path, default=CATALOGS_DIR)
    show = subparsers.add_parser("show", help="print one asset of an effective catalog (base + overrides)")
    show.add_argument("--project-dir", type=Path, required=True)
    show.add_argument("asset")
    args = parser.parse_args(argv)
    if args.command == "build":
        built = write_base_catalog(args.project, args.build_dir, args.out)
        print(f"{args.project}: {len(built.catalog['assets'])} assets, catalog sha256 {built.provenance['catalog_sha256']}")
        return 0
    if args.command == "audit":
        issues = load_issues(args.project, args.out)
        result = audit_project(args.project, args.build_dir, args.out)
        notes_path = args.out / args.project / "audit_notes.md"
        notes = notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""
        (args.out / args.project / "audit.md").write_text(render_audit(result, issues, notes), encoding="utf-8")
        failed = [item["id"] for item in result["issues"] if item["reproduced"] is False]
        print(f"{args.project}: {len(result['assets'])} assets audited, {len(issues)} issues, not reproduced: {failed or 'none'}")
        return 1 if failed else 0
    catalog = load_catalog(args.project_dir)
    entry = catalog.get(args.asset)
    if entry is None:
        print(f"unknown asset: {args.asset}")
        return 1
    print(canonical_json(entry), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
