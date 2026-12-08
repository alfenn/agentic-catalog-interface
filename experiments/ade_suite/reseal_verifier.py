"""Rebuild the pinned verifier image from a clean runtime checkout and reseal a candidate package onto it.

``image``: copy the attested verifier files (names from the old verifier-files.json) from the checkout at
``--runtime-sha`` onto the previous verifier's base image, pin the content-addressed tag and write the new
``verifier-files.json`` and ``verifier-mapping.json``.
``seal``: copy a package, repoint every task's ``tests/Dockerfile`` at the new verifier tag, recompute
``tests_sha256``, and write the new seal plus a delta receipt. Every other seal field must stay identical.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from catalog_steward import records
from catalog_steward.ade import harbor_pack
from catalog_steward.config import REPO_ROOT


def read(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(ok, message):
    if not ok:
        raise SystemExit(f"reseal failed: {message}")


def build_image(args) -> None:
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    require(sha == args.runtime_sha, f"checkout is {sha[:8]}, expected {args.runtime_sha[:8]}")
    require(not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO_ROOT, text=True),
            "runtime checkout is dirty")
    old = read(args.old_mapping)
    names = sorted(read(args.old_files))
    files = {name: records.file_sha256(REPO_ROOT / name) for name in names}
    args.out.mkdir(parents=True, exist_ok=True)
    listing = args.out / "verifier-files.json"
    listing.write_text(json.dumps(files, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory() as raw:
        context = Path(raw)
        for name in names:
            target = context / "repo" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO_ROOT / name, target)
        (context / "Dockerfile").write_text(
            f"FROM {old['base']}\nRUN rm -rf /opt/catalog-steward/repo\nCOPY repo/ /opt/catalog-steward/repo/\n"
            f"LABEL org.opencontainers.image.revision={sha}\n", encoding="utf-8")
        source = f"catalog-steward-b4/verifier-source:{sha[:12]}"
        subprocess.run(["docker", "build", "--platform", "linux/arm64", "-t", source, str(context)], check=True)
    image = harbor_pack.pin_verifier_image(source)
    mapping = {"git_sha": sha, "base": old["base"], "image": image, "files": len(files),
               "files_sha256": records.file_sha256(listing)}
    (args.out / "verifier-mapping.json").write_text(json.dumps(mapping, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(mapping))


def reseal(args) -> None:
    package = args.package.resolve()
    seal = read(package / "candidate-seal.json")
    mapping = read(args.mapping)
    old_tag = seal["verifier_image"]["tag"]
    new_seal = json.loads(json.dumps(seal))
    new_seal["verifier_image"] = mapping["image"]
    out = args.out.resolve()
    require(not out.exists(), f"{out} exists")
    shutil.copytree(package, out, ignore=shutil.ignore_patterns("candidate-seal.json", "private-delta-receipt.json",
                                                                 "verifier-mapping.json"))
    changes = []
    for old, new in zip(seal["tasks"], new_seal["tasks"]):
        directory = out / old["root"] / old["task_id"] if old["root"].startswith("harbor") else None
        require(directory is not None and directory.is_dir(), f"missing task dir {old['task_id']}")
        dockerfile = directory / "tests/Dockerfile"
        text = dockerfile.read_text(encoding="utf-8")
        require(text.splitlines()[0] == f"FROM {old_tag}", f"{old['task_id']}: unexpected verifier base")
        dockerfile.write_text(text.replace(old_tag, mapping["image"]["tag"], 1), encoding="utf-8")
        new["tests_sha256"] = records.artifact_hashes(directory / "tests")
        require(records.input_hash(directory / "environment") == old["public_bundle_sha256"],
                f"{old['task_id']}: public bundle changed")
        diff = {name for name in set(old["tests_sha256"]) | set(new["tests_sha256"])
                if old["tests_sha256"].get(name) != new["tests_sha256"].get(name)}
        require(diff == {"Dockerfile"}, f"{old['task_id']}: unexpected tests changes {sorted(diff)}")
        require({k: v for k, v in old.items() if k != "tests_sha256"} == {k: v for k, v in new.items() if k != "tests_sha256"},
                f"{old['task_id']}: other seal fields changed")
        changes.append([old["project"], old["task_id"], old["dev"]])
    seal_path = out / "candidate-seal.json"
    seal_path.write_text(json.dumps(new_seal, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.copyfile(args.mapping, out / "verifier-mapping.json")
    receipt = {"old_seal_sha256": records.file_sha256(package / "candidate-seal.json"),
               "new_seal_sha256": records.file_sha256(seal_path), "git_sha": seal["git_sha"],
               "old_verifier_image": seal["verifier_image"], "verifier_image": mapping["image"],
               "verifier_runtime_sha": mapping["git_sha"], "task_count": len(changes),
               "changed": "tests/Dockerfile (verifier base tag) and tests_sha256.Dockerfile for every task",
               "unchanged": "key.json, oracle/solution, environment, instruction, public bundle, task.toml for every task",
               "tasks": changes}
    (out / "private-delta-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: receipt[k] for k in ("old_seal_sha256", "new_seal_sha256", "task_count")}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    image = sub.add_parser("image")
    image.add_argument("--runtime-sha", required=True)
    image.add_argument("--old-mapping", type=Path, required=True)
    image.add_argument("--old-files", type=Path, required=True)
    image.add_argument("--out", type=Path, required=True)
    image.set_defaults(func=build_image)
    seal = sub.add_parser("seal")
    seal.add_argument("--package", type=Path, required=True)
    seal.add_argument("--mapping", type=Path, required=True)
    seal.add_argument("--out", type=Path, required=True)
    seal.set_defaults(func=reseal)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
