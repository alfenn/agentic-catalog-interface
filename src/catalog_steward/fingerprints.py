"""Content fingerprints that decide whether a stored run result may be reused.

Every run record carries four fingerprints under ``versions`` (the schema already allows extra string
fields there, so the attested ``run_record.schema.json`` is unchanged and old records still read; a
record without them is simply "unfingerprinted"):

``task_fp``     the task's agent-facing inputs: ``environment/``, ``instruction.md`` and the agent, metadata and
                environment tables of ``task.toml`` (the verifier tables belong to ``grade_fp``).
``grade_fp``    the verifier image digest named by ``tests/Dockerfile``, the ``tests/`` tree (key, Dockerfile,
                test.sh, ...) and the grader source files.
``agent_fp``    condition, model, reasoning effort, the arm's code/prompt/config files, pinned Codex CLI
                (Codex arms) and the harness limits.
``harness_fp``  launcher, replay, relay and egress sources. Recorded for audit; never part of validity.

Reuse rule (``decide``): a stored (task, arm) result is reused only if ``task_fp`` and ``agent_fp`` match the
current tree; if only ``grade_fp`` differs the result must be regraded offline from its artifacts with the
current verifier; any other mismatch, or a record without fingerprints, means a rerun.

    python -m catalog_steward.fingerprints check --results <dir...> --dataset <harbor root...>
    python -m catalog_steward.fingerprints regrade --results <dir...> --dataset <root...> --out <dir>
    python -m catalog_steward.fingerprints stamp --results <dir...> --dataset <root...> --out <dir>
    python -m catalog_steward.fingerprints show --task-dir <task> --condition <arm>
"""

from __future__ import annotations

import argparse
import dataclasses
import difflib
import functools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

import yaml

from catalog_steward import records
from catalog_steward.config import REPO_ROOT

FIELDS = ("task_fp", "grade_fp", "agent_fp", "harness_fp")
VALIDITY_FIELDS = ("task_fp", "grade_fp", "agent_fp")
AGENT_FACING_TOML = ("agent", "metadata", "environment")
CONFIG = "experiments/configs/final_steward.yaml"
CODEX_BASE_CONFIG = "experiments/configs/codex_baseline_v1.yaml"

GRADER_FILES = (
    "src/catalog_steward/grading.py", "src/catalog_steward/authorization.py", "src/catalog_steward/contract.py",
    "src/catalog_steward/records.py", "src/catalog_steward/harbor/grade.py", "src/catalog_steward/harbor/plans.py",
    "src/catalog_steward/harbor/policy.py", "src/catalog_steward/harbor/paths.py", "src/catalog_steward/harbor/verify.py",
    "design/hygiene_contract.yaml", "design/final/final_plan.schema.json", "design/final/final_plan.codex.schema.json",
    "design/final/task_key.schema.json", "design/final/run_record.schema.json", "design/final/write_audit.schema.json",
)
STEWARD_FILES = (
    "src/catalog_steward/agent.py", "src/catalog_steward/steward.py", "src/catalog_steward/final_steward.py",
    "src/catalog_steward/tools.py", "src/catalog_steward/retrieval.py", "src/catalog_steward/evidence.py",
    "src/catalog_steward/llm.py", "src/catalog_steward/episodes.py", "src/catalog_steward/contract.py",
    "src/catalog_steward/authorization.py", "src/catalog_steward/harbor/agents.py",
    "src/catalog_steward/harbor/steward_bridge.py", "src/catalog_steward/harbor/plans.py", CONFIG,
    "design/hygiene_contract.yaml", "design/final/final_plan.schema.json",
)
CODEX_FILES = (
    "src/catalog_steward/harbor/codex.py", "src/catalog_steward/harbor/codex_openrouter.py",
    "src/catalog_steward/harbor/agents.py", "src/catalog_steward/harbor/plans.py",
    "src/catalog_steward/authorization.py", "design/final/final_plan.codex.schema.json", CODEX_BASE_CONFIG, CONFIG,
)
COMPARATOR_FILES = (
    "src/catalog_steward/comparators.py", "src/catalog_steward/harbor/agents.py", "src/catalog_steward/harbor/plans.py",
    "design/final/ci_rules.yaml", "design/final/gx_expectations/mapping.yaml", "design/hygiene_contract.yaml",
)
ACCEPTANCE_FILES = ("src/catalog_steward/harbor/agents.py", "src/catalog_steward/harbor/plans.py")
HARNESS_FILES = (
    "src/catalog_steward/harbor/launch.py", "src/catalog_steward/harbor/replay.py",
    "src/catalog_steward/harbor/egress_proxy.py", "src/catalog_steward/harbor/codex_openrouter.py",
    "src/catalog_steward/matrix_budget.py", "src/catalog_steward/harbor/taskfiles.py",
)
_ALIAS_DIGEST = re.compile(r"sha256[:-]([0-9a-f]{64})")
_HEX64 = re.compile(r"[0-9a-f]{64}")


class FingerprintError(ValueError):
    pass


class StaleResultError(RuntimeError):
    """A stored result cannot be reused as is."""


def _tree(root: Path, names: Iterable[str]) -> dict[str, str]:
    result = {}
    for name in sorted(set(names)):
        path = Path(root) / name
        if not path.is_file():
            raise FingerprintError(f"fingerprinted file is missing: {name}")
        result[name] = records.file_sha256(path)
    return result


def task_fp(task_dir: Path) -> str:
    task_dir = Path(task_dir)
    toml = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    return records.sha256_of({
        "schema": "task-fp/1",
        "environment": records.artifact_hashes(task_dir / "environment"),
        "instruction": records.file_sha256(task_dir / "instruction.md"),
        "task_toml": {name: toml.get(name) for name in AGENT_FACING_TOML},
    })


def verifier_digest(task_dir: Path) -> str:
    """The verifier image identity: the digest its pinned alias encodes, else the alias itself."""
    lines = (Path(task_dir) / "tests/Dockerfile").read_text(encoding="utf-8").splitlines()
    base = next((line.split(None, 1)[1].strip() for line in lines if line.upper().startswith("FROM ")), None)
    if not base:
        raise FingerprintError(f"{task_dir}: tests/Dockerfile has no FROM line")
    found = _ALIAS_DIGEST.search(base)
    return found.group(1) if found else base


def grade_fp(task_dir: Path, root: Path = REPO_ROOT) -> str:
    task_dir = Path(task_dir)
    toml = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    return records.sha256_of({
        "schema": "grade-fp/1",
        "verifier_image": verifier_digest(task_dir),
        "tests": records.artifact_hashes(task_dir / "tests"),
        "verifier_toml": toml.get("verifier"),
        "grader": _tree(root, GRADER_FILES),
    })


def agent_spec(condition: str, root: Path = REPO_ROOT) -> dict[str, Any]:
    """What an arm is: identity, model, effort and the exact files that define its behaviour."""
    root = Path(root)
    if condition not in records.CONDITIONS:
        raise FingerprintError(f"unknown condition {condition!r}")
    config = yaml.safe_load((root / CONFIG).read_text(encoding="utf-8"))
    model = effort = None
    extra: dict[str, Any] = {}
    if condition in config["arms"]:
        arm = config["arms"][condition]
        model, effort, files = arm["model"], arm["reasoning_effort"], STEWARD_FILES
        extra = {"policy": arm.get("policy")}
    elif condition in config["codex"]["arms"]:
        from catalog_steward.harbor import codex

        arm = config["codex"]["arms"][condition]
        model, effort, files = arm["model"], arm["reasoning_effort"], CODEX_FILES
        extra = {"codex_cli_version": codex.CODEX_VERSION, "codex_cli_sha256": codex.CODEX_SHA256,
                 "bwrap_sha256": codex.BWRAP_SHA256}
    elif condition in records.DETERMINISTIC_CONDITIONS:
        files = COMPARATOR_FILES
    else:
        files = ACCEPTANCE_FILES
    return {
        "schema": "agent-fp/1", "condition": condition, "model": model, "effort": effort, **extra,
        "limits": {"agent_timeout_sec": records.AGENT_TIMEOUT_SEC, "setup_timeout_sec": records.SETUP_TIMEOUT_SEC,
                   "verifier_timeout_sec": records.VERIFIER_TIMEOUT_SEC, "max_retries": records.MAX_RETRIES,
                   "max_turns": config.get("max_turns"), "response_cache": config.get("response_cache")},
        "files": _tree(root, files),
    }


def agent_fp(condition: str, root: Path = REPO_ROOT) -> str:
    return records.sha256_of(agent_spec(condition, root))


def harness_fp(root: Path = REPO_ROOT) -> str:
    return records.sha256_of({"schema": "harness-fp/1", "files": _tree(root, HARNESS_FILES)})


def compute(task_dir: Path, condition: str, root: Path = REPO_ROOT) -> dict[str, str]:
    return {
        "task_fp": task_fp(task_dir), "grade_fp": grade_fp(task_dir, root),
        "agent_fp": agent_fp(condition, root), "harness_fp": harness_fp(root),
    }


def of_record(record: Mapping[str, Any]) -> dict[str, str] | None:
    """The fingerprints a run record carries, or None for a record written before they existed."""
    versions = record.get("versions") or {}
    found = {name: versions.get(name) for name in FIELDS}
    if any(not isinstance(found[name], str) or not _HEX64.fullmatch(found[name]) for name in VALIDITY_FIELDS):
        return None
    return {name: value for name, value in found.items() if isinstance(value, str)}


def decide(recorded: Mapping[str, str] | None, current: Mapping[str, str]) -> tuple[str, list[str]]:
    """``reuse`` | ``regrade`` | ``rerun`` for a stored result against the current fingerprints."""
    if recorded is None:
        return "rerun", ["no fingerprints recorded"]
    stale = [name for name in ("task_fp", "agent_fp") if recorded[name] != current[name]]
    if stale:
        return "rerun", [f"{name} differs" for name in stale]
    if recorded["grade_fp"] != current["grade_fp"]:
        return "regrade", ["grade_fp differs: regrade offline from the stored artifacts with the current verifier"]
    return "reuse", []


def task_index(roots: Iterable[Path]) -> dict[tuple[str, str], Path]:
    from catalog_steward.harbor.launch import discover_tasks
    from catalog_steward.harbor.replay import public_task_path

    index: dict[tuple[str, str], Path] = {}
    for root in roots:
        for task_dir in discover_tasks(Path(root)):
            public = json.loads(public_task_path(task_dir).read_text(encoding="utf-8"))
            key = public["project"], public["task_id"]
            if key in index:
                raise FingerprintError(f"duplicate task {key[0]}/{key[1]} across dataset roots")
            index[key] = task_dir
    return index


def load_accepted(results: Iterable[Path]) -> list[tuple[Path, dict[str, Any]]]:
    """Accepted run records from launcher output directories (any ``records/*.json`` underneath)."""
    found = []
    for directory in results:
        directory = Path(directory)
        paths = sorted(directory.rglob("records/*.json")) if directory.is_dir() else [directory]
        for path in paths:
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("schema") == "run-record/1" and record.get("accepted"):
                found.append((path, record))
    return found


def slot_of(record: Mapping[str, Any]) -> tuple[str, int, str, str]:
    key = record["run_key"]
    return key["condition"], key["replicate"], key["project"], key["task_id"]


class ReuseIndex:
    """Earlier accepted results by slot, for a launcher that may skip a slot only on matching fingerprints."""

    def __init__(self, results: Iterable[Path]):
        self.by_slot: dict[tuple[str, int, str, str], list[dict[str, Any]]] = defaultdict(list)
        for _, record in load_accepted(results):
            self.by_slot[slot_of(record)].append(record)

    def lookup(self, slot: Any, current: Mapping[str, str]) -> tuple[str, list[str], dict[str, Any] | None]:
        entries = self.by_slot.get((slot.condition, slot.replicate, slot.project, slot.task_id))
        if not entries:
            return "none", [], None
        if len(entries) > 1:
            return "rerun", ["several accepted earlier results for this slot"], None
        action, reasons = decide(of_record(entries[0]), current)
        return action, reasons, entries[0] if action == "reuse" else None


def check(results: Iterable[Path], datasets: Iterable[Path], root: Path = REPO_ROOT) -> dict[str, Any]:
    """Per-slot reuse/regrade/rerun for stored results, plus the mixing a combined analysis would hide."""
    results = list(results)
    index = task_index(datasets)
    accepted = load_accepted(results)
    by_slot: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for _, record in accepted:
        by_slot[slot_of(record)].append(record)
    slots: list[dict[str, Any]] = []
    problems: list[str] = []
    agent_cache: dict[str, str] = {}
    for slot in sorted(by_slot, key=lambda s: (s[0], s[2], s[3], s[1])):
        condition, replicate, project, task_id = slot
        entries = by_slot[slot]
        label = f"{condition}/{project}/{task_id}/r{replicate}"
        if len(entries) > 1:
            same = len({json.dumps(of_record(record), sort_keys=True) for record in entries}) == 1
            problems.append(f"{label}: {len(entries)} accepted results" + ("" if same else " with differing fingerprints"))
        task_dir = index.get((project, task_id))
        if task_dir is None:
            action, reasons = "rerun", ["task is not in the current dataset"]
        else:
            current = {"task_fp": task_fp(task_dir), "grade_fp": grade_fp(task_dir, root),
                       "agent_fp": agent_cache.setdefault(condition, agent_fp(condition, root))}
            action, reasons = decide(of_record(entries[0]), current)
        slots.append({"condition": condition, "replicate": replicate, "project": project, "task_id": task_id,
                      "run_ids": [record["run_id"] for record in entries], "action": action, "reasons": reasons})
    by_arm: dict[str, set[str]] = defaultdict(set)
    by_task: dict[tuple[str, str], set[str]] = defaultdict(set)
    for _, record in accepted:
        fingerprints = of_record(record)
        if fingerprints:
            condition, _, project, task_id = slot_of(record)
            by_arm[condition].add(fingerprints["agent_fp"])
            by_task[project, task_id].add(fingerprints["grade_fp"])
    for condition, values in sorted(by_arm.items()):
        if len(values) > 1:
            problems.append(f"{condition}: results from {len(values)} different agent fingerprints are mixed")
    for (project, task_id), values in sorted(by_task.items()):
        if len(values) > 1:
            problems.append(f"{project}/{task_id}: arms were graded under {len(values)} different verifier fingerprints")
    counts = {action: sum(1 for slot in slots if slot["action"] == action) for action in ("reuse", "regrade", "rerun")}
    return {"slots": slots, "problems": problems, "counts": counts}


@functools.lru_cache(maxsize=None)
def _trial_index(root: Path) -> dict[str, tuple[Path, ...]]:
    found: dict[str, list[Path]] = defaultdict(list)
    for trial in Path(root).glob("**/jobs/*/*"):
        if trial.is_dir():
            found[trial.relative_to(trial.parents[2]).as_posix()].append(trial.resolve())
    return {suffix: tuple(sorted(set(paths))) for suffix, paths in found.items()}


class AmbiguousTrialError(FingerprintError):
    pass


def resolve_trial(record: Mapping[str, Any], roots: Iterable[Path] = (), *, prefer_roots: bool = False) -> Path:
    """The local trial directory of a record, remapping CI paths by their ``jobs/<slot>/<trial>`` suffix.

    Without ``roots`` (or when the recorded path exists and ``prefer_roots`` is off) the recorded path is used.
    A suffix that matches several directories under the roots is an error, never a guess.
    """
    recorded = Path((record.get("diagnostics") or {}).get("trial_dir") or "")
    roots = [Path(root) for root in roots]
    if recorded.is_dir() and not (prefer_roots and roots):
        return recorded
    parts = recorded.parts
    if "jobs" not in parts:
        raise FingerprintError(f"{record['run_id']}: trial path {recorded} has no jobs/<slot>/<trial> suffix to remap")
    suffix = Path(*parts[len(parts) - 1 - parts[::-1].index("jobs"):])
    found = {match for root in roots for match in _trial_index(root).get(suffix.as_posix(), ())}
    if len(found) > 1:
        raise AmbiguousTrialError(f"{record['run_id']}: {suffix} matches {len(found)} directories: "
                                  + ", ".join(sorted(map(str, found))))
    if not found:
        if recorded.is_dir():
            return recorded
        raise FingerprintError(f"{record['run_id']}: no trial matching {suffix} under {[str(r) for r in roots]}")
    return found.pop()


def regrade_record(record: Mapping[str, Any], task_dir: Path, current: Mapping[str, str],
                   trial: Path | None = None) -> dict[str, Any]:
    """Grade a stored trial again with the current verifier, entirely offline, and return the new run record.

    The bundle's own file hashes must still hold, but the key is the task's current one (its change is
    usually why we regrade). The agent-side fingerprints carry over; only ``grade_fp`` is renewed.
    """
    from catalog_steward.harbor import paths
    from catalog_steward.harbor.grade import grade_bundle
    from catalog_steward.harbor.replay import ReplayError, build_run_record

    trial = trial or Path((record.get("diagnostics") or {}).get("trial_dir") or "")
    bundle = trial / "verifier" / paths.BUNDLE_NAME
    if not bundle.is_dir():
        raise ReplayError(f"{record['run_id']}: stored trial {trial} has no verifier bundle to regrade")
    inputs = json.loads((bundle / "inputs.json").read_text(encoding="utf-8")) if (bundle / "inputs.json").is_file() else {}
    for relative, digest in (inputs.get("files") or {}).items():
        target = bundle / relative
        if not target.is_file() or records.file_sha256(target) != digest:
            raise ReplayError(f"{record['run_id']}: bundle file {relative} changed since grading")
    key = json.loads((task_dir / "tests/key.json").read_text(encoding="utf-8"))
    grade = grade_bundle(bundle, key)
    old = of_record(record) or {}
    new = build_run_record(trial, condition=record["run_key"]["condition"], replicate=record["run_key"]["replicate"],
                           attempt=1, accepted=True, retry_of=record.get("retry_of"), regrade=grade, task_dir=task_dir,
                           extra_versions={**old, "grade_fp": current["grade_fp"]})
    new["versions"]["git_sha"] = record["versions"]["git_sha"]
    new["run_id"] = records.sha256_of({"run_key": new["run_key"], "regraded_from": record["run_id"],
                                       "grade_fp": current["grade_fp"]})[:16]
    for field in ("model", "effort", "limits", "usage", "started_at", "ended_at", "agent_seconds"):
        if record.get(field) is not None:
            new[field] = record[field]
    new["diagnostics"]["regraded_from"] = record["run_id"]
    new["diagnostics"]["regrade"] = {"from_grade_fp": old.get("grade_fp"), "to_grade_fp": current["grade_fp"],
                                     "from_status": record["status"], "from_reward": record["reward"]}
    return new


def regrade(results: Iterable[Path], datasets: Iterable[Path], out: Path, root: Path = REPO_ROOT,
            trial_roots: Iterable[Path] = ()) -> dict[str, Any]:
    """Regrade every slot whose only staleness is the verifier; write new records and a diff report."""
    index = task_index(datasets)
    results, trial_roots = list(results), list(trial_roots)
    report = check(results, datasets, root)
    out = Path(out)
    (out / "records").mkdir(parents=True, exist_ok=True)
    by_run = {record["run_id"]: record for _, record in load_accepted(results)}
    changes: list[dict[str, Any]] = []
    for slot in report["slots"]:
        if slot["action"] != "regrade":
            continue
        record = by_run[slot["run_ids"][0]]
        task_dir = index[slot["project"], slot["task_id"]]
        label = {k: slot[k] for k in ("condition", "replicate", "project", "task_id")}
        try:
            current = {"grade_fp": grade_fp(task_dir, root)}
            new = regrade_record(record, task_dir, current, resolve_trial(record, trial_roots or results, prefer_roots=bool(trial_roots)))
        except Exception as exc:
            changes.append({**label, "run_id": record["run_id"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        (out / "records" / f"{new['run_id']}.json").write_text(json.dumps(new, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        changes.append({**label, "run_id": record["run_id"], "new_run_id": new["run_id"],
                        "status": [record["status"], new["status"]], "reward": [record["reward"], new["reward"]],
                        "changed": (record["status"], record["reward"]) != (new["status"], new["reward"])})
    summary = {"regraded": sum("new_run_id" in c for c in changes), "changed": sum(bool(c.get("changed")) for c in changes),
               "failed": sum("error" in c for c in changes), "skipped": {k: v for k, v in report["counts"].items() if k != "regrade"},
               "problems": report["problems"], "changes": changes}
    (out / "regrade_report.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def materialize(commit: str, names: Iterable[str], dest: Path, repo: Path = REPO_ROOT) -> None:
    """Write the named files as they were at ``commit`` (those absent then are simply not written)."""
    for name in sorted(set(names)):
        shown = subprocess.run(["git", "show", f"{commit}:{name}"], cwd=repo, capture_output=True)
        if shown.returncode == 0:
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (dest / name).write_bytes(shown.stdout)


ALL_FILES = tuple(sorted(set(GRADER_FILES + STEWARD_FILES + CODEX_FILES + COMPARATOR_FILES + ACCEPTANCE_FILES + HARNESS_FILES)))


def _codex_transport_guard(record: Mapping[str, Any], trial: Path) -> str | None:
    """Refuse a record whose own Codex events trigger the post-run transport classification.

    Non-Codex arms never run that code path, so the guard has nothing to check for them.
    """
    from catalog_steward.harbor import codex

    if not record["run_key"]["condition"].startswith("codex-"):
        return None

    path = trial / "trusted" / "codex_events.jsonl"
    if not path.is_file():
        return "no trusted/codex_events.jsonl to check for transport failures"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    failures = codex.transport_failures(events)
    return f"codex events contain {len(failures)} transport failure(s)" if failures else None


GUARDS = {"codex-transport": _codex_transport_guard}


@dataclasses.dataclass(frozen=True)
class AgentDiffOverride:
    """An explicit, audited acceptance that agent files changed since ``sha`` without changing the agent's behaviour."""

    sha: str
    reason: str
    guards: tuple[str, ...] = ()

    def covers(self, commit: str) -> bool:
        return commit.startswith(self.sha) or self.sha.startswith(commit)


def agent_diff(condition: str, old_root: Path, current_root: Path) -> dict[str, Any]:
    old, new = agent_spec(condition, old_root), agent_spec(condition, current_root)
    other = sorted(key for key in set(old) | set(new) if key != "files" and old.get(key) != new.get(key))
    names = sorted(name for name in set(old["files"]) | set(new["files"]) if old["files"].get(name) != new["files"].get(name))
    text = ""
    for name in names:
        before = (Path(old_root) / name).read_text(encoding="utf-8").splitlines(keepends=True) if (Path(old_root) / name).is_file() else []
        after = (Path(current_root) / name).read_text(encoding="utf-8").splitlines(keepends=True) if (Path(current_root) / name).is_file() else []
        text += "".join(difflib.unified_diff(before, after, f"a/{name}", f"b/{name}"))
    return {"non_file_fields": other, "changed_files": names, "diff_sha256": records.sha256_of(text),
            "old_agent_fp": records.sha256_of(old), "current_agent_fp": records.sha256_of(new)}


def _stamp_one(record: Mapping[str, Any], task_dir: Path | None, trial: Path | None, current_root: Path,
               repo: Path, old_roots: dict[str, Path | None], override: AgentDiffOverride | None = None) -> tuple[dict[str, Any] | None, list[str]]:
    condition = record["run_key"]["condition"]
    sha = record["versions"]["git_sha"]
    if task_dir is None:
        return None, ["task is not in the current dataset"]
    if trial is None:
        return None, ["stored trial is not available to attest the task and verifier inputs"]
    reasons: list[str] = []
    key = (task_dir / "tests/key.json")
    inputs_path = trial / "verifier" / "bundle" / "inputs.json"
    inputs = json.loads(inputs_path.read_text(encoding="utf-8")) if inputs_path.is_file() else {}
    key_matches = bool(inputs.get("key_sha256")) and records.file_sha256(key) == inputs["key_sha256"]
    if records.input_hash(task_dir / "environment") != record["run_key"].get("input_hash"):
        reasons.append("task environment differs from the one the run saw (run_key.input_hash): rerun")
    if sha not in old_roots:
        known = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=repo, capture_output=True).returncode == 0
        old_roots[sha] = None
        if known:
            old_roots[sha] = Path(tempfile.mkdtemp(prefix="stamp-"))
            materialize(sha, ALL_FILES, old_roots[sha], repo)
    old_root = old_roots[sha]
    if old_root is None:
        return None, [f"commit {sha} is not in this repository"]
    if True:
        try:
            old_agent = agent_fp(condition, old_root)
        except (FingerprintError, OSError, KeyError) as exc:
            return None, [f"agent files at {sha[:10]} cannot be fingerprinted: {exc}"]
        accepted_diff = None
        if old_agent != agent_fp(condition, current_root):
            if override is None or not override.covers(sha):
                reasons.append(f"agent_fp at {sha[:10]} differs from the current one: rerun")
            else:
                diff = agent_diff(condition, old_root, current_root)
                if diff["non_file_fields"]:
                    reasons.append(f"agent spec fields changed since {sha[:10]} ({', '.join(diff['non_file_fields'])}): rerun")
                for name in override.guards:
                    refusal = GUARDS[name](record, trial)
                    if refusal:
                        reasons.append(f"agent-diff override refused by guard {name}: {refusal}")
                accepted_diff = {**diff, "reason": override.reason, "guards": list(override.guards),
                                 "accepted_for_commit": override.sha}
                old_agent = diff["current_agent_fp"]
        if reasons:
            return None, reasons
        try:
            old_harness = harness_fp(old_root)
        except FingerprintError:
            old_harness = None
        same_grader = _tree(old_root, GRADER_FILES) == _tree(current_root, GRADER_FILES) if all(
            (old_root / name).is_file() for name in GRADER_FILES) else False
        current_grade = grade_fp(task_dir, current_root)
        if key_matches and same_grader:
            grade, evidence = current_grade, "key and grader sources identical to the run's commit"
        else:
            grade = records.sha256_of({"schema": "grade-fp/legacy/1", "git_sha": sha, "key_sha256": inputs.get("key_sha256"),
                                       "grader": inputs.get("grader"), "policy": inputs.get("policy")})
            evidence = "verifier differs from (or cannot be tied to) the current one: legacy grade fingerprint, regrade required"
    stamped = {**record, "versions": {**record["versions"], "task_fp": task_fp(task_dir), "grade_fp": grade,
                                      "agent_fp": old_agent, **({"harness_fp": old_harness} if old_harness else {})}}
    stamped["diagnostics"] = {**(record.get("diagnostics") or {}), "stamped_from_commit": sha,
                              "stamp_evidence": {"task_fp": "environment input_hash equals the run's; instruction.md and "
                                                            "task.toml cannot be attested from the record",
                                                 "agent_fp": accepted_diff or f"agent files at {sha} equal the current ones",
                                                 "grade_fp": evidence}}
    return stamped, []


def stamp(results: Iterable[Path], datasets: Iterable[Path], out: Path, root: Path = REPO_ROOT,
          trial_roots: Iterable[Path] = (), override: AgentDiffOverride | None = None) -> dict[str, Any]:
    """Attest fingerprints of pre-fingerprint records; refuse (leave for rerun) when the evidence does not hold."""
    results, trial_roots = list(results), list(trial_roots)
    index = task_index(datasets)
    out = Path(out)
    (out / "records").mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    already = 0
    old_roots: dict[str, Path | None] = {}
    for _, record in load_accepted(results):
        if of_record(record) is not None:
            already += 1
            continue
        condition, replicate, project, task_id = slot_of(record)
        try:
            trial = resolve_trial(record, trial_roots or results, prefer_roots=bool(trial_roots))
        except AmbiguousTrialError:
            raise
        except FingerprintError:
            trial = None
        stamped, reasons = _stamp_one(record, index.get((project, task_id)), trial, Path(root), REPO_ROOT, old_roots, override)
        if stamped is not None:
            (out / "records" / f"{record['run_id']}.json").write_text(json.dumps(stamped, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        rows.append({"condition": condition, "replicate": replicate, "project": project, "task_id": task_id,
                     "run_id": record["run_id"], "stamped": stamped is not None, "reasons": reasons})
    for old in old_roots.values():
        if old is not None:
            shutil.rmtree(old, ignore_errors=True)
    summary = {"stamped": sum(r["stamped"] for r in rows), "refused": sum(not r["stamped"] for r in rows),
               "already_fingerprinted": already, "records": rows}
    (out / "stamp_report.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    checking = sub.add_parser("check", help="classify stored results as reuse, regrade or rerun")
    checking.add_argument("--results", type=Path, nargs="+", required=True, help="launcher output directories")
    checking.add_argument("--dataset", type=Path, nargs="+", required=True, help="current Harbor dataset roots")
    checking.add_argument("--json", action="store_true")
    regrading = sub.add_parser("regrade", help="regrade stale-verifier results offline into --out")
    regrading.add_argument("--results", type=Path, nargs="+", required=True)
    regrading.add_argument("--dataset", type=Path, nargs="+", required=True)
    regrading.add_argument("--out", type=Path, required=True)
    regrading.add_argument("--trial-root", type=Path, nargs="+", default=[],
                           help="where downloaded trials live; CI trial paths are remapped by their jobs/<slot>/<trial> suffix")
    stamping = sub.add_parser("stamp", help="attest fingerprints for records written before they existed")
    stamping.add_argument("--results", type=Path, nargs="+", required=True)
    stamping.add_argument("--dataset", type=Path, nargs="+", required=True)
    stamping.add_argument("--out", type=Path, required=True)
    stamping.add_argument("--trial-root", type=Path, nargs="+", default=[])
    stamping.add_argument("--accept-agent-diff", metavar="OLD_SHA",
                          help="accept agent-file changes since this commit as behaviour-neutral (needs --reason)")
    stamping.add_argument("--reason", help="why the accepted agent diff does not change behaviour; recorded in the stamp")
    stamping.add_argument("--guard", action="append", choices=sorted(GUARDS), default=[],
                          help="per-record check that the record's own events do not hit the changed code path")
    showing = sub.add_parser("show", help="print the current fingerprints for one task and arm")
    showing.add_argument("--task-dir", type=Path, required=True)
    showing.add_argument("--condition", required=True)
    args = parser.parse_args(argv)
    if args.command == "show":
        print(json.dumps(compute(args.task_dir, args.condition), indent=2, sort_keys=True))
        return 0
    if args.command == "stamp":
        override = None
        if args.accept_agent_diff:
            if not args.reason:
                parser.error("--accept-agent-diff needs --reason")
            override = AgentDiffOverride(args.accept_agent_diff, args.reason, tuple(args.guard))
        summary = stamp(args.results, args.dataset, args.out, trial_roots=args.trial_root, override=override)
        for row in summary["records"]:
            where = f"{row['condition']} r{row['replicate']} {row['project']}/{row['task_id']}"
            print(f"{'STAMPED ' if row['stamped'] else 'REFUSED '} {where}" + (f": {'; '.join(row['reasons'])}" if row["reasons"] else ""))
        print(f"stamped={summary['stamped']} refused={summary['refused']} already={summary['already_fingerprinted']}")
        return 1 if summary["refused"] else 0
    if args.command == "regrade":
        summary = regrade(args.results, args.dataset, args.out, trial_roots=args.trial_root)
        for change in summary["changes"]:
            where = f"{change['condition']} r{change['replicate']} {change['project']}/{change['task_id']}"
            if "error" in change:
                print(f"FAILED   {where}: {change['error']}")
            else:
                (a, b), (x, y) = change["status"], change["reward"]
                print(f"{'CHANGED ' if change['changed'] else 'same    '} {where}: {a}/{x} -> {b}/{y}")
        print(f"regraded={summary['regraded']} changed={summary['changed']} failed={summary['failed']}")
        for problem in summary["problems"]:
            print(f"MIXED: {problem}", file=sys.stderr)
        return 1 if summary["failed"] else 0
    report = check(args.results, args.dataset)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for slot in report["slots"]:
            why = f"  ({'; '.join(slot['reasons'])})" if slot["reasons"] else ""
            print(f"{slot['action']:<8} {slot['condition']} r{slot['replicate']} {slot['project']}/{slot['task_id']}{why}")
        counts = report["counts"]
        print(f"reuse={counts['reuse']} regrade={counts['regrade']} rerun={counts['rerun']}")
        for problem in report["problems"]:
            print(f"MIXED: {problem}", file=sys.stderr)
    if report["problems"]:
        return 2
    return 0 if counts_clean(report) else 1


def counts_clean(report: Mapping[str, Any]) -> bool:
    return report["counts"]["regrade"] == report["counts"]["rerun"] == 0


if __name__ == "__main__":
    raise SystemExit(main())
