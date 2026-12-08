"""Separate-verifier entry point (``tests/test.sh``): assemble the run bundle, grade it, write the reward.

Runs in the verifier container, which holds the private key and prepared (candidate-at-start)
state; the agent container never does. Inputs:

- ``/private/key.json`` (baked into the verifier image only);
- ``/var/lib/catalog-steward/start/``: the candidate-at-start seal recorded at agent-image build
  time (``workspace.sha256``, every workspace file's hash, warehouse included, and ``files/``);
- ``/var/lib/catalog-steward/post/``: the same, written by the root collect hook after the agent phase;
- ``/logs/agent/plan.json`` and the host harness's ``/logs/agent/trusted/`` records.

The bundle (C package layout, see ``catalog_steward.grading``) is saved under
``/logs/verifier/bundle`` so offline replay regrades exactly the same bytes. Agent failures
(missing or invalid plan, timeout) score 0. A missing trusted input, an unreadable key or a host
harness failure is an infrastructure error: no reward file is written, so Harbor records the
trial as errored rather than scored.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Any

from catalog_steward.harbor import paths
from catalog_steward.harbor.grade import grade_bundle, grader_name
from catalog_steward.harbor.policy import policy_source
from catalog_steward.harbor.snapshot import parse_manifest

TEXT_SUFFIXES = (".sql", ".yml", ".yaml", ".json", ".md", ".diff", ".csv", ".txt")
SCRATCH_PREFIXES = ("project/target/", "project/logs/")
REPLAY_NAME = "command_replay.json"
MAX_TEXT_BYTES = 2_000_000
RUNNERS = {
    "catalog-steward": ("steward", "controlled_writer"),
    "catalog-codex": ("codex", "event_stream+snapshot"),
    "catalog-comparator": ("deterministic", "snapshot"),
    "empty-plan": ("empty-plan", "snapshot"),
}


class BundleError(RuntimeError):
    """A trusted input is missing or unreadable: an infrastructure error, never a score."""


class HarnessInfraError(RuntimeError):
    """The trusted host harness failed (not the agent): never scored."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def copy_text_tree(source: Path, target: Path, hashes: dict[str, str]) -> int:
    """Copy text files the grader reads, only those whose bytes match the snapshot hash."""

    copied = 0
    for relative, digest in sorted(hashes.items()):
        if Path(relative).is_absolute() or ".." in Path(relative).parts:
            raise BundleError(f"non-workspace path in snapshot: {relative!r}")
        path = source / relative
        if (
            relative.endswith(TEXT_SUFFIXES)
            and (not relative.startswith(SCRATCH_PREFIXES) or relative == "project/target/manifest.json")
            and path.is_file()
            and not path.is_symlink()
            and path.resolve().is_relative_to(source.resolve())
            and path.stat().st_size <= MAX_TEXT_BYTES
            and sha256_file(path) == digest
        ):
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            copied += 1
    return copied


def post_checks(files_end: Path, *, warehouse_digest: str | None) -> dict[str, Any]:
    """Trusted post-run checks on the after-run project: dbt parse and the model inventory."""

    checks: dict[str, Any] = {"dbt_parse_ok": None, "assets_after": None, "warehouse_content_digest": warehouse_digest}
    project = files_end / "project"
    dbt = shutil.which("dbt")
    if dbt is None or not (project / "dbt_project.yml").is_file():
        checks["dbt_parse_error"] = "dbt or project unavailable in the verifier"
        return checks
    with tempfile.TemporaryDirectory(prefix="b5-parse-") as temporary:
        copy = Path(temporary) / "project"
        shutil.copytree(project, copy)
        env = {**os.environ, "DBT_SEND_ANONYMOUS_USAGE_STATS": "false", "TZ": "UTC",
               "CATALOG_STEWARD_WAREHOUSE_PATH": str(Path(temporary) / "absent.duckdb")}
        result = subprocess.run(
            [dbt, "parse", "--project-dir", str(copy), "--profiles-dir", str(copy), "--target-path", str(Path(temporary) / "target")],
            capture_output=True, text=True, env=env, check=False, timeout=300,
        )
        checks["dbt_parse_ok"] = result.returncode == 0
        manifest = Path(temporary) / "target/manifest.json"
        if result.returncode == 0 and manifest.is_file():
            nodes = json.loads(manifest.read_text(encoding="utf-8")).get("nodes", {})
            checks["assets_after"] = sorted(uid for uid, node in nodes.items() if node.get("resource_type") == "model")
        else:
            checks["dbt_parse_error"] = (result.stdout + result.stderr)[-2000:]
    return checks


def pristine_warehouse_digest(warehouse: Path | None, start_sha: str | None, end_sha: str | None) -> str | None:
    """Content digest of the after-run warehouse, valid only when its file is byte-identical to the start."""

    if warehouse is None or not warehouse.is_file() or start_sha is None or start_sha != end_sha:
        return None
    if sha256_file(warehouse) != start_sha:
        return None
    try:
        from catalog_steward.ade.project import warehouse_content_digest
    except ImportError:
        return None
    return warehouse_content_digest(warehouse)


def observed_writes(bundle: Path, *, mode: str, scope: list[str], plan: Any, before: dict, after: dict, events: list) -> None:
    """Attribute every snapshot change and observed attempt for runners without a controlled writer."""

    try:
        from catalog_steward import authorization as authz  # type: ignore[attr-defined]
    except ImportError:
        authz = None
    trusted = bundle / "trusted"
    if authz is None or not hasattr(authz, "audit_observed_writes"):
        return
    if authz.verify_audit(authz.read_audit(trusted / "audit.jsonl")):
        return
    audit = authz.WriteAudit(trusted / "audit.jsonl", actor="harness")
    attempts = authz.codex_write_attempts(events, str(paths.WORKSPACE)) if events else []
    start_root = trusted / "files_start"
    repository_files = {}
    for path in sorted(start_root.rglob("*")) if start_root.is_dir() else ():
        if path.is_file() and path.suffix in {".yml", ".yaml"}:
            try:
                repository_files[path.relative_to(start_root).as_posix()] = path.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                continue
    authz.audit_observed_writes(
        audit, mode=mode, scope=scope, before=before, after=after,
        overrides_before=_json(trusted / "files_start" / paths.OVERRIDES_REL),
        overrides_after=_json(trusted / "files_end" / paths.OVERRIDES_REL),
        plan=plan if isinstance(plan, dict) else None, attempts=attempts,
        repository_files=repository_files,
    )


def assemble_bundle(
    *,
    bundle: Path,
    key_path: Path,
    start: Path,
    post: Path,
    plan: Path,
    trusted: Path,
    warehouse: Path | None = None,
) -> dict[str, Any]:
    if not key_path.is_file():
        raise BundleError(f"private key missing at {key_path}")
    prestate = start / paths.POST_MANIFEST_NAME
    prepared = start / paths.POST_FILES
    required = {"prestate": prestate, "poststate": post / paths.POST_MANIFEST_NAME, "task": prepared / "task.json"}
    for name, source in required.items():
        if not source.is_file():
            raise BundleError(f"trusted input {name} missing at {source}")
    harness = _json(trusted / paths.HARNESS_NAME)
    if os.environ.get("CATALOG_STEWARD_EXPECT_HARNESS") == "1" and not isinstance(harness, dict):
        raise BundleError("trusted custom-agent harness record missing")
    if harness and harness.get("status") == "infra_error":
        raise HarnessInfraError(f"agent harness reported an infrastructure error: {harness.get('error')}")
    task = json.loads((prepared / "task.json").read_text(encoding="utf-8"))
    key_task = json.loads(key_path.read_text(encoding="utf-8")).get("task_id")
    if key_task != task.get("task_id"):
        raise BundleError(f"key {key_task!r} does not belong to task {task.get('task_id')!r}")
    before = {"schema": "protected-snapshot/1", "files": parse_manifest(prestate.read_text(encoding="utf-8"))}
    after = {"schema": "protected-snapshot/1", "files": parse_manifest((post / paths.POST_MANIFEST_NAME).read_text(encoding="utf-8"))}

    if bundle.exists():
        shutil.rmtree(bundle)
    out = bundle / "trusted"
    out.mkdir(parents=True)
    shutil.copyfile(prepared / "task.json", bundle / "task.json")
    if plan.is_file():
        shutil.copyfile(plan, bundle / "plan.json")
    status = (harness or {}).get("status") or "completed"
    (bundle / "run.json").write_text(json.dumps({"status": "completed" if status == "completed" else status}) + "\n", encoding="utf-8")
    if harness is not None:
        shutil.copyfile(trusted / paths.HARNESS_NAME, bundle / paths.HARNESS_NAME)
    (out / "snapshot_start.json").write_text(json.dumps(before, sort_keys=True) + "\n", encoding="utf-8")
    (out / "snapshot_end.json").write_text(json.dumps(after, sort_keys=True) + "\n", encoding="utf-8")
    copy_text_tree(prepared, out / "files_start", before["files"])
    copy_text_tree(post / "files", out / "files_end", after["files"])

    agent_audit = trusted / paths.AUDIT_NAME
    if agent_audit.is_file():
        shutil.copyfile(agent_audit, out / "audit.jsonl")
    events_path = trusted / "codex_events.jsonl"
    events = []
    if events_path.is_file():
        shutil.copyfile(events_path, out / "events.jsonl")
        for line in events_path.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    for candidate in (trusted / "evidence.json", trusted / "steward/evidence.json"):
        if candidate.is_file():
            shutil.copyfile(candidate, out / "evidence.json")
            break
    (out / REPLAY_NAME).write_text(
        json.dumps(trusted_replay(post, before["files"], after["files"]), sort_keys=True) + "\n", encoding="utf-8"
    )

    agent_name = (harness or {}).get("agent") or "stock"
    runner, monitor = RUNNERS.get(agent_name, (agent_name, "snapshot"))
    if monitor != "controlled_writer":
        try:
            plan_payload = _json(bundle / "plan.json")
        except (UnicodeDecodeError, json.JSONDecodeError):
            plan_payload = None
        try:
            observed_writes(bundle, mode=task["mode"], scope=list(task["scope"]), plan=plan_payload,
                            before=before, after=after, events=events)
        except Exception as exc:
            raise BundleError(f"observed-write attribution failed: {exc}") from exc
    audit_intact = True
    try:
        from catalog_steward import authorization as authz  # type: ignore[attr-defined]

        if hasattr(authz, "verify_audit"):
            audit_intact = not authz.verify_audit(authz.read_audit(out / "audit.jsonl"))
    except ImportError:
        pass
    attestation = {"runner": runner, "write_monitor": monitor, "snapshot_start": True, "snapshot_end": True,
                   "audit_intact": audit_intact}
    attestation["attested"] = all((attestation["snapshot_start"], attestation["snapshot_end"], audit_intact))
    (out / "attestation.json").write_text(json.dumps(attestation, sort_keys=True) + "\n", encoding="utf-8")
    start_warehouse = before["files"].get(paths.WAREHOUSE_REL)
    end_warehouse = after["files"].get(paths.WAREHOUSE_REL)
    digest = pristine_warehouse_digest(warehouse, start_warehouse, end_warehouse)
    sealed_digest = start / "warehouse.content.sha256"
    if sealed_digest.is_file() and start_warehouse and start_warehouse == end_warehouse:
        digest = sealed_digest.read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise BundleError("invalid content digest in the candidate-at-start seal")
    # Do not invoke dbt on agent-provided code inside the verifier. When protected inputs
    # are unchanged, parse the sealed candidate; otherwise fail the protected-state check.
    protected_start = {name: sha for name, sha in before["files"].items()
                       if name != paths.OVERRIDES_REL and not name.startswith(SCRATCH_PREFIXES)}
    protected_end = {name: sha for name, sha in after["files"].items()
                     if name != paths.OVERRIDES_REL and not name.startswith(SCRATCH_PREFIXES)}
    checks = post_checks(out / "files_start", warehouse_digest=digest) if protected_start == protected_end else {
        "dbt_parse_ok": False, "assets_after": None, "warehouse_content_digest": digest,
    }
    (out / "postchecks.json").write_text(
        json.dumps(checks, sort_keys=True) + "\n", encoding="utf-8"
    )

    inputs = {
        "key_sha256": sha256_file(key_path),
        "policy": policy_source(),
        "grader": grader_name(),
        "files": {
            path.relative_to(bundle).as_posix(): sha256_file(path)
            for path in sorted(bundle.rglob("*"))
            if path.is_file()
        },
    }
    (bundle / "inputs.json").write_text(json.dumps(inputs, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return inputs


def trusted_replay(post: Path, start: dict[str, str], end: dict[str, str]) -> dict[str, Any]:
    """Command citations resolve only against the collect hook's replay of pristine probes.

    The record (``probe_replay``) counts only when the warehouse it read is byte-identical to the
    start seal and no history file changed; otherwise every entry is kept as ``untrusted_state``.
    The bundle always carries this file, so the grader never falls back to an agent-side log.
    """

    try:
        record = _json(post / REPLAY_NAME)
    except (UnicodeDecodeError, json.JSONDecodeError):
        record = None
    if not isinstance(record, dict) or record.get("schema") != "command-replay/1" or not isinstance(record.get("commands"), list):
        return {"schema": "command-replay/1", "state_verified": False, "reason": "no replay record", "commands": []}
    sealed = start.get(paths.WAREHOUSE_REL)
    history = {name for name in set(start) | set(end) if name.startswith("history/")}
    problems = []
    if not sealed or not (
        record.get("warehouse_sha256_before") == record.get("warehouse_sha256_after") == end.get(paths.WAREHOUSE_REL) == sealed
    ):
        problems.append("replayed warehouse differs from the start seal")
    if any(start.get(name) != end.get(name) for name in history):
        problems.append("repository history changed during the run")
    commands = []
    for entry in record["commands"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("command"), str):
            continue
        output = entry.get("output") if isinstance(entry.get("output"), str) else ""
        row = {"command": entry["command"], "status": str(entry.get("status")), "exit_code": entry.get("exit_code"),
               "output": output, "reason": entry.get("reason")}
        if problems:
            row.update(status="untrusted_state", exit_code=None, output="", reason="; ".join(problems))
        commands.append(row)
    return {"schema": "command-replay/1", "state_verified": not problems, "reason": "; ".join(problems) or None,
            "commands": commands}


def write_outputs(out: Path, grade: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / paths.GRADE_NAME).write_text(json.dumps(grade, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / paths.REWARD_NAME).write_text(json.dumps({"reward": int(grade["reward"])}) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bundle = out / paths.BUNDLE_NAME
    try:
        inputs = assemble_bundle(
            bundle=bundle,
            key_path=Path(args.key),
            start=Path(args.start),
            post=Path(args.post),
            plan=Path(args.plan),
            trusted=Path(args.trusted),
            warehouse=Path(args.warehouse) if args.warehouse else None,
        )
        key = json.loads(Path(args.key).read_text(encoding="utf-8"))
        grade = grade_bundle(bundle, key)
    except Exception as exc:
        (out / paths.INFRA_ERROR_NAME).write_text(
            json.dumps(
                {"status": "infra_error", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (out / paths.REWARD_NAME).unlink(missing_ok=True)
        print(f"verifier infrastructure error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    write_outputs(out, {**grade, "inputs": inputs})
    print(json.dumps({"reward": grade["reward"], "grader": inputs["grader"]}))
    return 0


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Grade one Harbor trial in the separate verifier")
    parser.add_argument("--key", default=str(paths.KEY))
    parser.add_argument("--start", default=str(paths.START))
    parser.add_argument("--post", default=str(paths.POST))
    parser.add_argument("--plan", default=str(paths.PLAN))
    parser.add_argument("--trusted", default=str(paths.TRUSTED))
    parser.add_argument("--warehouse", default=os.environ.get("CATALOG_STEWARD_PRISTINE_WAREHOUSE"),
                        help="pristine warehouse in the verifier image, for the content digest")
    parser.add_argument("--out", default=str(paths.VERIFIER_LOGS))
    return parser


def main(argv: list[str] | None = None) -> int:
    return run(parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
