"""E4: attribution and parity cases for the deterministic comparator arms.

Builds each ADE project once with the B1 builder, assembles public task
workspaces (INTERFACES.md §2) for a fixed, predeclared set of cases, runs
ci-rules and gx-only on each, checks the expected attribution and writes a
timing-free summary. A second pass over the predeclared re-run sample must
produce byte-identical plans, reports and resolved suites.

    uv run --group gx python experiments/comparators/attribution.py --work ~/.capy/work/e-comparators/e4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path
from typing import Any, Callable

from catalog_steward import records
from catalog_steward.ade.project import build_project, model_nodes
from catalog_steward.comparators import run_ci_rules, run_gx_only
from catalog_steward.config import REPO_ROOT
from catalog_steward.contract import load_contract

RESULTS = REPO_ROOT / "experiments/comparators/attribution_results.json"
B2_CATALOGS = REPO_ROOT / "experiments/ade_suite/catalogs"
RERUN_SAMPLE = ("helixops_saas/gx_only_compound_grain", "airbnb/gx_only_accepted_values",
                "airbnb/ci_only_missing_owner", "helixops_saas/semantic_only_prose")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stub_catalog(project: str, manifest: dict[str, Any]) -> dict[str, Any]:
    """Catalog v2 stand-in used only when B2's catalog is absent.

    Descriptions come from dbt YAML or a neutral placeholder, owners from dbt
    meta or the explicit "unknown", column claims from declared schema tests.
    """

    claims: dict[str, dict[str, dict[str, Any]]] = {}
    grains: dict[str, list[str]] = {}
    for node in manifest["nodes"].values():
        if node["resource_type"] != "test" or not node.get("attached_node"):
            continue
        meta = node.get("test_metadata") or {}
        column = (meta.get("kwargs") or {}).get("column_name") or node.get("column_name")
        target = claims.setdefault(node["attached_node"], {})
        if meta.get("name") in {"not_null", "unique"} and column:
            target.setdefault(column, {})[meta["name"]] = True
        elif meta.get("name") == "accepted_values" and column:
            target.setdefault(column, {})["accepted_values"] = list(meta["kwargs"]["values"])
        if meta.get("name") == "unique" and column:
            grains.setdefault(node["attached_node"], [column])
    assets = []
    for uid in model_nodes(manifest):
        node = manifest["nodes"][uid]
        meta = (node.get("config") or {}).get("meta") or {}
        columns = {
            column: {"description": (spec or {}).get("description") or "",
                     "claims": {"not_null": bool(claims.get(uid, {}).get(column, {}).get("not_null")),
                                "unique": bool(claims.get(uid, {}).get(column, {}).get("unique")),
                                "accepted_values": claims.get(uid, {}).get(column, {}).get("accepted_values")}}
            for column, spec in sorted((node.get("columns") or {}).items())
        }
        for column, claim in sorted(claims.get(uid, {}).items()):
            columns.setdefault(column, {"description": "", "claims": {"not_null": False, "unique": False,
                                                                       "accepted_values": None}})
            columns[column]["claims"].update(claim)
        assets.append({
            "unique_id": uid, "name": node["name"], "type": "model",
            "description": node.get("description") or f"Model {node['name']} (E4 stand-in description).",
            "owner": meta.get("owner") or "unknown", "lifecycle": "active", "canonical": True,
            "replaced_by": None, "replaces": None, "grain": grains.get(uid), "columns": columns,
        })
    return {"version": "2.0", "project": project, "assets": assets}


def base_catalog(project: str, manifest: dict[str, Any]) -> tuple[dict[str, Any], str]:
    path = B2_CATALOGS / project / "catalog.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), str(path.relative_to(REPO_ROOT))
    return stub_catalog(project, manifest), "stub"


def _asset(catalog: dict[str, Any], uid: str) -> dict[str, Any]:
    return next(item for item in catalog["assets"] if item["unique_id"] == uid)


def _remove(path: Path) -> None:
    if not path.exists():
        return
    for item in [path, *path.rglob("*")]:
        if item.is_dir() and not item.is_symlink():
            item.chmod(item.stat().st_mode | stat.S_IWUSR)
    shutil.rmtree(path)


def assemble(build: Path, destination: Path, *, project: str, scope: list[str], catalog: dict[str, Any],
             ordinal: int, warehouse_sql: list[str] | None = None) -> Path:
    _remove(destination)
    destination.mkdir(parents=True)
    shutil.copytree(build / "project", destination / "project",
                    ignore=shutil.ignore_patterns("logs", "*.msgpack", "graph.gpickle", "run"))
    (destination / "project/catalog").mkdir(exist_ok=True)
    (destination / "project/catalog/catalog.json").write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")
    (destination / "project/catalog/overrides.json").write_text('{"version": "2.0", "assets": {}}\n')
    warehouse = destination / "warehouse.duckdb"
    if not warehouse_sql:
        try:
            os.link(build / "warehouse.duckdb", warehouse)
        except OSError:
            shutil.copyfile(build / "warehouse.duckdb", warehouse)
    else:
        shutil.copyfile(build / "warehouse.duckdb", warehouse)
    if warehouse_sql:
        import duckdb

        warehouse.chmod(0o644)
        connection = duckdb.connect(str(warehouse))
        try:
            connection.execute("SET TimeZone='UTC'")
            for statement in warehouse_sql:
                connection.execute(statement)
            connection.execute("CHECKPOINT")
        finally:
            connection.close()
    if warehouse_sql:
        warehouse.chmod(0o444)
    task = {"schema": "public-task/1",
            "task_id": records.opaque_task_id("e4-attribution", project, "e4-1", 20261203, ordinal),
            "project": project, "mode": "remediation", "scope": scope,
            "contract_version": load_contract()["version"],
            "instruction": "Review the scoped assets for catalog hygiene issues and write a final plan."}
    (destination / "task.json").write_text(json.dumps(task, indent=2, sort_keys=True) + "\n")
    (destination / "instruction.md").write_text(task["instruction"] + "\n")
    return destination


Case = dict[str, Any]


def cases(project: str, catalog: dict[str, Any]) -> list[Case]:
    """Predeclared cases. Expected = set of (issue_type, field) findings per arm."""

    def edit(uid: str, fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
        copy = json.loads(json.dumps(catalog))
        fn(_asset(copy, uid))
        return copy

    def drop_owner(asset: dict[str, Any]) -> None:
        asset.pop("owner")

    if project == "helixops_saas":
        revenue = "model.helixops_saas.fct_monthly_revenue"
        roster = "model.helixops_saas.int_workspace_roster"

        def revenue_grain(asset: dict[str, Any]) -> None:
            asset["grain"] = ["account_id", "invoice_month"]

        def roster_grain(asset: dict[str, Any]) -> None:
            asset["grain"] = ["account_id", "user_id"]

        def prose(asset: dict[str, Any]) -> None:
            asset["grain"] = ["account_id", "invoice_month"]
            asset["description"] = ("Monthly revenue per account, counting only fully collected invoices; "
                                    "open and past-due invoices are excluded.")

        clean = edit(revenue, revenue_grain)
        return [
            {"name": "clean_control", "scope": [revenue], "catalog": clean,
             "expect": {"ci-rules": set(), "gx-only": set()}, "kind": "clean"},
            {"name": "ci_only_missing_owner", "scope": [revenue],
             "catalog": edit(revenue, lambda a: (revenue_grain(a), drop_owner(a))),
             "expect": {"ci-rules": {("missing_required_metadata", "owner")}, "gx-only": set()}, "kind": "ci_only"},
            {"name": "gx_only_compound_grain", "scope": [roster], "catalog": edit(roster, roster_grain),
             "expect": {"ci-rules": set(), "gx-only": {("grain_or_join_drift", "grain")}}, "kind": "gx_only"},
            {"name": "semantic_only_prose", "scope": [revenue], "catalog": edit(revenue, prose),
             "expect": {"ci-rules": set(), "gx-only": set()}, "kind": "semantic_only"},
        ]
    hosts = "model.airbnb.dim_hosts"
    reviews = "model.airbnb.fct_reviews"
    monthly = "model.airbnb.monthly_agg_reviews"

    def prose(asset: dict[str, Any]) -> None:
        asset["description"] = "Weekly review totals per sentiment, restricted to superhost listings."

    dirty = [
        "INSERT INTO main.fct_reviews SELECT LISTING_ID, REVIEW_DATE, REVIEWER_NAME, REVIEW_TEXT, 'mixed' "
        "FROM main.fct_reviews ORDER BY LISTING_ID, REVIEW_DATE, REVIEWER_NAME LIMIT 1",
    ]
    return [
        {"name": "clean_control", "scope": [monthly], "catalog": catalog,
         "expect": {"ci-rules": set(), "gx-only": set()}, "kind": "clean"},
        {"name": "clean_truncated", "scope": [hosts], "catalog": catalog,
         "expect": {"ci-rules": set(), "gx-only": set()}, "kind": "clean_truncated"},
        {"name": "ci_only_missing_owner", "scope": [hosts], "catalog": edit(hosts, drop_owner),
         "expect": {"ci-rules": {("missing_required_metadata", "owner")}, "gx-only": set()}, "kind": "ci_only"},
        {"name": "gx_only_accepted_values", "scope": [reviews], "catalog": catalog, "warehouse_sql": dirty,
         "expect": {"ci-rules": set(), "gx-only": {("unsupported_reliability_claim", "columns.REVIEW_SENTIMENT.accepted_values")}},
         "kind": "gx_only"},
        {"name": "semantic_only_prose", "scope": [monthly], "catalog": edit(monthly, prose),
         "expect": {"ci-rules": set(), "gx-only": set()}, "kind": "semantic_only"},
    ]


def _run_arm(arm: str, workspace: Path, out: Path) -> dict[str, Any]:
    if out.exists():
        shutil.rmtree(out)
    report = run_ci_rules(workspace, out) if arm == "ci-rules" else run_gx_only(workspace, out)
    plan = json.loads((out / "plan.json").read_text())
    errors = records.validation_errors("final_plan", plan)
    files = sorted(name for name in ("plan.json", "report.json", "expectations.json", "evidence.json") if (out / name).exists())
    summary = {
        "plan_valid": not errors,
        "plan_errors": errors,
        "findings": sorted([finding["issue_type"], finding["asset"], finding["field"]] for finding in plan["findings"]),
        "gate_or_status": report.get("gate") or report.get("status"),
        "status_counts": report["status_counts"],
        "usage": report["usage"],
        "protected_inputs_unchanged": report["protected_inputs"]["unchanged"],
        "output_sha256": {name: _sha(out / name) for name in files},
        "checks": [{"id": check.get("rule") or check.get("expectation_id"), "asset": check["asset"],
                    "kind": check.get("kind"), "status": check["status"]} for check in report["checks"]],
    }
    if arm == "gx-only":
        summary["samples"] = {asset: {"relation_rows": sample.get("relation_rows"),
                                      "projections": [{key: projection.get(key) for key in
                                                       ("kind", "columns", "order_by", "rows_fetched", "truncated")}
                                                      for projection in sample.get("projections", [])]}
                              for asset, sample in report["samples"].items()}
        summary["detections"] = [{key: item[key] for key in ("asset", "issue_type", "field", "verdict")}
                                 | {"missing_evidence": item["evidence_contract"]["missing"]}
                                 for item in report["detections"]]
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", type=Path, required=True, help="scratch directory outside the repository")
    parser.add_argument("--out", type=Path, default=RESULTS)
    parser.add_argument("--projects", nargs="+", default=["helixops_saas", "airbnb"])
    parser.add_argument("--keep-workspaces", action="store_true")
    args = parser.parse_args(argv)
    work = args.work.resolve()
    if work.is_relative_to(REPO_ROOT):
        raise SystemExit("--work must be outside the repository")
    os.environ.setdefault("GX_ANALYTICS_ENABLED", "False")
    summary: dict[str, Any] = {"schema": "comparator-attribution/1", "rerun_sample": list(RERUN_SAMPLE),
                               "projects": {}, "failures": []}
    for project in args.projects:
        build = work / "builds" / project
        if not (build / "warehouse.duckdb").exists():
            build_project(project, build)
        manifest = json.loads((build / "project/target/manifest.json").read_text())
        catalog, catalog_source = base_catalog(project, manifest)
        project_summary: dict[str, Any] = {"catalog_source": catalog_source, "cases": {}}
        for ordinal, case in enumerate(cases(project, catalog)):
            workspace = assemble(build, work / "ws" / project / case["name"], project=project, scope=case["scope"],
                                 catalog=case["catalog"], ordinal=ordinal, warehouse_sql=case.get("warehouse_sql"))
            entry: dict[str, Any] = {"kind": case["kind"], "scope": case["scope"],
                                     "input_hash": records.input_hash(workspace), "arms": {}}
            for arm in ("ci-rules", "gx-only"):
                result = _run_arm(arm, workspace, work / "out" / project / case["name"] / arm)
                observed = {(issue, field) for issue, _asset, field in result["findings"]}
                result["expected"] = sorted(list(item) for item in case["expect"][arm])
                result["attribution_ok"] = observed == case["expect"][arm]
                if not result["attribution_ok"] or not result["plan_valid"] or not result["protected_inputs_unchanged"] \
                        or result["usage"]["llm_calls"] != 0:
                    summary["failures"].append(f"{project}/{case['name']}/{arm}")
                if f"{project}/{case['name']}" in RERUN_SAMPLE:
                    again = _run_arm(arm, workspace, work / "rerun" / project / case["name"] / arm)
                    result["rerun_identical"] = again["output_sha256"] == result["output_sha256"]
                    if not result["rerun_identical"]:
                        summary["failures"].append(f"{project}/{case['name']}/{arm}/rerun")
                entry["arms"][arm] = result
            project_summary["cases"][case["name"]] = entry
            if not args.keep_workspaces:
                _remove(workspace)
        summary["projects"][project] = project_summary
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    for project, project_summary in summary["projects"].items():
        for name, entry in project_summary["cases"].items():
            cells = []
            for arm, result in entry["arms"].items():
                rerun = "" if "rerun_identical" not in result else f" rerun={'same' if result['rerun_identical'] else 'DIFF'}"
                cells.append(f"{arm}={result['gate_or_status']}:{len(result['findings'])}f"
                             f"{'' if result['attribution_ok'] else ' UNEXPECTED'}{rerun}")
            print(f"{project:<14} {name:<26} {'  '.join(cells)}")
    print(f"failures: {summary['failures'] or 'none'}")
    return 1 if summary["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
