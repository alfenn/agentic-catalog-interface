"""Host-only, single-attempt Responses relay for the Codex arms.

The launcher starts one relay per attempt (``attempt_relay``). The real OpenRouter key is read
from the launcher's own process environment per forwarded request and only ever placed in the
upstream TLS request; the container gets a per-attempt relay token that is useless upstream.
Each forwarded request is one ledger turn (``TurnLedger``). For every forwarded turn the relay also
records the model-facing context it carried (``context_metrics``): which tool results are new on that turn,
the call that produced each, and the provider's token usage, so per-result cost can be priced offline. An
optional payload log keeps the exact forwarded input items, appended as deltas, with the relay token redacted.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import secrets
import ssl
import threading
import traceback
from contextlib import contextmanager
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Lock
from time import monotonic

from catalog_steward.harbor import codex, codex_mock

UPSTREAM_HOST = "openrouter.ai"
UPSTREAM_ROUTE = "/api/v1/responses"
KEY_ENV = "OPENROUTER_API_KEY"
LOOPBACK = "127.0.0.1"
WILDCARD_BINDS = frozenset({"0.0.0.0", "::", ""})
LITE_NAMESPACES = frozenset({"functions", "clock", "collaboration"})
LITE_FUNCTIONS = frozenset({
    "wait", "request_user_input", "request_user_input_async", "sleep", "followup_task", "interrupt_agent",
    "list_agents", "send_message", "spawn_agent", "wait_agent",
})
LOCAL_FUNCTIONS = frozenset({"exec_command", "write_stdin", "apply_patch", "update_plan"}) | LITE_FUNCTIONS
LOCAL_CUSTOM = frozenset({"apply_patch", "exec"})
REQUEST_FIELDS = frozenset({
    "model", "stream", "store", "instructions", "input", "tools", "tool_choice", "parallel_tool_calls",
    "reasoning", "include", "text", "max_output_tokens", "prompt_cache_key", "client_metadata",
})
DROPPED_FIELDS = ("prompt_cache_key", "client_metadata")
MAX_EVENT = 2 * 1024 * 1024
MAX_STREAM = 16 * 1024 * 1024
CALL_TYPES = frozenset({"function_call", "custom_tool_call"})
OUTPUT_TYPES = frozenset({"function_call_output", "custom_tool_call_output"})
USAGE_FIELDS = (
    ("input_tokens", ("input_tokens",)), ("cached_input_tokens", ("input_tokens_details", "cached_tokens")),
    ("output_tokens", ("output_tokens",)), ("reasoning_output_tokens", ("output_tokens_details", "reasoning_tokens")),
)
EVENTS = frozenset({
    "response.created", "response.in_progress", "response.completed", "response.output_item.added",
    "response.output_item.done", "response.content_part.added", "response.content_part.done",
    "response.output_text.delta", "response.output_text.done", "response.refusal.delta", "response.refusal.done",
    "response.function_call_arguments.delta", "response.function_call_arguments.done",
    "response.custom_tool_call_input.delta", "response.custom_tool_call_input.done",
    "response.reasoning_summary_part.added", "response.reasoning_summary_part.done",
    "response.reasoning_summary_text.delta", "response.reasoning_summary_text.done",
    "response.reasoning_text.delta", "response.reasoning_text.done",
})


class BadRequest(ValueError):
    pass


class UpstreamFailure(Exception):
    pass


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise BadRequest
        result[key] = value
    return result


def _invalid_constant(_):
    raise BadRequest


def _loads(data, *, parse_float=float):
    return json.loads(data, object_pairs_hook=_object, parse_constant=_invalid_constant, parse_float=parse_float)


def _local_tool(tool, *, namespaced=False):
    if not isinstance(tool, dict):
        return False
    if tool.get("type") == "function":
        return (tool.get("name") in (LITE_FUNCTIONS if namespaced else LOCAL_FUNCTIONS)
                and tool.keys() <= {"type", "name", "description", "parameters", "strict"}
                and isinstance(tool.get("parameters"), dict))
    return (tool.get("type") == "custom" and tool.get("name") in LOCAL_CUSTOM
            and tool.keys() <= {"type", "name", "description", "format"})


def _lite_tools(item):
    """The `additional_tools` input item Codex sends for catalog models flagged `use_responses_lite`."""
    tools = item.get("tools")
    return (item.keys() <= {"type", "id", "role", "tools"} and item.get("role") == "developer"
            and isinstance(tools, list) and bool(tools)
            and all(isinstance(space, dict) and space.get("type") == "namespace"
                    and space.get("name") in LITE_NAMESPACES and space.keys() <= {"type", "name", "description", "tools"}
                    and isinstance(space.get("tools"), list)
                    and all(_local_tool(tool, namespaced=True) for tool in space["tools"])
                    for space in tools))


def _lite_exec(inputs):
    return any(isinstance(item, dict) and item.get("type") == "additional_tools" and _lite_tools(item)
               and any(tool.get("type") == "custom" and tool.get("name") == "exec"
                       for space in item["tools"] if space["name"] == "functions" for tool in space["tools"])
               for item in inputs)


def _item_hash(item) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _output_text(output) -> str:
    return output if isinstance(output, str) else "".join(part["text"] for part in output)


def _usage(usage) -> dict[str, int] | None:
    """Provider token counts from a ``response.completed`` usage object (missing fields omitted)."""
    if not isinstance(usage, dict):
        return None
    result = {}
    for name, path in USAGE_FIELDS:
        value = usage
        for key in path:
            value = value.get(key) if isinstance(value, dict) else None
        if type(value) is int and value >= 0:
            result[name] = value
    return result


def context_metrics(payload: dict, seen: dict[str, int]) -> dict:
    """Describe the tool results one forwarded request carries; ``seen`` maps call_id to first-turn ordinal.

    Codex sends the whole history each turn (``store=false``), so a result is *new* on the first request that
    carries it and *resent* afterwards. Sizes are characters and UTF-8 bytes; tokens are left to analysis.
    """
    inputs = payload.get("input") or []
    calls = {item.get("call_id"): item for item in inputs if isinstance(item, dict) and item.get("type") in CALL_TYPES}
    new, resent_chars, outputs, output_chars = [], 0, 0, 0
    for item in inputs:
        if not isinstance(item, dict) or item.get("type") not in OUTPUT_TYPES:
            continue
        text = _output_text(item["output"])
        outputs += 1
        output_chars += len(text)
        call_id = item.get("call_id")
        if call_id in seen:
            resent_chars += len(text)
            continue
        seen[call_id] = len(seen) + 1
        call = calls.get(call_id) or {}
        arguments = call.get("arguments", call.get("input"))
        new.append({
            "ordinal": seen[call_id], "call_id": call_id, "type": item["type"],
            "name": call.get("name", item.get("name")), "namespace": call.get("namespace"),
            "call_chars": len(arguments) if isinstance(arguments, str) else None,
            "output_chars": len(text), "output_bytes": len(text.encode()),
            "output_sha256": hashlib.sha256(text.encode()).hexdigest(),
        })
    return {
        "input_items": len(inputs), "instructions_chars": len(payload.get("instructions") or ""),
        "tool_outputs": outputs, "tool_output_chars": output_chars,
        "new_tool_outputs": new, "resent_tool_output_chars": resent_chars,
    }


def _output_ok(output):
    return isinstance(output, str) or (isinstance(output, list) and all(
        isinstance(part, dict) and part.get("type") == "input_text" and part.keys() <= {"type", "text"}
        and isinstance(part.get("text"), str) for part in output))


def _local_item(item):
    if not isinstance(item, dict):
        return False
    kind = item.get("type")
    if kind == "message" or (kind is None and "role" in item):
        if item.get("role") not in ("system", "developer", "user", "assistant"):
            return False
        if not item.keys() <= {"type", "role", "content", "id", "status", "phase"}:
            return False
        content = item.get("content")
        return isinstance(content, str) or (isinstance(content, list) and all(
            isinstance(part, dict) and part.get("type") in ("input_text", "output_text", "refusal")
            and part.keys() <= {"type", "text", "annotations", "refusal", "logprobs"}
            and (isinstance(part.get("text"), str) or isinstance(part.get("refusal"), str))
            and not part.get("annotations") and not part.get("logprobs")
            for part in content
        ))
    if kind == "reasoning":
        return (item.keys() <= {"type", "id", "status", "summary", "content", "encrypted_content"}
                and all(isinstance(part, dict) and part.get("type") in ("summary_text", "reasoning_text")
                        and part.keys() <= {"type", "text"} and isinstance(part.get("text"), str)
                        for key in ("summary", "content") for part in (item.get(key) or [])))
    if kind == "additional_tools":
        return _lite_tools(item)
    if kind in ("function_call", "custom_tool_call"):
        field = "arguments" if kind == "function_call" else "input"
        return (item.keys() <= {"type", "name", field, "call_id", "id", "status", "namespace"}
                and item.get("namespace") in (None, *LITE_NAMESPACES)
                and (item.get("name") in LOCAL_FUNCTIONS if kind == "function_call" else item.get("name") in LOCAL_CUSTOM)
                and isinstance(item.get(field), str))
    return (kind in ("function_call_output", "custom_tool_call_output")
            and item.keys() <= {"type", "call_id", "id", "status", "output", "name"}
            and _output_ok(item.get("output")))


class Relay:
    """One configured Codex arm and one request window for a single accepted launcher attempt.

    The trusted host supplies the only key reader. Reserve/settle callbacks are synchronous
    and must not inspect client data. Settle receives None on any unconfirmed provider cost.
    """

    def __init__(
        self, condition: str, *, read_key: Callable[[], str],
        reserve_turn: Callable[[], bool], settle_turn: Callable[[Decimal | None], None],
        max_requests: int, max_output_tokens: int, token: str | None = None,
        record_turn: Callable[[dict], None] | None = None, payload_log: Path | None = None,
    ):
        arm = codex.CONDITIONS[condition]
        if type(max_requests) is not int or not 1 <= max_requests <= 64:
            raise ValueError("expected 1–64 requests per attempt")
        if type(max_output_tokens) is not int or not 1 <= max_output_tokens <= 32_768:
            raise ValueError("expected a bounded output token cap")
        self.model, self.effort = arm["model"], arm["effort"]
        self._schema = _loads(codex.output_schema_path().read_bytes())
        self._read_key = read_key
        self._reserve_turn, self._settle_turn = reserve_turn, settle_turn
        self._left, self._output_max = max_requests, max_output_tokens
        self._active = Lock()
        self._token = token
        self._record_turn, self._payload_log = record_turn, payload_log
        self._seen: dict[str, int] = {}
        self._sent: list[str] = []
        self._instructions: str | None = None
        self._turn = 0
        self.diagnostics: list[str] = []

    def _payload(self, data: bytes) -> bytes:
        payload = _loads(data)
        if not isinstance(payload, dict) or not payload.keys() <= REQUEST_FIELDS:
            raise BadRequest
        if payload.get("model") != self.model or payload.get("stream") is not True:
            raise BadRequest
        reason = payload.get("reasoning")
        if (not isinstance(reason, dict) or reason.get("effort") != self.effort
                or not reason.keys() <= {"effort", "summary", "context"}
                or reason.get("context") not in (None, "all_turns", "current_turn")
                or reason.get("summary") not in (None, "auto", "concise", "detailed", "none")):
            raise BadRequest
        if (payload.get("store", False) is not False
                or payload.get("tool_choice", "auto") not in ("auto", "none", "required")
                or type(payload.get("parallel_tool_calls", False)) is not bool
                or payload.get("include", []) not in ([], ["reasoning.encrypted_content"])
                or not isinstance(payload.get("instructions", ""), str)):
            raise BadRequest
        tools, inputs = payload.get("tools"), payload.get("input")
        tools = tools if tools is not None else []
        if (not isinstance(tools, list) or not isinstance(inputs, list) or not all(_local_item(item) for item in inputs)
                or not all(_local_tool(tool) for tool in tools)
                or len({tool["name"] for tool in tools}) != len(tools)
                or not (codex_mock.advertises_exec(tools) or _lite_exec(inputs))):
            raise BadRequest
        if not isinstance(payload.get("client_metadata", {}), dict):
            raise BadRequest
        output = payload.get("max_output_tokens", self._output_max)
        if type(output) is not int or not 1 <= output <= self._output_max:
            raise BadRequest
        text = payload.get("text")
        if not isinstance(text, dict) or not text.keys() <= {"format", "verbosity"}:
            raise BadRequest
        fmt = text.get("format")
        if (not isinstance(fmt, dict) or fmt.get("type") != "json_schema" or fmt.get("strict") is not True
                or not fmt.keys() <= {"type", "name", "strict", "schema"} or fmt.get("schema") != self._schema):
            raise BadRequest
        if not isinstance(payload.get("prompt_cache_key", ""), str):
            raise BadRequest
        for name in DROPPED_FIELDS:
            payload.pop(name, None)
        payload.update(model=f"openai/{self.model}", store=False, max_output_tokens=output)
        return json.dumps(payload, allow_nan=False, ensure_ascii=True).encode()

    def dispatch(self, method, path, headers, data, start, emit) -> None:
        """Send safe local status with `start(status)`; `emit(bytes)` streams SSE frames."""
        def header(name):
            return next((value for key, value in headers.items() if key.lower() == name), None)

        if (method, path) != ("POST", codex_mock.MOCK_ROUTE):
            return start(404)
        if any(header(name) is not None for name in ("proxy-authorization", "transfer-encoding",
                                                     "content-encoding", "upgrade", "expect")):
            return start(403)
        presented = header("authorization")
        if self._token is None:
            if presented is not None:
                return start(403)
        elif not isinstance(presented, str) or not secrets.compare_digest(presented.encode(), f"Bearer {self._token}".encode()):
            return start(403)
        if len(data) > codex_mock.MAX_REQUEST:
            return start(413)
        if (header("content-type") or "").partition(";")[0].strip().lower() != "application/json":
            return start(415)
        try:
            body = self._payload(data)
        except (ValueError, TypeError, RecursionError) as exc:
            self._note("request", exc)
            return start(422)
        if not self._active.acquire(blocking=False):
            return start(429)
        try:
            if not self._left:
                return start(429)
            self._left -= 1
            try:
                key = self._read_key()
                if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,256}", key):
                    return start(503)
                if not self._reserve_turn():
                    return start(429)
            except Exception:
                return start(503)
            self._turn += 1
            try:
                context = self._observe(body)
            except Exception as exc:
                self._note("context", exc)
                context = None
            self._forward(body, key, start, emit, context)
        finally:
            self._active.release()

    def _observe(self, body: bytes) -> dict:
        """Context metrics for this turn and, when configured, append its forwarded input delta to the log."""
        payload = json.loads(body)
        context = {"request_bytes": len(body), **context_metrics(payload, self._seen)}
        if self._payload_log is None:
            return context
        try:
            inputs = payload.get("input") or []
            hashes = [_item_hash(item) for item in inputs]
            kept = len(self._sent) if hashes[:len(self._sent)] == self._sent else 0
            instructions = payload.get("instructions") or ""
            entry = {"turn": self._turn, "prefix_items_kept": kept, "items": inputs[kept:]}
            if instructions != self._instructions:
                entry["instructions"] = instructions
            self._sent, self._instructions = hashes, instructions
            line = json.dumps(entry, ensure_ascii=False, sort_keys=True)
            if self._token:
                line = line.replace(self._token, "[relay-token]")
            with self._payload_log.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except Exception as exc:
            self._note("payload_log", exc)
        return context

    def _note(self, stage, exc):
        """Record where a request or stream was refused (code line and event name only, never content)."""
        line = traceback.extract_tb(exc.__traceback__)[-1].lineno if exc.__traceback__ else 0
        self.diagnostics.append(f"{stage}:{type(exc).__name__}:line{line}" + (f":{exc.args[0]}" if exc.args and isinstance(exc.args[0], str) and re.fullmatch(r"[a-z_.:0-9]{1,80}", exc.args[0]) else ""))

    def _forward(self, body, key, start, emit, context=None):
        cost, usage, started = None, None, False
        connection = None
        try:
            deadline = monotonic() + 120
            connection = http.client.HTTPSConnection(UPSTREAM_HOST, 443, timeout=15, context=ssl.create_default_context())
            connection.request("POST", UPSTREAM_ROUTE, body=body, headers={
                "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "text/event-stream",
            })
            response = connection.getresponse()
            if (response.status != 200 or (response.getheader("Content-Type") or "").split(";")[0] != "text/event-stream"
                    or response.getheader("Content-Encoding") not in (None, "identity")):
                raise UpstreamFailure
            started = True
            start(200)
            for frame, event in _frames(response, deadline, key, f"openai/{self.model}"):
                completed = event.get("type") == "response.completed"
                if completed:
                    raw = event.get("response", {}).get("usage", {})
                    usage = _usage(raw)
                    amount = raw.get("cost") if isinstance(raw, dict) else None
                    if (type(amount) in (int, Decimal, str) and len(str(amount)) <= 64
                            and re.fullmatch(r"\d+(\.\d+)?([eE][+-]?\d+)?", str(amount))):
                        parsed = Decimal(str(amount))
                        if parsed.is_finite() and 0 <= parsed <= 1_000:
                            cost = parsed
                emit(frame)
                if completed:
                    break
        except Exception as exc:
            self._note("stream" if started else "upstream", exc)
            if not started:
                start(502)
        finally:
            try:
                if connection is not None:
                    connection.close()
            finally:
                if self._record_turn is not None and context is not None:
                    try:
                        self._record_turn({**context, "usage": usage})
                    except Exception as exc:
                        self._note("record_turn", exc)
                try:
                    self._settle_turn(cost)
                except Exception:
                    self._left = 0


def _frames(response, deadline, key, model):
    buffer = b""
    total = 0
    while monotonic() < deadline:
        chunk = response.read1(16_384)
        if not chunk:
            return
        buffer += chunk
        total += len(chunk)
        if total > MAX_STREAM:
            raise UpstreamFailure
        while match := re.search(rb"\r?\n\r?\n", buffer):
            frame, buffer = buffer[:match.end()], buffer[match.end():]
            if len(frame) > MAX_EVENT or key.encode() in frame:
                raise UpstreamFailure
            lines = frame.splitlines()
            data = b"\n".join(line[5:].lstrip(b" ") for line in lines if line.startswith(b"data:"))
            if not data:
                continue
            value = _loads(data, parse_float=Decimal)
            if key in json.dumps(value, ensure_ascii=False, default=str):
                raise UpstreamFailure
            event = value.get("type") if isinstance(value, dict) else None
            event_names = [line[6:].strip() for line in lines if line.startswith(b"event:")]
            if not isinstance(event, str) or event not in EVENTS or event_names not in ([], [event.encode()]):
                raise UpstreamFailure(f"event:{event}" if isinstance(event, str) and re.fullmatch(r"[a-z_.]{1,60}", event) else "event")
            if "item" in value and not _local_item(value["item"]):
                raise UpstreamFailure
            if "response" in value:
                output = value["response"].get("output", [])
                if (value["response"].get("model", model) != model or not isinstance(output, list)
                        or not all(_local_item(item) for item in output)):
                    raise UpstreamFailure
            yield frame, value
        if len(buffer) > MAX_EVENT:
            raise UpstreamFailure


def loopback_server(relay: Relay, port: int = 0, host: str = LOOPBACK) -> HTTPServer:
    """Construct the host listener; anything wider than loopback requires the relay token check."""
    if host in WILDCARD_BINDS and relay._token is None:
        raise ValueError("refusing a wildcard relay bind without a per-attempt token")
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *_):
            pass

        def _start(self, status):
            self.send_response_only(status)
            self.send_header("Connection", "close")
            if status == 200:
                self.send_header("Content-Type", "text/event-stream")
            else:
                self.send_header("Content-Length", "0")
            self.end_headers()

        def handle_expect_100(self):
            self._start(403)
            return False

        def do_POST(self):
            sizes = self.headers.get_all("Content-Length", [])
            if self.headers.get("Transfer-Encoding") is not None or len(sizes) != 1 or not sizes[0].isdecimal():
                return self._start(400)
            size = int(sizes[0]) if len(sizes[0]) <= 10 else codex_mock.MAX_REQUEST + 1
            if size > codex_mock.MAX_REQUEST:
                return self._start(413)
            data = self.rfile.read(size)
            if len(data) != size:
                return self._start(400)
            relay.dispatch(self.command, self.path, self.headers, data, self._start, self.wfile.write)

        def send_error(self, code, message=None, explain=None):
            self._start(404)

    class QuietServer(HTTPServer):
        def handle_error(self, request, client_address):
            pass

    return QuietServer((host, port), Handler)


def host_key() -> str:
    """The OpenRouter key from the launcher's own environment, read at forward time."""
    return os.environ[KEY_ENV]


class TurnLedger:
    """Per-turn reservations for one Codex attempt: ``<attempt_id>/turn-NN`` rows in a shared budget.

    ``open`` pre-reserves the first turn so an attempt that cannot afford one request never starts.
    Receipts keep only the turn number and provider cost, never stream content.
    """

    def __init__(self, budget, attempt_id: str, condition: str, amount_usd: float | None):
        if budget is not None and (amount_usd is None or amount_usd <= 0):
            raise ValueError("a budgeted Codex attempt needs a positive per-turn reservation")
        self.budget, self.attempt_id, self.condition, self.amount = budget, attempt_id, condition, amount_usd
        self.receipts: list[dict] = []
        self._held: str | None = None
        self._lock = Lock()

    def turn_id(self, n: int) -> str:
        from catalog_steward.matrix_budget import turn_id

        return turn_id(self.attempt_id, n)

    def _reserve(self, n: int) -> bool:
        return self.budget is None or self.budget.reserve(self.turn_id(n), self.condition, self.amount)

    def open(self) -> bool:
        with self._lock:
            if not self._reserve(1):
                return False
            self._held = self.turn_id(1)
            return True

    def reserve_turn(self) -> bool:
        with self._lock:
            n = len(self.receipts) + 1
            if self._held == self.turn_id(n):
                self._held = None
            elif not self._reserve(n):
                return False
            self.receipts.append({"turn": n, "cost_usd": None, "settled": False})
            return True

    def record_context(self, context: dict) -> None:
        """Attach a forwarded turn's context metrics and provider usage to its receipt."""
        with self._lock:
            receipt = self.receipts[-1]
            receipt["usage"] = context.get("usage")
            receipt["context"] = {k: v for k, v in context.items() if k != "usage"}

    def settle_turn(self, cost: Decimal | None) -> None:
        with self._lock:
            receipt = self.receipts[-1]
            if receipt["settled"]:
                raise ValueError("turn already settled")
            receipt.update(cost_usd=None if cost is None else float(cost), settled=True)
            if self.budget is not None:
                self.budget.settle(self.turn_id(receipt["turn"]), receipt["cost_usd"])

    def close(self) -> None:
        """Release a pre-reserved turn that never reached upstream (no request was sent: zero spend)."""
        with self._lock:
            if self._held is not None and self.budget is not None:
                self.budget.settle(self._held, 0)
            self._held = None

    def reconcile_unknown_at_reserve(self) -> int:
        """Settle this attempt's unknown-cost turns at their padded per-turn reservation (an upper bound).

        Used only when the attempt is infrastructure-failed and about to be retried: an unknown turn would
        otherwise block every later reservation. Returns the number of turns settled; never lowers the ledger.
        """
        with self._lock:
            unknown = [r for r in self.receipts if r["cost_usd"] is None and r["settled"]]
            if not unknown or self.budget is None:
                return 0
            known = sum(Decimal(str(r["cost_usd"])) for r in self.receipts if r["cost_usd"] is not None)
            total = known + Decimal(str(self.amount)) * len(unknown)
            self.budget.reconcile(self.attempt_id, float(total))
            for receipt in unknown:
                receipt["cost_usd"] = float(Decimal(str(self.amount)))
            return len(unknown)

    @property
    def total_usd(self) -> float | None:
        costs = [receipt["cost_usd"] for receipt in self.receipts]
        return None if any(cost is None for cost in costs) else float(sum(Decimal(str(cost)) for cost in costs))

    def summary(self) -> dict:
        turns = [{"turn": r["turn"], "cost_usd": r["cost_usd"],
                  **{k: r[k] for k in ("usage", "context") if k in r}} for r in self.receipts]
        return {"turns": turns, "turn_count": len(self.receipts), "cost_usd": self.total_usd}


@contextmanager
def attempt_relay(condition: str, ledger: TurnLedger, *, max_requests: int, max_output_tokens: int = 32_768,
                  host: str = LOOPBACK, read_key: Callable[[], str] = host_key, payload_log: Path | None = None):
    """Serve one attempt's relay on ``host`` (an ephemeral port); yield (port, token).

    Each turn's context metrics land on the ledger receipt; ``payload_log`` (optional) receives the forwarded
    input deltas as JSONL.
    """
    token = secrets.token_urlsafe(24)
    relay = Relay(condition, read_key=read_key, reserve_turn=ledger.reserve_turn, settle_turn=ledger.settle_turn,
                  max_requests=max_requests, max_output_tokens=max_output_tokens, token=token,
                  record_turn=ledger.record_context, payload_log=payload_log)
    server = loopback_server(relay, 0, host)
    thread = threading.Thread(target=server.serve_forever, name=f"codex-relay-{ledger.attempt_id}", daemon=True)
    thread.start()
    try:
        yield server.server_address[1], token
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        ledger.close()
