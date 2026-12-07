"""Selective evidence access: a compact scope index, gated on-demand reads and a retrieval log.

The index is built only from files an agent may read in its workspace (catalog, manifest,
schema YAML, the proposed diff and task-local history). It never sees an episode label,
operator, injection or private key. Every read goes through `RetrievalGate`, which enforces
the hygiene contract's scope limits, avoids re-sending identical payloads and logs initial,
fetched and cited evidence separately.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable

import duckdb

from catalog_steward.evidence import DUCKDB_CONFIG, EvidenceItem, EvidenceStore, ade_evidence_tools
from catalog_steward.tools import ToolSpec

INDEX_VERSION = "selective-index-v1"
REQUIRED_CATALOG_FIELDS = ("description", "owner", "lifecycle")
SHORT_TEXT_CHARS = 160
MAX_HUNK_LINES = 40
MAX_HISTORY_BYTES = 20_000
HISTORY_LOG_LIMIT = 50
_PREDICATE = re.compile(r"\b(where|having|qualify|case|filter)\b", re.IGNORECASE)
_GROUPING = re.compile(r"\b(group\s+by|join|distinct|union|partition\s+by)\b", re.IGNORECASE)
_LIFECYCLE = re.compile(r"\b(lifecycle|canonical|deprecated|replaced_by|replaces)\b", re.IGNORECASE)


@dataclass(frozen=True)
class AssetRef:
    unique_id: str
    name: str
    resource_type: str
    sql_path: str | None
    schema_path: str | None
    schema: str | None
    alias: str | None
    depends_on: tuple[str, ...] = ()


class ScopeResolver:
    """Map manifest unique IDs and bare names to assets; resolve bounded lineage."""

    def __init__(self, project_dir: Path) -> None:
        self.project_dir = project_dir
        manifest_path = project_dir / "target/manifest.json"
        self.manifest: dict[str, Any] = (
            json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
        )
        self.assets: dict[str, AssetRef] = {}
        nodes = {**self.manifest.get("nodes", {}), **self.manifest.get("sources", {})}
        for unique_id, node in nodes.items():
            if node.get("resource_type") not in {"model", "seed", "snapshot", "source"}:
                continue
            patch = node.get("patch_path") or None
            if patch and "://" in patch:
                patch = patch.split("://", 1)[1]
            self.assets[unique_id] = AssetRef(
                unique_id=unique_id,
                name=str(node.get("name")),
                resource_type=str(node.get("resource_type")),
                sql_path=node.get("original_file_path") if node.get("resource_type") == "model" else None,
                schema_path=patch,
                schema=node.get("schema"),
                alias=node.get("alias") or node.get("identifier") or node.get("name"),
                depends_on=tuple(node.get("depends_on", {}).get("nodes", [])),
            )
        self._children: dict[str, list[str]] = {key: [] for key in self.assets}
        for unique_id, ref in self.assets.items():
            for parent in ref.depends_on:
                self._children.setdefault(parent, []).append(unique_id)
        self.tests: dict[str, list[dict[str, Any]]] = {}
        for node in self.manifest.get("nodes", {}).values():
            if node.get("resource_type") != "test":
                continue
            attached = node.get("attached_node")
            metadata = node.get("test_metadata") or {}
            if attached:
                self.tests.setdefault(attached, []).append(
                    {
                        "test": metadata.get("name") or node.get("name"),
                        "column": node.get("column_name"),
                        "kwargs": {
                            key: value
                            for key, value in (metadata.get("kwargs") or {}).items()
                            if key not in {"model", "column_name"}
                        },
                    }
                )

    def resolve(self, identifier: str) -> AssetRef | None:
        if identifier in self.assets:
            return self.assets[identifier]
        matches = [ref for ref in self.assets.values() if ref.name == identifier]
        return matches[0] if len(matches) == 1 else None

    def unique_id(self, identifier: str) -> str | None:
        ref = self.resolve(identifier)
        return ref.unique_id if ref else None

    def parents(self, unique_id: str) -> list[str]:
        ref = self.assets.get(unique_id)
        return list(ref.depends_on) if ref else []

    def children(self, unique_id: str) -> list[str]:
        return sorted(self._children.get(unique_id, []))

    def within_hops(self, start: Iterable[str], hops: int) -> set[str]:
        seen = set(start)
        frontier = list(seen)
        for _ in range(hops):
            nxt: list[str] = []
            for node in frontier:
                for neighbor in self.parents(node) + self.children(node):
                    if neighbor not in seen:
                        seen.add(neighbor)
                        nxt.append(neighbor)
            frontier = nxt
        return seen


def _short(value: Any) -> tuple[Any, bool]:
    if isinstance(value, str) and len(value) > SHORT_TEXT_CHARS:
        return value[:SHORT_TEXT_CHARS] + "…", True
    return value, False


def load_catalog_entries(project_dir: Path) -> dict[str, dict[str, Any]]:
    """Effective catalog (base merged with overrides) keyed by unique ID and by name."""

    path = project_dir / "catalog/catalog.json"
    if not path.exists():
        return {}
    catalog = json.loads(path.read_text(encoding="utf-8"))
    entries: dict[str, dict[str, Any]] = {}
    for entry in catalog.get("assets", []):
        key = entry.get("unique_id") or entry.get("name")
        entries[str(key)] = dict(entry)
    overrides_path = project_dir / "catalog/overrides.json"
    if overrides_path.exists():
        overrides = json.loads(overrides_path.read_text(encoding="utf-8"))
        for key, override in overrides.get("assets", {}).items():
            entries.setdefault(key, {}).update(override)
    by_name = {str(entry.get("name")): entry for entry in entries.values() if entry.get("name")}
    return {**by_name, **entries}


def parse_diff(text: str) -> list[dict[str, Any]]:
    """Split a unified diff into per-file hunks."""

    hunks: list[dict[str, Any]] = []
    current_file: str | None = None
    old_file: str | None = None
    lines: list[str] = []

    def flush() -> None:
        if current_file is not None and lines:
            hunks.append({"file": current_file, "old_file": old_file, "lines": list(lines)})

    for line in text.splitlines():
        if line.startswith("--- "):
            flush()
            lines = []
            old_file = line[4:].strip().removeprefix("a/")
            current_file = None
        elif line.startswith("+++ "):
            current_file = line[4:].strip().removeprefix("b/")
            if current_file == "/dev/null":
                current_file = old_file
        elif line.startswith("@@"):
            flush()
            lines = [line]
        elif current_file is not None:
            lines.append(line)
    flush()
    return hunks


def build_scope_index(
    *,
    project_dir: Path,
    resolver: ScopeResolver,
    scope: list[str],
    mode: str,
    contract: dict[str, Any],
    diff_text: str | None,
    history_dir: Path | None,
) -> dict[str, Any]:
    """Compact, payload-free view of the authorized scope plus scored next reads."""

    max_assets = int(contract["scope"]["max_assets"])
    visible = scope[:max_assets]
    omitted = scope[max_assets:]
    catalog = load_catalog_entries(project_dir)
    scope_ids = {resolver.unique_id(item) or item for item in visible}
    hunks = parse_diff(diff_text) if diff_text else []
    changed: dict[str, list[dict[str, Any]]] = {}
    unmapped: list[dict[str, Any]] = []
    for hunk in hunks:
        body = hunk["lines"]
        truncated = len(body) > MAX_HUNK_LINES
        entry = {
            "file": hunk["file"],
            "old_file": hunk["old_file"] if hunk["old_file"] != hunk["file"] else None,
            "hunk": "\n".join(body[:MAX_HUNK_LINES]),
            "lines": len(body),
            "truncated": truncated,
        }
        targets = _hunk_assets(hunk, resolver, scope_ids)
        for target in targets:
            changed.setdefault(target, []).append(entry)
        if not targets:
            unmapped.append(entry)

    history_available = bool(history_dir and (history_dir / ".git").exists())
    assets: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    canonical_by_grain: dict[str, list[str]] = {}
    for item in visible:
        ref = resolver.resolve(item)
        unique_id = ref.unique_id if ref else item
        name = ref.name if ref else item
        entry = catalog.get(unique_id) or catalog.get(name)
        short: dict[str, Any] = {"present": entry is not None}
        truncated_fields: list[str] = []
        if entry is not None:
            for key in ("description", "owner", "lifecycle", "canonical", "grain", "replaced_by", "replaces"):
                if key in entry:
                    value, cut = _short(entry[key])
                    short[key] = value
                    if cut:
                        truncated_fields.append(key)
            if entry.get("canonical") is True and entry.get("grain"):
                canonical_by_grain.setdefault(json.dumps(entry["grain"]), []).append(unique_id)
        catalogued = ref is None or ref.resource_type == "model"
        missing = [
            key
            for key in REQUIRED_CATALOG_FIELDS
            if catalogued and (entry is None or entry.get(key) in (None, "", []))
        ]
        tests = resolver.tests.get(unique_id, [])
        claims = _declared_claims(entry, tests)
        parents = resolver.parents(unique_id)
        unresolved = [parent for parent in parents if parent not in resolver.assets]
        asset_hunks = changed.get(unique_id, [])
        assets.append(
            {
                "unique_id": unique_id,
                "name": name,
                "resolved": ref is not None,
                "resource_type": ref.resource_type if ref else None,
                "paths": {"sql": ref.sql_path if ref else None, "schema": ref.schema_path if ref else None},
                "catalog": short,
                "truncated_fields": truncated_fields,
                "missing_fields": missing,
                "declared_claims": claims,
                "depends_on": parents,
                "children": resolver.children(unique_id),
                "unresolved_dependencies": unresolved,
                "changed": bool(asset_hunks),
            }
        )
        candidates.append(
            _score_candidate(
                unique_id=unique_id,
                entry=entry,
                missing=missing,
                claims=claims,
                unresolved=unresolved,
                hunks=asset_hunks,
                mode=mode,
                history_available=history_available,
                out_of_scope_parents=[p for p in parents if p not in scope_ids and p in resolver.assets],
            )
        )
    for ids in canonical_by_grain.values():
        names = {unique_id: unique_id.rsplit(".", 1)[-1] for unique_id in ids}
        for unique_id, name in names.items():
            rivals = sorted(
                other for other, other_name in names.items()
                if other != unique_id and (other_name in name or name in other_name)
            )
            if rivals:
                candidate = next(c for c in candidates if c["asset"] == unique_id)
                _add_lifecycle_trigger(candidate, f"canonical flag and grain shared with {rivals}", history_available)
    ranked = sorted(
        (candidate for candidate in candidates if candidate["score"] > 0),
        key=lambda candidate: (-candidate["score"], candidate["asset"]),
    )
    hunk_entries = [
        {"asset": asset, **hunk} for asset, items in sorted(changed.items()) for hunk in items
    ] + [{"asset": None, **hunk} for hunk in unmapped]
    return {
        "schema": "scope-index/1",
        "index_version": INDEX_VERSION,
        "mode": mode,
        "limits": {
            "max_assets": max_assets,
            "max_lineage_hops": int(contract["scope"]["max_lineage_hops"]),
            "max_probe_rows": int(contract["scope"]["max_probe_rows"]),
            "max_findings": int(contract["scope"]["max_findings"]),
        },
        "scope_size": len(scope),
        "truncated": bool(omitted),
        "omitted_assets": omitted,
        "assets": assets,
        "change_hunks": hunk_entries if mode == "change_review" else [],
        "history_available": history_available,
        "candidates": ranked,
        "no_trigger_assets": [c["asset"] for c in candidates if c["score"] == 0],
    }


def _hunk_assets(hunk: dict[str, Any], resolver: ScopeResolver, scope_ids: set[str]) -> list[str]:
    paths = {hunk["file"], hunk.get("old_file")}
    text = "\n".join(hunk["lines"])
    found: list[str] = []
    for unique_id in sorted(scope_ids):
        ref = resolver.assets.get(unique_id)
        name = ref.name if ref else unique_id
        if ref and ref.sql_path in paths:
            found.append(unique_id)
        elif any(path and Path(path).stem == name and path.endswith(".sql") for path in paths):
            found.append(unique_id)
        elif any(path and path.endswith((".yml", ".yaml", ".json")) for path in paths) and re.search(
            rf"(name:\s*{re.escape(name)}\b|\"{re.escape(name)}\"|{re.escape(unique_id)})", text
        ):
            found.append(unique_id)
    return found


def _declared_claims(entry: dict[str, Any] | None, tests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    for test in tests:
        if test["test"] in {"unique", "not_null", "accepted_values", "unique_combination_of_columns"}:
            claims.append({"claim": test["test"], "column": test["column"], "source": "dbt_test"})
    if entry:
        if entry.get("grain"):
            claims.append({"claim": "grain", "columns": entry["grain"], "source": "catalog"})
        for column, spec in (entry.get("columns") or {}).items():
            for claim, value in ((spec or {}).get("claims") or {}).items():
                if value not in (None, False):
                    claims.append({"claim": claim, "column": column, "source": "catalog"})
    return claims


def _key_columns(claims: list[dict[str, Any]]) -> list[list[str]]:
    keys: list[list[str]] = []
    for claim in claims:
        if claim["claim"] == "grain":
            columns = claim["columns"] if isinstance(claim["columns"], list) else [claim["columns"]]
            keys.append([str(column) for column in columns])
        elif claim["claim"] == "unique" and claim.get("column"):
            keys.append([str(claim["column"])])
    unique: list[list[str]] = []
    for key in keys:
        if key not in unique:
            unique.append(key)
    return unique


def _score_candidate(
    *,
    unique_id: str,
    entry: dict[str, Any] | None,
    missing: list[str],
    claims: list[dict[str, Any]],
    unresolved: list[str],
    hunks: list[dict[str, Any]],
    mode: str,
    history_available: bool,
    out_of_scope_parents: list[str],
) -> dict[str, Any]:
    signals: list[str] = []
    triggers: list[dict[str, Any]] = []
    score = 0
    changed_text = "\n".join(
        line for hunk in hunks for line in hunk["hunk"].splitlines() if line[:1] in {"+", "-"}
    )
    if hunks:
        score += 3
        signals.append("visible change")
    if missing:
        score += 2 * len(missing)
        signals.append(f"missing catalog fields: {missing}")
    if missing or (hunks and _PREDICATE.search(changed_text)):
        reads = [
            {"tool": "get_catalog_metadata", "asset": unique_id},
            {"tool": "get_dbt_schema", "asset": unique_id},
            {"tool": "get_sql_facts", "asset": unique_id},
        ]
        if mode == "change_review":
            reads.append({"tool": "get_change_diff"})
        triggers.append(
            {
                "trigger": "missing_field_or_changed_predicate",
                "next_reads": reads,
                "stop_or_expand": (
                    "cite corroborating evidence; with no repository owner source, propose or "
                    "report instead of guessing"
                ),
            }
        )
    keys = _key_columns(claims)
    grouping_changed = bool(hunks and _GROUPING.search(changed_text))
    if keys:
        score += 1
        signals.append(f"declared key/uniqueness: {keys}")
    if grouping_changed:
        score += 2
        signals.append("changed grouping or join")
    if grouping_changed or (keys and (hunks or mode == "remediation")):
        reads = [
            {"tool": "get_dbt_schema", "asset": unique_id},
            {"tool": "get_sql_facts", "asset": unique_id},
        ]
        reads += [{"tool": "probe_key", "asset": unique_id, "columns": key} for key in keys]
        triggers.append(
            {
                "trigger": "changed_grouping_or_declared_uniqueness",
                "next_reads": reads,
                "stop_or_expand": (
                    "probe the named key tuple on the resolved relation; expand to direct "
                    "neighbors (get_lineage, max_hops 1) for fanout or downstream impact; a "
                    "clean truncated sample does not establish uniqueness"
                ),
            }
        )
    column_claims = [
        claim for claim in claims
        if claim["claim"] in {"not_null", "accepted_values"} and claim.get("column")
        and (mode == "remediation" or claim["column"] in changed_text)
    ]
    if column_claims:
        if mode == "remediation":
            score += 1
        signals.append(f"declared column claims: {sorted({c['column'] for c in column_claims})}")
        triggers.append(
            {
                "trigger": "declared_column_claim",
                "next_reads": [{"tool": "get_dbt_schema", "asset": unique_id}]
                + [
                    {"tool": "profile_column", "asset": unique_id, "column": column}
                    for column in sorted({c["column"] for c in column_claims})
                ],
                "stop_or_expand": (
                    "profile the claimed column; a failing test without a corresponding claim is "
                    "not enough, and a clean truncated sample does not establish the claim"
                ),
            }
        )
    if unresolved:
        score += 1
        signals.append(f"unresolved dependencies: {unresolved}")
    if out_of_scope_parents and grouping_changed:
        signals.append(f"out-of-scope parents: {out_of_scope_parents}")
    candidate = {
        "asset": unique_id,
        "score": score,
        "signals": signals,
        "triggers": triggers,
    }
    lifecycle_reason = None
    if entry and (entry.get("replaced_by") or entry.get("replaces") or entry.get("lifecycle") in {"deprecated", "replaced"}):
        lifecycle_reason = "lifecycle or replacement link in catalog"
    removed_text = "\n".join(line for line in changed_text.splitlines() if line.startswith("-"))
    renamed = any(h.get("old_file") not in (None, "/dev/null") for h in hunks)
    if hunks and (_LIFECYCLE.search(removed_text) or renamed):
        lifecycle_reason = "rename or lifecycle field in the visible change"
    if lifecycle_reason:
        _add_lifecycle_trigger(candidate, lifecycle_reason, history_available)
    return candidate


def _add_lifecycle_trigger(candidate: dict[str, Any], reason: str, history_available: bool) -> None:
    if any(t["trigger"] == "rename_duplicate_or_canonical_conflict" for t in candidate["triggers"]):
        return
    candidate["score"] += 2
    candidate["signals"].append(reason)
    reads = [
        {"tool": "get_lineage", "asset": candidate["asset"], "direction": "both", "max_hops": 1},
        {"tool": "get_catalog_metadata", "asset": candidate["asset"]},
    ]
    if history_available:
        reads.append({"tool": "read_history"})
    candidate["triggers"].append(
        {
            "trigger": "rename_duplicate_or_canonical_conflict",
            "next_reads": reads,
            "stop_or_expand": (
                "check explicit lineage, prior state and scoped history"
                if history_available
                else "no task-local history is available: record the uncertainty instead of a "
                "confident lifecycle finding"
            ),
        }
    )


SELECTIVE_RULES = (
    "Selective evidence policy: you start from a compact index of the authorized scope, not "
    "payloads. Read only what a trigger calls for, then stop when each finding is supported or "
    "the missing evidence is named. Triggers: (1) missing field or changed predicate -> target "
    "catalog metadata and schema, SQL facts and the relevant diff; with no owner source, propose "
    "or report rather than guess. (2) changed grouping/join or declared uniqueness -> the declared "
    "schema/test as well as SQL, then probe the named key tuple with probe_key; expand to direct "
    "neighbors for fanout or downstream impact; a clean truncated sample does not establish "
    "uniqueness. (3) rename, duplicate or conflicting canonical flag -> explicit lineage, prior "
    "state and read_history; missing history means recording uncertainty, not a confident "
    "lifecycle finding. Give a short `reason` with each tool call. Truncated or missing results "
    "are disclosed in the result; they do not end the session."
)


def _payload_bytes(value: Any) -> int:
    return len(json.dumps(value, sort_keys=True, default=str).encode("utf-8"))


def _rows(content: Any) -> int | None:
    if not isinstance(content, dict):
        return None
    for key in ("sampled_rows", "scanned_rows", "rows_examined"):
        if isinstance(content.get(key), int):
            return content[key]
    if isinstance(content.get("rows"), list):
        return len(content["rows"])
    return None


def _truncation(content: Any) -> dict[str, Any] | None:
    if not isinstance(content, dict):
        return None
    flags = {
        key: content[key]
        for key in ("at_sample_limit", "at_limit", "truncated")
        if content.get(key) is True
    }
    return flags or None


class RetrievalLog:
    """Append-only record of initial, fetched and cited evidence; streams to JSONL."""

    def __init__(self, path: Path | None = None, *, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self.clock = clock
        self.events: list[dict[str, Any]] = []
        self.visible_scope: list[str] = []
        self.initial_ids: list[str] = []
        self.fetched_ids: list[str] = []
        self.item_bytes: dict[str, int] = {}
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def _append(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            event = {"seq": len(self.events), "t": round(self.clock(), 3), **event}
            self.events.append(event)
            if self.path is not None:
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, sort_keys=True, default=str) + "\n")
        return event

    def scope(self, policy: str, visible: list[str], *, omitted: list[str]) -> None:
        self.visible_scope = list(visible)
        self._append({"phase": "scope", "policy": policy, "visible_scope": visible, "omitted": omitted})

    def initial(self, item: EvidenceItem, *, origin: str) -> None:
        size = _payload_bytes(item.to_dict())
        self.item_bytes[item.id] = size
        if item.id not in self.initial_ids:
            self.initial_ids.append(item.id)
        self._append(
            {
                "phase": "initial",
                "origin": origin,
                "evidence_id": item.id,
                "kind": item.kind,
                "asset": item.asset,
                "bytes": size,
                "rows": _rows(item.content),
                "truncation": _truncation(item.content),
                "missing": isinstance(item.content, dict) and item.content.get("present") is False,
            }
        )

    def note(self, phase: str, **fields: Any) -> None:
        self._append({"phase": phase, **fields})

    def fetched(self, **fields: Any) -> None:
        evidence_id = fields.get("evidence_id")
        if evidence_id and not fields.get("duplicate_of") and evidence_id not in self.fetched_ids:
            self.fetched_ids.append(evidence_id)
            self.item_bytes.setdefault(evidence_id, int(fields.get("bytes") or 0))
        self._append({"phase": "fetch", **fields})

    def delivered(self) -> set[str]:
        return set(self.initial_ids) | set(self.fetched_ids)

    def summary(self, cited_ids: Iterable[str] = ()) -> dict[str, Any]:
        cited = sorted(set(cited_ids))
        fetches = [event for event in self.events if event["phase"] == "fetch"]

        def total(ids: Iterable[str]) -> int:
            return sum(self.item_bytes.get(evidence_id, 0) for evidence_id in ids)

        return {
            "visible_scope": self.visible_scope,
            "initial": {
                "items": len(self.initial_ids),
                "bytes": total(self.initial_ids),
                "evidence_ids": list(self.initial_ids),
            },
            "fetched": {
                "calls": len(fetches),
                "items": len(self.fetched_ids),
                "bytes": total(self.fetched_ids),
                "rows": sum(int(event.get("rows") or 0) for event in fetches),
                "duplicates_suppressed": sum(1 for event in fetches if event.get("duplicate_of")),
                "refused": sum(1 for event in fetches if event.get("outcome") == "refused"),
                "errors": sum(1 for event in fetches if event.get("outcome") == "error"),
                "evidence_ids": list(self.fetched_ids),
            },
            "cited": {
                "items": len(cited),
                "bytes": total(cited),
                "evidence_ids": cited,
                "from_initial": sorted(set(cited) & set(self.initial_ids)),
                "from_fetched": sorted(set(cited) & set(self.fetched_ids) - set(self.initial_ids)),
            },
            "expansions": [
                {
                    "seq": event["seq"],
                    "tool": event.get("tool"),
                    "asset": event.get("asset"),
                    "reason": event.get("reason"),
                    "trigger": event.get("trigger"),
                    "scope_relation": event.get("scope_relation"),
                }
                for event in fetches
                if event.get("outcome") == "ok"
            ],
            "truncations": [
                {"seq": event["seq"], "evidence_id": event.get("evidence_id"), "truncation": event["truncation"]}
                for event in self.events
                if event.get("truncation")
            ],
            "missing": [
                {"seq": event["seq"], "evidence_id": event.get("evidence_id"), "asset": event.get("asset")}
                for event in self.events
                if event.get("missing")
            ],
        }


class ScopeLimitError(ValueError):
    """A read outside the authorized scope, its 2-hop neighborhood or the asset budget."""


class RetrievalGate:
    """Wrap evidence tools with scope enforcement, deduplication and logging."""

    def __init__(
        self,
        store: EvidenceStore,
        resolver: ScopeResolver,
        scope: list[str],
        contract: dict[str, Any],
        log: RetrievalLog,
        *,
        history_dir: Path | None = None,
        index: dict[str, Any] | None = None,
    ) -> None:
        self.store = store
        self.resolver = resolver
        self.contract = contract
        self.log = log
        self.history_dir = history_dir
        self.max_assets = int(contract["scope"]["max_assets"])
        self.max_hops = int(contract["scope"]["max_lineage_hops"])
        self.max_rows = int(contract["scope"]["max_probe_rows"])
        self.scope = [resolver.unique_id(item) or item for item in scope[: self.max_assets]]
        self.neighborhood = resolver.within_hops(self.scope, self.max_hops)
        self.touched: list[str] = []
        self.triggers: dict[tuple[str, str | None], str] = {}
        for candidate in (index or {}).get("candidates", []):
            for trigger in candidate["triggers"]:
                for read in trigger["next_reads"]:
                    self.triggers.setdefault((read["tool"], read.get("asset")), trigger["trigger"])

    def scope_relation(self, unique_id: str) -> str:
        if unique_id in self.scope:
            return "in_scope"
        if unique_id in self.resolver.within_hops(self.scope, 1):
            return "direct_neighbor"
        return "two_hop_neighbor"

    def admit(self, identifier: str) -> AssetRef | str:
        ref = self.resolver.resolve(identifier)
        if ref is None:
            if identifier in self.scope:
                return identifier
            raise ScopeLimitError(f"unknown asset {identifier!r}; use a unique ID from the scope")
        if ref.unique_id not in self.neighborhood:
            raise ScopeLimitError(
                f"{ref.unique_id} is outside the authorized scope and its {self.max_hops}-hop lineage"
            )
        if ref.unique_id not in self.touched:
            if len(self.touched) >= self.max_assets:
                raise ScopeLimitError(f"asset budget of {self.max_assets} distinct assets reached")
            self.touched.append(ref.unique_id)
        return ref

    def seed(self, items: Iterable[EvidenceItem], *, origin: str) -> None:
        for item in items:
            self.log.initial(item, origin=origin)

    def tools(self) -> list[ToolSpec]:
        base = {tool.name: tool for tool in ade_evidence_tools(self.store)}
        base["probe_key"] = ToolSpec(
            "probe_key",
            "Uniqueness probe of a named key tuple on one model's resolved relation. "
            "Defaults to a full aggregate with bounded counterexamples; use sample for a bounded scan.",
            {
                "type": "object",
                "properties": {
                    "asset": {"type": "string", "minLength": 1},
                    "columns": {
                        "type": "array",
                        "items": {"type": "string", "minLength": 1},
                        "minItems": 1,
                        "maxItems": 8,
                    },
                    "mode": {"type": "string", "enum": ["full", "sample"]},
                },
                "required": ["asset", "columns"],
                "additionalProperties": False,
            },
            lambda asset, columns, mode="full": self.probe(asset, columns, mode=mode).to_dict(),
        )
        base["read_history"] = ToolSpec(
            "read_history",
            "Read the task-local repository history (bounded git log with changed files), "
            "optionally limited to one project-relative path.",
            {
                "type": "object",
                "properties": {"path": {"type": "string", "minLength": 1}},
                "required": [],
                "additionalProperties": False,
            },
            lambda path=None: self.read_history(path).to_dict(),
        )
        return [self._wrap(tool) for tool in base.values()]

    def _wrap(self, tool: ToolSpec) -> ToolSpec:
        parameters = copy.deepcopy(tool.parameters)
        parameters.setdefault("properties", {})["reason"] = {
            "type": "string",
            "maxLength": 300,
            "description": "why this read is needed (logged)",
        }
        takes_asset = "asset" in parameters["properties"]
        handler = tool.handler

        def run(**arguments: Any) -> Any:
            reason = arguments.pop("reason", None)
            record: dict[str, Any] = {"tool": tool.name, "arguments": copy.deepcopy(arguments), "reason": reason}
            asset_id: str | None = None
            if takes_asset:
                try:
                    admitted = self.admit(arguments["asset"])
                except ScopeLimitError as exc:
                    self.log.fetched(**record, outcome="refused", error=str(exc))
                    raise
                if isinstance(admitted, AssetRef):
                    asset_id = admitted.unique_id
                    arguments["asset"] = admitted.unique_id if getattr(self.store, "v2", False) else admitted.name
                    record["scope_relation"] = self.scope_relation(asset_id)
                else:
                    asset_id = admitted
                    record["scope_relation"] = "in_scope"
                record["asset"] = asset_id
            record["trigger"] = self.triggers.get((tool.name, asset_id)) or self.triggers.get((tool.name, None))
            try:
                value = handler(**arguments)
            except Exception as exc:
                self.log.fetched(**record, outcome="error", error=str(exc))
                raise
            evidence_id = value.get("id") if isinstance(value, dict) else None
            content = value.get("content") if isinstance(value, dict) else None
            fields = {
                **record,
                "outcome": "ok",
                "evidence_id": evidence_id,
                "kind": value.get("kind") if isinstance(value, dict) else None,
                "bytes": _payload_bytes(value),
                "rows": _rows(content),
                "truncation": _truncation(content),
                "missing": isinstance(content, dict) and content.get("present") is False,
            }
            if evidence_id and evidence_id in self.log.delivered():
                self.log.fetched(**fields, duplicate_of=evidence_id)
                return {
                    "duplicate_of": evidence_id,
                    "note": "identical evidence was already delivered in this session; cite that ID",
                }
            self.log.fetched(**fields)
            return value

        return replace(tool, parameters=parameters, handler=run)

    def _relation(self, ref: AssetRef) -> str:
        def quote(part: str) -> str:
            return '"' + part.replace('"', '""') + '"'

        schema = ref.schema or "main"
        return f"{quote(schema)}.{quote(ref.alias or ref.name)}"

    def probe(self, asset: str, columns: list[str], *, mode: str = "full") -> EvidenceItem:
        """The store's manifest-resolved key probe when available (catalog v2), else probe_key."""

        native = getattr(self.store, "key_probe", None)
        if callable(native):
            ref = self.resolver.resolve(asset)
            if ref is not None:
                asset = ref.unique_id if getattr(self.store, "v2", False) else ref.name
            return native(asset, columns, mode=mode)
        return self.probe_key(asset, columns)

    def probe_key(self, asset: str, columns: list[str]) -> EvidenceItem:
        ref = self.resolver.resolve(asset)
        if ref is None:
            raise KeyError(f"unknown asset {asset!r}")
        if not self.store.workspace.warehouse_path.exists():
            raise FileNotFoundError("warehouse is missing")
        relation = self._relation(ref)
        limit = self.max_rows
        with duckdb.connect(str(self.store.workspace.warehouse_path), read_only=True, config=DUCKDB_CONFIG) as con:
            con.execute("SET TimeZone='UTC'")
            described = con.execute(f"describe select * from {relation}").fetchall()
            available = {str(row[0]) for row in described}
            unknown = sorted(set(columns) - available)
            if unknown:
                raise KeyError(f"unknown columns for {ref.name}: {unknown}")
            key = ", ".join('"' + column.replace('"', '""') + '"' for column in columns)
            sample = f"(select {key} from {relation} order by {key} limit {limit}) as sample"
            scanned = int(con.execute(f"select count(*) from {sample}").fetchone()[0])
            distinct = int(con.execute(f"select count(*) from (select distinct {key} from {sample})").fetchone()[0])
            null_keys = int(
                con.execute(
                    f"select count(*) from {sample} where "
                    + " or ".join('"' + c.replace('"', '""') + '" is null' for c in columns)
                ).fetchone()[0]
            )
            examples = con.execute(
                f"select {key}, count(*) as n from {sample} group by all having count(*) > 1 "
                f"order by n desc, {key} limit 5"
            ).fetchall()
        at_limit = scanned == limit
        duplicates = scanned - distinct
        if duplicates > 0:
            verdict = "duplicates_found"
        elif at_limit:
            verdict = "inconclusive_truncated_sample"
        else:
            verdict = "unique_in_full_relation"
        content = {
            "relation": relation,
            "columns": list(columns),
            "scanned_rows": scanned,
            "sample_limit": limit,
            "at_sample_limit": at_limit,
            "distinct_tuples": distinct,
            "duplicate_rows": duplicates,
            "null_key_rows": null_keys,
            "duplicate_examples": [
                {"key": dict(zip(columns, row[:-1])), "count": int(row[-1])} for row in examples
            ],
            "verdict": verdict,
        }
        return self.store.external_evidence(
            "bounded_uniqueness_probe", source=f"warehouse:{relation}", content=content, asset=ref.name
        )

    def read_history(self, path: str | None = None) -> EvidenceItem:
        history = self.history_dir
        if history is None or not (history / ".git").exists():
            return self.store.external_evidence(
                "repository_diff_or_history",
                source="history",
                content={"present": False, "reason": "no task-local history in this workspace"},
            )
        command = [
            "git", "-C", str(history), "--no-pager", "log", "--no-color", "--date=iso-strict",
            f"--max-count={HISTORY_LOG_LIMIT}", "--name-status", "--format=commit %h %ad%n%s",
        ]
        if path:
            command += ["--", path]
        result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60)
        if result.returncode != 0:
            raise ValueError(f"git log failed: {result.stderr.strip()[:300]}")
        text = result.stdout
        truncated = len(text.encode("utf-8")) > MAX_HISTORY_BYTES
        if truncated:
            text = text.encode("utf-8")[:MAX_HISTORY_BYTES].decode("utf-8", errors="ignore")
        return self.store.external_evidence(
            "repository_diff_or_history",
            source=f"history/{path or ''}",
            content={
                "present": True,
                "path": path,
                "log": text,
                "max_commits": HISTORY_LOG_LIMIT,
                "truncated": truncated,
            },
        )
