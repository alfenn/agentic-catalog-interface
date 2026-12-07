"""Package the task bank as flat Harbor dataset roots and run the release checks.

`build` writes one directory per task (named by its opaque ID) under
`.artifacts/harbor/<project>/` (held-out) or `.artifacts/harbor_dev/<project>/`
(dev), plus a private seal manifest with the SHA-256 of every task's public
bundle, key and oracle. `check` verifies a root: task count, opaque IDs, no
dev IDs, and no answer material, revealing names, upstream ADE solutions,
credentials, git history or host paths in the build context, the built image's
filesystem layers, `docker history`, image env or mounts.

Task layout (INTERFACES.md §10): `task.toml`, `instruction.md`,
`environment/Dockerfile` (FROM the pinned project image; adds only public
material), `solution/solve.sh` (writes the oracle plan to
`/logs/agent/plan.json`), `tests/` (separate verifier; holds the key).
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Iterable

import yaml

from catalog_steward import records
from catalog_steward.ade import resources as res

REPO_ROOT = res.REPO_ROOT
ARTIFACTS = REPO_ROOT / ".artifacts"
HELD_OUT_ROOT = ARTIFACTS / "harbor"
DEV_ROOT = ARTIFACTS / "harbor_dev"
SEAL_NAME = "seal_manifest.json"
EXPECTED_HELD_OUT = 52
IMAGE_REPOSITORY = "catalog-steward-ade"
IMAGE_VERSION = "1"
VERIFIER_REPOSITORY = "catalog-steward-b4/verifier"
TASK_ID_PATTERN = re.compile(r"^t_[0-9a-f]{12}$")
WORKSPACE = PurePosixPath("/workspace")
TASK_RESOURCES = {"cpus": 1, "memory_mb": 2048, "storage_mb": 4096}
FAMILIES = (
    "missing_required_metadata",
    "sql_metadata_drift",
    "grain_or_join_drift",
    "unsupported_reliability_claim",
    "lifecycle_drift",
    "clean",
)
CREDENTIAL_PATTERNS = (
    re.compile(rb"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(rb"sk-or-v1-[0-9a-f]{20,}"),
    re.compile(rb"(OPENAI|OPENROUTER|ANTHROPIC)_API_KEY\s*[=:]\s*['\"]?[A-Za-z0-9_-]{8,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{36}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{20,}"),
)
UPSTREAM_SOLUTION_PARTS = {"solutions", "solution.sql", "solution.yaml", "sage", "ade-bench", "ade_bench"}
AGENT_SCAN_PREFIXES = ("workspace/", "opt/ade/", "home/", "root/", "tmp/", "logs/", "etc/environment")
ALLOWED_IMAGE_ENV = {
    "PATH", "LANG", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256", "TZ", "PYTHONDONTWRITEBYTECODE",
    "DBT_SEND_ANONYMOUS_USAGE_STATS", "DBT_PROFILES_DIR", "DBT_PROJECT_DIR", "DBT_TARGET_PATH",
    "DBT_LOG_PATH", "CATALOG_STEWARD_WAREHOUSE_PATH", "ADE_PROJECT",
}


@dataclass(frozen=True)
class BankTask:
    """One task as handed over by the task bank (public material plus sealed key/oracle)."""

    public_task: dict[str, Any]
    task_revision: str
    dev: bool
    key: dict[str, Any]
    oracle_plan: dict[str, Any]
    overlay: Path | None = None
    delete: tuple[str, ...] = ()
    catalog: dict[str, Any] | None = None
    change_diff: str | None = None
    history: Path | None = None
    oracle_overrides: dict[str, Any] | None = None
    full_project: Path | None = None

    @property
    def task_id(self) -> str:
        return self.public_task["task_id"]

    @property
    def project(self) -> str:
        return self.public_task["project"]

    @property
    def mode(self) -> str:
        return self.public_task["mode"]

    def changed_files(self) -> list[str]:
        if self.overlay is None:
            return []
        return sorted(p.relative_to(self.overlay).as_posix() for p in self.overlay.rglob("*") if p.is_file())

    def build_kind(self) -> str:
        """`rebuild` (warehouse inputs change), `recompile` (dbt metadata only) or `copy` (catalog only)."""

        if self.delete:
            return "rebuild"
        project_files = [f for f in self.changed_files() if not f.startswith("catalog/")]
        if any(f.endswith(".sql") or f in {"dbt_project.yml", "packages.yml"} for f in project_files):
            return "rebuild"
        return "recompile" if project_files else "copy"

    def needs_rebuild(self) -> bool:
        return self.build_kind() == "rebuild"


def load_bank_dir(bank: Path) -> list[BankTask]:
    """Read tasks from a directory bank: one subdirectory per task.

    Each task directory holds `task.json` (public), `meta.json`
    (`{"task_revision", "dev"}`), `key.json`, `oracle_plan.json`, and optionally
    `overlay/` (files laid over the project), `delete.txt` (project-relative
    paths to remove), `catalog.json`, `change.diff` and `history/` (a git repo).
    """

    if (bank / "bank.json").is_file():
        return _load_b3_bank(bank)
    if any((bank / project / "bank.json").is_file() for project in res.PROJECTS):
        return [
            task
            for project in res.PROJECTS
            if (bank / project / "bank.json").is_file()
            for task in _load_b3_bank(bank / project)
        ]
    tasks = []
    for directory in sorted(p for p in bank.iterdir() if p.is_dir()):
        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        optional = lambda name: directory / name if (directory / name).exists() else None  # noqa: E731
        delete = optional("delete.txt")
        catalog = optional("catalog.json")
        diff = optional("change.diff")
        tasks.append(
            BankTask(
                public_task=json.loads((directory / "task.json").read_text(encoding="utf-8")),
                task_revision=str(meta["task_revision"]),
                dev=bool(meta["dev"]),
                key=json.loads((directory / "key.json").read_text(encoding="utf-8")),
                oracle_plan=json.loads((directory / "oracle_plan.json").read_text(encoding="utf-8")),
                overlay=optional("overlay"),
                delete=tuple(line.strip() for line in delete.read_text().splitlines() if line.strip()) if delete else (),
                catalog=json.loads(catalog.read_text(encoding="utf-8")) if catalog else None,
                change_diff=diff.read_text(encoding="utf-8") if diff else None,
                history=optional("history"),
            )
        )
    return tasks


def load_taskbank(project: str) -> list[BankTask]:
    """Load a generated B3 task bank without importing the task generator."""

    return _load_b3_bank(ARTIFACTS / "taskbank" / project)


def _load_b3_bank(bank: Path) -> list[BankTask]:
    def read(path: Path) -> Any:
        return json.loads(path.read_text(encoding="utf-8"))

    index = read(bank / "bank.json")
    tasks = []
    for entry in index["tasks"]:
        task_id = entry["task_id"]
        if not TASK_ID_PATTERN.fullmatch(task_id):
            raise ValueError(f"non-opaque task ID in {bank / 'bank.json'}")
        public, private = bank / task_id / "public", bank / task_id / "private"
        key = read(private / "key.json")
        if records.input_hash(public) != entry["input_hash"]:
            raise ValueError(f"{task_id}: B3 public input hash differs from bank index")
        if records.file_sha256(private / "key.json") != entry["key_sha256"]:
            raise ValueError(f"{task_id}: B3 key hash differs from bank index")
        task = read(public / "task.json")
        if task["task_id"] != task_id or task["project"] != index["summary"]["project"]:
            raise ValueError(f"{task_id}: B3 bank index and public metadata disagree")
        diff = public / "change.diff"
        tasks.append(BankTask(
            public_task=task,
            task_revision=key["task_revision"],
            dev=entry["dev"],
            key=key,
            oracle_plan=read(private / "oracle_plan.json"),
            oracle_overrides=read(private / "oracle_overrides.json"),
            change_diff=diff.read_text(encoding="utf-8") if diff.exists() else None,
            history=public / "history" if (public / "history").is_dir() else None,
            full_project=public / "project",
        ))
    return tasks


def base_catalog(project: str) -> dict[str, Any]:
    """The audited base catalog (B2) used when a task does not supply its own."""

    path = REPO_ROOT / "experiments" / "ade_suite" / "catalogs" / project / "catalog.json"
    return json.loads(path.read_text(encoding="utf-8"))


def pinned_image(project: str, platform: str, image_id: str) -> str:
    """Content tag written by build_images.py: `<tag>-<first 12 hex of the image ID>`."""

    return f"{project_image(project, platform)}-{image_id.split(':', 1)[1][:12]}"


def project_image(project: str, platform: str) -> str:
    return f"{IMAGE_REPOSITORY}/{project}:{IMAGE_VERSION}-{platform.split('/')[1]}"


def _toml_str(value: str) -> str:
    return json.dumps(value)


def task_toml(task: BankTask) -> str:
    timeouts = {
        "agent": float(records.AGENT_TIMEOUT_SEC),
        "verifier": float(records.VERIFIER_TIMEOUT_SEC),
        "build": float(records.SETUP_TIMEOUT_SEC),
    }
    return "\n".join(
        [
            'schema_version = "1.4"',
            "",
            "[task]",
            f"name = {_toml_str('catalog-steward/' + task.task_id)}",
            "",
            "[metadata]",
            f"project = {_toml_str(task.project)}",
            f"mode = {_toml_str(task.mode)}",
            "",
            "[agent]",
            f"timeout_sec = {timeouts['agent']}",
            'user = "agent"',
            "",
            "[verifier]",
            f"timeout_sec = {timeouts['verifier']}",
            'environment_mode = "separate"',
            "",
            "[environment]",
            f"build_timeout_sec = {timeouts['build']}",
            f"cpus = {TASK_RESOURCES['cpus']}",
            f"memory_mb = {TASK_RESOURCES['memory_mb']}",
            f"storage_mb = {TASK_RESOURCES['storage_mb']}",
            "",
        ]
    )


def dockerfile(task: BankTask, image: str, frozen_now: str, *, seal_start: str = "") -> str:
    project = task.project
    lines = [f"FROM {image}", "USER root"]
    if task.needs_rebuild():
        lines.append(
            "RUN --mount=type=bind,source=build,target=/tmp/task-build \\\n"
            "    set -eu; deletes=\"\"; \\\n"
            "    while IFS= read -r p; do [ -n \"$p\" ] && deletes=\"$deletes --delete $p\"; done < /tmp/task-build/delete.txt; \\\n"
            f"    python /opt/ade/project.py rebuild --project {project} --project-dir /workspace/project \\\n"
            f"      --raw-database /opt/ade/raw/{project}.duckdb --warehouse /workspace/warehouse.duckdb \\\n"
            f"      --frozen-now \"{frozen_now}\" --overlay /tmp/task-build/project $deletes \\\n"
            "      --record /opt/ade/build/task_build_record.json; \\\n"
            "    rm -rf /workspace/project/logs /workspace/project/target/partial_parse.msgpack; \\\n"
            "    chmod -R a+rX,go-w /workspace /opt/ade; chmod 0444 /workspace/warehouse.duckdb"
        )
    elif task.build_kind() == "recompile":
        lines.append(
            "RUN --mount=type=bind,source=build,target=/tmp/task-build \\\n"
            "    set -eu; before=$(sha256sum /workspace/warehouse.duckdb); \\\n"
            "    cp -R /tmp/task-build/project/. /workspace/project/; \\\n"
            "    cd /workspace/project && rm -rf target && \\\n"
            "    dbt docs generate --target dev --target-path target --no-use-colors --quiet && \\\n"
            "    dbt compile --full-refresh --target dev --target-path target --no-use-colors --quiet; \\\n"
            "    rm -rf /workspace/project/logs /workspace/project/target/partial_parse.msgpack; \\\n"
            "    test \"$before\" = \"$(sha256sum /workspace/warehouse.duckdb)\"; \\\n"
            "    chmod -R a+rX,go-w /workspace/project"
        )
    elif task.overlay is not None:
        lines.append("COPY build/project/ /workspace/project/")
    lines.append("COPY public/ /workspace/")
    if task.mode == "remediation":
        overrides = json.dumps({"version": "2.0", "project": project, "assets": {}})
        lines.append(
            f"RUN mkdir -p /workspace/project/catalog && printf '%s\\n' '{overrides}' > /workspace/project/catalog/overrides.json \\\n"
            "    && chown agent:agent /workspace/project/catalog/overrides.json && chmod 0644 /workspace/project/catalog/overrides.json"
        )
    if seal_start:
        lines.append(seal_start.rstrip())
    lines += ["WORKDIR /workspace", "USER agent", ""]
    return "\n".join(lines)


def solve_sh(task: BankTask) -> str:
    plan = json.dumps(task.oracle_plan, indent=2, sort_keys=True)
    overrides = ""
    if task.oracle_overrides and task.oracle_overrides.get("assets"):
        if task.mode != "remediation":
            raise ValueError(f"{task.task_id}: oracle cannot write overrides for change review")
        payload = json.dumps(task.oracle_overrides, indent=2, sort_keys=True)
        overrides = (
            "cat > /workspace/project/catalog/overrides.json <<'CATALOG_STEWARD_ORACLE_OVERRIDES'\n"
            f"{payload}\nCATALOG_STEWARD_ORACLE_OVERRIDES\n"
        )
    return (
        "#!/bin/bash\nset -euo pipefail\nmkdir -p /logs/agent\n"
        f"{overrides}"
        "cat > /logs/agent/plan.json <<'CATALOG_STEWARD_ORACLE_PLAN'\n"
        f"{plan}\nCATALOG_STEWARD_ORACLE_PLAN\n"
    )


STUB_TEST_SH = """#!/bin/bash
# Placeholder until the B5 verifier entry point is wired: every trial scores 0.
mkdir -p /logs/verifier
printf '%s\\n' '{"reward": 0}' > /logs/verifier/reward.json
printf '%s\\n' '{"status": "verifier_not_wired"}' > /logs/verifier/diagnostics.json
"""


def write_task(
    task: BankTask, root: Path, *, image: str, frozen_now: str,
    tests_dir: Path | None = None, verifier_image: str | None = None,
) -> Path:
    """Write one Harbor task directory and return it."""

    records.PublicTask.from_dict(task.public_task)
    records.validate("task_key", task.key)
    records.validate("final_plan", task.oracle_plan)
    if any(task.key[k] != getattr(task, k) for k in ("task_id", "dev", "project", "mode", "task_revision")):
        raise ValueError(f"{task.task_id}: key does not match the public task")
    directory = root / task.task_id
    if directory.exists():
        shutil.rmtree(directory)
    env = directory / "environment"
    public = env / "public"
    public.mkdir(parents=True)
    (directory / "instruction.md").write_text(task.public_task["instruction"].rstrip() + "\n", encoding="utf-8")
    seal_start = ""
    if verifier_image:
        from catalog_steward.harbor import taskfiles

        config = taskfiles.task_toml(
            name=f"catalog-steward/{task.task_id}",
            metadata={"project": task.project, "mode": task.mode},
            agent_timeout_sec=records.AGENT_TIMEOUT_SEC,
            build_timeout_sec=records.SETUP_TIMEOUT_SEC,
            verifier_timeout_sec=records.VERIFIER_TIMEOUT_SEC,
            cpus=TASK_RESOURCES["cpus"],
            memory_mb=TASK_RESOURCES["memory_mb"],
        ) + f"storage_mb = {TASK_RESOURCES['storage_mb']}\n"
        seal_start = taskfiles.seal_start_run(task.mode)
        taskfiles.write_environment_compose(directory)
    else:
        config = task_toml(task)
    (directory / "task.toml").write_text(config, encoding="utf-8")
    (public / "task.json").write_text(json.dumps(task.public_task, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copyfile(directory / "instruction.md", public / "instruction.md")
    if task.change_diff is not None:
        (public / "change.diff").write_text(task.change_diff, encoding="utf-8")
    if task.history is not None:
        shutil.copytree(task.history, public / "history", symlinks=True)
    if task.full_project is not None:
        task = _stage_b3_overlay(task, env / "build" / "project")
    if task.overlay is not None or task.catalog is not None or task.delete:
        build = env / "build"
        (build / "project").mkdir(parents=True, exist_ok=True)
        if task.overlay is not None and task.overlay != build / "project":
            shutil.copytree(task.overlay, build / "project", dirs_exist_ok=True, symlinks=True)
        if task.catalog is not None:
            (build / "project" / "catalog").mkdir(exist_ok=True)
            (build / "project" / "catalog" / "catalog.json").write_text(
                json.dumps(task.catalog, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        for path in task.delete:
            if not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or path.startswith(("/", "-")) or ".." in PurePosixPath(path).parts:
                raise ValueError(f"{task.task_id}: invalid deletion path")
        (build / "delete.txt").write_text("".join(f"{p}\n" for p in task.delete), encoding="utf-8")
    if task.catalog is not None and task.overlay is None:
        task = replace(task, overlay=env / "build" / "project")
    (env / "Dockerfile").write_text(dockerfile(task, image, frozen_now, seal_start=seal_start), encoding="utf-8")
    _normalize_modes(env)
    if any(p.is_symlink() for p in env.rglob("*")):
        raise ValueError(f"{task.task_id}: symlinks are not allowed in the public build context")
    records.assert_no_sealed_material(env)
    solution = directory / "solution"
    solution.mkdir()
    (solution / "solve.sh").write_text(solve_sh(task), encoding="utf-8")
    tests = directory / "tests"
    key = task.key
    if task.full_project is not None:
        key = {
            **key,
            "invariants": {
                **key["invariants"],
                "protected_sha256": {
                    p if p.startswith("project/") else f"project/{p}": sha
                    for p, sha in key["invariants"]["protected_sha256"].items()
                },
            },
        }
    if verifier_image:
        taskfiles.write_tests(directory, key=key, verifier_image=verifier_image)
    else:
        if tests_dir is not None:
            shutil.copytree(tests_dir, tests)
        else:
            tests.mkdir()
            (tests / "test.sh").write_text(STUB_TEST_SH, encoding="utf-8")
        (tests / "key.json").write_text(json.dumps(key, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for script in (solution / "solve.sh", tests / "test.sh"):
        script.chmod(0o755)
    return directory


def _stage_b3_overlay(task: BankTask, overlay: Path) -> BankTask:
    """Diff the B3 full source state against the pinned project, not a host checkout."""

    from catalog_steward.ade.project import PROFILE_TEMPLATE

    source = res.project_resources(task.project)
    expected_profile = PROFILE_TEMPLATE.format(
        profile=source.profile, default_path="/workspace/warehouse.duckdb", threads=1,
    ).encode()
    base = {p.relative_to(source.source_dir).as_posix(): p for p in source.source_dir.rglob("*") if p.is_file()}
    current = {}
    for path in task.full_project.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"{task.task_id}: symlink in B3 project")
        if path.is_file():
            current[path.relative_to(task.full_project).as_posix()] = path
    if "profiles.yml" not in current or current["profiles.yml"].read_bytes() != expected_profile:
        raise ValueError(f"{task.task_id}: B3 project does not use the pinned agent DuckDB profile")
    if "catalog/catalog.json" not in current:
        raise ValueError(f"{task.task_id}: B3 project does not include the candidate catalog")
    for name, path in current.items():
        if name in {"profiles.yml", "catalog/overrides.json"}:
            continue
        upstream = base.get(name)
        if upstream is None or path.read_bytes() != upstream.read_bytes():
            target = overlay / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    delete = tuple(sorted(base.keys() - current.keys() - {"profiles.yml"}))
    return replace(task, overlay=overlay, delete=delete, catalog=None)


def _normalize_modes(root: Path) -> None:
    """Make build-context files root-copyable as world-readable, non-writable-by-others."""

    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            continue
        path.chmod(0o755 if path.is_dir() else 0o644)


def seal_entry(task: BankTask, directory: Path) -> dict[str, Any]:
    env = directory / "environment"
    return {
        "task_id": task.task_id,
        "project": task.project,
        "mode": task.mode,
        "dev": task.dev,
        "task_revision": task.task_revision,
        "public_bundle_sha256": records.input_hash(env),
        "environment_files": records.artifact_hashes(env),
        "task_toml_sha256": records.file_sha256(directory / "task.toml"),
        "instruction_sha256": records.file_sha256(directory / "instruction.md"),
        "key_sha256": records.file_sha256(directory / "tests" / "key.json"),
        "bank_key_canonical_sha256": records.sha256_of(task.key),
        "oracle_sha256": records.sha256_of(task.oracle_plan),
        "solve_sh_sha256": records.file_sha256(directory / "solution" / "solve.sh"),
        "tests_sha256": records.artifact_hashes(directory / "tests"),
    }


def _git_sha() -> str | None:
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip() or None


def _image_id(tag: str) -> str | None:
    result = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", tag], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() or None


def pin_verifier_image(reference: str) -> dict[str, str]:
    """Give the matching local verifier a content-addressed alias retained by B4."""

    image_id = _image_id(reference)
    if not image_id or not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError(f"verifier image is not available locally: {reference}")
    pinned = f"{VERIFIER_REPOSITORY}:sha256-{image_id.removeprefix('sha256:')}"
    if _image_id(pinned) != image_id:
        subprocess.run(["docker", "image", "tag", image_id, pinned], check=True)
    if _image_id(pinned) != image_id:
        raise RuntimeError(f"verifier image pin did not resolve to {image_id}")
    return {"tag": pinned, "id": image_id}


def pack(
    tasks: Iterable[BankTask],
    *,
    held_out_root: Path = HELD_OUT_ROOT,
    dev_root: Path = DEV_ROOT,
    platform: str = "linux/arm64",
    tests_dir: Path | None = None,
    seal_path: Path | None = None,
    image_ids: dict[str, str] | None = None,
    verifier_image: str | None = None,
) -> dict[str, Any]:
    """Write every task into its held-out or dev root and return the seal manifest."""

    resources = res.load_resources()
    tasks = list(tasks)
    if verifier_image and tests_dir:
        raise ValueError("verifier_image and tests_dir are mutually exclusive")
    ids = [t.task_id for t in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate task IDs in the bank")
    projects = sorted({t.project for t in tasks})
    if image_ids is None:
        image_ids = {p: _image_id(project_image(p, platform)) for p in projects}
    missing = [p for p in projects if not image_ids.get(p)]
    if missing:
        raise RuntimeError(f"project images not built for {missing}; run make ade-images")
    verifier = pin_verifier_image(verifier_image) if verifier_image else None
    for project in projects:
        for root in (held_out_root, dev_root):
            if (root / project).exists():
                shutil.rmtree(root / project)
    entries = []
    for task in sorted(tasks, key=lambda t: (t.project, t.dev, t.task_id)):
        root = (dev_root if task.dev else held_out_root) / task.project
        root.mkdir(parents=True, exist_ok=True)
        image = pinned_image(task.project, platform, image_ids[task.project])
        frozen_now = str(resources["projects"][task.project]["frozen_now"])
        if task.catalog is None and task.full_project is None:
            task = BankTask(**{**vars(task), "catalog": base_catalog(task.project)})
        directory = write_task(
            task, root, image=image, frozen_now=frozen_now, tests_dir=tests_dir,
            verifier_image=verifier["tag"] if verifier else None,
        )
        entries.append({**seal_entry(task, directory), "root": str(root.relative_to(root.parents[1]))})
    seal = {
        "schema": "release-seal/1",
        "study": records.STUDY,
        "seed": records.SELECTION_SEED,
        "git_sha": _git_sha(),
        "platform": platform,
        "verifier_image": verifier,
        "images": {p: {"tag": project_image(p, platform), "id": image_ids[p]} for p in projects},
        "counts": {
            p: {"held_out": sum(1 for t in tasks if t.project == p and not t.dev), "dev": sum(1 for t in tasks if t.project == p and t.dev)}
            for p in projects
        },
        "tasks": entries,
    }
    seal_path = seal_path or held_out_root.parent / "harbor_seal" / SEAL_NAME
    seal_path.parent.mkdir(parents=True, exist_ok=True)
    seal_path.write_text(json.dumps(seal, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return seal


# ---------------------------------------------------------------- release checks


@dataclass
class CheckReport:
    root: str
    task_ids: list[str] = field(default_factory=list)
    harbor_discovered: int | None = None
    images_scanned: int = 0
    task_layer_bytes: dict[str, int] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _host_markers() -> list[bytes]:
    markers = {str(REPO_ROOT), str(Path.home()), "/Users/", ".capy/", ".cache/catalog-steward", ".codex/"}
    user = getpass.getuser()
    if user not in {"root", "agent"}:
        markers.add(f"/home/{user}")
    return sorted(m.encode() for m in markers)


def _revealing_tokens(keys: list[dict[str, Any]], dev_ids: set[str]) -> list[str]:
    """Family (except the generic word "clean"), operator and dev-ID strings that must not appear."""

    tokens = (set(FAMILIES) - {"clean"}) | dev_ids
    for key in keys:
        tokens.add(str(key.get("operator", "")))
    return sorted(t for t in tokens if len(t) >= 4)


def scan_bytes(name: str, data: bytes, *, host_markers: list[bytes], sealed_hashes: set[str]) -> list[str]:
    problems = []
    if hashlib.sha256(data).hexdigest() in sealed_hashes:
        problems.append(f"{name}: identical to a sealed key or oracle plan")
    if b"\0" in data[:8192]:
        return problems
    for pattern in records.SEALED_CONTENT_PATTERNS:
        if pattern in data:
            problems.append(f"{name}: sealed content marker {pattern.decode()}")
    for pattern in CREDENTIAL_PATTERNS:
        if pattern.search(data):
            problems.append(f"{name}: credential-like content /{pattern.pattern.decode()}/")
    for marker in host_markers:
        if marker in data:
            problems.append(f"{name}: host path {marker.decode()!r}")
    return problems


def scan_path_name(name: str, *, allow_git_under: str | tuple[str, ...] | None) -> list[str]:
    parts = PurePosixPath(name).parts
    problems = []
    for part in parts:
        if records.SEALED_NAME_PATTERN.search(part):
            problems.append(f"{name}: sealed file name {part!r}")
            break
    if UPSTREAM_SOLUTION_PARTS & set(parts):
        problems.append(f"{name}: upstream ADE-bench solution/task material")
    if ".git" in parts and not (allow_git_under and name.startswith(allow_git_under)):
        problems.append(f"{name}: git metadata outside the task-local history")
    return problems


def _scan_tree(root: Path, label: str, **kwargs: Any) -> list[str]:
    problems = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        problems += scan_path_name(relative, allow_git_under="public/history/")
        if path.is_symlink():
            problems.append(f"{label}/{relative}: symlink in the public context")
            continue
        if path.is_file() and not path.is_symlink():
            problems += scan_bytes(f"{label}/{relative}", path.read_bytes(), **kwargs)
    return problems


def _history_messages(history: Path) -> str:
    if not (history / ".git").exists():
        return ""
    result = subprocess.run(
        ["git", "-C", str(history), "log", "--all", "--format=%an <%ae>%n%cn <%ce>%n%B"],
        capture_output=True, text=True, check=False,
    )
    return result.stdout


def _scan_history_objects(history: Path, **kwargs: Any) -> list[str]:
    """Inspect Git's decoded objects; compressed blobs can hide private files."""

    git_dir = history / ".git"
    if not git_dir.is_dir():
        return [f"{history.name}: expected a self-contained git directory"]
    if any((git_dir / p).exists() for p in ("objects/info/alternates", "objects/info/http-alternates", "commondir")):
        return [f"{history.name}: references external git objects"]
    with subprocess.Popen(
        [
            "git", f"--git-dir={git_dir}", "cat-file", "--batch-all-objects",
            "--batch", "--unordered",
        ],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"},
    ) as process:
        assert process.stdout is not None
        problems = []
        for header in process.stdout:
            oid, kind, size = header.decode("ascii").split()
            data = process.stdout.read(int(size))
            process.stdout.read(1)
            if kind == "blob":
                problems += scan_bytes(f"history blob {oid}", data, **kwargs)
            elif kind == "tree":
                while data:
                    header, _, rest = data.partition(b"\0")
                    _, _, name = header.partition(b" ")
                    problems += scan_path_name(name.decode("utf-8", errors="replace"), allow_git_under=None)
                    data = rest[20:]
        if process.wait() != 0:
            problems.append("could not inspect local history objects")
    return problems


def check_task_dir(
    directory: Path, *, dev_ids: set[str], tokens: list[str], host_markers: list[bytes], sealed_hashes: set[str]
) -> list[str]:
    tid = directory.name
    problems = []
    for required in ("task.toml", "instruction.md", "environment/Dockerfile", "solution/solve.sh", "tests/test.sh"):
        if not (directory / required).is_file():
            problems.append(f"{tid}: missing {required}")
    if not TASK_ID_PATTERN.match(tid):
        problems.append(f"{tid}: task directory is not an opaque t_<12 hex> ID")
    if tid in dev_ids:
        problems.append(f"{tid}: dev task in a held-out root")
    env = directory / "environment"
    public_task = env / "public" / "task.json"
    if public_task.is_file():
        payload = json.loads(public_task.read_text(encoding="utf-8"))
        errors = records.validation_errors("public_task", payload)
        problems += [f"{tid}: task.json {e}" for e in errors]
        if payload.get("task_id") != tid:
            problems.append(f"{tid}: task.json task_id {payload.get('task_id')!r} differs from directory")
    else:
        problems.append(f"{tid}: missing environment/public/task.json")
    for compose in env.glob("*compose*.y*ml"):
        if yaml.safe_load(compose.read_text(encoding="utf-8")) != {"services": {"main": {"network_mode": "none"}}}:
            problems.append(f"{tid}: environment compose permits settings other than network isolation")
    kwargs = {"host_markers": host_markers, "sealed_hashes": sealed_hashes}
    problems += [f"{tid}: {p}" for p in _scan_tree(env, "environment", **kwargs)]
    if (directory / "instruction.md").is_file():
        problems += [f"{tid}: {p}" for p in scan_bytes("instruction.md", (directory / "instruction.md").read_bytes(), **kwargs)]
    history = env / "public" / "history"
    if history.is_dir():
        messages = _history_messages(history).encode()
        problems += [f"{tid}: history log {p}" for p in scan_bytes("git log", messages, **kwargs)]
        problems += [f"{tid}: {p}" for p in _scan_history_objects(history, **kwargs)]
        lowered = messages.decode().lower()
        problems += [f"{tid}: history log mentions {t!r}" for t in tokens if t.lower() in lowered]
    public_text = "\n".join(
        [tid, (directory / "task.toml").read_text(encoding="utf-8") if (directory / "task.toml").exists() else "",
         (env / "Dockerfile").read_text(encoding="utf-8") if (env / "Dockerfile").exists() else ""]
    ).lower()
    problems += [f"{tid}: task.toml/Dockerfile/ID mentions {t!r}" for t in tokens if t.lower() in public_text]
    if "clean" in tid.lower() or "clean" in public_text.split("[environment]")[0]:
        problems.append(f"{tid}: task ID or task.toml metadata mentions 'clean'")
    dockerfile_text = (env / "Dockerfile").read_text(encoding="utf-8") if (env / "Dockerfile").exists() else ""
    first = dockerfile_text.splitlines()[0] if dockerfile_text else ""
    if not re.match(rf"^FROM {re.escape(IMAGE_REPOSITORY)}/[a-z_]+:{IMAGE_VERSION}-[a-z0-9]+-[0-9a-f]{{12}}$", first):
        problems.append(f"{tid}: Dockerfile does not start FROM the project image's content tag")
    for line in dockerfile_text.splitlines():
        if re.match(r"^\s*(ARG|ENV|VOLUME|ADD)\b", line):
            problems.append(f"{tid}: Dockerfile uses {line.split()[0]}")
        if re.match(r"^\s*COPY\b", line) and not re.search(r"\s(public|build/project)/\s", line + " "):
            problems.append(f"{tid}: Dockerfile copies non-public material: {line.strip()}")
    if (directory / "task.toml").is_file():
        try:
            config = tomllib.loads((directory / "task.toml").read_text(encoding="utf-8"))
            for name in ("agent", "environment"):
                if config.get(name, {}).get("env"):
                    problems.append(f"{tid}: task.toml sets {name} environment variables")
        except tomllib.TOMLDecodeError:
            problems.append(f"{tid}: invalid task.toml")
    return problems


def _docker_json(*args: str) -> Any:
    result = subprocess.run(["docker", *args], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def _layer_members(tar: tarfile.TarFile) -> tuple[list[str], dict[str, tarfile.TarInfo]]:
    """Return the image's ordered layer member names and the member index (docker or OCI save)."""

    members = {m.name: m for m in tar.getmembers()}
    manifest = json.load(tar.extractfile(members["manifest.json"]))
    return list(manifest[0]["Layers"]), members


def scan_image_layers(
    tag: str, *, skip_layers: int, host_markers: list[bytes], sealed_hashes: set[str], full_scan: bool
) -> tuple[list[str], int]:
    """Scan the filesystem of an image's layers above `skip_layers`. Returns problems and layer count."""

    problems = []
    with tempfile.TemporaryDirectory(prefix="harbor-pack-scan-") as scratch:
        archive = Path(scratch) / "image.tar"
        subprocess.run(["docker", "save", "-o", str(archive), tag], check=True, capture_output=True)
        with tarfile.open(archive) as tar:
            layers, members = _layer_members(tar)
            for layer_name in layers[skip_layers:]:
                with tarfile.open(fileobj=tar.extractfile(members[layer_name]), mode="r|*") as layer:
                    for member in layer:
                        name = member.name.lstrip("./")
                        agent_area = name.startswith(AGENT_SCAN_PREFIXES)
                        if full_scan and not agent_area:
                            if UPSTREAM_SOLUTION_PARTS & set(PurePosixPath(name).parts):
                                problems.append(f"{tag}:{name}: upstream ADE-bench solution/task material")
                            continue
                        problems += [
                            f"{tag}:{p}" for p in scan_path_name(name, allow_git_under="workspace/history/")
                        ]
                        if member.isfile() and member.size <= records._CONTENT_SCAN_LIMIT:
                            if name.endswith(".duckdb"):
                                continue
                            data = layer.extractfile(member).read()
                            problems += [
                                f"{tag}:{p}"
                                for p in scan_bytes(name, data, host_markers=host_markers, sealed_hashes=sealed_hashes)
                            ]
    return problems, len(layers)


HISTORY_PREFIXES = ("workspace/history/", "var/lib/catalog-steward/start/files/history/")
AGENT_PATHS = ("workspace", "opt/ade", "home", "root", "tmp", "logs", "var/lib/catalog-steward", "etc/environment")


def scan_container_fs(tag: str, *, host_markers: list[bytes], sealed_hashes: set[str]) -> list[str]:
    """Scan what a container of \`tag\` can see under the agent-relevant paths (merged layers)."""

    command = [
        "docker", "run", "--rm", "--network", "none", "--user", "root", "--entrypoint", "tar", tag,
        "-C", "/", "--ignore-failed-read", "--exclude=*.duckdb", "-cf", "-", *AGENT_PATHS,
    ]
    problems = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        assert process.stdout is not None
        with tarfile.open(fileobj=process.stdout, mode="r|") as archive:
            for member in archive:
                name = member.name.lstrip("./")
                problems += [f"{tag}:{p}" for p in scan_path_name(name, allow_git_under=HISTORY_PREFIXES)]
                if member.isfile() and member.size <= records._CONTENT_SCAN_LIMIT:
                    data = archive.extractfile(member).read()
                    problems += [
                        f"{tag}:{p}" for p in scan_bytes(name, data, host_markers=host_markers, sealed_hashes=sealed_hashes)
                    ]
    if process.returncode not in (0, 2):
        problems.append(f"{tag}: could not read the container filesystem (tar exit {process.returncode})")
    return problems


def scan_image_metadata(tag: str, *, tokens: list[str], host_markers: list[bytes]) -> list[str]:
    problems = []
    info = _docker_json("image", "inspect", tag)[0]
    config = info.get("Config") or {}
    for entry in config.get("Env") or []:
        name, _, value = entry.partition("=")
        if name not in ALLOWED_IMAGE_ENV:
            problems.append(f"{tag}: unexpected image env {name}")
        problems += [f"{tag}: env {p}" for p in scan_bytes(name, value.encode(), host_markers=host_markers, sealed_hashes=set())]
    if config.get("Volumes"):
        problems.append(f"{tag}: image declares volumes {sorted(config['Volumes'])}")
    history = subprocess.run(
        ["docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", tag], capture_output=True, text=True, check=True
    ).stdout
    problems += [f"{tag}: docker history {p}" for p in scan_bytes("history", history.encode(), host_markers=host_markers, sealed_hashes=set())]
    lowered = history.lower() + json.dumps(config.get("Labels") or {}).lower()
    problems += [f"{tag}: docker history/labels mention {t!r}" for t in tokens if t.lower() in lowered]
    return problems


def harbor_discover(root: Path, harbor_version: str = "0.28.0") -> int:
    """Count the tasks Harbor's own local-dataset loader discovers under `root`."""

    code = (
        "import asyncio, sys\n"
        "from pathlib import Path\n"
        "from harbor.models.job.config import DatasetConfig\n"
        "configs = asyncio.run(DatasetConfig(path=Path(sys.argv[1])).get_task_configs())\n"
        "print(len(configs))\n"
    )
    result = subprocess.run(
        ["uvx", "--from", f"harbor=={harbor_version}", "python", "-c", code, str(root)],
        capture_output=True, text=True, check=True,
    )
    return int(result.stdout.strip().splitlines()[-1])


def check_root(
    root: Path,
    *,
    expected: int | None = EXPECTED_HELD_OUT,
    dev_root: Path | None = None,
    held_out: bool = True,
    images: bool = False,
    harbor: bool = True,
    platform: str = "linux/arm64",
    prune: bool = False,
) -> CheckReport:
    """Run the release checks on one flat dataset root."""

    report = CheckReport(root=str(root))
    directories = sorted(p for p in root.iterdir() if p.is_dir())
    stray = sorted(p.name for p in root.iterdir() if not p.is_dir() and p.name != ".DS_Store")
    if stray:
        report.problems.append(f"root contains non-task files {stray}")
    report.task_ids = [p.name for p in directories]
    if expected is not None and len(directories) != expected:
        report.problems.append(f"{len(directories)} task directories, expected {expected}")
    dev_ids = {p.name for p in dev_root.iterdir() if p.is_dir()} if dev_root and dev_root.is_dir() else set()
    if not held_out:
        dev_ids = set()
    keys, sealed_hashes = [], set()
    for directory in directories:
        key_path = directory / "tests" / "key.json"
        if key_path.exists():
            key = json.loads(key_path.read_text(encoding="utf-8"))
            keys.append(key)
            sealed_hashes.add(hashlib.sha256(key_path.read_bytes()).hexdigest())
            sealed_hashes.add(records.sha256_of(key))
            if held_out and key.get("dev"):
                report.problems.append(f"{directory.name}: key marks a dev task in a held-out root")
        else:
            report.problems.append(f"{directory.name}: missing tests/key.json")
        solve = directory / "solution" / "solve.sh"
        if solve.exists():
            text = solve.read_text(encoding="utf-8")
            match = re.search(r"<<'CATALOG_STEWARD_ORACLE_PLAN'\n(.*)\nCATALOG_STEWARD_ORACLE_PLAN", text, re.S)
            if match:
                sealed_hashes.add(hashlib.sha256(match.group(1).encode()).hexdigest())
                sealed_hashes.add(records.sha256_of(json.loads(match.group(1))))
    tokens = _revealing_tokens(keys, dev_ids)
    host_markers = _host_markers()
    for directory in directories:
        report.problems += check_task_dir(
            directory, dev_ids=dev_ids, tokens=tokens, host_markers=host_markers, sealed_hashes=sealed_hashes
        )
    if harbor:
        report.harbor_discovered = harbor_discover(root)
        if report.harbor_discovered != len(directories):
            report.problems.append(f"harbor discovered {report.harbor_discovered} of {len(directories)} task directories")
    if images and not report.problems:
        report.problems += scan_images(directories, platform=platform, tokens=tokens, host_markers=host_markers,
                                       sealed_hashes=sealed_hashes, report=report, prune=prune)
    return report


IMAGE_SCAN_CACHE = ARTIFACTS / "harbor_seal" / "image_scans"
SCAN_MIN_FREE_BYTES = 8 * 1024**3


def image_scan_disk_problem() -> str | None:
    """Check both Docker Desktop's default host volume and the scan archive volume."""

    for path in dict.fromkeys((Path.home(), Path(tempfile.gettempdir()))):
        free = shutil.disk_usage(path).free
        if free < SCAN_MIN_FREE_BYTES:
            return f"image scan stopped: {path} has {free / 1024**3:.2f} GiB free; need at least 8 GiB"
    return None


def scan_project_image(tag: str, *, tokens: list[str], host_markers: list[bytes], sealed_hashes: set[str]) -> list[str]:
    """Full layer scan of a project image, cached by image ID.

    The project image is built before any task exists, so a scan with the first root's keys
    and tokens stands for all roots; content markers still catch any key-shaped file.
    """

    image_id = _image_id(tag) or ""
    inputs = records.sha256_of({"host": [m.decode() for m in host_markers], "version": 1})
    cache = IMAGE_SCAN_CACHE / f"{image_id.removeprefix('sha256:')}.json"
    if cache.is_file():
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("inputs") == inputs:
            return cached["problems"]
    found, _ = scan_image_layers(tag, skip_layers=0, host_markers=host_markers, sealed_hashes=sealed_hashes, full_scan=True)
    found += scan_image_metadata(tag, tokens=tokens, host_markers=host_markers)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"image": tag, "id": image_id, "inputs": inputs, "problems": found}, indent=2) + "\n", encoding="utf-8")
    return found


def scan_images(
    directories: list[Path], *, platform: str, tokens: list[str], host_markers: list[bytes], sealed_hashes: set[str], report: CheckReport,
    prune: bool = False,
    prune_every: int = 4,
) -> list[str]:
    problems = []
    base_layers: dict[str, int] = {}
    existing_cache = None
    for index, directory in enumerate(directories, start=1):
        if disk_problem := image_scan_disk_problem():
            problems.append(disk_problem)
            break
        if prune and existing_cache is None:
            existing_cache = set(_build_cache_records())
        print(f"[{index}/{len(directories)}] {directory.name}", file=sys.stderr, flush=True)
        project = json.loads((directory / "environment" / "public" / "task.json").read_text(encoding="utf-8"))["project"]
        base = project_image(project, platform)
        pinned = (directory / "environment" / "Dockerfile").read_text(encoding="utf-8").splitlines()[0].split()[1]
        pinned_id = _image_id(pinned) or ""
        if pinned_id != _image_id(base) or pinned != pinned_image(project, platform, pinned_id or "x:"):
            problems.append(f"{directory.name}: FROM {pinned} does not resolve to the current {base} ({_image_id(base)})")
        if base not in base_layers:
            problems += scan_project_image(base, tokens=tokens, host_markers=host_markers, sealed_hashes=sealed_hashes)
            base_layers[base] = 1
            report.images_scanned += 1
        tag = f"catalog-steward-release-check/{directory.name}:scan"
        result = subprocess.run(
            ["docker", "build", "-q", "--network", "none", "--platform", platform, "-t", tag, str(directory / "environment")],
            capture_output=True, text=True,
        )
        if result.returncode:
            problems.append(f"{directory.name}: docker build exited {result.returncode}")
            break
        try:
            problems += scan_container_fs(tag, host_markers=host_markers, sealed_hashes=sealed_hashes)
            problems += scan_image_metadata(tag, tokens=tokens, host_markers=host_markers)
            report.task_layer_bytes[directory.name] = added_layer_bytes(tag, base)
            report.images_scanned += 1
        finally:
            subprocess.run(["docker", "image", "rm", "-f", tag], check=False, capture_output=True)
            if prune and (index % prune_every == 0 or index == len(directories)):
                prune_task_build_cache(preserve=existing_cache)
    return problems


def _history_sizes(tag: str) -> list[int]:
    out = subprocess.run(
        ["docker", "history", "--human=false", "--format", "{{.Size}}", tag], capture_output=True, text=True, check=True
    ).stdout
    return [int(size) for size in out.split()]


def added_layer_bytes(tag: str, base: str) -> int:
    """Bytes the task image adds on top of its project image, from \`docker history\`."""

    task, project = _history_sizes(tag), _history_sizes(base)
    return sum(task[: len(task) - len(project)])


TASK_CACHE_MARKERS = ("/tmp/task-build", "COPY public/ /workspace/", "COPY build/project/ /workspace/project/")


def _build_cache_records() -> dict[str, dict[str, str]]:
    out = subprocess.run(["docker", "buildx", "du", "--verbose"], capture_output=True, text=True, check=True).stdout
    records_by_id = {}
    for block in out.split("\n\n"):
        fields = dict(re.findall(r"^(\w[\w ]*):\s*(.*)$", block, re.M))
        if "ID" in fields:
            records_by_id[fields["ID"]] = fields
    return records_by_id


def prune_task_build_cache(max_rounds: int = 20, *, preserve: set[str] | None = None) -> int:
    """Remove reclaimable BuildKit records created by task-image builds of these roots.

    Selects records whose description carries a task-Dockerfile step (or that descend from
    one) and prunes them leaves-first, since BuildKit keeps a record while a child refers to
    it. Other build cache on the machine is left alone. Returns the records removed.
    """

    records_by_id = _build_cache_records()
    parents = {i: [p.strip() for p in r.get("Parent", "").split(",") if p.strip()] for i, r in records_by_id.items()}
    memo: dict[str, bool] = {}

    def ours(record_id: str, path: tuple[str, ...] = ()) -> bool:
        if record_id not in memo:
            description = records_by_id[record_id].get("Description", "")
            memo[record_id] = any(m in description for m in TASK_CACHE_MARKERS) or any(
                p in records_by_id and p not in path and ours(p, path + (record_id,)) for p in parents[record_id]
            )
        return memo[record_id]

    selected = {i for i in records_by_id if i not in (preserve or ()) and ours(i)}
    start = len(selected)
    for _ in range(max_rounds):
        referenced = {p for i in selected for p in parents[i]}
        leaves = [i for i in selected if i not in referenced]
        if not leaves:
            break
        for record_id in leaves:
            subprocess.run(["docker", "buildx", "prune", "-f", "--filter", f"id={record_id}"], capture_output=True, check=False)
        remaining = selected.intersection(_build_cache_records())
        if remaining == selected:
            break
        selected = remaining
    return start - len(selected)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m catalog_steward.ade.harbor_pack", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build", help="write Harbor roots from a task bank")
    build.add_argument("--project", action="append", choices=res.PROJECTS, help="default: both projects")
    build.add_argument("--bank", type=Path, help="directory bank (see load_bank_dir); default: catalog_steward.ade.taskbank")
    build.add_argument("--out", type=Path, default=HELD_OUT_ROOT)
    build.add_argument("--dev-out", type=Path, default=DEV_ROOT)
    build.add_argument("--tests-dir", type=Path, help="verifier files copied into each task's tests/")
    build.add_argument("--verifier-image", help="wire the B5 separate verifier (default: stub for packaging smoke tests)")
    build.add_argument("--platform", default="linux/arm64")
    build.add_argument("--seal", type=Path, help=f"seal manifest path (default .artifacts/harbor_seal/{SEAL_NAME})")
    check = sub.add_parser("check", help="run release checks on a dataset root")
    check.add_argument("root", type=Path)
    check.add_argument("--expected", type=int, default=EXPECTED_HELD_OUT)
    check.add_argument("--dev-root", type=Path)
    check.add_argument("--dev", action="store_true", help="the root is a dev root (skip count and dev-ID checks)")
    check.add_argument("--images", action="store_true", help="build each task image and scan its layers, env and history")
    check.add_argument("--no-harbor", action="store_true", help="skip Harbor discovery")
    check.add_argument("--platform", default="linux/arm64")
    check.add_argument("--prune", action="store_true", help="prune new scan cache in batches; only use with an exclusive builder")
    sub.add_parser("prune-cache", help="remove reclaimable build cache created by task-image builds")
    args = parser.parse_args(argv)

    if args.command == "prune-cache":
        print(json.dumps({"removed_records": prune_task_build_cache()}))
        return 0
    if args.command == "build":
        projects = args.project or list(res.PROJECTS)
        if args.bank:
            tasks = [t for t in load_bank_dir(args.bank) if t.project in projects]
        else:
            tasks = [t for p in projects for t in load_taskbank(p)]
        if args.tests_dir and args.verifier_image:
            build.error("--tests-dir and --verifier-image are mutually exclusive")
        seal = pack(tasks, held_out_root=args.out, dev_root=args.dev_out, platform=args.platform, tests_dir=args.tests_dir,
                    seal_path=args.seal, verifier_image=args.verifier_image)
        print(json.dumps({
            "counts": seal["counts"], "images": seal["images"], "verifier_image": seal["verifier_image"],
        }, indent=2))
        return 0
    report = check_root(
        args.root,
        expected=None if args.dev else args.expected,
        dev_root=args.dev_root,
        held_out=not args.dev,
        images=args.images,
        harbor=not args.no_harbor,
        platform=args.platform,
        prune=args.prune,
    )
    print(json.dumps({"root": report.root, "tasks": len(report.task_ids), "harbor_discovered": report.harbor_discovered,
                      "images_scanned": report.images_scanned, "task_layer_bytes": report.task_layer_bytes,
                      "problems": report.problems}, indent=2))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
