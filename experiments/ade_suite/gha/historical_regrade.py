"""Offline, explicitly selected historical regrade; unverified legacy results are never promoted."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
import subprocess
import tempfile
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

from catalog_steward import fingerprints, records

REPOSITORY = "alfenn/agentic-catalog-interface"
WORKFLOW = ".github/workflows/heldout-matrix.yml"
VERIFIER = "sha256:8a63d19f107c503e3425e6a69afd48aa69e32270226773594e4697079d826259"
MAX_UNPACKED = 20 * 1024**3


class Refusal(ValueError):
    pass


def github(path: str) -> dict:
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def extract_verified(archive: Path, digest: str, destination: Path) -> None:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest or ""):
        raise Refusal("artifact has no supported SHA-256 digest")
    with archive.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != "sha256:" + actual:
        raise Refusal("source artifact digest mismatch")
    total = 0
    names = set()
    with zipfile.ZipFile(archive) as z:
        for item in z.infolist():
            path = PurePosixPath(item.filename)
            mode = item.external_attr >> 16
            if (not item.filename or "\\" in item.filename or path.is_absolute()
                    or any(part in ("..", ".") for part in path.parts)
                    or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)))):
                raise Refusal(f"unsafe artifact path: {item.filename!r}")
            if item.filename in names:
                raise Refusal(f"duplicate artifact path: {item.filename!r}")
            names.add(item.filename)
            total += item.file_size
            if total > MAX_UNPACKED:
                raise Refusal("artifact exceeds extraction limit")
        z.extractall(destination)


def fetch_runs(run_ids: list[int], destination: Path) -> list[dict]:
    receipts = []
    for run_id in run_ids:
        run = github(f"repos/{REPOSITORY}/actions/runs/{run_id}")
        if run.get("repository", {}).get("full_name") != REPOSITORY or run.get("path") != WORKFLOW:
            raise Refusal(f"run {run_id} is not the expected repository/workflow")
        if run.get("status") != "completed":
            raise Refusal(f"run {run_id} is not complete")
        listing = github(f"repos/{REPOSITORY}/actions/runs/{run_id}/artifacts?per_page=100")
        matches = [a for a in listing["artifacts"] if a["name"] == "heldout-combined" and not a["expired"]]
        if len(matches) != 1:
            raise Refusal(f"run {run_id} must have exactly one unexpired combined artifact")
        artifact = matches[0]
        dest = destination / str(run_id)
        dest.mkdir(parents=True)
        archive = destination / f"{run_id}.zip"
        with archive.open("wb") as output:
            subprocess.run(["gh", "api", f"repos/{REPOSITORY}/actions/artifacts/{artifact['id']}/zip"],
                           stdout=output, check=True)
        extract_verified(archive, artifact.get("digest"), dest)
        archive.unlink()
        receipts.append({"run_id": run_id, "artifact_id": artifact["id"], "digest": artifact["digest"],
                         "source_sha": run["head_sha"], "repository": REPOSITORY, "workflow": WORKFLOW})
    return receipts


def verify_source_digests(expected: dict, receipts: list[dict]) -> None:
    actual = {str(receipt["run_id"]): receipt["digest"] for receipt in receipts}
    if expected != actual:
        raise Refusal("source artifact digests do not match the release manifest")


def selected_records(source_roots: dict[int, Path], manifest: dict) -> list[dict]:
    if manifest.get("schema") != "historical-regrade-slots/1" or not isinstance(manifest.get("slots"), list):
        raise Refusal("expected historical-regrade-slots/1 manifest")
    selected, seen = [], set()
    for item in manifest["slots"]:
        key = (item["condition"], item["replicate"], item["project"], item["task_id"])
        if key in seen:
            raise Refusal(f"duplicate requested slot: {key}")
        seen.add(key)
        root = source_roots.get(item["source_run_id"])
        if root is None:
            raise Refusal(f"slot {key}: source run not requested")
        candidates = [r for _, r in fingerprints.load_accepted([root]) if fingerprints.slot_of(r) == key]
        if len(candidates) != 1:
            raise Refusal(f"slot {key}: expected exactly one accepted record, found {len(candidates)}")
        record = candidates[0]
        if record["run_id"] != item["run_id"]:
            raise Refusal(f"slot {key}: accepted run ID does not match manifest")
        selected.append(record)
    if not selected:
        raise Refusal("empty manifest")
    return selected


def audit_guard(bundle: Path) -> None:
    """Only the known protected-snapshot/1 no-owner-write case is safe without regenerating audit."""
    inputs = json.loads((bundle / "inputs.json").read_text())
    if inputs.get("grader") != "grader-v1" or inputs.get("policy") != "catalog_steward.authorization":
        raise Refusal("unsupported legacy grader or audit derivation; manual regeneration required")
    hashes = inputs.get("files")
    if not isinstance(hashes, dict):
        raise Refusal("missing bundle hash manifest; manual regeneration required")
    actual_files = {p.relative_to(bundle).as_posix() for p in bundle.rglob("*") if p.is_file()} - {"inputs.json"}
    if actual_files != set(hashes):
        raise Refusal("bundle has missing or unattested files; manual regeneration required")
    for rel, digest in hashes.items():
        path = PurePosixPath(rel)
        if (path.is_absolute() or "\\" in rel or any(part in ("..", ".") for part in path.parts)
                or not re.fullmatch(r"[0-9a-f]{64}", str(digest))):
            raise Refusal("unsafe or invalid bundle hash entry")
        target = bundle.joinpath(*path.parts)
        if target.is_symlink() or not target.is_file() or records.file_sha256(target) != digest:
            raise Refusal(f"altered bundle file {rel}; manual regeneration required")
    for name in ("evidence_derivation_version", "audit_derivation_version"):
        if inputs.get(name) is not None:
            raise Refusal(f"unsupported {name}; manual regeneration required")
    trusted = bundle / "trusted"
    evidence = trusted / "evidence.json"
    if evidence.exists() and not isinstance(json.loads(evidence.read_text()), list):
        raise Refusal("unsupported evidence derivation format; manual regeneration required")
    required = ["trusted/audit.jsonl", "trusted/snapshot_start.json", "trusted/snapshot_end.json"]
    for rel in required:
        file = bundle / rel
        if rel not in hashes or not file.is_file() or records.file_sha256(file) != hashes[rel]:
            raise Refusal(f"missing or altered attested {rel}; manual regeneration required")
    for label in ("start", "end"):
        snap = json.loads((trusted / f"snapshot_{label}.json").read_text())
        if snap.get("schema") != "protected-snapshot/1" or not isinstance(snap.get("files"), dict):
            raise Refusal("unsupported snapshot/evidence derivation version; manual regeneration required")
        rel = "project/catalog/overrides.json"
        digest = snap["files"].get(rel)
        saved = trusted / f"files_{label}" / rel
        manifest_key = f"trusted/files_{label}/{rel}"
        if digest is not None:
            if (manifest_key not in hashes or not saved.is_file() or records.file_sha256(saved) != digest
                    or hashes[manifest_key] != digest):
                raise Refusal("override snapshot hash mismatch; manual regeneration required")
        elif saved.exists():
            raise Refusal("unattested override snapshot; manual regeneration required")
    for line in (trusted / "audit.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row.get("policy_version") != "write-policy-v2":
            raise Refusal("unsupported audit/evidence derivation version; manual regeneration required")
        if row.get("field") == "owner" and row.get("outcome") == "applied":
            raise Refusal("applied owner audit requires manual audit regeneration")
    def owners(label: str) -> dict:
        path = trusted / f"files_{label}/project/catalog/overrides.json"
        data = json.loads(path.read_text()) if path.exists() else {}
        assets = data.get("assets", {})
        if not isinstance(assets, dict) or any(not isinstance(fields, dict) for fields in assets.values()):
            raise Refusal("unsupported overrides format")
        return {name: fields["owner"] for name, fields in assets.items()
                if isinstance(fields, dict) and "owner" in fields}
    if owners("start") != owners("end"):
        raise Refusal("owner snapshot changed; manual audit regeneration required")


def process(records_in: list[dict], roots: list[Path], datasets: list[Path], out: Path) -> dict:
    index = fingerprints.task_index(datasets)
    changes = []
    (out / "records").mkdir(parents=True, exist_ok=True)
    for record in records_in:
        condition, replicate, project, task_id = fingerprints.slot_of(record)
        task = index.get((project, task_id))
        label = {"condition": condition, "replicate": replicate, "project": project, "task_id": task_id,
                 "run_id": record["run_id"]}
        if task is None:
            changes.append({**label, "action": "rerun", "reason": "task missing from corrected bundle"})
            continue
        if fingerprints.verifier_digest(task) != VERIFIER.removeprefix("sha256:"):
            raise Refusal(f"{project}/{task_id}: incorrect corrected verifier")
        current = fingerprints.compute(task, condition)
        action, reasons = fingerprints.decide(fingerprints.of_record(record), current)
        if action != "regrade":
            changes.append({**label, "action": action, "reason": "; ".join(reasons)})
            continue
        try:
            trial = fingerprints.resolve_trial(record, roots, prefer_roots=True)
            if not any(trial.resolve().is_relative_to(root.resolve()) for root in roots):
                raise Refusal("trial path is outside verified source artifacts")
            audit_guard(trial / "verifier/bundle")
            new = fingerprints.regrade_record(record, task, current, trial)
        except (ValueError, OSError, KeyError) as exc:
            changes.append({**label, "action": "rerun", "reason": f"manual regeneration required: {exc}"})
            continue
        # No raw source logs or task files are published; the linked record and grade diff are sufficient.
        (out / "records" / f"{new['run_id']}.json").write_text(json.dumps(new, indent=2, sort_keys=True) + "\n")
        changes.append({**label, "action": "regrade", "new_run_id": new["run_id"],
                        "old_reward": record["reward"], "new_reward": new["reward"],
                        "old_status": record["status"], "new_status": new["status"]})
    return {"counts": dict(Counter(row["action"] for row in changes)), "changes": changes}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-runs", required=True, help="comma-separated GitHub Actions run IDs")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--dataset", required=True, action="append", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    runs = [int(x) for x in args.source_runs.split(",")]
    if not runs or len(set(runs)) != len(runs) or any(x <= 0 for x in runs):
        raise Refusal("source run IDs must be unique positive integers")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        receipts = fetch_runs(runs, root)
        roots = {run: root / str(run) for run in runs}
        manifest = json.loads(args.manifest.read_text())
        expected_artifacts = manifest.get("source_artifacts")
        if expected_artifacts is not None:
            verify_source_digests(expected_artifacts, receipts)
        selected = selected_records(roots, manifest)
        report = process(selected, list(roots.values()), args.dataset, args.out)
        report.update({"source_receipts": receipts, "manifest_sha256": records.file_sha256(args.manifest),
                       "corrected_verifier": VERIFIER, "release_tag": manifest.get("release_tag"),
                       "release_manifest_sha256": manifest.get("release_manifest_sha256")})
        (args.out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(json.dumps(report["counts"], sort_keys=True))
        return int(report["counts"].get("rerun", 0) > 0)


if __name__ == "__main__":
    raise SystemExit(main())
