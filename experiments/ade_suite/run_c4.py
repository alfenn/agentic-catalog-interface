"""Prepare and run the model-free C4 acceptance on a frozen candidate (evaluation tasks, no model calls).

Phases: ``verify`` (offline: package, seal and verifier pins), ``run`` (Docker: oracle, empty-plan and
one nop control per project), ``replay`` (offline: two independent replay passes), ``gate`` (offline:
``release_gate``). Run from the clean checkout of the pinned runtime (``PYTHONPATH`` may point at it).
The per-task verifier layer is a ``tests/Dockerfile`` (FROM the pinned verifier image) plus the task's
``tests/key.json``; Harbor builds it per trial, so a corrected key needs no image rebuild, only the
packaged ``key.json`` to match the seal (checked by ``verify``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from catalog_steward import records
from catalog_steward.config import REPO_ROOT

ARMS = ("oracle", "empty-plan")
PROJECTS = ("helixops_saas", "airbnb")
SEED = 20261203


def read(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(ok, message):
    if not ok:
        raise SystemExit(f"C4 preparation failed: {message}")


def verify(args) -> dict:
    package = args.package.resolve()
    seal_path = package / "candidate-seal.json"
    seal = read(seal_path)
    mapping = read(package / "verifier-mapping.json")
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    require(sha == args.runtime_sha, f"checkout is {sha[:8]}, expected the pinned runtime {args.runtime_sha[:8]}")
    require(mapping["git_sha"] == args.runtime_sha and mapping["image"] == seal["verifier_image"]
            and seal["verifier_image"]["id"] == args.verifier_id, "verifier mapping/seal do not attest the pinned runtime")
    listing = args.verifier_files or package / "verifier-files.json"
    require(records.file_sha256(listing) == mapping["files_sha256"], "verifier file list differs from the mapping")
    files = read(listing)
    for name, digest in files.items():
        require(records.file_sha256(REPO_ROOT / name) == digest, f"{name}: runtime bytes differ from verifier mapping")
    if args.delta_receipt:
        receipt = read(args.delta_receipt)
        require(receipt["new_seal_sha256"] == records.file_sha256(seal_path),
                "candidate seal differs from the corrected-key delta receipt")
    tasks = [t for t in seal["tasks"] if not t["dev"]]
    require(len(tasks) == 104, f"expected 104 evaluation tasks, found {len(tasks)}")
    for task in tasks:
        directory = package / "harbor" / task["project"] / task["task_id"]
        require(records.file_sha256(directory / "tests/key.json") == task["key_sha256"],
                f"{task['task_id']}: packaged key differs from the seal")
        require(records.input_hash(directory / "environment") == task["public_bundle_sha256"],
                f"{task['task_id']}: public bundle differs from the seal")
        require(records.artifact_hashes(directory / "tests") == task["tests_sha256"],
                f"{task['task_id']}: verifier layer files differ from the seal")
        first = (directory / "tests/Dockerfile").read_text(encoding="utf-8").splitlines()[0]
        require(first == f"FROM {seal['verifier_image']['tag']}", f"{task['task_id']}: verifier layer base differs")
    return {"candidate_seal_sha256": records.file_sha256(seal_path), "runtime_sha": sha,
            "verifier": seal["verifier_image"]["id"], "held_out_tasks": len(tasks),
            "packer_sha": seal["git_sha"]}


def launch(args, gate: Path) -> None:
    harbor = [sys.executable, "-m", "catalog_steward.harbor.launch", "run", "--seed", str(SEED),
              "--concurrency", str(args.concurrency), "--min-free-gib", str(args.min_free_gib)]
    datasets = [x for project in PROJECTS for x in ("--dataset", str(args.package / "harbor" / project))]
    for arm in ARMS:
        out = gate / arm
        require(not out.exists(), f"{out} exists; use a fresh --out")
        subprocess.run([*harbor, *datasets, "--condition", arm, "--replicates", "1", "--out", str(out)], check=True)
    for project in PROJECTS:
        out = gate / f"nop-{project}"
        require(not out.exists(), f"{out} exists; use a fresh --out")
        subprocess.run([*harbor[:3], "run", "--seed", str(SEED), "--concurrency", "1", "--min-free-gib",
                        str(args.min_free_gib), "--dataset", str(args.package / "harbor" / project), "--condition", "nop",
                        "--replicates", "1", "--limit", "1", "--out", str(out)], check=True)


def replay(gate: Path) -> None:
    trials = sorted(p.parent for p in gate.glob("*/jobs/*/*/run_record.json") if read(p)["accepted"])
    require(bool(trials), "no accepted Harbor trials")
    for name in ("replay-1.jsonl", "replay-2.jsonl"):
        require(not (gate / name).exists(), f"{name} already exists")
        with (gate / name).open("w") as output:
            subprocess.run([sys.executable, "-m", "catalog_steward.harbor.replay", *map(str, trials)], stdout=output,
                           check=True)


def gate_check(args, gate: Path) -> None:
    jobs = [x for arm in ("oracle", "empty-plan", *(f"nop-{p}" for p in PROJECTS)) for x in ("--job", str(gate / arm))]
    with (gate / "c4-accounting.json").open("w") as output:
        subprocess.run([sys.executable, str(REPO_ROOT / "experiments/ade_suite/release_gate.py"),
                        "--seal", str(args.package / "candidate-seal.json"), "--dataset-root", str(args.package / "harbor"),
                        *jobs, "--replay-first", str(gate / "replay-1.jsonl"), "--replay-second", str(gate / "replay-2.jsonl")],
                       stdout=output, check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("verify", "run", "replay", "gate", "all"))
    parser.add_argument("--package", type=Path, required=True, help="corrected package dir (candidate-seal.json, harbor/)")
    parser.add_argument("--runtime-sha", required=True)
    parser.add_argument("--verifier-id", required=True)
    parser.add_argument("--verifier-files", type=Path, help="default: <package>/verifier-files.json")
    parser.add_argument("--delta-receipt", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="gate output directory (fresh)")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--min-free-gib", type=int, default=12)
    args = parser.parse_args(argv)
    args.package = args.package.resolve()
    gate = args.out.resolve()
    if args.phase in {"verify", "run", "all"}:
        report = verify(args)
        print(json.dumps(report, sort_keys=True))
        if args.phase == "verify":
            return
    if args.phase in {"run", "all"}:
        gate.mkdir(parents=True, exist_ok=True)
        (gate / "preflight.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        launch(args, gate)
    if args.phase in {"replay", "all"}:
        replay(gate)
    if args.phase in {"gate", "all"}:
        gate_check(args, gate)


if __name__ == "__main__":
    main()
