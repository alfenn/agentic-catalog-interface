"""Rebuild the ADE base and project images from scratch and record their digests.

Usage: `uv run python experiments/ade_suite/images/build_images.py [--platform linux/arm64 ...]`.
Resources are fetched and verified first; build contexts are staged in a
temporary directory outside the repository and deleted afterwards. Each image is
verified inside a container running as the agent user, and the results are
written to `experiments/ade_suite/images/digests.json` for the platforms built.
"""

from __future__ import annotations

import argparse
import json
import platform as host_platform
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from catalog_steward.ade import resources as res

IMAGES_DIR = Path(__file__).resolve().parent
REPO_ROOT = IMAGES_DIR.parents[2]
DIGESTS_PATH = IMAGES_DIR / "digests.json"
IMAGE_VERSION = "1"
REPOSITORY = "catalog-steward-ade"


def native_platform() -> str:
    machine = host_platform.machine().lower()
    return "linux/arm64" if machine in {"arm64", "aarch64"} else "linux/amd64"


def image_tag(name: str, platform: str) -> str:
    return f"{REPOSITORY}/{name}:{IMAGE_VERSION}-{platform.split('/')[1]}"


def content_tag(tag: str, image_id: str) -> str:
    """Tag naming the image content (`<tag>-<first 12 hex of the image ID>`).

    Task Dockerfiles use it in FROM: BuildKit cannot resolve `name@sha256:...`
    for local-only images reliably, so the digest is pinned by tag and checked.
    """

    return f"{tag}-{image_id.split(':', 1)[1][:12]}"


def _run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(command), file=sys.stderr, flush=True)
    return subprocess.run(command, check=True, **kwargs)


def _image_id(tag: str) -> str:
    return _run(["docker", "image", "inspect", "--format", "{{.Id}}", tag], capture_output=True, text=True).stdout.strip()


def _image_size(tag: str) -> int:
    return int(_run(["docker", "image", "inspect", "--format", "{{.Size}}", tag], capture_output=True, text=True).stdout)


def _build(
    context: Path, dockerfile: Path, tag: str, platform: str, build_args: dict[str, str], *, no_cache: bool = False
) -> None:
    command = ["docker", "buildx", "build", "--load", "--platform", platform, "-f", str(dockerfile), "-t", tag]
    if no_cache:
        command += ["--no-cache", "--pull"]
    for key, value in build_args.items():
        command += ["--build-arg", f"{key}={value}"]
    _run([*command, str(context)])


def stage_base(context: Path) -> None:
    context.mkdir(parents=True)
    requirements = _run(
        ["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--no-header"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    ).stdout
    (context / "requirements.txt").write_text(requirements, encoding="utf-8")


def stage_project(context: Path, project: str) -> res.ProjectResources:
    spec = res.project_resources(project)
    context.mkdir(parents=True)
    shutil.copyfile(spec.raw_database, context / "raw.duckdb")
    shutil.copyfile(REPO_ROOT / "src" / "catalog_steward" / "ade" / "project.py", context / "project.py")
    shutil.copyfile(spec.license_path, context / "LICENSE")
    shutil.copyfile(IMAGES_DIR / "NOTICE.md", context / "NOTICE.md")
    shutil.copytree(spec.source_dir, context / "source")
    (context / "packages").mkdir()
    for archive in spec.packages.values():
        shutil.copyfile(archive, context / "packages" / archive.name)
    return spec


def verify_image(tag: str, platform: str) -> dict:
    result = _run(
        [
            "docker", "run", "--rm", "--network", "none", "--platform", platform, "--user", "agent",
            "-v", f"{IMAGES_DIR / 'verify_image.py'}:/tmp/verify_image.py:ro",
            tag, "python", "/tmp/verify_image.py",
        ],
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def check_verification(project: str, spec: res.ProjectResources, record: dict) -> list[str]:
    problems = []
    if record["model_nodes"] != spec.expected_model_nodes:
        problems.append(f"{record['model_nodes']} model nodes, expected {spec.expected_model_nodes}")
    if record["relations_missing"]:
        problems.append(f"missing relations {record['relations_missing']}")
    if record["warehouse_writable_by_agent"] or record["warehouse_read_write_connect"]:
        problems.append("warehouse writable by the agent user")
    if record["project_writable_by_agent"]:
        problems.append("project directory writable by the agent user")
    if record["dbt_compile_read_only_exit"] != 0:
        problems.append("dbt compile failed against the read-only warehouse")
    if record["raw_database_sha256"] != res.sha256_file(spec.raw_database):
        problems.append("raw database in image differs from the pinned release")
    return [f"{project}: {p}" for p in problems]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--platform", action="append", dest="platforms", help="default: the native linux platform")
    parser.add_argument("--project", action="append", dest="projects", choices=res.PROJECTS)
    parser.add_argument("--no-cache", action="store_true", help="ignore the docker build cache and re-pull pinned bases")
    args = parser.parse_args(argv)
    platforms = args.platforms or [native_platform()]
    projects = args.projects or list(res.PROJECTS)

    res.fetch()
    digests = json.loads(DIGESTS_PATH.read_text(encoding="utf-8")) if DIGESTS_PATH.exists() else {}
    digests.setdefault("platforms", {})
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="catalog-steward-images-") as scratch:
        root = Path(scratch)
        stage_base(root / "base")
        for platform in platforms:
            base_tag = image_tag("base", platform)
            _build(root / "base", IMAGES_DIR / "base.Dockerfile", base_tag, platform, {}, no_cache=args.no_cache)
            entry = {
                "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "host": f"{host_platform.system()} {host_platform.machine()}",
                "native": platform == native_platform(),
                "base": {"tag": base_tag, "id": _image_id(base_tag), "size_bytes": _image_size(base_tag)},
                "projects": dict(digests["platforms"].get(platform, {}).get("projects", {})),
            }
            for project in projects:
                context = root / f"{project}-{platform.replace('/', '-')}"
                spec = stage_project(context, project)
                tag = image_tag(project, platform)
                _build(
                    context,
                    IMAGES_DIR / "project.Dockerfile",
                    tag,
                    platform,
                    {
                        "BASE_IMAGE": base_tag,
                        "PROJECT": project,
                        "PROFILE": spec.profile,
                        "FROZEN_NOW": spec.frozen_now,
                        "EXPECTED_MODELS": str(spec.expected_model_nodes),
                    },
                    no_cache=args.no_cache,
                )
                shutil.rmtree(context)
                _run(["docker", "tag", tag, content_tag(tag, _image_id(tag))])
                verification = verify_image(tag, platform)
                problems += check_verification(project, spec, verification)
                entry["projects"][project] = {
                    "tag": tag,
                    "content_tag": content_tag(tag, _image_id(tag)),
                    "id": _image_id(tag),
                    "size_bytes": _image_size(tag),
                    "verification": verification,
                }
            digests["platforms"][platform] = entry
    digests["verified_platforms"] = sorted(digests["platforms"])
    DIGESTS_PATH.write_text(json.dumps(digests, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
