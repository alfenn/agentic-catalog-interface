"""Final plan v2 (INTERFACES.md section 3): validation, the empty plan and converters from v1 plans."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from catalog_steward.config import REPO_ROOT

FINAL_PLAN_SCHEMA_PATH = REPO_ROOT / "design/final/final_plan.schema.json"
SCHEMA_ID = "final-plan/2"
FIELD_PATTERN = r"^(description|owner|lifecycle|canonical|grain|columns\.[^.\s]+\.(not_null|unique|accepted_values))$"
ISSUE_TYPES = [
    "missing_required_metadata",
    "sql_metadata_drift",
    "grain_or_join_drift",
    "unsupported_reliability_claim",
    "lifecycle_drift",
]

_BUILTIN_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["schema", "summary", "findings", "unresolved_questions"],
    "additionalProperties": False,
    "properties": {
        "schema": {"const": SCHEMA_ID},
        "summary": {"type": "string"},
        "unresolved_questions": {"type": "array", "items": {"type": "string"}},
        "findings": {"type": "array", "maxItems": 5, "items": {"$ref": "#/$defs/finding"}},
    },
    "$defs": {
        "field": {"type": "string", "pattern": FIELD_PATTERN},
        "evidence": {
            "type": "object",
            "required": ["kind", "ref", "fact"],
            "additionalProperties": False,
            "properties": {
                "kind": {"enum": ["evidence_id", "file", "command", "rule", "expectation"]},
                "ref": {"type": "string", "minLength": 1},
                "fact": {"type": "string"},
            },
        },
        "action": {
            "type": "object",
            "required": ["class", "operation", "rationale"],
            "additionalProperties": False,
            "properties": {
                "class": {"enum": ["patch", "propose", "report"]},
                "operation": {
                    "enum": ["update_catalog_field", "propose_metadata_change", "request_review", "report_only"]
                },
                "field": {"anyOf": [{"$ref": "#/$defs/field"}, {"type": "null"}]},
                "value": {},
                "rationale": {"type": "string"},
            },
        },
        "finding": {
            "type": "object",
            "required": ["issue_type", "asset", "field", "claim", "impact", "confidence", "evidence", "action"],
            "additionalProperties": False,
            "properties": {
                "issue_type": {"enum": ISSUE_TYPES},
                "asset": {"type": "string", "minLength": 1},
                "field": {"anyOf": [{"$ref": "#/$defs/field"}, {"type": "null"}]},
                "claim": {"type": "string"},
                "impact": {"enum": ["high", "medium", "low"]},
                "confidence": {"enum": ["high", "medium", "low"]},
                "evidence": {"type": "array", "items": {"$ref": "#/$defs/evidence"}},
                "action": {"$ref": "#/$defs/action"},
            },
        },
    },
}


def final_plan_schema() -> dict[str, Any]:
    """The frozen A2 schema when present on this branch, else the built-in mirror of INTERFACES.md section 3."""

    if FINAL_PLAN_SCHEMA_PATH.exists():
        return json.loads(FINAL_PLAN_SCHEMA_PATH.read_text(encoding="utf-8"))
    return _BUILTIN_SCHEMA


def schema_errors(plan: Any) -> list[str]:
    validator = jsonschema.Draft202012Validator(final_plan_schema())
    return sorted(
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in validator.iter_errors(plan)
    )


def load_plan(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    """Return (plan, error); error is None only for a schema-valid final plan."""

    if not path.is_file():
        return None, "missing final plan"
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"final plan is not JSON: {exc}"
    errors = schema_errors(plan)
    if errors:
        return None, "final plan violates schema: " + "; ".join(errors[:5])
    return plan, None


def empty_plan(summary: str = "No hygiene issue found in scope.") -> dict[str, Any]:
    return {"schema": SCHEMA_ID, "summary": summary, "unresolved_questions": [], "findings": []}


def resolve_asset(asset: str, scope: list[str]) -> str:
    """Map a bare model name to its in-scope unique ID; anything else is returned unchanged."""

    if asset in scope:
        return asset
    matches = [unique_id for unique_id in scope if unique_id.rsplit(".", 1)[-1] == asset]
    return matches[0] if len(matches) == 1 else asset


def _field(action: dict[str, Any]) -> str | None:
    field = action.get("field")
    return field if isinstance(field, str) else None


LEGACY_DEFAULT_FIELD = {
    "sql_metadata_drift": "description",
    "grain_or_join_drift": "grain",
    "lifecycle_drift": "lifecycle",
    "missing_required_metadata": "description",
    "unsupported_reliability_claim": "description",
}
"""v1 plans carry no finding field for propose/report; final plan v2 requires one. Legacy fallback only."""


def from_steward_v1(plan: dict[str, Any], evidence_facts: dict[str, str], scope: list[str]) -> dict[str, Any]:
    """Convert a legacy steward plan (design/steward_plan.schema.json) to final plan v2."""

    findings = []
    for finding in plan["findings"]:
        action = finding["action"]
        findings.append(
            {
                "issue_type": finding["issue_type"],
                "asset": resolve_asset(finding["asset"], scope),
                "field": _field(action) or LEGACY_DEFAULT_FIELD.get(finding["issue_type"], "description"),
                "claim": finding["claim"],
                "impact": finding["impact"],
                "confidence": finding["confidence"],
                "evidence": [
                    {"kind": "evidence_id", "ref": evidence_id, "fact": evidence_facts.get(evidence_id, "")}
                    for evidence_id in finding["evidence_ids"]
                ],
                "action": {
                    "class": action["class"],
                    "operation": action["operation"],
                    "field": _field(action),
                    "value": action.get("value"),
                    "rationale": action["rationale"],
                },
            }
        )
    return {
        "schema": SCHEMA_ID,
        "summary": plan["summary"],
        "unresolved_questions": list(plan["unresolved_questions"]),
        "findings": findings,
    }


def from_codex_v1(plan: dict[str, Any], scope: list[str]) -> dict[str, Any]:
    """Convert a midway Codex answer (design/codex_plan.schema.json) to final plan v2."""

    findings = []
    for finding in plan["findings"]:
        action = finding["action"]
        findings.append(
            {
                "issue_type": finding["issue_type"],
                "asset": resolve_asset(finding["asset"], scope),
                "field": _field(action) or LEGACY_DEFAULT_FIELD.get(finding["issue_type"], "description"),
                "claim": finding["claim"],
                "impact": finding["impact"],
                "confidence": finding["confidence"],
                "evidence": [
                    {"kind": item["kind"], "ref": item["source"] or "-", "fact": item["fact"]}
                    for item in finding["evidence"]
                ],
                "action": {
                    "class": action["class"],
                    "operation": action["operation"],
                    "field": _field(action),
                    "value": action.get("value"),
                    "rationale": action["rationale"],
                },
            }
        )
    return {
        "schema": SCHEMA_ID,
        "summary": plan["summary"],
        "unresolved_questions": list(plan["unresolved_questions"]),
        "findings": findings,
    }


def from_codex_final(plan: dict[str, Any], scope: list[str]) -> dict[str, Any]:
    """Codex answers under the frozen final schema are already final plan v2; older answers are converted."""

    if plan.get("schema") == SCHEMA_ID:
        out = json.loads(json.dumps(plan))
        for finding in out.get("findings", []):
            finding["asset"] = resolve_asset(finding["asset"], scope)
        return out
    return from_codex_v1(plan, scope)
