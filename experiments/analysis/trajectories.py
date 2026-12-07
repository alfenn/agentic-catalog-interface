"""Normalize steward, Codex, ci-rules, GX and Harbor traces into run and event tables (F1).

Events follow design/final/trace_event.schema.json, one phase clock for every arm:
setup / preload / model / retrieval / probe / decision / write / denial / verification.
Native start/completed pairs are counted once, unknown native events are kept with
action "unknown", and timings that a source does not record stay null (never inferred
from ordinals). Tool failures, protocol rejections and harness warnings are separate
categories (event ``detail.category``).

CLI::

    uv run python -m experiments.analysis.trajectories reconcile-midway
    uv run python -m experiments.analysis.trajectories export --midway --trial DIR ... --out DIR
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shlex
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

from catalog_steward import records
from catalog_steward.config import REPO_ROOT

RESULTS = REPO_ROOT / "experiments/results"
MIDWAY_STEWARD = RESULTS / "midpoint_v1_2_pilot"
MIDWAY_CODEX = RESULTS / "codex_baseline_v1"
MIDWAY_STATIC = RESULTS / "midpoint_v1_static"
MIDWAY_EXPECTED = {"steward_replies": 14, "steward_tool_calls": 1, "codex_cli_turns": 20, "codex_shell_calls": 127}
CATEGORIES = ("inspect", "query_profile", "edit_propose", "verify", "setup_other")
TOOL_FAILURE = "tool_failure"
HARNESS_WARNING = "harness_warning"
PROTOCOL_ERROR = "protocol_error"
TERMINAL_TYPES = {"timeout", "cancelled", "provider_error", "context_limit", "output_limit", "protocol_error",
                  "max_turns", "infra_error", "invalid_final"}
STEWARD_OK = {"ok"}

_ID = re.compile(r"\bev_[a-z_]+_[0-9a-f]{12}\b")


class TraceError(ValueError):
    """A trace source is malformed beyond what normalization can represent."""


@dataclass
class Run:
    """One run row. ``model_turns`` counts steward replies or Codex CLI turns; null means N/A."""

    run_id: str
    source: str
    actor: str
    condition: str
    study: str
    project: str | None = None
    task_id: str | None = None
    replicate: int | None = None
    attempt: int | None = None
    run_key: dict[str, Any] | None = None
    status: str | None = None
    accepted: bool | None = None
    turn_unit: str | None = None
    model_turns: int | None = None
    tool_calls: int = 0
    shell_calls: int = 0
    steps: int = 0
    failed_calls: int = 0
    harness_warnings: int = 0
    protocol_errors: int = 0
    repairs: int = 0
    llm_calls: int | None = None
    preloaded_items: int | None = None
    fetched_items: int | None = None
    cited_items: int | None = None
    cited_preloaded: int | None = None
    assets_read: int | None = None
    findings: int | None = None
    t_start: float | None = None
    t_end: float | None = None
    agent_seconds: float | None = None
    incomplete_events: int = 0
    duplicate_events: int = 0
    unknown_events: int = 0
    artifact: str = ""

    @property
    def wall_seconds(self) -> float | None:
        if self.agent_seconds is not None:
            return self.agent_seconds
        if self.t_start is None or self.t_end is None:
            return None
        return round(self.t_end - self.t_start, 3)


@dataclass
class Trace:
    run: Run
    events: list[dict[str, Any]] = field(default_factory=list)

    def add(self, phase: str, action: str, *, source: tuple[str, int | None], actor: str | None = None,
            detail: Mapping[str, Any] | None = None, **fields: Any) -> dict[str, Any]:
        event = {
            "run_id": self.run.run_id,
            "seq": len(self.events),
            "actor": actor or self.run.actor,
            "phase": phase,
            "native_turn": fields.pop("native_turn", None),
            "call_id": fields.pop("call_id", None),
            "action": action,
            "tool": fields.pop("tool", None),
            "rule": fields.pop("rule", None),
            "asset": fields.pop("asset", None),
            "evidence_id": fields.pop("evidence_id", None),
            "input_fp": fields.pop("input_fp", None),
            "output_fp": fields.pop("output_fp", None),
            "outcome": fields.pop("outcome", None),
            "error": fields.pop("error", None),
            "t_start": fields.pop("t_start", None),
            "t_end": fields.pop("t_end", None),
            "source": {"artifact": source[0], "line": source[1]},
        }
        if fields:
            raise TraceError(f"unexpected event fields {sorted(fields)}")
        if detail:
            event["detail"] = dict(detail)
        self.events.append(event)
        return event


def fingerprint(value: Any) -> str | None:
    if value is None:
        return None
    return records.sha256_of(value if isinstance(value, (str, bytes)) else records.canonical_json(value))[:16]


def _rel(path: Path) -> str:
    path = Path(path)
    try:
        return path.resolve().relative_to(REPO_ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else None


def read_jsonl(path: Path) -> Iterator[tuple[int, dict[str, Any] | None]]:
    """Yield (1-based line, object); malformed lines yield None so callers can count them."""

    if not Path(path).is_file():
        return
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            yield number, None
            continue
        yield number, value if isinstance(value, dict) else None


def epoch(value: Any) -> float | None:
    """ISO-8601 or numeric timestamp to epoch seconds; anything else is unavailable (None)."""

    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _midway_run_id(source: str, condition: str, episode: str) -> str:
    return records.sha256_of({"study": "midway", "source": source, "condition": condition, "episode": episode})[:16]


# ------------------------------------------------------------------------------------- classification

_STEWARD_TOOL_CATEGORY = (
    (re.compile(r"profile|probe|query|sql_|uniqueness|sample|count", re.I), "query_profile"),
    (re.compile(r"patch|propose|write|update", re.I), "edit_propose"),
    (re.compile(r"verify|parse|validate|test", re.I), "verify"),
    (re.compile(r"read|get|list|fetch|lineage|diff|history|catalog|schema|manifest|search|show|describe", re.I), "inspect"),
)
_SHELL_VERIFY = re.compile(r"\bdbt\s+(parse|compile|test|build|ls)\b|json\.tool|\bjq\s+(-e\s+)?empty\b|jsonschema|\bgit\s+(diff|status)\b")
_SHELL_QUERY = re.compile(r"duckdb|\bselect\b.+\bfrom\b|\.execute\(|read_only=True|\bsqlite3\b", re.I | re.S)
_SHELL_EDIT = re.compile(r"apply_patch|\bsed\s+-i\b|\btee\b|(^|[^0-9&])>\s*[^&\s]|\bmv\b|\bcp\b|\brm\b|write_text|json\.dump\(|\bpatch\b")
_SHELL_INSPECT = re.compile(r"\b(cat|sed|rg|grep|ls|find|head|tail|wc|jq|nl|awk|less|tree|stat|file|git\s+(log|show))\b")
_WRAPPER = re.compile(r"^/bin/(ba|z)?sh\s+-l?c\s+")


def unwrap_command(command: str) -> str:
    text = command.strip()
    match = _WRAPPER.match(text)
    if match:
        rest = text[match.end():]
        try:
            parts = shlex.split(rest)
            text = parts[0] if len(parts) == 1 else rest
        except ValueError:
            text = rest.strip("'\"")
    return text


def shell_category(command: str) -> str:
    text = unwrap_command(command)
    if _SHELL_EDIT.search(text) and not _SHELL_QUERY.search(text):
        return "edit_propose"
    if _SHELL_VERIFY.search(text):
        return "verify"
    if _SHELL_QUERY.search(text):
        return "query_profile"
    if _SHELL_INSPECT.search(text):
        return "inspect"
    return "setup_other"


_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n\s*\2\s*(?=\n|$)", re.S)


def _segments(text: str) -> list[str]:
    """Split a shell command at unquoted |, ||, &&, ; and newlines (heredoc bodies removed)."""

    text = _HEREDOC.sub(lambda match: match.group(0).split("\n", 1)[0], text)
    segments, current, quote, index = [], [], None, 0
    while index < len(text):
        char = text[index]
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            elif char == "\\" and quote == '"' and index + 1 < len(text):
                current.append(text[index + 1])
                index += 1
        elif char in "'\"":
            quote = char
            current.append(char)
        elif char in "|;\n" or text.startswith("&&", index):
            segments.append("".join(current))
            current = []
            if text.startswith(("&&", "||"), index):
                index += 1
        else:
            current.append(char)
        index += 1
    segments.append("".join(current))
    return [segment.strip() for segment in segments if segment.strip()]


def shell_patterns(command: str) -> list[str]:
    """Distinct programs/patterns in one shell invocation (each counted once per invocation)."""

    text = unwrap_command(command)
    patterns: set[str] = set()
    for segment in _segments(text):
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split()
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        program = Path(words[0].strip("()")).name
        if not re.match(r"^[A-Za-z0-9_.+\-\[]+$", program) or program in {"cd", "true", "then", "fi", "do", "done"}:
            continue
        if program in {"python", "python3", "uv"} and len(words) > 1 and words[1] in {"-c", "-m", "run", "-"}:
            program = f"{program} {words[1]}"
        elif program in {"dbt", "git"} and len(words) > 1:
            program = f"{program} {words[1]}"
        patterns.add(program)
    if re.search(r"duckdb", text, re.I):
        patterns.add("duckdb query")
    return sorted(patterns)


def steward_tool_category(name: str | None) -> str:
    for pattern, category in _STEWARD_TOOL_CATEGORY:
        if name and pattern.search(name):
            return category
    return "setup_other"


def _steward_tool_phase(name: str | None) -> str:
    category = steward_tool_category(name)
    return {"query_profile": "probe", "edit_propose": "write", "verify": "verification"}.get(category, "retrieval")


PHASE_CATEGORY = {"setup": "setup_other", "preload": None, "retrieval": "inspect", "probe": "query_profile",
                  "decision": "verify", "write": "edit_propose", "denial": "edit_propose", "verification": "verify",
                  "model": None}


def event_category(event: Mapping[str, Any]) -> str | None:
    """Activity category of a call/step event; None for model, preload and non-call events."""

    detail = event.get("detail") or {}
    if "activity" in detail:
        return detail["activity"]
    if event["actor"] in {"ci", "gx"}:
        return PHASE_CATEGORY.get(event["phase"])
    return None


# ------------------------------------------------------------------------------------- steward

def _steward_transcript(trace: Trace, transcript: Sequence[Mapping[str, Any]], artifact: str,
                        line_of: Sequence[int | None] | None = None) -> None:
    run = trace.run
    turn = 0
    pending: dict[str, Any] | None = None
    calls = 0
    for index, entry in enumerate(transcript):
        line = line_of[index] if line_of else index + 1
        kind = entry.get("type")
        src = (artifact, line)
        if kind == "user":
            trace.add("model", "prompt", source=src, native_turn=turn or None, input_fp=fingerprint(entry.get("content")))
        elif kind == "assistant":
            turn += 1
            trace.add("model", "model_reply", source=src, native_turn=turn, output_fp=fingerprint(entry.get("content")),
                      outcome="received")
        elif kind == "tool_call":
            if pending is not None:
                pending["outcome"] = "incomplete"
            calls += 1
            name = entry.get("name")
            arguments = entry.get("arguments")
            pending = trace.add(_steward_tool_phase(name), "tool_call", source=src, native_turn=turn,
                                call_id=f"call_{calls}", tool=name, input_fp=fingerprint(arguments), outcome="incomplete",
                                detail={"activity": steward_tool_category(name), "arguments": arguments})
            run.incomplete_events += 1
        elif kind == "tool_result":
            content = entry.get("content")
            status = entry.get("status")
            if pending is None or (pending["tool"] and entry.get("name") and pending["tool"] != entry.get("name")):
                trace.add("retrieval", "unknown", source=src, native_turn=turn, tool=entry.get("name"), outcome=status,
                          detail={"native_type": "tool_result", "note": "result without a matching call"})
                run.unknown_events += 1
                continue
            run.incomplete_events -= 1
            pending["outcome"] = status
            pending["output_fp"] = fingerprint(content)
            ids = sorted(set(_ID.findall(content if isinstance(content, str) else json.dumps(content))))
            if ids:
                pending["evidence_id"] = ids[0]
                pending["detail"]["evidence_ids"] = ids
            pending["detail"]["result_line"] = line
            if status not in STEWARD_OK:
                pending["error"] = str(content)[:500]
                pending["detail"]["category"] = TOOL_FAILURE
                run.failed_calls += 1
            pending = None
        elif kind == "error":
            run.protocol_errors += 1
            trace.add("model", "protocol_error", source=src, native_turn=turn, outcome="rejected",
                      error=str(entry.get("content"))[:500], detail={"category": PROTOCOL_ERROR})
        elif kind == "final_rejected":
            run.repairs += 1
            trace.add("decision", "final_rejected", source=src, native_turn=turn, outcome="rejected",
                      error=str(entry.get("content"))[:500], detail={"category": PROTOCOL_ERROR})
        elif kind in TERMINAL_TYPES:
            trace.add("model" if kind in {"timeout", "cancelled"} else "decision", kind, source=src, actor="harness",
                      native_turn=turn, outcome=kind, error=str(entry.get("content"))[:500],
                      detail={"pending": entry.get("pending")} if entry.get("pending") else None)
        else:
            run.unknown_events += 1
            trace.add("model", "unknown", source=src, native_turn=turn, detail={"native_type": kind})
    run.model_turns = turn
    run.turn_unit = "steward_replies"
    run.tool_calls = calls


def _evidence_ids(plan: Mapping[str, Any] | None) -> set[str]:
    cited: set[str] = set()
    for finding in (plan or {}).get("findings") or []:
        cited |= set(finding.get("evidence_ids") or [])
        for entry in finding.get("evidence") or []:
            if isinstance(entry, dict) and entry.get("kind") == "evidence_id":
                cited.add(entry.get("ref"))
    return {item for item in cited if item}


def _plan_events(trace: Trace, plan: Mapping[str, Any] | None, artifact: str) -> None:
    if plan is None:
        trace.add("decision", "final_plan", source=(artifact, None), outcome="missing")
        return
    findings = plan.get("findings") or []
    trace.run.findings = len(findings)
    trace.add("decision", "final_plan", source=(artifact, None), outcome="submitted", output_fp=fingerprint(plan),
              detail={"findings": len(findings)})


def midway_steward_run(episode_dir: Path) -> Trace:
    path = Path(episode_dir) / "steward.json"
    payload = _load_json(path)
    if payload is None:
        raise TraceError(f"{path} is missing")
    result = payload["result"]
    artifact = _rel(path)
    run = Run(run_id=_midway_run_id("midpoint_v1_2_pilot", "steward", episode_dir.name), source="midway-steward",
              actor="steward", condition="steward-midway", study="midway", task_id=episode_dir.name, replicate=1,
              attempt=1, status=result.get("status"), accepted=True, artifact=artifact)
    trace = Trace(run)
    transcript = result.get("transcript") or []
    first_user = next((entry for entry in transcript if entry.get("type") == "user"), None)
    preloaded = sorted(set(_ID.findall(first_user["content"]))) if first_user else []
    evidence = {item["id"]: item for item in result.get("evidence") or []}
    for evidence_id in preloaded:
        item = evidence.get(evidence_id, {})
        trace.add("preload", "preload_evidence", source=(artifact, None), evidence_id=evidence_id,
                  asset=item.get("asset"), tool=item.get("kind"), output_fp=fingerprint(item.get("content")),
                  outcome="delivered" if item else "unresolved")
    _steward_transcript(trace, transcript, artifact, None)
    fetched = sorted(set(evidence) - set(preloaded))
    ledger = Path(episode_dir) / "steward_artifacts" / "steward_ledger.jsonl"
    for line, row in read_jsonl(ledger):
        _ledger_event(trace, row, _rel(ledger), line)
    plan = result.get("plan")
    _plan_events(trace, plan, artifact)
    cited = _evidence_ids(plan)
    usage = result.get("usage") or {}
    run.llm_calls = usage.get("calls")
    run.preloaded_items = len(preloaded)
    run.fetched_items = len(fetched)
    run.cited_items = len(cited)
    run.cited_preloaded = len(cited & set(preloaded))
    run.assets_read = len({item.get("asset") for item in evidence.values() if item.get("asset")})
    run.agent_seconds = result.get("seconds")
    return trace


def _ledger_event(trace: Trace, row: Mapping[str, Any] | None, artifact: str, line: int) -> None:
    if row is None:
        trace.run.unknown_events += 1
        trace.add("decision", "unknown", source=(artifact, line), detail={"native_type": "malformed_line"})
        return
    ts = epoch(row.get("ts"))
    if row.get("event") == "run_summary":
        trace.add("decision", "run_summary", source=(artifact, line), outcome=row.get("status") or "summary",
                  error=row.get("error"), t_start=ts, t_end=ts)
        return
    if "finding" in row:
        status = row.get("status")
        finding = row.get("finding") or {}
        action = (finding.get("action") or {}).get("class")
        if status in {"patched", "applied"} or row.get("patch_path") not in (None, "None"):
            phase = "write"
        elif status in {"denied", "rejected", "blocked"}:
            phase = "denial"
        else:
            phase = "decision"
        trace.add(phase, "execute_finding", source=(artifact, line), asset=finding.get("asset"), outcome=status,
                  t_start=ts, t_end=ts, detail={"action_class": action, "finding_key": row.get("finding_key")})
        return
    if "decision" in row or "outcome" in row:
        denied = row.get("decision") == "deny" or row.get("outcome") in {"denied", "reverted"}
        trace.add("denial" if denied else "write", "patch_submission", source=(artifact, line), asset=row.get("asset"),
                  outcome=row.get("outcome") or row.get("decision"), t_start=ts, t_end=ts,
                  detail={"field": row.get("field"), "reason": row.get("reason")})
        return
    trace.run.unknown_events += 1
    trace.add("decision", "unknown", source=(artifact, line), t_start=ts, t_end=ts,
              detail={"native_type": row.get("event") or "ledger_row"})


def final_steward_run(logs_dir: Path, *, run: Run | None = None) -> Trace:
    """Final layout (D package): transcript.jsonl, retrieval.jsonl, steward_ledger.jsonl, receipts.json, plan.json."""

    logs_dir = Path(logs_dir)
    receipts = _load_json(logs_dir / "receipts.json") or {}
    transcript_path = logs_dir / "transcript.jsonl"
    if run is None:
        run = Run(run_id=records.sha256_of({"logs": _rel(logs_dir)})[:16], source="final-steward", actor="steward",
                  condition=receipts.get("condition") or receipts.get("arm") or "steward", study=records.STUDY,
                  task_id=receipts.get("task_id"), artifact=_rel(logs_dir))
    run.status = receipts.get("status", run.status)
    if run.accepted is None and "accepted" in receipts:
        run.accepted = receipts["accepted"]
    trace = Trace(run)
    retrieval = logs_dir / "retrieval.jsonl"
    preloaded: list[str] = []
    fetched: set[str] = set()
    assets: set[str] = set()
    times: list[float] = []
    for line, row in read_jsonl(retrieval):
        src = (_rel(retrieval), line)
        if row is None:
            run.unknown_events += 1
            trace.add("retrieval", "unknown", source=src, detail={"native_type": "malformed_line"})
            continue
        t = epoch(row.get("t"))
        if t is not None:
            times.append(t)
        phase = row.get("phase")
        if phase == "scope":
            trace.add("setup", "scope", source=src, outcome="ok", t_start=t, t_end=t,
                      detail={"policy": row.get("policy"), "visible": len(row.get("visible_scope") or []),
                              "omitted": len(row.get("omitted") or [])})
        elif phase == "initial":
            if row.get("evidence_id") not in preloaded:
                preloaded.append(row.get("evidence_id"))
            if row.get("asset"):
                assets.add(row["asset"])
            trace.add("preload", "preload_evidence", source=src, evidence_id=row.get("evidence_id"), asset=row.get("asset"),
                      tool=row.get("kind"), outcome="missing" if row.get("missing") else "delivered", t_start=t, t_end=t,
                      detail={"bytes": row.get("bytes"), "rows": row.get("rows"), "truncation": row.get("truncation"),
                              "origin": row.get("origin")})
        elif phase == "fetch":
            if row.get("evidence_id") and not row.get("duplicate_of"):
                fetched.add(row["evidence_id"])
            if row.get("asset"):
                assets.add(row["asset"])
            outcome = row.get("outcome")
            tool = row.get("tool")
            phase_name = "probe" if steward_tool_category(tool) == "query_profile" else "retrieval"
            trace.add(phase_name, "evidence_fetch", source=src, tool=tool, asset=row.get("asset"),
                      evidence_id=row.get("evidence_id"), outcome=outcome, t_start=t, t_end=t,
                      error=row.get("error"),
                      detail={key: row.get(key) for key in ("reason", "trigger", "scope_relation", "bytes", "rows",
                                                            "duplicate_of", "truncation") if row.get(key) is not None})
        else:
            trace.add("retrieval", phase or "unknown", source=src, t_start=t, t_end=t,
                      detail={key: value for key, value in row.items() if key not in {"seq", "t", "phase"}})
    lines: list[int | None] = []
    transcript: list[dict[str, Any]] = []
    for line, row in read_jsonl(transcript_path):
        lines.append(line)
        transcript.append(row if row is not None else {"type": "malformed_line"})
    _steward_transcript(trace, transcript, _rel(transcript_path), lines)
    ledger = logs_dir / "steward_ledger.jsonl"
    for line, row in read_jsonl(ledger):
        _ledger_event(trace, row, _rel(ledger), line)
    plan = _load_json(logs_dir / "plan.json")
    _plan_events(trace, plan, _rel(logs_dir / "plan.json"))
    cited = _evidence_ids(plan)
    summary = receipts.get("retrieval") or {}
    usage = receipts.get("usage") or {}
    run.llm_calls = usage.get("calls")
    run.preloaded_items = len(preloaded) if preloaded or retrieval.is_file() else (summary.get("initial") or {}).get("items")
    run.fetched_items = len(fetched) if retrieval.is_file() else (summary.get("fetched") or {}).get("items")
    run.cited_items = len(cited) if plan is not None else None
    run.cited_preloaded = len(cited & set(preloaded)) if plan is not None else None
    run.assets_read = len(assets) if retrieval.is_file() else None
    run.agent_seconds = receipts.get("seconds")
    if times:
        run.t_start, run.t_end = min(times), max(times)
    if isinstance(receipts.get("turns"), int) and receipts["turns"] != run.model_turns:
        trace.add("decision", "turn_count_mismatch", source=(_rel(logs_dir / "receipts.json"), None), actor="harness",
                  outcome="mismatch", detail={"receipts": receipts["turns"], "transcript": run.model_turns,
                                              "category": HARNESS_WARNING})
        run.harness_warnings += 1
    return trace


# ------------------------------------------------------------------------------------- codex

_CODEX_ITEM_PHASE = {"command_execution": "retrieval", "file_change": "write", "reasoning": "model",
                     "agent_message": "model", "error": "setup", "todo_list": "model", "web_search": "retrieval",
                     "mcp_tool_call": "retrieval"}


def codex_events(trace: Trace, events_path: Path) -> None:
    """Item lifecycle from a Codex ``--json`` stream; started/completed pairs become one event."""

    run = trace.run
    artifact = _rel(events_path)
    turn = 0
    turn_event: dict[str, Any] | None = None
    items: dict[str, dict[str, Any]] = {}
    completed: set[str] = set()
    for line, event in read_jsonl(events_path):
        src = (artifact, line)
        if event is None:
            run.unknown_events += 1
            trace.add("model", "unknown", source=src, detail={"native_type": "malformed_line"})
            continue
        kind = event.get("type")
        if kind == "thread.started":
            trace.add("setup", "thread_started", source=src, actor="harness", call_id=event.get("thread_id"), outcome="ok")
        elif kind == "turn.started":
            if turn_event is not None and turn_event["outcome"] == "incomplete":
                run.incomplete_events += 1
            turn += 1
            turn_event = trace.add("model", "cli_turn", source=src, native_turn=turn, outcome="incomplete")
        elif kind in {"turn.completed", "turn.failed"}:
            if turn_event is None:
                run.unknown_events += 1
                trace.add("model", "unknown", source=src, detail={"native_type": kind, "note": "no turn.started"})
                continue
            if turn_event["outcome"] != "incomplete":
                run.duplicate_events += 1
                continue
            turn_event["outcome"] = "completed" if kind == "turn.completed" else "failed"
            turn_event.setdefault("detail", {})
            turn_event["detail"].update({"usage": event.get("usage"), "completed_line": line})
            if kind == "turn.failed":
                turn_event["error"] = json.dumps(event.get("error"))[:500]
        elif kind in {"item.started", "item.updated", "item.completed"}:
            item = event.get("item") or {}
            item_id = item.get("id") or f"line{line}"
            item_type = item.get("type")
            existing = items.get(item_id)
            if kind == "item.completed" and item_id in completed:
                run.duplicate_events += 1
                continue
            if existing is None:
                existing = _codex_item_event(trace, item, src, turn)
                items[item_id] = existing
            elif kind == "item.started":
                run.duplicate_events += 1
                continue
            if kind == "item.completed":
                completed.add(item_id)
                _codex_complete(trace, existing, item, line)
        elif kind == "error":
            run.harness_warnings += 1
            trace.add("model", "stream_error", source=src, actor="harness", outcome="error",
                      error=str(event.get("message"))[:500], detail={"category": HARNESS_WARNING})
        else:
            run.unknown_events += 1
            trace.add("model", "unknown", source=src, native_turn=turn or None, detail={"native_type": kind})
    for item_id, event in items.items():
        if item_id not in completed:
            run.incomplete_events += 1
    if turn_event is not None and turn_event["outcome"] == "incomplete":
        run.incomplete_events += 1
    run.model_turns = turn
    run.turn_unit = "codex_cli_turns"


def _codex_item_event(trace: Trace, item: Mapping[str, Any], src: tuple[str, int], turn: int) -> dict[str, Any]:
    item_type = item.get("type")
    phase = _CODEX_ITEM_PHASE.get(item_type)
    run = trace.run
    if phase is None:
        run.unknown_events += 1
        return trace.add("model", "unknown", source=src, native_turn=turn or None, call_id=item.get("id"),
                         outcome="incomplete", detail={"native_type": item_type})
    if item_type == "command_execution":
        command = item.get("command") or ""
        category = shell_category(command)
        run.shell_calls += 1
        run.tool_calls += 1
        phase = {"query_profile": "probe", "verify": "verification", "edit_propose": "write"}.get(category, "retrieval")
        return trace.add(phase, "shell_call", source=src, native_turn=turn, call_id=item.get("id"), tool="shell",
                         input_fp=fingerprint(command), outcome="incomplete",
                         detail={"activity": category, "command": unwrap_command(command)[:2000],
                                 "patterns": shell_patterns(command)})
    if item_type == "file_change":
        run.tool_calls += 1
        return trace.add("write", "file_change", source=src, native_turn=turn, call_id=item.get("id"), tool="apply_patch",
                         input_fp=fingerprint(item.get("changes")), outcome="incomplete",
                         detail={"activity": "edit_propose",
                                 "paths": sorted({change.get("path", "") for change in item.get("changes") or []})})
    if item_type == "error":
        run.harness_warnings += 1
        return trace.add("setup", "harness_warning", source=src, actor="harness", call_id=item.get("id"),
                         outcome="warning", error=str(item.get("message"))[:500], detail={"category": HARNESS_WARNING})
    if item_type in {"web_search", "mcp_tool_call"}:
        run.tool_calls += 1
        return trace.add("retrieval", item_type, source=src, native_turn=turn, call_id=item.get("id"), tool=item_type,
                         outcome="incomplete", detail={"activity": "inspect"})
    return trace.add("model", item_type, source=src, native_turn=turn, call_id=item.get("id"), outcome="incomplete",
                     output_fp=fingerprint(item.get("text")))


def _codex_complete(trace: Trace, event: dict[str, Any], item: Mapping[str, Any], line: int) -> None:
    item_type = item.get("type")
    detail = event.setdefault("detail", {})
    detail["completed_line"] = line
    if item_type == "command_execution":
        exit_code = item.get("exit_code")
        status = item.get("status")
        event["output_fp"] = fingerprint(item.get("aggregated_output"))
        detail["exit_code"] = exit_code
        if exit_code == 0 and status in (None, "completed"):
            event["outcome"] = "ok"
        else:
            event["outcome"] = status or "failed"
            event["error"] = (item.get("aggregated_output") or "")[-500:] or None
            detail["category"] = TOOL_FAILURE
            trace.run.failed_calls += 1
    elif item_type == "file_change":
        event["outcome"] = item.get("status") or "completed"
        if event["outcome"] not in {"completed", "ok"}:
            detail["category"] = TOOL_FAILURE
            trace.run.failed_calls += 1
    elif item_type == "error":
        event["outcome"] = "warning"
    else:
        event["outcome"] = item.get("status") or "completed"
        if item_type in {"agent_message", "reasoning"}:
            event["output_fp"] = fingerprint(item.get("text"))


def midway_codex_run(episode_dir: Path, condition: str) -> Trace:
    path = Path(episode_dir) / f"{condition}.json"
    payload = _load_json(path)
    if payload is None:
        raise TraceError(f"{path} is missing")
    result = payload["result"]
    run = Run(run_id=_midway_run_id("codex_baseline_v1", condition, episode_dir.name), source="midway-codex",
              actor="codex", condition=condition, study="midway", task_id=episode_dir.name, replicate=1, attempt=1,
              status=result.get("status"), accepted=True, artifact=_rel(path))
    trace = Trace(run)
    codex_events(trace, Path(episode_dir) / f"{condition}_artifacts" / "events.jsonl")
    plan = result.get("codex_final") or result.get("plan")
    _plan_events(trace, plan, _rel(path))
    run.agent_seconds = result.get("seconds") or (payload.get("score") or {}).get("wall_clock_seconds")
    run.llm_calls = None
    return trace


def final_codex_run(logs_dir: Path, *, run: Run) -> Trace:
    logs_dir = Path(logs_dir)
    trace = Trace(run)
    events = next((logs_dir / name for name in ("codex_events.jsonl", "events.jsonl") if (logs_dir / name).is_file()), None)
    if events is None:
        trace.add("model", "events_missing", source=(_rel(logs_dir), None), actor="harness", outcome="missing")
    else:
        codex_events(trace, events)
    final = _load_json(logs_dir / "codex_final.json")
    _plan_events(trace, final, _rel(logs_dir / "codex_final.json"))
    return trace


# ------------------------------------------------------------------------------------- comparators and static

def comparator_run(trace_path: Path, *, run: Run, report_path: Path | None = None) -> Trace:
    """ci-rules / gx-only stage traces (already in trace-event shape; run_id is filled here)."""

    trace = Trace(run)
    artifact = _rel(trace_path)
    times: list[float] = []
    for line, event in read_jsonl(trace_path):
        if event is None:
            run.unknown_events += 1
            trace.add("setup", "unknown", source=(artifact, line), detail={"native_type": "malformed_line"})
            continue
        fields = {key: event.get(key) for key in ("native_turn", "call_id", "tool", "rule", "asset", "evidence_id",
                                                    "input_fp", "output_fp", "outcome", "error", "t_start", "t_end")}
        detail = dict(event.get("detail") or {})
        activity = PHASE_CATEGORY.get(event.get("phase"))
        if activity:
            detail["activity"] = activity
        if event.get("outcome") == "error":
            detail["category"] = TOOL_FAILURE
            run.failed_calls += 1
        phase = event.get("phase") if event.get("phase") in PHASE_CATEGORY else "setup"
        if phase != event.get("phase"):
            detail["native_phase"] = event.get("phase")
        trace.add(phase, event.get("action") or "unknown", source=(artifact, line), actor=event.get("actor") or run.actor,
                  detail=detail or None, **fields)
        run.steps += 1
        for key in ("t_start", "t_end"):
            if isinstance(event.get(key), (int, float)):
                times.append(float(event[key]))
    if times:
        run.t_start, run.t_end = min(times), max(times)
    report = _load_json(report_path) if report_path else None
    if report:
        usage = report.get("usage") or {}
        run.llm_calls = usage.get("llm_calls", 0)
        run.status = run.status or "completed"
    else:
        run.llm_calls = 0
    run.model_turns = None
    run.turn_unit = None
    return trace


def midway_static_run(episode_dir: Path) -> Trace:
    path = Path(episode_dir) / "static.json"
    result = (_load_json(path) or {})["result"]
    run = Run(run_id=_midway_run_id(episode_dir.parent.name, "static", episode_dir.name), source="midway-static",
              actor="ci", condition="static", study="midway", task_id=episode_dir.name, replicate=1, attempt=1,
              status=result.get("status"), accepted=True, artifact=_rel(path), llm_calls=0)
    trace = Trace(run)
    for item in result.get("evidence") or []:
        trace.add("retrieval", "collect_evidence", source=(_rel(path), None), tool=item.get("kind"), asset=item.get("asset"),
                  evidence_id=item.get("id"), outcome="ok", detail={"activity": "inspect"})
        run.steps += 1
    for check in result.get("verification") or []:
        trace.add("verification", "dbt_test", source=(_rel(path), None), tool="dbt", outcome="ran" if check.get("dbt_tests_ran") else "not_run",
                  detail={"activity": "verify", "failed_assets": check.get("failed_assets")})
        run.steps += 1
    _plan_events(trace, result.get("plan"), _rel(path))
    run.agent_seconds = result.get("seconds")
    run.model_turns = None
    run.llm_calls = (result.get("usage") or {}).get("calls", 0)
    return trace


# ------------------------------------------------------------------------------------- harbor trials

HARBOR_PHASES = (("environment_setup", "setup", "environment_setup"), ("agent_setup", "setup", "agent_setup"),
                 ("agent_execution", "model", "agent_phase"), ("verifier", "verification", "verifier"))


def harbor_trial(trial_dir: Path, *, condition: str | None = None, replicate: int | None = None,
                 attempt: int | None = None) -> Trace:
    """One Harbor trial dir: result.json timings/exception, run_record.json, and the arm's trusted logs."""

    trial_dir = Path(trial_dir)
    result = _load_json(trial_dir / "result.json") or {}
    record = _load_json(trial_dir / "run_record.json")
    trusted = trial_dir / "trusted"
    if not trusted.is_dir():
        trusted = trial_dir / "agent" / "trusted"
    harness = _load_json(trusted / "harness.json") or {}
    key = (record or {}).get("run_key") or harness.get("run_key")
    condition = condition or (key or {}).get("condition") or harness.get("condition") or "unknown"
    run_id = (record or {}).get("run_id") or (records.run_id(key) if _valid_key(key) else
                                             records.sha256_of({"trial": _rel(trial_dir)})[:16])
    actor = _actor_for(condition)
    run = Run(run_id=run_id, source="harbor", actor=actor, condition=condition, study=(key or {}).get("study", records.STUDY),
              project=(key or {}).get("project"), task_id=(key or {}).get("task_id") or result.get("task_name"),
              replicate=(key or {}).get("replicate", replicate), attempt=(key or {}).get("attempt", attempt),
              run_key=key, status=(record or {}).get("status") or harness.get("status"),
              accepted=(record or {}).get("accepted"), artifact=_rel(trial_dir))
    if actor == "steward":
        logs = next((path for path in (trusted / "steward", trusted, trial_dir / "agent")
                     if (path / "transcript.jsonl").is_file()), None)
        if logs is not None:
            trace = final_steward_run(logs, run=run)
        else:
            trace = Trace(run)
            legacy = _load_json(trusted / "steward_transcript.json")
            if isinstance(legacy, list):
                _steward_transcript(trace, legacy, _rel(trusted / "steward_transcript.json"))
            else:
                trace.add("model", "transcript_missing", source=(_rel(trial_dir), None), actor="harness", outcome="missing")
    elif actor == "codex":
        trace = final_codex_run(trusted, run=run)
    elif actor in {"ci", "gx"}:
        trace_path = trusted / "comparator_trace.jsonl"
        trace = comparator_run(trace_path, run=run, report_path=trusted / "comparator_report.json") if trace_path.is_file() else Trace(run)
    else:
        trace = Trace(run)
    starts, ends = [], []
    for key_name, phase, action in HARBOR_PHASES:
        timing = result.get(key_name) or {}
        start, end = epoch(timing.get("started_at")), epoch(timing.get("finished_at"))
        if not timing:
            continue
        trace.add(phase, action, source=(_rel(trial_dir / "result.json"), None), actor="verifier" if key_name == "verifier" else "harness",
                  outcome="completed" if end is not None else "incomplete", t_start=start, t_end=end)
        if key_name == "agent_execution" and start is not None and end is not None:
            run.agent_seconds = round(end - start, 3)
        starts += [start] if start is not None else []
        ends += [end] if end is not None else []
    exception = result.get("exception_info")
    if exception:
        trace.add("verification", "trial_exception", source=(_rel(trial_dir / "result.json"), None), actor="harness",
                  outcome=exception.get("exception_type"), error=str(exception.get("exception_message"))[:500],
                  detail={"category": HARNESS_WARNING})
        run.harness_warnings += 1
    verifier = result.get("verifier_result") or {}
    if verifier:
        trace.add("verification", "reward", source=(_rel(trial_dir / "result.json"), None), actor="verifier",
                  outcome=str((verifier.get("rewards") or {}).get("reward")))
    if starts:
        run.t_start = min(starts)
    if ends:
        run.t_end = max(ends)
    usage = harness.get("usage") or {}
    if run.llm_calls is None and actor in {"steward", "codex"}:
        run.llm_calls = usage.get("calls")
    return trace


def _valid_key(key: Any) -> bool:
    if not isinstance(key, dict):
        return False
    try:
        records.validate_run_key(key)
    except records.RecordError:
        return False
    return True


def _actor_for(condition: str) -> str:
    if condition.startswith("steward"):
        return "steward"
    if condition.startswith("codex"):
        return "codex"
    if condition == "ci-rules":
        return "ci"
    if condition == "gx-only":
        return "gx"
    return "harness"


# ------------------------------------------------------------------------------------- collections

def midway_traces(results_root: Path = RESULTS) -> list[Trace]:
    traces = [midway_steward_run(path.parent) for path in sorted((results_root / MIDWAY_STEWARD.name).glob("*/steward.json"))]
    for condition in ("codex-matched", "codex-frontier"):
        traces += [midway_codex_run(path.parent, condition)
                   for path in sorted((results_root / MIDWAY_CODEX.name).glob(f"*/{condition}.json"))]
    traces += [midway_static_run(path.parent) for path in sorted((results_root / MIDWAY_STATIC.name).glob("*/static.json"))]
    return traces


def midway_reconciliation(traces: Iterable[Trace] | None = None) -> dict[str, int]:
    traces = list(traces if traces is not None else midway_traces())
    steward = [trace.run for trace in traces if trace.run.source == "midway-steward"]
    codex = [trace.run for trace in traces if trace.run.source == "midway-codex"]
    return {
        "steward_runs": len(steward),
        "steward_replies": sum(run.model_turns or 0 for run in steward),
        "steward_tool_calls": sum(run.tool_calls for run in steward),
        "steward_preloaded": sum(run.preloaded_items or 0 for run in steward),
        "steward_cited_preloaded": sum(run.cited_preloaded or 0 for run in steward),
        "codex_runs": len(codex),
        "codex_cli_turns": sum(run.model_turns or 0 for run in codex),
        "codex_shell_calls": sum(run.shell_calls for run in codex),
    }


def slot_attempts(runs: Iterable[Run]) -> dict[tuple[Any, ...], list[Run]]:
    """Group run rows by slot (everything in the run key but attempt); attempts stay separate rows."""

    slots: dict[tuple[Any, ...], list[Run]] = defaultdict(list)
    for run in runs:
        key = run.run_key or {}
        slot = (run.study, run.project, run.task_id, key.get("task_revision"), run.condition, run.replicate)
        slots[slot].append(run)
    return {slot: sorted(items, key=lambda item: item.attempt or 0) for slot, items in slots.items()}


def validate_events(traces: Iterable[Trace]) -> int:
    count = 0
    for trace in traces:
        for event in trace.events:
            records.validate("trace_event", event)
            count += 1
    return count


# ------------------------------------------------------------------------------------- exports

def _call_events(trace: Trace) -> Iterator[dict[str, Any]]:
    for event in trace.events:
        if event_category(event) is not None:
            yield event


def activity_rows(traces: Iterable[Trace]) -> list[dict[str, Any]]:
    """Count and share of calls/steps per category, by condition and actor; failed calls included."""

    counts: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for trace in traces:
        for event in _call_events(trace):
            group = (trace.run.condition, trace.run.actor, "deterministic" if trace.run.actor in {"ci", "gx"} else "agent")
            category = event_category(event)
            counts[group][category] += 1
            if (event.get("detail") or {}).get("category") == TOOL_FAILURE:
                counts[group]["failed:" + category] += 1
    rows = []
    for (condition, actor, panel), counter in sorted(counts.items()):
        total = sum(counter[category] for category in CATEGORIES)
        for category in CATEGORIES:
            rows.append({"condition": condition, "actor": actor, "panel": panel, "category": category,
                         "count": counter[category], "failed": counter["failed:" + category], "total": total,
                         "share": round(counter[category] / total, 6) if total else None})
    return rows


def popularity_rows(traces: Iterable[Trace]) -> list[dict[str, Any]]:
    """Tool / shell-pattern / rule / expectation popularity, each pattern counted once per invocation."""

    counts: Counter = Counter()
    invocations: Counter = Counter()
    runs_with: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for trace in traces:
        run = trace.run
        for event in trace.events:
            panel_items: list[tuple[str, str]] = []
            if event["action"] == "tool_call" and event["tool"]:
                panel_items = [("steward_tool", event["tool"])]
            elif event["action"] == "shell_call":
                panel_items = [("shell_pattern", pattern) for pattern in (event.get("detail") or {}).get("patterns", [])]
            elif event["action"] == "file_change":
                panel_items = [("shell_pattern", "apply_patch (file_change)")]
            elif event["actor"] == "ci" and event["rule"]:
                panel_items = [("ci_rule", event["rule"])]
            elif event["actor"] == "gx" and event["action"] == "gx_expectation" and event["rule"]:
                panel_items = [("gx_expectation", event["rule"])]
            if event["action"] in {"tool_call", "shell_call", "file_change"} or panel_items:
                invocations[(run.condition, panel_items[0][0] if panel_items else "steward_tool")] += 1
            for panel, name in set(panel_items):
                counts[(run.condition, panel, name)] += 1
                runs_with[(run.condition, panel, name)].add(run.run_id)
    rows = []
    for (condition, panel, name), count in sorted(counts.items()):
        total = invocations[(condition, panel)]
        rows.append({"condition": condition, "panel": panel, "pattern": name, "invocations_with_pattern": count,
                     "invocations": total, "share_of_invocations": round(count / total, 6) if total else None,
                     "runs_with_pattern": len(runs_with[(condition, panel, name)])})
    return rows


SUMMARY_METRICS = ("model_turns", "tool_calls", "shell_calls", "steps", "failed_calls", "repairs", "protocol_errors",
                   "llm_calls", "preloaded_items", "fetched_items", "cited_items", "assets_read", "findings",
                   "wall_seconds", "repeated_inputs", "calls_to_first_finding")


def _repeated_inputs(trace: Trace) -> int:
    seen: Counter = Counter()
    for event in trace.events:
        if event["action"] in {"tool_call", "shell_call"} and event["input_fp"]:
            seen[(event["tool"], event["input_fp"])] += 1
    return sum(count - 1 for count in seen.values() if count > 1)


def run_rows(traces: Iterable[Trace]) -> list[dict[str, Any]]:
    rows = []
    for trace in traces:
        run = trace.run
        row = {key: value for key, value in asdict(run).items() if key != "run_key"}
        row["task_revision"] = (run.run_key or {}).get("task_revision")
        row["input_hash"] = (run.run_key or {}).get("input_hash")
        row["wall_seconds"] = run.wall_seconds
        row["repeated_inputs"] = _repeated_inputs(trace)
        row["calls_to_first_finding"] = None
        row["agent_turns"] = "N/A" if run.turn_unit is None else run.model_turns
        rows.append(row)
    return rows


def coverage_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """n available / n eligible per condition and summary metric (null values are unavailable)."""

    out = []
    by_condition: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_condition[row["condition"]].append(row)
    for condition, items in sorted(by_condition.items()):
        for metric in SUMMARY_METRICS:
            eligible = [row for row in items if not (metric == "model_turns" and row["turn_unit"] is None)]
            available = [row[metric] for row in eligible if row.get(metric) is not None]
            out.append({"condition": condition, "metric": metric, "n_available": len(available),
                        "n_eligible": len(eligible),
                        "mean": round(sum(available) / len(available), 6) if available else None,
                        "sum": round(sum(available), 6) if available else None})
    return out


def event_rows(traces: Iterable[Trace]) -> Iterator[dict[str, Any]]:
    for trace in traces:
        for event in trace.events:
            detail = event.get("detail") or {}
            yield {**{key: value for key, value in event.items() if key not in {"source", "detail"}},
                   "condition": trace.run.condition, "source_artifact": event["source"]["artifact"],
                   "source_line": event["source"]["line"], "category": detail.get("category"),
                   "activity": event_category(event)}


def _write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    rows = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: ("" if value is None else value) for key, value in row.items()})
    return len(rows)


def export(traces: Sequence[Trace], out_dir: Path) -> dict[str, int]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = run_rows(traces)
    counts = {
        "runs.csv": _write_csv(out_dir / "runs.csv", runs),
        "events.csv": _write_csv(out_dir / "events.csv", event_rows(traces)),
        "activity_share.csv": _write_csv(out_dir / "activity_share.csv", activity_rows(traces)),
        "popularity.csv": _write_csv(out_dir / "popularity.csv", popularity_rows(traces)),
        "run_summary_coverage.csv": _write_csv(out_dir / "run_summary_coverage.csv", coverage_rows(runs)),
    }
    with (out_dir / "events.jsonl").open("w", encoding="utf-8") as handle:
        for trace in traces:
            for event in trace.events:
                handle.write(json.dumps(event, sort_keys=True) + "\n")
    counts["events.jsonl"] = sum(len(trace.events) for trace in traces)
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Normalize run traces into run/event tables and figure CSVs.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("reconcile-midway", help="check the saved midway pilot reconciles to the known counts")
    exp = sub.add_parser("export", help="write runs/events/activity/popularity/coverage CSVs")
    exp.add_argument("--midway", action="store_true", help="include the saved midway runs")
    exp.add_argument("--trial", action="append", type=Path, default=[], help="Harbor trial directory (repeatable)")
    exp.add_argument("--trials-root", type=Path, help="directory whose subdirectories with result.json are trials")
    exp.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "reconcile-midway":
        traces = midway_traces()
        counts = midway_reconciliation(traces)
        events = validate_events(traces)
        mismatches = {key: (counts[key], value) for key, value in MIDWAY_EXPECTED.items() if counts[key] != value}
        print(json.dumps({**counts, "events_validated": events, "mismatches": mismatches}, indent=2))
        return 1 if mismatches else 0
    traces = midway_traces() if args.midway else []
    trial_dirs = list(args.trial)
    if args.trials_root:
        trial_dirs += sorted(path.parent for path in args.trials_root.rglob("result.json") if path.parent != args.trials_root)
    traces += [harbor_trial(path) for path in trial_dirs]
    validate_events(traces)
    print(json.dumps(export(traces, args.out), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
