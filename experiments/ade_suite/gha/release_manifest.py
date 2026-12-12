"""Validate a tracked, exact-tag pointer manifest before a release can trigger an offline regrade."""

from __future__ import annotations

import json
import hashlib
import os
import re
import subprocess
from pathlib import Path


TAG_PATTERN = re.compile(r"heldout-verifier-[a-z0-9]+(?:-[a-z0-9]+)*")
PINNED = {
    "bundle_tag": "heldout-bundle-taskbank5-c4fix2-8a63d19f",
    "package": "taskbank-5",
    "verifier_image": "sha256:8a63d19f107c503e3425e6a69afd48aa69e32270226773594e4697079d826259",
    "verifier_archive_sha256": "64dd44ce43d3bca2d8d1a7bc9a8f755b03cbc0b63e360b3dd33fdbba333603fa",
    "seal_sha256": "70f3d2bd7404b93dc39bba1355b2d7b5be33ae6c5df9c330e8c26edaa6455ee6",
    "grader_runtime_commit": "31c24df2a0b53ef3d67b7967302784ba3fca898d",
    "evidence_derivation": "c4-no-applied-owner-v1",
}
CONDITIONS = frozenset({
    "steward-eager-luna", "steward-toolsonly-luna", "steward-selective-luna",
    "steward-selective-sol", "steward-eager-sol", "steward-toolsonly-sol", "codex-luna", "codex-sol", "ci-rules", "gx-only",
    "oracle", "empty-plan", "nop",
})


def load_manifest(root: Path, tag: str) -> dict:
    if not TAG_PATTERN.fullmatch(tag) or len(tag) > 100:
        raise ValueError("invalid historical verifier release tag")
    relative = Path("experiments/ade_suite/gha/release_manifests") / f"{tag}.json"
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise ValueError("no tracked manifest for this release tag")
    subprocess.run(["git", "ls-files", "--error-unmatch", "--", str(relative)],
                   cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data) != {"schema", "release_tag", "bundle", "sources", "slots"}:
        raise ValueError("unexpected manifest fields")
    if data["schema"] != "historical-regrade-release/1" or data["release_tag"] != tag:
        raise ValueError("manifest schema or release tag mismatch")
    if data["bundle"] != PINNED:
        raise ValueError("unsupported bundle, verifier, grader, or evidence derivation pin")
    sources = data["sources"]
    if not isinstance(sources, list) or not sources or len(sources) > 100:
        raise ValueError("invalid source list")
    by_id = {}
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"run_id", "artifact_digest"}:
            raise ValueError("invalid source")
        run_id = source["run_id"]
        digest = source["artifact_digest"]
        if (type(run_id) is not int or not 0 < run_id < 2**63 or run_id in by_id
                or not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)):
            raise ValueError("invalid or duplicate source ID or artifact digest")
        by_id[run_id] = digest
    slots = data["slots"]
    if not isinstance(slots, list) or not slots or len(slots) > 10000:
        raise ValueError("invalid slots")
    seen = set()
    for slot in slots:
        if not isinstance(slot, dict) or set(slot) != {
            "source_run_id", "run_id", "condition", "replicate", "project", "task_id"
        }:
            raise ValueError("invalid slot fields")
        if (type(slot["source_run_id"]) is not int or slot["source_run_id"] not in by_id
                or type(slot["replicate"]) is not int or not 1 <= slot["replicate"] <= 100
                or slot["condition"] not in CONDITIONS or slot["project"] not in {"airbnb", "helixops_saas"}
                or not isinstance(slot["run_id"], str) or not re.fullmatch(r"[0-9a-f]{16}", slot["run_id"])
                or not isinstance(slot["task_id"], str) or not re.fullmatch(r"t_[0-9a-f]{12}", slot["task_id"])):
            raise ValueError("invalid slot identity")
        key = (slot["condition"], slot["replicate"], slot["project"], slot["task_id"])
        if key in seen:
            raise ValueError("duplicate requested slot")
        seen.add(key)
    if {s["source_run_id"] for s in slots} != set(by_id):
        raise ValueError("each source must be used by at least one slot")
    return data


def main() -> None:
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    tag = os.environ["RELEASE_TAG"]
    data = load_manifest(root, tag)
    slot_path = Path(os.environ["RUNNER_TEMP"]) / "release-regrade-slots.json"
    slot_path.write_text(json.dumps({
        "schema": "historical-regrade-slots/1",
        "slots": data["slots"],
        "source_artifacts": {str(s["run_id"]): s["artifact_digest"] for s in data["sources"]},
        "release_tag": tag,
        "release_manifest_sha256": hashlib.sha256(
            (root / "experiments/ade_suite/gha/release_manifests" / f"{tag}.json").read_bytes()
        ).hexdigest(),
    }, sort_keys=True) + "\n", encoding="utf-8")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(f"source_runs={','.join(str(s['run_id']) for s in data['sources'])}\n")
        output.write(f"slot_manifest={slot_path}\n")
        output.write(f"bundle_tag={data['bundle']['bundle_tag']}\n")


if __name__ == "__main__":
    main()
