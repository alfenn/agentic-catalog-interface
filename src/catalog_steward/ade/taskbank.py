"""Build, select, materialize and validate the final-evaluation task bank.

The bank holds, per project, 52 held-out tasks (5 families x (4 remediation +
4 change review) + 6 + 6 clean controls) and 4 dev tasks. Each task is written
to `.artifacts/taskbank/<project>/<task_id>/` with `public/` material (what the
agent environment may contain) and `private/` key and oracle plan. Only the
per-cell counts and the bank hash are committed (`experiments/ade_suite/taskbank/`).

Witnesses are re-checked by :func:`verify_witness`, which reads only the stored check
specifications and the built task state; it never imports operator code.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import duckdb
import yaml

from catalog_steward.config import REPO_ROOT

GENERATOR_VERSION = "taskbank-1"
TASK_REVISION = "r1"
STUDY = "final-v1"
SEED = 20261203
PROJECTS = ("helixops_saas", "airbnb")
ADE_COMMIT = "c305600ebf17e7e7c4550bd401b6ddb530beb7c8"
RAW_SHA256 = {
    "helixops_saas": "911dc733f778bd3bf832a069369852b91eb5a4bcf2c2df17335714e73adfc24c",
    "airbnb": "29b83129330bedb5d81a0de76868615f96b90e6373ebc68bfba6d3202ed174ab",
}
HELD_OUT_FAULTY = {"remediation": 4, "change_review": 4}
HELD_OUT_CLEAN = {"remediation": 6, "change_review": 6}
ARTIFACTS = REPO_ROOT / ".artifacts/taskbank"
COUNTS_ROOT = REPO_ROOT / "experiments/ade_suite/taskbank"
CATALOGS_ROOT = REPO_ROOT / "experiments/ade_suite/catalogs"
SKIP_PARTS = {"target", "dbt_packages", "logs", ".user.yml"}


class TaskBankError(RuntimeError):
    pass


# resources ---------------------------------------------------------------------

def ade_cache() -> Path:
    return Path(os.environ.get("CATALOG_STEWARD_ADE_CACHE", Path.home() / ".cache/catalog-steward/ade"))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def raw_database(project: str) -> Path:
    path = ade_cache() / "db" / f"{project}.duckdb"
    if not path.is_file():
        raise TaskBankError(f"missing raw database {path}; download the ADE-bench 'databases' release")
    actual = file_sha256(path)
    if actual != RAW_SHA256[project]:
        raise TaskBankError(f"{path} has SHA-256 {actual}, expected {RAW_SHA256[project]}")
    return path


def ade_project_source(project: str) -> Path:
    path = ade_cache() / "src" / f"ade-bench-{ADE_COMMIT[:7]}" / "shared/projects/dbt" / project
    if not (path / "dbt_project.yml").is_file():
        raise TaskBankError(f"missing ADE-bench project source at {path}")
    return path


def dbt_packages(project: str) -> Path | None:
    if not (ade_project_source(project) / "packages.yml").exists():
        return None
    configured = os.environ.get("CATALOG_STEWARD_DBT_PACKAGES")
    root = Path(configured) if configured else ade_cache() / "dbt_packages" / project
    if not root.is_dir():
        raise TaskBankError(f"{project} needs installed dbt packages at {root} (run dbt deps once)")
    return root


def dbt_executable() -> str:
    candidate = Path(sys.executable).with_name("dbt")
    return str(candidate) if candidate.exists() else "dbt"


# base project and catalog ------------------------------------------------------------

def copy_tree(source: Path, destination: Path) -> None:
    def ignore(directory: str, names: list[str]) -> list[str]:
        return [n for n in names if n in SKIP_PARTS or n.endswith((".duckdb", ".duckdb.wal"))]

    shutil.copytree(source, destination, ignore=ignore)


def project_files(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_dir() or set(relative.parts) & SKIP_PARTS or path.suffix in {".duckdb", ".wal"}:
            continue
        if path.name == ".DS_Store" or relative.parts[0] == ".git":
            continue
        files[relative.as_posix()] = path.read_text(encoding="utf-8")
    return files


def base_catalog_path(project: str) -> Path:
    return CATALOGS_ROOT / project / "catalog.json"


def inherited_issue_assets(project: str) -> list[str]:
    path = CATALOGS_ROOT / project / "inherited_issues.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    issues = data.get("issues", data if isinstance(data, list) else [])
    assets: set[str] = set()
    for issue in issues:
        for key in ("asset", "assets", "affected_assets"):
            value = issue.get(key)
            if isinstance(value, str):
                assets.add(value)
            elif isinstance(value, list):
                assets.update(value)
    return sorted(assets)


def empty_overrides(project: str) -> str:
    return json.dumps({"version": "2.0", "project": project, "assets": {}}, indent=2) + "\n"


@dataclass(frozen=True)
class Built:
    project_dir: Path
    warehouse: Path
    manifest: dict[str, Any]
    log: str


def build_project(project: str, project_dir: Path, *, warehouse: Path | None = None) -> Built:
    """Full-refresh build of one task state from a fresh raw-database copy.

    Data tests are not run here: a deliberately failing test is a witness.
    After the build the incremental branch is compiled against the existing
    relations so both branches are known to compile.
    """

    packages = dbt_packages(project)
    if packages is not None and not (project_dir / "dbt_packages").exists():
        shutil.copytree(packages, project_dir / "dbt_packages")
    db_file = project_dir / f"{project}.duckdb"
    shutil.copyfile(raw_database(project), db_file)
    os.chmod(db_file, 0o644)
    env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false", TZ="UTC")
    logs: list[str] = []
    for args in (["run", "--full-refresh"], ["compile"], ["parse"]):
        command = [dbt_executable(), *args, "--project-dir", ".", "--profiles-dir", "."]
        result = subprocess.run(command, cwd=project_dir, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        logs.append(f"$ dbt {' '.join(args)}\n{result.stdout}")
        if result.returncode != 0:
            raise TaskBankError(f"dbt {' '.join(args)} failed in {project_dir}:\n{result.stdout[-4000:]}")
    manifest = json.loads((project_dir / "target/manifest.json").read_text(encoding="utf-8"))
    if warehouse is not None:
        shutil.move(str(db_file), warehouse)
    else:
        warehouse = db_file
    return Built(project_dir=project_dir, warehouse=warehouse, manifest=manifest, log="\n".join(logs))


def run_dbt_test(project: str, project_dir: Path, warehouse: Path, select: str) -> list[dict[str, Any]]:
    """Run selected data tests against a copy of a built warehouse and return their results."""

    with tempfile.TemporaryDirectory(prefix="tb-test-") as tmp:
        work = Path(tmp) / "project"
        shutil.copytree(project_dir, work, symlinks=True,
                        ignore=lambda d, n: [x for x in n if x.endswith(".duckdb") or x in {"target", "logs"}])
        shutil.copyfile(warehouse, work / f"{project}.duckdb")
        env = dict(os.environ, DBT_SEND_ANONYMOUS_USAGE_STATS="false", TZ="UTC")
        command = [dbt_executable(), "test", "--select", select, "--project-dir", ".", "--profiles-dir", "."]
        result = subprocess.run(command, cwd=work, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        results_path = work / "target/run_results.json"
        if not results_path.exists():
            raise TaskBankError(f"dbt test produced no results:\n{result.stdout[-3000:]}")
        results = json.loads(results_path.read_text(encoding="utf-8"))["results"]
        return [{"unique_id": r["unique_id"], "status": r["status"], "failures": r.get("failures")}
                for r in results]


