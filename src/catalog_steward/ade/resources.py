"""Fetch, verify and cache the pinned ADE-bench resources.

The manifest is `experiments/ade_suite/resources.yaml`. Downloads go to a
temporary name in the cache and are renamed into place only after their size
and SHA-256 match, so concurrent readers never see a partial file. Cached files
are re-verified before every use and are never modified afterwards.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RESOURCES_PATH = REPO_ROOT / "experiments" / "ade_suite" / "resources.yaml"
PROJECTS = ("helixops_saas", "airbnb")


class ResourceError(RuntimeError):
    """A pinned resource is missing or does not match its recorded hash."""


def load_resources(path: Path = RESOURCES_PATH) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def cache_dir(resources: dict[str, Any] | None = None) -> Path:
    override = os.environ.get("CATALOG_STEWARD_ADE_CACHE")
    if override:
        return Path(override).expanduser()
    resources = resources or load_resources()
    return Path(resources["cache_dir"]).expanduser()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class ProjectResources:
    """Verified cached inputs for one project build."""

    name: str
    source_dir: Path
    raw_database: Path
    packages: dict[str, Path]
    frozen_now: str
    expected_model_nodes: int
    profile: str
    license_path: Path


def _check_file(path: Path, *, size: int, sha256: str) -> None:
    if not path.is_file():
        raise ResourceError(f"missing cached file: {path}")
    actual_size = path.stat().st_size
    if actual_size != size:
        raise ResourceError(f"{path}: {actual_size} bytes, expected {size}")
    actual = sha256_file(path)
    if actual != sha256:
        raise ResourceError(f"{path}: sha256 {actual}, expected {sha256}")


def _download(url: str, destination: Path, *, size: int, sha256: str) -> Path:
    if destination.is_file():
        _check_file(destination, size=size, sha256=sha256)
        return destination
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle, urllib.request.urlopen(url, timeout=300) as response:
            shutil.copyfileobj(response, handle, 1 << 20)
        _check_file(tmp, size=size, sha256=sha256)
        tmp.chmod(0o444)
        os.replace(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)
    _check_file(destination, size=size, sha256=sha256)
    return destination


def _database_path(resources: dict[str, Any], project: str) -> Path:
    return cache_dir(resources) / "db" / resources["projects"][project]["database"]["name"]


def _package_path(resources: dict[str, Any], name: str) -> Path:
    spec = resources["packages"][name]
    return cache_dir(resources) / "packages" / f"{name}-{spec['version']}-{spec['commit'][:12]}.tar.gz"


def _ade_dir(resources: dict[str, Any]) -> Path:
    return cache_dir(resources) / "ade-bench" / resources["ade_bench"]["commit"]


def _git(*args: str, cwd: Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def _fetch_ade_sources(resources: dict[str, Any]) -> Path:
    """Sparse-fetch the pinned project directories and LICENSE at the pinned commit."""

    final = _ade_dir(resources)
    if final.is_dir():
        return final
    spec = resources["ade_bench"]
    final.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix=".fetch.", dir=final.parent))
    try:
        clone = scratch / "clone"
        subprocess.run(
            ["git", "clone", "--quiet", "--filter=blob:none", "--no-checkout", spec["repository"], str(clone)],
            check=True,
        )
        paths = [spec["license_path"], *(p["path"] for p in resources["projects"].values())]
        _git("sparse-checkout", "set", "--no-cone", *paths, cwd=clone)
        _git("checkout", "--quiet", spec["commit"], cwd=clone)
        for name, project in resources["projects"].items():
            tree = _git("rev-parse", f"HEAD:{project['path']}", cwd=clone)
            if tree != project["git_tree"]:
                raise ResourceError(f"{name}: git tree {tree}, expected {project['git_tree']}")
        staged = scratch / "out"
        for relative in paths:
            source = clone / relative
            target = staged / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_dir():
                shutil.copytree(source, target)
            else:
                shutil.copy2(source, target)
        (staged / "SOURCE.json").write_text(
            json.dumps({"repository": spec["repository"], "commit": spec["commit"]}, indent=2) + "\n",
            encoding="utf-8",
        )
        try:
            os.rename(staged, final)
        except OSError:
            if not final.is_dir():
                raise
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return final


def _verify_ade_sources(resources: dict[str, Any]) -> dict[str, str]:
    root = _ade_dir(resources)
    if not root.is_dir():
        raise ResourceError(f"missing ADE-bench sources: {root}")
    digests = {}
    for name, project in resources["projects"].items():
        digest = _git_tree_of_dir(root / project["path"])
        if digest != project["git_tree"]:
            raise ResourceError(f"{name}: cached tree {digest}, expected {project['git_tree']}")
        digests[name] = digest
    return digests


def _git_tree_of_dir(path: Path) -> str:
    """Compute git's tree object ID for a plain directory (blobs stored as 100644)."""

    entries = []
    for child in path.iterdir():
        if child.is_dir():
            entries.append((child.name + "/", b"40000", child.name, bytes.fromhex(_git_tree_of_dir(child))))
        else:
            data = child.read_bytes()
            blob = hashlib.sha1(b"blob %d\0" % len(data) + data).digest()
            mode = b"100755" if os.access(child, os.X_OK) else b"100644"
            entries.append((child.name, mode, child.name, blob))
    body = b"".join(mode + b" " + name.encode() + b"\0" + oid for _, mode, name, oid in sorted(entries))
    return hashlib.sha1(b"tree %d\0" % len(body) + body).hexdigest()


def locked_versions(lock_path: Path = REPO_ROOT / "uv.lock") -> dict[str, str]:
    lock = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    return {package["name"]: package["version"] for package in lock.get("package", [])}


def verify_tool_pins(resources: dict[str, Any]) -> dict[str, str]:
    locked = locked_versions()
    pins = {}
    for name in ("dbt-core", "dbt-duckdb", "duckdb"):
        expected = str(resources["tools"][name])
        if locked.get(name) != expected:
            raise ResourceError(f"uv.lock pins {name}=={locked.get(name)}, resources.yaml says {expected}")
        pins[name] = expected
    return pins


def fetch(resources: dict[str, Any] | None = None) -> dict[str, Any]:
    resources = resources or load_resources()
    for name, project in resources["projects"].items():
        db = project["database"]
        _download(db["url"], _database_path(resources, name), size=db["bytes"], sha256=db["sha256"])
    for name, spec in resources["packages"].items():
        _download(spec["url"], _package_path(resources, name), size=spec["bytes"], sha256=spec["sha256"])
    _fetch_ade_sources(resources)
    return verify(resources)


def verify(resources: dict[str, Any] | None = None) -> dict[str, Any]:
    resources = resources or load_resources()
    report: dict[str, Any] = {"cache_dir": str(cache_dir(resources)), "databases": {}, "packages": {}}
    for name, project in resources["projects"].items():
        db = project["database"]
        path = _database_path(resources, name)
        _check_file(path, size=db["bytes"], sha256=db["sha256"])
        report["databases"][name] = {"path": str(path), "bytes": db["bytes"], "sha256": db["sha256"]}
    for name, spec in resources["packages"].items():
        path = _package_path(resources, name)
        _check_file(path, size=spec["bytes"], sha256=spec["sha256"])
        report["packages"][name] = {"path": str(path), "sha256": spec["sha256"]}
    report["ade_bench"] = {"commit": resources["ade_bench"]["commit"], "trees": _verify_ade_sources(resources)}
    report["tools"] = verify_tool_pins(resources)
    return report


def project_resources(project: str, resources: dict[str, Any] | None = None) -> ProjectResources:
    """Return verified cached inputs for one project, raising if anything differs."""

    resources = resources or load_resources()
    if project not in resources["projects"]:
        raise ResourceError(f"unknown project {project!r}; expected one of {sorted(resources['projects'])}")
    spec = resources["projects"][project]
    db = spec["database"]
    raw = _database_path(resources, project)
    _check_file(raw, size=db["bytes"], sha256=db["sha256"])
    source = _ade_dir(resources) / spec["path"]
    tree = _git_tree_of_dir(source) if source.is_dir() else None
    if tree != spec["git_tree"]:
        raise ResourceError(f"{project}: source tree {tree}, expected {spec['git_tree']} (run fetch)")
    packages = {}
    for name in spec.get("packages", []):
        package = resources["packages"][name]
        path = _package_path(resources, name)
        _check_file(path, size=package["bytes"], sha256=package["sha256"])
        packages[name] = path
    return ProjectResources(
        name=project,
        source_dir=source,
        raw_database=raw,
        packages=packages,
        frozen_now=str(spec["frozen_now"]),
        expected_model_nodes=int(spec["expected_model_nodes"]),
        profile=spec["profile"],
        license_path=_ade_dir(resources) / resources["ade_bench"]["license_path"],
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.ade.resources", description=__doc__)
    parser.add_argument("command", choices=["fetch", "verify"])
    args = parser.parse_args(argv)
    try:
        report = fetch() if args.command == "fetch" else verify()
    except ResourceError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
