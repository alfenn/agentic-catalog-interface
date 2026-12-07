"""Run inside a project image (as the agent user) and print a JSON verification record."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, "/opt/ade")

import duckdb  # noqa: E402
import project as builder  # noqa: E402

WORKSPACE = Path("/workspace")


def _version(command: list[str]) -> str:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    return (result.stdout or result.stderr).strip().splitlines()[0] if result.returncode == 0 else f"error {result.returncode}"


def main() -> int:
    record = json.loads(Path("/opt/ade/build/build_record.json").read_text(encoding="utf-8"))
    project_dir = WORKSPACE / "project"
    warehouse = WORKSPACE / "warehouse.duckdb"
    manifest = builder.load_manifest(project_dir)
    relations = builder.resolved_relations(manifest)
    present = {r.lower() for r in builder.warehouse_relations(warehouse)}
    try:
        duckdb.connect(str(warehouse)).close()
        writable_connect = True
    except duckdb.Error:
        writable_connect = False
    with duckdb.connect(str(warehouse), read_only=True) as con:
        frozen = [str(v) for v in con.execute("SELECT now(), current_date").fetchone()]
    compile_run = subprocess.run(
        ["dbt", "compile", "--no-use-colors", "--quiet"], cwd=project_dir, capture_output=True, text=True, check=False
    )
    out = {
        "project": record["project"],
        "uid": os.getuid(),
        "model_nodes": len(builder.model_nodes(manifest)),
        "relations": relations,
        "relations_missing": sorted(r for r in relations.values() if r.lower() not in present),
        "baseline_tests": record["tests"],
        "baseline_test_summary": record["test_summary"],
        "frozen_clock": frozen,
        "warehouse_mode": oct(warehouse.stat().st_mode & 0o777),
        "warehouse_owner_uid": warehouse.stat().st_uid,
        "warehouse_writable_by_agent": os.access(warehouse, os.W_OK),
        "warehouse_read_write_connect": writable_connect,
        "project_writable_by_agent": os.access(project_dir, os.W_OK),
        "dbt_compile_read_only_exit": compile_run.returncode,
        "warehouse_sha256": builder.sha256_file(warehouse),
        "warehouse_content_digest": builder.warehouse_content_digest(warehouse),
        "raw_database_sha256": builder.sha256_file(Path(f"/opt/ade/raw/{record['project']}.duckdb")),
        "versions": {
            "python": sys.version.split()[0],
            "dbt-core": version("dbt-core"),
            "dbt-duckdb": version("dbt-duckdb"),
            "duckdb": duckdb.__version__,
            "git": _version(["git", "--version"]),
            "node": _version(["node", "--version"]),
            "codex": _version(["codex", "--version"]),
        },
    }
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
