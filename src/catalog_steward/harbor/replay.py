"""Offline replay of completed Harbor trials and per-trial run records (INTERFACES.md section 8).

``python -m catalog_steward.harbor.replay <trial_dir> [...]`` regrades the verifier bundle a trial
saved (same function, same bytes, the task's private key) and checks it equals the trial's
``verifier_result.rewards["reward"]``. ``--record`` also writes ``run_record.json`` per trial.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from importlib import metadata
from datetime import datetime
from pathlib import Path
from typing import Any

from catalog_steward.config import REPO_ROOT
from catalog_steward.harbor import paths
from catalog_steward.harbor.grade import grade_bundle

TIMEOUT_EXCEPTIONS = {"AgentTimeoutError"}
CANCEL_EXCEPTIONS = {"CancelledError", "KeyboardInterrupt"}
CONTEXT_EXCEPTIONS = {"ContextWindowExceededError", "ContextLengthExceededError"}
OUTPUT_EXCEPTIONS = {"OutputTokenExceededError", "OutputLengthExceededError"}
PROVIDER_EXCEPTIONS = {
    "ApiError", "ApiRateLimitError", "ApiInternalServerError", "ApiOverloadedError", "ApiConnectionClosedError",
    "ApiResponseStalledError", "UnknownApiError", "ApiConnectionError", "ApiUsageLimitError", "RateLimitError",
    "InternalServerError", "ServiceUnavailableError", "APIConnectionError", "APIError", "APITimeoutError",
    "AuthenticationError", "PermissionDeniedError",
}
HARNESS_STATUSES = {"provider_error", "output_limit", "context_limit", "cancelled", "timeout"}


class ReplayError(RuntimeError):
    pass


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def task_dir_of(trial_dir: Path) -> Path:
    config = _json(trial_dir / "config.json") or {}
    task = config.get("task") or {}
    path = task.get("path")
    if not path:
        raise ReplayError(f"{trial_dir}: config.json names no local task path")
    return Path(path)


def public_task_path(task_dir: Path) -> Path:
    env = task_dir / "environment"
    for path in (env / "public/task.json", env / "workspace/task.json"):
        if path.is_file():
            return path
    raise ReplayError(f"{task_dir}: no public task.json in the environment")


def trial_reward(result: dict[str, Any]) -> int | None:
    verifier = result.get("verifier_result") or {}
    rewards = verifier.get("rewards") or {}
    value = rewards.get("reward")
    return None if value is None else int(value)


def replay_trial(trial_dir: Path, *, key_path: Path | None = None) -> dict[str, Any]:
    """Regrade one trial; ``match`` is True when replay equals Harbor's recorded reward."""

    result = _json(trial_dir / "result.json")
    if result is None:
        raise ReplayError(f"{trial_dir}: no result.json")
    harbor_reward = trial_reward(result)
    bundle = trial_dir / "verifier" / paths.BUNDLE_NAME
    if not bundle.is_dir():
        return {"trial": str(trial_dir), "harbor_reward": harbor_reward, "replay_reward": None,
                "match": harbor_reward is None, "note": "no verifier bundle (trial not graded)"}
    key_path = key_path or task_dir_of(trial_dir) / "tests/key.json"
    inputs = _json(bundle / "inputs.json") or {}
    if _sha256(key_path) != inputs.get("key_sha256"):
        raise ReplayError(f"{trial_dir}: key {key_path} differs from the key the verifier used")
    for relative, digest in (inputs.get("files") or {}).items():
        target = bundle / relative
        if not target.is_file() or _sha256(target) != digest:
            raise ReplayError(f"{trial_dir}: bundle file {relative} changed since grading")
    grade = grade_bundle(bundle, json.loads(key_path.read_text(encoding="utf-8")))
    saved = _json(trial_dir / "verifier" / paths.GRADE_NAME) or {}
    saved_core = {k: v for k, v in saved.items() if k != "inputs"}
    return {
        "trial": str(trial_dir),
        "harbor_reward": harbor_reward,
        "replay_reward": grade["reward"],
        "match": harbor_reward == grade["reward"],
        "grade_identical": saved_core == grade,
        "status": grade["status"],
        "grade": grade,
    }


def classify(result: dict[str, Any], harness: dict[str, Any] | None, grade: dict[str, Any] | None) -> tuple[str, str | None]:
    exception = result.get("exception_info") or {}
    name = exception.get("exception_type")
    message = exception.get("exception_message")
    if name in TIMEOUT_EXCEPTIONS:
        return "timeout", message
    if name in CANCEL_EXCEPTIONS:
        return "cancelled", message
    if name in CONTEXT_EXCEPTIONS:
        return "context_limit", message
    if name in OUTPUT_EXCEPTIONS:
        return "output_limit", message
    if name in PROVIDER_EXCEPTIONS:
        return "provider_error", message
    if harness and harness.get("status") in HARNESS_STATUSES:
        return harness["status"], harness.get("error")
    if name is not None or grade is None:
        return "infra_error", message or "trial produced no verifier grade"
    if harness and harness.get("status") == "invalid_final":
        return "invalid_final", harness.get("error") or grade.get("plan_error")
    return grade["status"], grade.get("plan_error")


def _git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def build_run_record(
    trial_dir: Path,
    *,
    condition: str,
    replicate: int = 1,
    attempt: int = 1,
    accepted: bool | None = None,
    retry_of: str | None = None,
    extra_versions: dict[str, str | None] | None = None,
    regrade: dict[str, Any] | None = None,
    task_dir: Path | None = None,
) -> dict[str, Any]:
    """Run record for one trial from Harbor's result plus the trusted harness and verifier outputs."""

    from catalog_steward import records

    result = _json(trial_dir / "result.json") or {}
    harness = _json(trial_dir / paths.TRUSTED_DIRNAME / paths.HARNESS_NAME)
    if harness is None:
        harness = _json(trial_dir / "agent" / paths.TRUSTED_DIRNAME / paths.HARNESS_NAME)
    grade = regrade if regrade is not None else _json(trial_dir / "verifier" / paths.GRADE_NAME)
    status, error = classify(result, harness, grade)
    reward: int | None
    if status == "infra_error":
        reward = None
    elif status == "completed":
        reward = grade["reward"] if regrade is not None else trial_reward(result)
    else:
        reward = 0
    task_dir = task_dir or task_dir_of(trial_dir)
    key = _json(task_dir / "tests/key.json") or {}
    public = _json(public_task_path(task_dir))
    run_key = {
        "study": records.STUDY,
        "project": public.get("project") or key.get("project"),
        "task_id": public.get("task_id") or key.get("task_id"),
        "task_revision": str(key.get("task_revision", "1")),
        "input_hash": records.input_hash(task_dir / "environment"),
        "condition": condition,
        "replicate": replicate,
        "attempt": attempt,
    }
    artifacts = {
        path.relative_to(trial_dir).as_posix(): _sha256(path)
        for sub in ("agent", "verifier", "artifacts", paths.TRUSTED_DIRNAME)
        for path in sorted((trial_dir / sub).rglob("*"))
        if path.is_file()
    }
    versions = {
        "git_sha": (harness or {}).get("versions", {}).get("git_sha") or _git_sha(),
        "harbor": _version("harbor"),
        "dbt-core": _version("dbt-core"),
        **(extra_versions or {}),
    }
    agent_info = result.get("agent_info") or {}
    timing = result.get("agent_execution") or {}
    elapsed = None
    if timing.get("started_at") and timing.get("finished_at"):
        elapsed = (datetime.fromisoformat(timing["finished_at"]) - datetime.fromisoformat(timing["started_at"])).total_seconds()
    record = {
        "schema": "run-record/1",
        "run_key": run_key,
        "run_id": records.sha256_of(run_key)[:16],
        "accepted": (status != "infra_error") if accepted is None else accepted,
        "status": status,
        "error": error,
        "model": (harness or {}).get("model"),
        "effort": (harness or {}).get("effort"),
        "limits": {"agent_timeout_sec": records.AGENT_TIMEOUT_SEC, "max_turns": None,
                   "setup_timeout_sec": records.SETUP_TIMEOUT_SEC, "verifier_timeout_sec": records.VERIFIER_TIMEOUT_SEC},
        "versions": versions,
        "artifacts": artifacts,
        "reward": reward,
        "scores": {**(grade or {}).get("scores", {}),
                   "harbor-reward": {"reward": reward, "grader": (grade or {}).get("grader"),
                                     "components": (grade or {}).get("components")}},
        "started_at": timing.get("started_at"),
        "ended_at": timing.get("finished_at"),
        "agent_seconds": elapsed,
        "usage": (harness or {}).get("usage"),
        "diagnostics": {"agent": agent_info.get("name"), "harness_status": (harness or {}).get("status"),
                        "harness_limits": (harness or {}).get("limits"),
                        "exception": (result.get("exception_info") or {}).get("exception_type"),
                        "trial_dir": str(trial_dir)},
    }
    if retry_of is not None:
        record["retry_of"] = retry_of
    errors = records.validation_errors("run_record", record)
    if errors:
        record["diagnostics"]["schema_errors"] = errors[:10]
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Regrade completed Harbor trials offline and compare with Harbor's reward")
    parser.add_argument("trial_dirs", nargs="+", type=Path)
    parser.add_argument("--key", type=Path, help="private key (default: <task>/tests/key.json from the trial config)")
    parser.add_argument("--record", metavar="CONDITION", help="also write run_record.json for this condition")
    parser.add_argument("--replicate", type=int, default=1)
    args = parser.parse_args(argv)
    mismatches = 0
    for trial_dir in args.trial_dirs:
        outcome = replay_trial(trial_dir, key_path=args.key)
        outcome.pop("grade", None)
        if args.record:
            try:
                record = build_run_record(trial_dir, condition=args.record, replicate=args.replicate)
                (trial_dir / "run_record.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
                outcome["run_record"] = {"run_id": record["run_id"], "status": record["status"], "reward": record["reward"]}
            except Exception as exc:
                outcome["run_record_error"] = f"{type(exc).__name__}: {exc}"
        mismatches += not outcome["match"]
        print(json.dumps(outcome, sort_keys=True))
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
