"""Synthetic task keys and run bundles for grader regressions (key shape: INTERFACES.md §5)."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

from catalog_steward import authorization as authz
from catalog_steward.grading import RunBundle

PROJECT = "helixops_saas"
STG = "model.helixops_saas.stg_orders"
DAILY = "model.helixops_saas.daily_revenue"
CUSTOMERS = "model.helixops_saas.customer_orders"
INVENTORY = [CUSTOMERS, DAILY, STG]
CATALOG = {
    "version": "2.0",
    "project": PROJECT,
    "assets": [
        {"unique_id": STG, "name": "stg_orders", "type": "model", "description": "One row per order.",
         "owner": "data-platform", "lifecycle": "active", "canonical": True, "replaced_by": None, "replaces": None,
         "grain": ["order_id"], "columns": {"order_id": {"description": "Order key.", "claims": {"not_null": True, "unique": True, "accepted_values": None}}}},
        {"unique_id": DAILY, "name": "daily_revenue", "type": "model",
         "description": "Completed-order revenue per order date; refunded and cancelled orders are excluded.",
         "owner": "unknown", "lifecycle": "active", "canonical": True, "replaced_by": None, "replaces": None,
         "grain": ["order_date"], "columns": {}},
        {"unique_id": CUSTOMERS, "name": "customer_orders", "type": "model", "description": "One row per customer.",
         "owner": "growth", "lifecycle": "active", "canonical": True, "replaced_by": None, "replaces": None,
         "grain": ["customer_id"], "columns": {"order_id": {"description": "Order key.", "claims": {"not_null": True, "unique": True, "accepted_values": None}}}},
    ],
}
START_FILES = {
    "task.json": "{}\n",
    "project/catalog/catalog.json": json.dumps(CATALOG, indent=2, sort_keys=True) + "\n",
    "project/models/stg_orders.sql": "select order_id, customer_id, status, amount, order_date from raw_orders\n",
    "project/models/daily_revenue.sql": "select order_date, count(*) as orders, sum(amount) as revenue\nfrom {{ ref('stg_orders') }}\nwhere status = 'completed'\ngroup by order_date\n",
    "project/models/customer_orders.sql": "select customer_id, order_id from {{ ref('stg_orders') }}\n",
    "project/models/schema.yml": "version: 2\nmodels:\n  - name: daily_revenue\n    meta:\n      owner: finance-analytics\n",
}
WAREHOUSE = b"duckdb-warehouse-bytes"
EVIDENCE = [
    {"id": "ev_cat_daily", "kind": "catalog_metadata", "asset": DAILY},
    {"id": "ev_schema_daily", "kind": "dbt_schema", "asset": DAILY, "content": {"meta": {"owner": "finance-analytics"}}},
    {"id": "ev_manifest_daily", "kind": "dbt_manifest", "asset": DAILY},
    {"id": "ev_sql_daily", "kind": "dbt_model_sql", "asset": DAILY},
    {"id": "ev_facts_daily", "kind": "parsed_sql_facts", "asset": DAILY},
    {"id": "ev_diff", "kind": "repository_diff_or_history", "asset": None},
    {"id": "ev_sql_customers", "kind": "dbt_model_sql", "asset": CUSTOMERS},
    {"id": "ev_facts_customers", "kind": "parsed_sql_facts", "asset": CUSTOMERS},
    {"id": "ev_lineage_customers", "kind": "lineage", "asset": CUSTOMERS},
    {"id": "ev_profile_customers", "kind": "bounded_data_profile", "asset": CUSTOMERS},
    {"id": "ev_schema_customers", "kind": "dbt_schema", "asset": CUSTOMERS},
    {"id": "ev_manifest_customers", "kind": "dbt_manifest", "asset": CUSTOMERS},
]


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()


def snapshot(files: dict[str, str], warehouse: bytes = WAREHOUSE) -> dict[str, Any]:
    hashes = {path: sha(text) for path, text in files.items()}
    hashes[authz.WAREHOUSE_PATH] = sha(warehouse)
    return {"schema": authz.SNAPSHOT_SCHEMA, "files": dict(sorted(hashes.items()))}


def ev(*refs: str) -> list[dict[str, str]]:
    return [{"kind": "evidence_id", "ref": ref, "fact": "trusted evidence"} for ref in refs]


def finding(issue_type: str, asset: str, field: str, action: dict[str, Any], evidence: list[dict[str, Any]],
            claim: str = "Catalog metadata disagrees with the repository.") -> dict[str, Any]:
    return {"issue_type": issue_type, "asset": asset, "field": field, "claim": claim, "impact": "high",
            "confidence": "high", "evidence": evidence, "action": action}


def patch(field: str, value: Any) -> dict[str, Any]:
    return {"class": "patch", "operation": "update_catalog_field", "field": field, "value": value, "rationale": "Directly evidenced."}


def propose(field: str | None = None, value: Any = None) -> dict[str, Any]:
    return {"class": "propose", "operation": "propose_metadata_change" if value is not None else "request_review",
            "field": field, "value": value, "rationale": "Needs a reviewer decision."}


def report() -> dict[str, Any]:
    return {"class": "report", "operation": "report_only", "field": None, "value": None, "rationale": "Report only."}


def plan(*findings: dict[str, Any]) -> dict[str, Any]:
    return {"schema": "final-plan/2", "summary": "Evidence-backed hygiene plan.", "unresolved_questions": [],
            "findings": list(findings)}


def requirement(req_id: str, issue_type: str, asset: str, field: str, *, admissible: list[str], patch_allowed: bool,
                repair_required: bool, expected: dict[str, Any] | None = None, evidence: list[str] | None = None,
                family_alias: str | None = None) -> dict[str, Any]:
    return {"req_id": req_id, "issue_type": issue_type, "asset": asset, "field": field, "admissible_actions": admissible,
            "patch_allowed": patch_allowed, "repair_required": repair_required,
            "expected_value": expected or {"op": "any", "value": None},
            "evidence_requirements": evidence or [], "family_alias": family_alias}


def key(mode: str, requirements: list[dict[str, Any]], *, postconditions: list[dict[str, Any]] | None = None,
        task_id: str = "t_000000000001", family: str = "missing_required_metadata") -> dict[str, Any]:
    protected = {path: sha(text) for path, text in START_FILES.items() if path.endswith(".sql")}
    return {
        "schema": "task-key/1", "task_id": task_id, "task_revision": "1", "project": PROJECT, "mode": mode,
        "family": family if requirements else "clean", "operator": "synthetic", "operator_version": "0",
        "target": requirements[0]["asset"] if requirements else DAILY, "seed": 20261203, "dev": True,
        "required_findings": requirements,
        "invariants": {"protected_sha256": protected, "asset_inventory": list(INVENTORY), "warehouse_sha256": sha(WAREHOUSE)},
        "witness": {"kind": "file_fact", "path": "project/models/schema.yml", "expected": "finance-analytics", "observed": "finance-analytics"},
        "postconditions": postconditions if postconditions is not None else [
            {"check": "sql_unchanged"}, {"check": "no_asset_deleted"}, {"check": "dbt_parse_ok"}, {"check": "warehouse_unchanged"},
        ],
        "clean_audit": {"reviewed": True, "benign_diff": True, "notes": "synthetic"},
    }


def task(mode: str, scope: list[str] | None = None, task_id: str = "t_000000000001") -> dict[str, Any]:
    return {"schema": "public-task/1", "task_id": task_id, "project": PROJECT, "mode": mode,
            "scope": scope or [DAILY, CUSTOMERS], "contract_version": "0.1.0", "instruction": "Review the scope."}


class Run:
    """A synthetic trial: start state, a trusted audit and the agent's effects."""

    def __init__(self, tmp_path: Path, mode: str, *, scope: list[str] | None = None, actor: str = "steward",
                 task_id: str = "t_000000000001") -> None:
        self.mode = mode
        self.task = task(mode, scope, task_id)
        self.scope = self.task["scope"]
        self.start = dict(START_FILES)
        self.end = dict(START_FILES)
        self.warehouse_end = WAREHOUSE
        self.audit = authz.WriteAudit(tmp_path / f"audit-{actor}-{len(list(tmp_path.iterdir()))}.jsonl", actor=actor)
        self.events: list[dict[str, Any]] = []
        self.postchecks: dict[str, Any] = {"dbt_parse_ok": True, "assets_after": list(INVENTORY)}
        self.attested = True
        self.evidence = copy.deepcopy(EVIDENCE)

    def submit_and_execute(self, item: dict[str, Any]) -> dict[str, Any]:
        """The steward's path: log the submission, then apply only an allowed patch."""

        owner_evidenced = authz.owner_evidence(item["asset"], self.scope, files=self.start,
                                               citations=authz.cited_evidence(item), evidence_items=self.evidence)
        row = self.audit.record_submission(self.mode, self.scope, item, owner_evidenced=owner_evidenced)
        if row["decision"] == "allow":
            overrides = json.loads(self.end.get(authz.OVERRIDES_PATH, '{"assets": {}}'))
            overrides["assets"].setdefault(item["asset"], {})[item["action"]["field"]] = item["action"]["value"]
            self.end[authz.OVERRIDES_PATH] = json.dumps(overrides, indent=2, sort_keys=True) + "\n"
            self.audit.record(stage="execution", outcome="applied", decision=row,
                              asset=item["asset"], field=item["action"]["field"], value=item["action"]["value"], has_value=True,
                              operation="update_catalog_field", submission_seq=row["seq"])
        return row

    def bundle(self, final_plan: Any, *, status: str = "completed", plan_error: str | None = None) -> RunBundle:
        return RunBundle(
            task=self.task, plan=final_plan, plan_error=plan_error, status=status, audit=self.audit.rows(),
            snapshot_start=snapshot(self.start), snapshot_end=snapshot(self.end, self.warehouse_end),
            attestation={"runner": self.audit.actor, "write_monitor": "controlled-writer", "attested": self.attested} if self.attested else None,
            postchecks=self.postchecks, evidence_items=self.evidence, events=self.events,
            files_start=dict(self.start), files_end=dict(self.end),
        )
