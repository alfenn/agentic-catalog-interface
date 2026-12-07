"""Build and inspect the ADE-derived dbt projects.

A build copies the pinned project source (plus an optional overlay) into a
fresh directory, vendors locked packages from the verified cache, copies the
raw DuckDB release file (the cached file is never opened for writing), pins
the clock, runs `dbt run --full-refresh`, `dbt test`, `dbt docs generate` and
finally `dbt compile --full-refresh` (so `target/compiled` and the manifest's
`compiled_code` show the full-refresh branch of incremental models, matching
the warehouse), then checkpoints the warehouse and leaves it read-only (mode 0444, default
dbt target opens it with `access_mode: READ_ONLY`).

Clock pinning: HelixOps views call `now()` and Airbnb's incremental branches
use `CURRENT_DATE`. The builder persists DuckDB macros named `now`, `today`,
`current_date`, `current_timestamp` and `get_current_timestamp` in the
warehouse's `main` schema, returning the project's `frozen_now`. Unqualified
calls resolve to these macros, so the build and every later read-only query see
the same instant. `TZ=UTC` is set for every dbt process (and in the images)
so `to_timestamp(...)::timestamp` casts do not depend on the host time zone;
readers outside the images should `SET TimeZone = 'UTC'` before querying views.

This module depends only on the standard library and `duckdb` so the image
build can run it standalone (`python project.py build-dir ...`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import duckdb

BUILD_RECORD = "build_record.json"
TIME_MACROS = ("now", "today", "current_date", "current_timestamp", "get_current_timestamp")
IGNORED_SOURCE_PARTS = {"target", "dbt_packages", "logs", ".user.yml"}
PROFILE_TEMPLATE = """{profile}:
  target: dev
  outputs:
    dev:
      type: duckdb
      path: "{{{{ env_var('CATALOG_STEWARD_WAREHOUSE_PATH', '{default_path}') }}}}"
      schema: main
      threads: {threads}
      config_options:
        access_mode: READ_ONLY
    build:
      type: duckdb
      path: "{{{{ env_var('CATALOG_STEWARD_WAREHOUSE_PATH', '{default_path}') }}}}"
      schema: main
      threads: {threads}
"""


class BuildError(RuntimeError):
    """A dbt step needed to materialize the project failed."""


@dataclass
class BuildRecord:
    project: str
    project_dir: str
    warehouse: str
    raw_database_sha256: str
    frozen_now: str
    timezone: str
    mode: str
    dbt_version: str
    duckdb_version: str
    compiled_mode: str = "full_refresh"
    steps: list[dict[str, Any]] = field(default_factory=list)
    model_nodes: list[str] = field(default_factory=list)
    relations: dict[str, str] = field(default_factory=dict)
    tests: dict[str, str] = field(default_factory=dict)
    test_summary: dict[str, int] = field(default_factory=dict)
    manifest_sha256: str = ""
    warehouse_sha256: str = ""
    warehouse_content_digest: str = ""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _ignore(directory: str, names: list[str]) -> set[str]:
    return {n for n in names if n in IGNORED_SOURCE_PARTS or n.endswith((".duckdb", ".duckdb.wal"))}


def extract_package(archive: Path, destination: Path) -> None:
    """Extract a GitHub source tarball into `destination`, dropping its top directory."""

    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar.getmembers():
            parts = Path(member.name).parts[1:]
            if not parts or not (member.isfile() or member.isdir()):
                continue
            member.name = str(Path(*parts))
            tar.extract(member, destination, filter="data")


def prepare_project(
    source: Path,
    project_dir: Path,
    *,
    profile: str,
    packages: dict[str, Path] | None = None,
    overlay: Path | None = None,
    default_warehouse: str = "/workspace/warehouse.duckdb",
    threads: int = 1,
) -> None:
    """Copy the project source (+ overlay), vendor packages and write a DuckDB-only profile."""

    if project_dir.exists():
        raise FileExistsError(f"refusing to overwrite {project_dir}")
    shutil.copytree(source, project_dir, ignore=_ignore)
    if overlay is not None:
        shutil.copytree(overlay, project_dir, dirs_exist_ok=True, ignore=_ignore)
    for name, archive in (packages or {}).items():
        extract_package(archive, project_dir / "dbt_packages" / name)
    (project_dir / "profiles.yml").write_text(
        PROFILE_TEMPLATE.format(profile=profile, default_path=default_warehouse, threads=threads),
        encoding="utf-8",
    )


def seed_warehouse(raw_database: Path, warehouse: Path, frozen_now: str) -> None:
    """Copy the raw DB to `warehouse` and persist the frozen clock macros in it."""

    if warehouse.exists():
        raise FileExistsError(f"refusing to overwrite {warehouse}")
    warehouse.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(raw_database, warehouse)
    warehouse.chmod(0o644)
    instant = frozen_now.replace("'", "")
    with duckdb.connect(str(warehouse)) as con:
        con.execute(f"CREATE OR REPLACE MACRO main.now() AS TIMESTAMP '{instant}'")
        con.execute(f"CREATE OR REPLACE MACRO main.get_current_timestamp() AS TIMESTAMP '{instant}'")
        con.execute(f"CREATE OR REPLACE MACRO main.current_timestamp() AS TIMESTAMP '{instant}'")
        con.execute(f"CREATE OR REPLACE MACRO main.today() AS DATE '{instant[:10]}'")
        con.execute(f"CREATE OR REPLACE MACRO main.current_date() AS DATE '{instant[:10]}'")
        con.execute("CHECKPOINT")


def finalize_warehouse(warehouse: Path) -> None:
    """Checkpoint, drop any WAL and leave the file read-only."""

    with duckdb.connect(str(warehouse)) as con:
        con.execute("CHECKPOINT")
    Path(f"{warehouse}.wal").unlink(missing_ok=True)
    warehouse.chmod(0o444)


def dbt_environment(project_dir: Path, warehouse: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DBT_")}
    env.update(
        {
            "TZ": "UTC",
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "DBT_PROFILES_DIR": str(project_dir),
            "DBT_PROJECT_DIR": str(project_dir),
            "CATALOG_STEWARD_WAREHOUSE_PATH": str(warehouse),
        }
    )
    return env


def _dbt_executable() -> str:
    candidate = Path(sys.executable).with_name("dbt")
    return str(candidate) if candidate.exists() else "dbt"


def _run_dbt(args: list[str], project_dir: Path, warehouse: Path, log: Path) -> dict[str, Any]:
    command = [_dbt_executable(), *args, "--target", "build", "--no-use-colors"]
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"$ dbt {' '.join(args)}\n")
        handle.flush()
        result = subprocess.run(
            command,
            cwd=project_dir,
            env=dbt_environment(project_dir, warehouse),
            stdout=handle,
            stderr=subprocess.STDOUT,
            check=False,
        )
    step: dict[str, Any] = {"command": ["dbt", *args], "exit_code": result.returncode}
    run_results = project_dir / "target" / "run_results.json"
    if run_results.exists():
        payload = json.loads(run_results.read_text(encoding="utf-8"))
        step["results"] = {r["unique_id"]: r["status"] for r in payload.get("results", [])}
    return step


def model_nodes(manifest: dict[str, Any]) -> list[str]:
    """Model unique IDs that belong to the root project (packages excluded)."""

    project = manifest["metadata"].get("project_name")
    return sorted(
        uid
        for uid, node in manifest["nodes"].items()
        if node["resource_type"] == "model" and node.get("package_name") == project
    )


def resolved_relations(manifest: dict[str, Any]) -> dict[str, str]:
    """Map each root-project model to `database.schema.alias`."""

    return {
        uid: f"{manifest['nodes'][uid]['database']}.{manifest['nodes'][uid]['schema']}.{manifest['nodes'][uid]['alias']}"
        for uid in model_nodes(manifest)
    }


def load_manifest(project_dir: Path) -> dict[str, Any]:
    return json.loads((project_dir / "target" / "manifest.json").read_text(encoding="utf-8"))


def baseline_test_results(record: BuildRecord | dict[str, Any]) -> dict[str, str]:
    tests = record.tests if isinstance(record, BuildRecord) else record["tests"]
    return dict(tests)


def summarize_tests(tests: dict[str, str]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for status in tests.values():
        summary[status] = summary.get(status, 0) + 1
    return dict(sorted(summary.items()))


def warehouse_relations(warehouse: Path) -> set[str]:
    """Relations (tables and views) present in the warehouse, opened read-only."""

    with duckdb.connect(str(warehouse), read_only=True) as con:
        rows = con.execute(
            "SELECT table_catalog, table_schema, table_name FROM information_schema.tables"
        ).fetchall()
    return {".".join(row) for row in rows}


def warehouse_content_digest(warehouse: Path) -> str:
    """Order-independent fingerprint of every relation's schema and rows.

    DuckDB files are not byte-reproducible across builds, so build equivalence
    is checked on content: per relation, column names/types, row count and the
    sum of row hashes.
    """

    summary = {}
    with duckdb.connect(str(warehouse), read_only=True) as con:
        con.execute("SET TimeZone = 'UTC'")
        rows = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables ORDER BY 1, 2"
        ).fetchall()
        for schema, name in rows:
            relation = f'"{schema}"."{name}"'
            columns = con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
                [schema, name],
            ).fetchall()
            count, total = con.execute(f"SELECT count(*), sum(hash(t)::HUGEINT) FROM {relation} t").fetchone()
            summary[f"{schema}.{name}"] = [columns, count, str(total)]
    payload = json.dumps(summary, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def build_dir(
    *,
    project: str,
    project_dir: Path,
    raw_database: Path,
    warehouse: Path,
    frozen_now: str,
    expected_model_nodes: int | None = None,
    record_path: Path | None = None,
) -> BuildRecord:
    """Materialize an already prepared project directory into a fresh read-only warehouse."""

    record_path = record_path or project_dir.parent / BUILD_RECORD
    log = record_path.with_name("dbt_build.log")
    log.unlink(missing_ok=True)
    seed_warehouse(raw_database, warehouse, frozen_now)
    record = BuildRecord(
        project=project,
        project_dir=str(project_dir),
        warehouse=str(warehouse),
        raw_database_sha256=sha256_file(raw_database),
        frozen_now=frozen_now,
        timezone="UTC",
        mode="full_refresh",
        dbt_version=_dbt_version(),
        duckdb_version=duckdb.__version__,
    )
    run = _run_dbt(["run", "--full-refresh"], project_dir, warehouse, log)
    record.steps.append(run)
    if run["exit_code"] != 0:
        raise BuildError(f"{project}: dbt run failed (see {log})")
    test = _run_dbt(["test"], project_dir, warehouse, log)
    record.steps.append(test)
    if test["exit_code"] not in (0, 1) or "results" not in test:
        raise BuildError(f"{project}: dbt test did not complete (see {log})")
    docs = _run_dbt(["docs", "generate"], project_dir, warehouse, log)
    record.steps.append({k: v for k, v in docs.items() if k != "results"})
    if docs["exit_code"] != 0:
        raise BuildError(f"{project}: dbt docs generate failed (see {log})")
    compiled = _run_dbt(["compile", "--full-refresh"], project_dir, warehouse, log)
    record.steps.append({k: v for k, v in compiled.items() if k != "results"})
    if compiled["exit_code"] != 0:
        raise BuildError(f"{project}: dbt compile --full-refresh failed (see {log})")
    (project_dir / "target" / "run_results.json").unlink(missing_ok=True)
    shutil.rmtree(project_dir / "logs", ignore_errors=True)
    finalize_warehouse(warehouse)

    manifest = load_manifest(project_dir)
    record.model_nodes = model_nodes(manifest)
    record.relations = resolved_relations(manifest)
    record.tests = dict(sorted(test["results"].items()))
    record.test_summary = summarize_tests(record.tests)
    record.manifest_sha256 = sha256_file(project_dir / "target" / "manifest.json")
    record.warehouse_sha256 = sha256_file(warehouse)
    record.warehouse_content_digest = warehouse_content_digest(warehouse)
    problems = check_build(record, warehouse, expected_model_nodes)
    if problems:
        raise BuildError(f"{project}: " + "; ".join(problems))
    record_path.write_text(json.dumps(asdict(record), indent=2) + "\n", encoding="utf-8")
    return record


def check_build(record: BuildRecord, warehouse: Path, expected_model_nodes: int | None) -> list[str]:
    problems = []
    if expected_model_nodes is not None and len(record.model_nodes) != expected_model_nodes:
        problems.append(f"{len(record.model_nodes)} model nodes, expected {expected_model_nodes}")
    run_status = record.steps[0].get("results", {})
    not_built = [uid for uid in record.model_nodes if run_status.get(uid) != "success"]
    if not_built:
        problems.append(f"models not built: {not_built}")
    present = {r.lower() for r in warehouse_relations(warehouse)}
    missing = [rel for rel in record.relations.values() if rel.lower() not in present]
    if missing:
        problems.append(f"relations missing from warehouse: {missing}")
    if warehouse.stat().st_mode & 0o222:
        problems.append("warehouse is writable")
    return problems


def rebuild_in_place(
    *,
    project: str,
    project_dir: Path,
    raw_database: Path,
    warehouse: Path,
    frozen_now: str,
    overlay: Path | None = None,
    delete: list[str] | None = None,
    record_path: Path | None = None,
) -> BuildRecord:
    """Apply an overlay/deletions to a built project and rebuild it from the raw snapshot."""

    for relative in delete or []:
        target = (project_dir / relative).resolve()
        if project_dir.resolve() not in target.parents:
            raise BuildError(f"refusing to delete outside the project: {relative}")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
    if overlay is not None:
        shutil.copytree(overlay, project_dir, dirs_exist_ok=True, ignore=_ignore)
    shutil.rmtree(project_dir / "target", ignore_errors=True)
    shutil.rmtree(project_dir / "logs", ignore_errors=True)
    if warehouse.exists():
        warehouse.chmod(0o644)
        warehouse.unlink()
    Path(f"{warehouse}.wal").unlink(missing_ok=True)
    return build_dir(
        project=project,
        project_dir=project_dir,
        raw_database=raw_database,
        warehouse=warehouse,
        frozen_now=frozen_now,
        record_path=record_path,
    )


def _dbt_version() -> str:
    from importlib.metadata import version

    return version("dbt-core")


def build_project(
    project: str,
    destination: Path,
    *,
    overlay: Path | None = None,
    default_warehouse: str | None = None,
) -> BuildRecord:
    """Build `project` from verified cached resources into `destination`.

    Layout matches the agent workspace: `destination/project` and
    `destination/warehouse.duckdb`, plus `build_record.json` and `dbt_build.log`.
    """

    from catalog_steward.ade.resources import load_resources, project_resources

    resources = load_resources()
    spec = project_resources(project, resources)
    destination.mkdir(parents=True, exist_ok=True)
    project_dir = destination / "project"
    warehouse = destination / "warehouse.duckdb"
    prepare_project(
        spec.source_dir,
        project_dir,
        profile=spec.profile,
        packages=spec.packages,
        overlay=overlay,
        default_warehouse=default_warehouse or str(warehouse.resolve()),
        threads=int(resources["build"]["threads"]),
    )
    return build_dir(
        project=project,
        project_dir=project_dir,
        raw_database=spec.raw_database,
        warehouse=warehouse,
        frozen_now=spec.frozen_now,
        expected_model_nodes=None if overlay else spec.expected_model_nodes,
        record_path=destination / BUILD_RECORD,
    )


def inspect(destination: Path) -> dict[str, Any]:
    """Summarize a finished build: model count, relations and baseline test outcomes."""

    record = json.loads((destination / BUILD_RECORD).read_text(encoding="utf-8"))
    warehouse = Path(record["warehouse"])
    manifest = load_manifest(Path(record["project_dir"]))
    return {
        "project": record["project"],
        "model_nodes": len(model_nodes(manifest)),
        "relations": resolved_relations(manifest),
        "test_summary": record["test_summary"],
        "warehouse_read_only": not (warehouse.stat().st_mode & 0o222),
        "warehouse_sha256": sha256_file(warehouse),
        "warehouse_content_digest": warehouse_content_digest(warehouse),
        "manifest_sha256": sha256_file(Path(record["project_dir"]) / "target" / "manifest.json"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.ade.project", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="build a project from verified cached resources")
    build.add_argument("project", choices=["helixops_saas", "airbnb"])
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--overlay", type=Path)
    build.add_argument("--default-warehouse", help="warehouse path written into profiles.yml")
    raw = sub.add_parser("build-dir", help="materialize an already prepared project (used inside images)")
    raw.add_argument("--project", required=True)
    raw.add_argument("--project-dir", type=Path, required=True)
    raw.add_argument("--raw-database", type=Path, required=True)
    raw.add_argument("--warehouse", type=Path, required=True)
    raw.add_argument("--frozen-now", required=True)
    raw.add_argument("--expected-model-nodes", type=int)
    raw.add_argument("--record", type=Path)
    prep = sub.add_parser("prepare", help="copy a source project, vendor packages and write profiles.yml")
    prep.add_argument("--source", type=Path, required=True)
    prep.add_argument("--project-dir", type=Path, required=True)
    prep.add_argument("--profile", required=True)
    prep.add_argument("--package", action="append", default=[], metavar="NAME=ARCHIVE")
    prep.add_argument("--overlay", type=Path)
    prep.add_argument("--default-warehouse", default="/workspace/warehouse.duckdb")
    again = sub.add_parser("rebuild", help="apply an overlay to a built project and rebuild from the raw DB")
    again.add_argument("--project", required=True)
    again.add_argument("--project-dir", type=Path, required=True)
    again.add_argument("--raw-database", type=Path, required=True)
    again.add_argument("--warehouse", type=Path, required=True)
    again.add_argument("--frozen-now", required=True)
    again.add_argument("--overlay", type=Path)
    again.add_argument("--delete", action="append", default=[], metavar="RELATIVE_PATH")
    again.add_argument("--record", type=Path)
    show = sub.add_parser("inspect", help="summarize a finished build directory")
    show.add_argument("destination", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "build":
            record = build_project(args.project, args.out, overlay=args.overlay, default_warehouse=args.default_warehouse)
            print(json.dumps(inspect(args.out), indent=2))
        elif args.command == "build-dir":
            record = build_dir(
                project=args.project,
                project_dir=args.project_dir,
                raw_database=args.raw_database,
                warehouse=args.warehouse,
                frozen_now=args.frozen_now,
                expected_model_nodes=args.expected_model_nodes,
                record_path=args.record,
            )
            print(json.dumps({"model_nodes": len(record.model_nodes), "tests": record.test_summary}, indent=2))
        elif args.command == "rebuild":
            record = rebuild_in_place(
                project=args.project,
                project_dir=args.project_dir,
                raw_database=args.raw_database,
                warehouse=args.warehouse,
                frozen_now=args.frozen_now,
                overlay=args.overlay,
                delete=args.delete,
                record_path=args.record,
            )
            print(json.dumps({"model_nodes": len(record.model_nodes), "tests": record.test_summary}, indent=2))
        elif args.command == "prepare":
            packages = dict(item.split("=", 1) for item in args.package)
            prepare_project(
                args.source,
                args.project_dir,
                profile=args.profile,
                packages={k: Path(v) for k, v in packages.items()},
                overlay=args.overlay,
                default_warehouse=args.default_warehouse,
            )
        else:
            print(json.dumps(inspect(args.destination), indent=2))
    except (BuildError, FileExistsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
