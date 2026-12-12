"""Shared final-evaluation records: run keys, hashes, opaque IDs and schema validation.

The JSON Schemas under design/final/ are the source of truth (experiments/ade_suite/INTERFACES.md
sections 3-9); the dataclasses here are thin typed views that validate against them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

import jsonschema
from referencing import Registry, Resource

from catalog_steward.config import REPO_ROOT

SCHEMA_DIR = REPO_ROOT / "design/final"
STUDY = "final-v1"
SELECTION_SEED = 20261203
PROJECTS = ("helixops_saas", "airbnb")
MODES = ("remediation", "change_review")
MODEL_CONDITIONS = (
    "steward-eager-luna",
    "steward-toolsonly-luna",
    "steward-selective-luna",
    "codex-luna",
    "steward-selective-sol",
    "codex-sol",
)
EXPLORATORY_CONDITIONS = ("steward-eager-sol", "steward-toolsonly-sol")
PAID_CONDITIONS = MODEL_CONDITIONS + EXPLORATORY_CONDITIONS
DETERMINISTIC_CONDITIONS = ("ci-rules", "gx-only")
ACCEPTANCE_CONDITIONS = ("oracle", "empty-plan", "nop")
CONDITIONS = PAID_CONDITIONS + DETERMINISTIC_CONDITIONS + ACCEPTANCE_CONDITIONS
STATUSES = (
    "completed",
    "invalid_final",
    "timeout",
    "cancelled",
    "context_limit",
    "output_limit",
    "provider_error",
    "infra_error",
)
RETRYABLE_STATUSES = frozenset({"infra_error"})
MAX_RETRIES = 2
AGENT_TIMEOUT_SEC = 1800
SETUP_TIMEOUT_SEC = 1800
VERIFIER_TIMEOUT_SEC = 600
FIELD_PATTERN = re.compile(
    r"^(description|owner|lifecycle|canonical|grain|columns\.[^.\s]+\.(not_null|unique|accepted_values))$"
)
SCHEMA_FILES = {
    "public_task": "public_task.schema.json",
    "final_plan": "final_plan.schema.json",
    "final_plan_codex": "final_plan.codex.schema.json",
    "task_key": "task_key.schema.json",
    "run_record": "run_record.schema.json",
    "trace_event": "trace_event.schema.json",
    "write_audit": "write_audit.schema.json",
}

_HEX12 = re.compile(r"^[0-9a-f]{12}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_IGNORED_NAMES = frozenset({".DS_Store"})
SEALED_NAME_PATTERN = re.compile(
    r"(task[_-]?key|answer[_-]?key|oracle|reverse[_-]?map|provenance\.json|review[_-]?labels?|"
    r"^labels?\.(json|jsonl|csv)$|^solution$|^solve\.sh$|^manifest\.yaml$|^episode\.json$)",
    re.IGNORECASE,
)
SEALED_CONTENT_PATTERNS = (
    b'"task-key/1"',
    b'"reverse-map/1"',
    b'"review-labels/1"',
    b'"required_findings"',
    b'"expected_findings"',
    b"expected_findings:",
    b'"operator_version"',
    b'"family_alias"',
)
_CONTENT_SCAN_LIMIT = 64 * 1024 * 1024


class RecordError(ValueError):
    """A record does not satisfy its schema or a records invariant."""


class SealedMaterialError(RuntimeError):
    """A directory meant for agents or publication contains sealed key/oracle/reviewer material."""


def canonical_json(value: Any) -> str:
    """Canonical serialization used for every hash in the final study."""

    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_of(value: Any) -> str:
    """SHA-256 hex of bytes, of a string's UTF-8 encoding, or of any other value's canonical JSON."""

    if isinstance(value, (bytes, bytearray, memoryview)):
        data = bytes(value)
    elif isinstance(value, str):
        data = value.encode("utf-8")
    else:
        data = canonical_json(value).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@lru_cache(maxsize=None)
def _schemas() -> tuple[dict[str, dict[str, Any]], Registry]:
    schemas = {name: json.loads((SCHEMA_DIR / file).read_text(encoding="utf-8")) for name, file in SCHEMA_FILES.items()}
    resources = []
    for name, schema in schemas.items():
        jsonschema.Draft202012Validator.check_schema(schema)
        resource = Resource.from_contents(schema)
        resources.append((SCHEMA_FILES[name], resource))
        if "$id" in schema:
            resources.append((schema["$id"], resource))
    return schemas, Registry().with_resources(resources)


def schema(kind: str) -> dict[str, Any]:
    try:
        return _schemas()[0][kind]
    except KeyError:
        raise RecordError(f"unknown record kind {kind!r}; expected one of {sorted(SCHEMA_FILES)}") from None


def validator(kind: str) -> jsonschema.Draft202012Validator:
    schemas, registry = _schemas()
    return jsonschema.Draft202012Validator(
        schema(kind), registry=registry, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )


def validation_errors(kind: str, document: Any) -> list[str]:
    errors = sorted(validator(kind).iter_errors(document), key=lambda error: list(error.absolute_path))
    return [f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}" for error in errors]


def validate(kind: str, document: Any) -> Any:
    """Validate a document against design/final/<kind> and return it unchanged."""

    errors = validation_errors(kind, document)
    if errors:
        raise RecordError(f"invalid {kind}: " + "; ".join(errors[:10]))
    if kind == "task_key":
        _check_key_invariants(document)
    return document


def _check_key_invariants(key: Mapping[str, Any]) -> None:
    req_ids = [finding["req_id"] for finding in key["required_findings"]]
    if len(req_ids) != len(set(req_ids)):
        raise RecordError(f"invalid task_key: duplicate req_id in {req_ids}")
    triples = [(f["asset"], f["issue_type"], f["field"]) for f in key["required_findings"]]
    if len(triples) != len(set(triples)):
        raise RecordError("invalid task_key: two required findings share (asset, issue_type, field)")


@dataclass(frozen=True)
class RunKey:
    """Identity of one attempt of one slot (INTERFACES.md section 8)."""

    project: str
    task_id: str
    task_revision: str
    input_hash: str
    condition: str
    replicate: int
    attempt: int = 1
    study: str = STUDY

    def __post_init__(self) -> None:
        validate_run_key(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def run_id(self) -> str:
        return run_id(self)

    @property
    def slot(self) -> tuple[str, str, str, str, str, int]:
        return (self.study, self.project, self.task_id, self.task_revision, self.condition, self.replicate)

    def retry(self) -> "RunKey":
        if self.attempt > MAX_RETRIES:
            raise RecordError(f"slot already used {self.attempt} attempts; at most {MAX_RETRIES} retries")
        return RunKey(**{**self.to_dict(), "attempt": self.attempt + 1})

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RunKey":
        validate_run_key(payload)
        return cls(**payload)


def validate_run_key(payload: Mapping[str, Any]) -> None:
    _, registry = _schemas()
    reference = {"$ref": schema("run_record")["$id"] + "#/$defs/run_key"}
    errors = list(jsonschema.Draft202012Validator(reference, registry=registry).iter_errors(dict(payload)))
    if errors:
        raise RecordError("invalid run_key: " + "; ".join(error.message for error in errors[:10]))


def run_key(
    *,
    project: str,
    task_id: str,
    task_revision: str,
    input_hash: str,
    condition: str,
    replicate: int,
    attempt: int = 1,
    study: str = STUDY,
) -> RunKey:
    return RunKey(
        project=project,
        task_id=task_id,
        task_revision=task_revision,
        input_hash=input_hash,
        condition=condition,
        replicate=replicate,
        attempt=attempt,
        study=study,
    )


def run_id(key: RunKey | Mapping[str, Any]) -> str:
    """First 16 hex characters of the SHA-256 of the run key's canonical JSON."""

    payload = key.to_dict() if isinstance(key, RunKey) else dict(key)
    validate_run_key(payload)
    return sha256_of(payload)[:16]


def opaque_task_id(study: str, project: str, task_revision: str, seed: int, ordinal: int) -> str:
    """Opaque public task ID: t_ + sha256(study NUL project NUL revision NUL seed NUL ordinal)[:12].

    The inputs carry no family, operator or target, so the ID cannot reveal them.
    """

    if project not in PROJECTS:
        raise RecordError(f"unknown project {project!r}")
    if not isinstance(seed, int) or not isinstance(ordinal, int) or isinstance(ordinal, bool) or ordinal < 0:
        raise RecordError("seed and ordinal must be integers and ordinal must be non-negative")
    material = "\0".join([study, project, str(task_revision), str(seed), str(ordinal)])
    return "t_" + sha256_of(material)[:12]


def _files(root: Path) -> Iterable[Path]:
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        if path.name in _IGNORED_NAMES:
            continue
        if path.is_symlink() or path.is_file():
            yield path


def artifact_hashes(directory: Path) -> dict[str, str]:
    """Map every file under a directory (POSIX relative path) to its SHA-256.

    A symlink is hashed by its target string, never followed.
    """

    root = Path(directory)
    if not root.is_dir():
        raise RecordError(f"{root} is not a directory")
    hashes = {}
    for path in _files(root):
        relative = path.relative_to(root).as_posix()
        hashes[relative] = sha256_of("symlink:" + str(path.readlink())) if path.is_symlink() else file_sha256(path)
    return hashes


def input_hash(public_dir: Path) -> str:
    """Hash of the public task material an agent receives, after checking it holds nothing sealed."""

    assert_no_sealed_material(public_dir)
    hashes = artifact_hashes(public_dir)
    if not hashes:
        raise RecordError(f"{public_dir} contains no public task material")
    return sha256_of({"schema": "public-input/1", "files": hashes})


def sealed_material(directory: Path) -> list[str]:
    """Return findings of sealed material (name or content) under a directory; empty means clean."""

    root = Path(directory)
    problems = []
    for path in _files(root):
        relative = path.relative_to(root)
        for part in relative.parts:
            if SEALED_NAME_PATTERN.search(part):
                problems.append(f"{relative.as_posix()}: sealed file or directory name {part!r}")
                break
        if path.is_symlink() or path.stat().st_size > _CONTENT_SCAN_LIMIT:
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue
        for pattern in SEALED_CONTENT_PATTERNS:
            if pattern in data:
                problems.append(f"{relative.as_posix()}: sealed content marker {pattern.decode()}")
    return problems


def assert_no_sealed_material(directory: Path) -> None:
    problems = sealed_material(directory)
    if problems:
        raise SealedMaterialError(f"{directory} contains sealed material: " + "; ".join(problems[:20]))


@dataclass(frozen=True)
class PublicTask:
    task_id: str
    project: str
    mode: str
    scope: tuple[str, ...]
    contract_version: str
    instruction: str
    schema: str = "public-task/1"

    def __post_init__(self) -> None:
        validate("public_task", self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "scope": list(self.scope)}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "PublicTask":
        validate("public_task", payload)
        return cls(**{**payload, "scope": tuple(payload["scope"])})


@dataclass(frozen=True)
class WriteAuditEntry:
    seq: int
    ts: str
    run_key: dict[str, Any]
    actor: str
    asset: str | None
    field: str | None
    value_sha256: str | None
    decision: str
    outcome: str
    operation: str | None = None
    path: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        validate("write_audit", self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TraceEvent:
    run_id: str
    seq: int
    actor: str
    phase: str
    action: str
    source: dict[str, Any]
    native_turn: int | None = None
    call_id: str | None = None
    tool: str | None = None
    rule: str | None = None
    asset: str | None = None
    evidence_id: str | None = None
    input_fp: str | None = None
    output_fp: str | None = None
    outcome: str | None = None
    error: str | None = None
    t_start: float | None = None
    t_end: float | None = None

    def __post_init__(self) -> None:
        validate("trace_event", self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RunRecord:
    run_key: RunKey
    accepted: bool
    status: str
    versions: dict[str, Any]
    error: str | None = None
    model: str | None = None
    effort: str | None = None
    limits: dict[str, Any] = field(
        default_factory=lambda: {
            "agent_timeout_sec": AGENT_TIMEOUT_SEC,
            "max_turns": None,
            "setup_timeout_sec": SETUP_TIMEOUT_SEC,
            "verifier_timeout_sec": VERIFIER_TIMEOUT_SEC,
        }
    )
    artifacts: dict[str, str] = field(default_factory=dict)
    reward: int | None = None
    scores: dict[str, Any] = field(default_factory=dict)
    retry_of: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        validate("run_record", self.to_dict())
        if self.retry_of is not None and self.run_key.attempt == 1:
            raise RecordError("a first attempt cannot be a retry")

    @property
    def run_id(self) -> str:
        return self.run_key.run_id

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "schema": "run-record/1",
            "run_key": self.run_key.to_dict(),
            "run_id": self.run_key.run_id,
            "accepted": self.accepted,
            "status": self.status,
            "error": self.error,
            "model": self.model,
            "effort": self.effort,
            "limits": self.limits,
            "versions": self.versions,
            "artifacts": self.artifacts,
            "reward": self.reward,
            "scores": self.scores,
        }
        if self.retry_of is not None:
            payload["retry_of"] = self.retry_of
        return {**payload, **self.extra}

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "RunRecord":
        validate("run_record", payload)
        key = RunKey.from_dict(payload["run_key"])
        if payload["run_id"] != key.run_id:
            raise RecordError(f"run_id {payload['run_id']} does not match its run key ({key.run_id})")
        known = {"schema", "run_key", "run_id", "accepted", "status", "error", "model", "effort", "limits",
                 "versions", "artifacts", "reward", "scores", "retry_of"}
        return cls(
            run_key=key,
            accepted=payload["accepted"],
            status=payload["status"],
            versions=payload["versions"],
            error=payload["error"],
            model=payload["model"],
            effort=payload["effort"],
            limits=payload["limits"],
            artifacts=payload["artifacts"],
            reward=payload["reward"],
            scores=payload["scores"],
            retry_of=payload.get("retry_of"),
            extra={k: v for k, v in payload.items() if k not in known},
        )


def check_slot_attempts(records: Iterable[RunRecord]) -> RunRecord | None:
    """Check one slot's attempts against the retry policy; return the accepted attempt (None if exhausted).

    Attempts must be numbered 1..n, every attempt but the last must be infra_error, retries are at most
    MAX_RETRIES, and exactly the last attempt is accepted unless all attempts were infra errors.
    """

    attempts = sorted(records, key=lambda record: record.run_key.attempt)
    if not attempts:
        raise RecordError("slot has no attempts")
    slots = {record.run_key.slot for record in attempts}
    if len(slots) != 1:
        raise RecordError(f"attempts span several slots: {sorted(slots)}")
    numbers = [record.run_key.attempt for record in attempts]
    if numbers != list(range(1, len(attempts) + 1)):
        raise RecordError(f"attempt numbers must be 1..n without gaps, got {numbers}")
    if len(attempts) > MAX_RETRIES + 1:
        raise RecordError(f"{len(attempts) - 1} retries exceed the limit of {MAX_RETRIES}")
    for earlier, later in zip(attempts, attempts[1:]):
        if earlier.status not in RETRYABLE_STATUSES:
            raise RecordError(f"attempt {earlier.run_key.attempt} ({earlier.status}) is a scored outcome and was retried")
        if later.retry_of != earlier.run_id:
            raise RecordError(f"attempt {later.run_key.attempt} does not name attempt {earlier.run_key.attempt} as retry_of")
    accepted = [record for record in attempts if record.accepted]
    last = attempts[-1]
    if last.status in RETRYABLE_STATUSES:
        if accepted:
            raise RecordError("an infra_error attempt cannot be accepted")
        return None
    if accepted != [last]:
        raise RecordError("exactly the final, scored attempt must be accepted")
    return last


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate final-study records and hash public task material.")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("validate", help="validate JSON or JSONL files against a design/final schema")
    check.add_argument("kind", choices=sorted(SCHEMA_FILES))
    check.add_argument("paths", nargs="+", type=Path)
    hashing = sub.add_parser("input-hash", help="hash a public task directory (fails on sealed material)")
    hashing.add_argument("directory", type=Path)
    sealed = sub.add_parser("check-sealed", help="fail if a directory contains sealed material")
    sealed.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    if args.command == "validate":
        failures = 0
        for path in args.paths:
            text = path.read_text(encoding="utf-8")
            documents = [json.loads(line) for line in text.splitlines() if line.strip()] if path.suffix == ".jsonl" else [json.loads(text)]
            for index, document in enumerate(documents):
                errors = validation_errors(args.kind, document)
                if not errors and args.kind == "task_key":
                    try:
                        _check_key_invariants(document)
                    except RecordError as exc:
                        errors = [str(exc)]
                for error in errors:
                    failures += 1
                    print(f"{path}[{index}]: {error}")
        print(f"{'ok' if not failures else 'FAILED'}: {len(args.paths)} file(s), {failures} error(s)")
        return 1 if failures else 0
    if args.command == "input-hash":
        print(input_hash(args.directory))
        return 0
    problems = sealed_material(args.directory)
    for problem in problems:
        print(problem)
    print("clean" if not problems else f"{len(problems)} sealed item(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
