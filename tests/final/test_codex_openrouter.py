import json
from decimal import Decimal

import pytest

from catalog_steward.harbor import codex, codex_openrouter as relay_mod

KEY = "sk-or-v1-" + "f" * 40
SCHEMA = json.loads(codex.output_schema_path().read_text())
EXEC_TOOL = {"type": "function", "name": "exec_command",
             "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}}}
VALID = {
    "model": "gpt-6-luna", "stream": True, "store": False, "instructions": "Review the catalog.",
    "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Go."}]}],
    "tools": [EXEC_TOOL], "tool_choice": "auto", "parallel_tool_calls": False,
    "reasoning": {"effort": "low", "summary": "auto"}, "include": ["reasoning.encrypted_content"],
    "prompt_cache_key": "session-123",
    "text": {"format": {"type": "json_schema", "name": "final_plan", "strict": True, "schema": SCHEMA}},
}
HEADERS = {"Content-Type": "application/json"}


def sse(*events):
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


CALL = {"type": "response.output_item.done", "item": {
    "type": "function_call", "name": "exec_command", "call_id": "call_1", "arguments": '{"cmd":"ls"}'}}
DONE = {"type": "response.completed", "response": {
    "id": "resp_1", "model": "openai/gpt-6-luna", "output": [], "usage": {"input_tokens": 10, "cost": 0.0123}}}


class FakeResponse:
    def __init__(self, body, status=200, content_type="text/event-stream"):
        self.status, self._body, self._type = status, body, content_type

    def getheader(self, name):
        return {"Content-Type": self._type}.get(name)

    def read1(self, size):
        chunk, self._body = self._body[:7], self._body[7:]
        return chunk


class Upstream:
    def __init__(self, response):
        self.response, self.calls = response, []

    def __call__(self, host, port, **kwargs):
        upstream = self

        class Connection:
            def request(self, method, route, body, headers):
                upstream.calls.append({"host": host, "port": port, "method": method, "route": route,
                                       "body": json.loads(body), "headers": headers,
                                       "verify": kwargs["context"].check_hostname})

            def getresponse(self):
                return upstream.response

            def close(self):
                pass

        return Connection()


@pytest.fixture
def harness(monkeypatch):
    def make(response=None, *, reserve=True, max_requests=4, key=KEY):
        upstream = Upstream(response or FakeResponse(sse(CALL, DONE)))
        monkeypatch.setattr(relay_mod.http.client, "HTTPSConnection", upstream)
        log = {"reads": 0, "reserved": 0, "settled": []}

        def read_key():
            log["reads"] += 1
            return key

        def reserve_turn():
            log["reserved"] += 1
            return reserve

        relay = relay_mod.Relay("codex-luna", read_key=read_key, reserve_turn=reserve_turn,
                                settle_turn=log["settled"].append, max_requests=max_requests,
                                max_output_tokens=8192)
        return relay, upstream, log
    return make


def call(relay, payload=VALID, *, method="POST", path="/v1/responses", headers=HEADERS):
    statuses, frames = [], []
    relay.dispatch(method, path, headers, json.dumps(payload).encode(), statuses.append, frames.append)
    return statuses, b"".join(frames)


def test_forwards_exact_arm_and_preserves_stream_with_cost_receipt(harness):
    relay, upstream, log = harness()
    statuses, body = call(relay)
    assert statuses == [200] and body == sse(CALL, DONE)
    [sent] = upstream.calls
    assert (sent["host"], sent["port"], sent["method"], sent["route"]) == ("openrouter.ai", 443, "POST", "/api/v1/responses")
    assert sent["verify"] is True and sent["headers"]["Authorization"] == f"Bearer {KEY}"
    assert sent["body"]["model"] == "openai/gpt-6-luna" and sent["body"]["reasoning"]["effort"] == "low"
    assert sent["body"]["store"] is False and sent["body"]["max_output_tokens"] == 8192
    assert "prompt_cache_key" not in sent["body"]
    assert log["settled"] == [Decimal("0.0123")]
    assert KEY not in repr(vars(relay)) and KEY.encode() not in body


@pytest.mark.parametrize("change", [
    {"model": "gpt-6.1-sol"}, {"model": "openai/gpt-6-luna"}, {"reasoning": {"effort": "high"}},
    {"stream": False}, {"store": True}, {"tools": []}, {"tools": [{"type": "function", "name": "exec_command"}]},
    {"tools": [EXEC_TOOL, {"type": "web_search"}]},
    {"tools": [EXEC_TOOL, {"type": "mcp", "server_url": "https://example.com"}]},
    {"tools": [EXEC_TOOL, {**EXEC_TOOL, "name": "fetch_url"}]}, {"tools": [EXEC_TOOL, EXEC_TOOL]},
    {"background": True}, {"previous_response_id": "resp_0"}, {"n": 4}, {"max_output_tokens": 100_000},
    {"include": ["file_search_call.results"]}, {"text": None},
    {"input": [{"type": "input_image", "image_url": "https://example.com/x.png"}]},
    {"input": [{"type": "message", "role": "user", "content": [{"type": "input_file", "file_url": "https://x"}]}]},
])
def test_rejects_unsupported_requests_before_reading_key(harness, change):
    relay, upstream, log = harness()
    payload = {key: value for key, value in {**VALID, **change}.items() if value is not None}
    assert call(relay, payload)[0] == [422]
    assert upstream.calls == [] and log == {"reads": 0, "reserved": 0, "settled": []}


@pytest.mark.parametrize(("method", "path", "headers", "status"), [
    ("GET", "/v1/models", HEADERS, 404), ("CONNECT", "openrouter.ai:443", HEADERS, 404),
    ("POST", "/api/v1/responses", HEADERS, 404), ("POST", "/v1/responses?route=fallback", HEADERS, 404),
    ("POST", "/v1/responses", {**HEADERS, "Authorization": "Bearer x"}, 403),
    ("POST", "/v1/responses", {**HEADERS, "Content-Encoding": "zstd"}, 403),
    ("POST", "/v1/responses", {"Content-Type": "text/plain"}, 415),
])
def test_rejects_other_routes_methods_and_client_auth(harness, method, path, headers, status):
    relay, upstream, log = harness()
    assert call(relay, method=method, path=path, headers=headers)[0] == [status]
    assert upstream.calls == [] and log["reads"] == 0


def test_bounds_requests_and_budget_refusal(harness):
    relay, upstream, _ = harness(max_requests=1)
    assert call(relay)[0] == [200] and call(relay)[0] == [429] and len(upstream.calls) == 1
    relay, upstream, log = harness(reserve=False)
    assert call(relay)[0] == [429] and upstream.calls == [] and log["settled"] == []
    relay, upstream, log = harness(key="bad key")
    assert call(relay)[0] == [503] and upstream.calls == [] and log["reserved"] == 0


@pytest.mark.parametrize("response", [
    FakeResponse(b"", status=500),
    FakeResponse(sse(CALL, DONE), content_type="application/json"),
])
def test_upstream_errors_fail_closed_with_unknown_cost(harness, response):
    relay, _, log = harness(response)
    assert call(relay) == ([502], b"") and log["settled"] == [None]


@pytest.mark.parametrize("events", [
    (CALL, {"type": "response.mcp_call.in_progress"}),
    (CALL, {"type": "response.output_item.done", "item": {"type": "web_search_call", "id": "ws"}}),
    (CALL, {"type": "response.output_item.done", "item": {"type": "function_call", "name": "fetch_url",
                                                           "call_id": "c", "arguments": "{}"}}),
    (CALL, {"type": "response.completed", "response": {**DONE["response"], "model": "anthropic/other"}}),
    (CALL, {"type": "response.failed", "response": {"output": []}}),
    (CALL, {"type": "response.output_text.delta", "delta": KEY}),
])
def test_stream_stops_on_remote_tools_wrong_route_or_echoed_key(harness, events):
    relay, _, log = harness(FakeResponse(sse(*events)))
    statuses, body = call(relay)
    assert statuses == [200] and body == sse(CALL)
    assert log["settled"] == [None] and KEY.encode() not in body


def test_missing_cost_settles_unknown_and_comments_are_dropped(harness):
    done = {"type": "response.completed", "response": {"id": "r", "output": [], "usage": {"input_tokens": 3}}}
    relay, _, log = harness(FakeResponse(b": OPENROUTER PROCESSING\n\n" + sse(CALL, done)))
    assert call(relay) == ([200], sse(CALL, done)) and log["settled"] == [None]


def test_listener_is_loopback_only(harness):
    relay, _, _ = harness()
    server = relay_mod.loopback_server(relay)
    try:
        assert server.server_address[0] == "127.0.0.1"
    finally:
        server.server_close()


def test_loopback_listener_streams_sse_end_to_end(harness):
    import http.client
    import threading

    relay, upstream, log = harness()
    server = relay_mod.loopback_server(relay)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        client.request("POST", "/v1/responses", body=json.dumps(VALID), headers=HEADERS)
        response = client.getresponse()
        assert response.status == 200 and response.getheader("Content-Type") == "text/event-stream"
        assert response.read() == sse(CALL, DONE)
        client.close()
        client = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        client.request("GET", "/v1/models")
        assert client.getresponse().status == 404
        client.close()
    finally:
        server.shutdown()
        server.server_close()
    assert len(upstream.calls) == 1 and log["settled"] == [Decimal("0.0123")]


def test_relay_token_is_required_when_configured(monkeypatch):
    upstream = Upstream(FakeResponse(sse(CALL, DONE)))
    monkeypatch.setattr(relay_mod.http.client, "HTTPSConnection", upstream)
    relay = relay_mod.Relay("codex-luna", read_key=lambda: KEY, reserve_turn=lambda: True,
                            settle_turn=lambda cost: None, max_requests=3, max_output_tokens=8192, token="t" * 24)
    assert call(relay)[0] == [403] and call(relay, headers={**HEADERS, "Authorization": "Bearer wrong"})[0] == [403]
    assert upstream.calls == []
    assert call(relay, headers={**HEADERS, "Authorization": "Bearer " + "t" * 24})[0] == [200]
    assert upstream.calls[0]["headers"]["Authorization"] == f"Bearer {KEY}"


def test_wildcard_bind_needs_a_token(harness):
    relay, _, _ = harness()
    for host in ("0.0.0.0", "::", ""):
        with pytest.raises(ValueError, match="wildcard"):
            relay_mod.loopback_server(relay, 0, host)


class Budget:
    def __init__(self, allow=True):
        self.rows, self.allow = {}, allow

    def reserve(self, attempt_id, condition, amount):
        self.rows[attempt_id] = ("reserved", amount, condition) if self.allow else ("refused",)
        return self.allow

    def settle(self, attempt_id, actual):
        self.rows[attempt_id] = ("unknown" if actual is None else "settled", actual)


def test_turn_ledger_reserves_one_row_per_request_and_settles_unknown_as_none():
    budget = Budget()
    ledger = relay_mod.TurnLedger(budget, "runabc", "codex-luna", 0.05)
    assert ledger.open() and budget.rows == {"runabc/turn-01": ("reserved", 0.05, "codex-luna")}
    assert ledger.reserve_turn() and len(budget.rows) == 1
    ledger.settle_turn(Decimal("0.01"))
    assert ledger.reserve_turn() and set(budget.rows) == {"runabc/turn-01", "runabc/turn-02"}
    ledger.settle_turn(None)
    assert budget.rows["runabc/turn-01"] == ("settled", 0.01) and budget.rows["runabc/turn-02"] == ("unknown", None)
    assert ledger.total_usd is None and ledger.summary()["turn_count"] == 2
    with pytest.raises(ValueError):
        ledger.settle_turn(Decimal(1))
    refusing = relay_mod.TurnLedger(Budget(allow=False), "r", "codex-sol", 0.05)
    assert not refusing.open()
    with pytest.raises(ValueError, match="positive per-turn"):
        relay_mod.TurnLedger(Budget(), "r", "codex-sol", None)


def test_unused_prereserved_turn_is_released_at_zero_when_no_request_is_sent():
    budget = Budget()
    ledger = relay_mod.TurnLedger(budget, "r", "codex-luna", 0.05)
    ledger.open()
    ledger.close()
    assert budget.rows["r/turn-01"] == ("settled", 0)


def test_attempt_relay_end_to_end_with_token_and_ledger(harness):
    import http.client

    _, upstream, _ = harness()
    budget = Budget()
    ledger = relay_mod.TurnLedger(budget, "attempt1", "codex-luna", 0.05)
    assert ledger.open()
    with relay_mod.attempt_relay("codex-luna", ledger, max_requests=3, read_key=lambda: KEY) as (port, token):
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        client.request("POST", "/v1/responses", body=json.dumps(VALID), headers={**HEADERS, "Authorization": f"Bearer {token}"})
        response = client.getresponse()
        assert response.status == 200 and response.read() == sse(CALL, DONE)
        client.close()
    assert budget.rows["attempt1/turn-01"] == ("settled", 0.0123)
    context = {"request_bytes": ledger.receipts[0]["context"]["request_bytes"], "input_items": 1,
               "instructions_chars": len(VALID["instructions"]), "tool_outputs": 0, "tool_output_chars": 0,
               "new_tool_outputs": [], "resent_tool_output_chars": 0}
    assert ledger.summary() == {"turns": [{"turn": 1, "cost_usd": 0.0123, "usage": {"input_tokens": 10}, "context": context}],
                                "turn_count": 1, "cost_usd": 0.0123}
    assert KEY not in json.dumps(ledger.summary()) and token not in json.dumps(ledger.summary())


def test_host_key_comes_only_from_the_process_environment(monkeypatch):
    monkeypatch.setenv(relay_mod.KEY_ENV, KEY)
    assert relay_mod.host_key() == KEY
    monkeypatch.delenv(relay_mod.KEY_ENV)
    with pytest.raises(KeyError):
        relay_mod.host_key()


LITE_TOOLS = {"type": "additional_tools", "id": "at_1", "role": "developer", "tools": [
    {"type": "namespace", "name": "functions", "description": "", "tools": [
        {"type": "custom", "name": "exec", "description": "Run JavaScript",
         "format": {"type": "grammar", "syntax": "lark", "definition": "start: /.+/"}},
        {"type": "function", "name": "wait", "description": "", "strict": False,
         "parameters": {"type": "object", "properties": {"cell_id": {"type": "string"}}}}]},
    {"type": "namespace", "name": "collaboration", "description": "", "tools": [
        {"type": "function", "name": "spawn_agent", "description": "", "strict": False,
         "parameters": {"type": "object", "properties": {"message": {"type": "string"}}}}]},
]}
LITE = {**{k: v for k, v in VALID.items() if k != "tools"}, "input": [LITE_TOOLS, *VALID["input"]],
        "reasoning": {"effort": "low", "context": "all_turns"},
        "client_metadata": {"thread_id": "t", "x-codex-turn-metadata": "{}"}}


def test_codex_responses_lite_shape_is_accepted_and_metadata_is_not_forwarded(harness):
    relay, upstream, _ = harness()
    assert call(relay, LITE)[0] == [200] and relay.diagnostics == []
    sent = upstream.calls[0]["body"]
    assert "client_metadata" not in sent and "prompt_cache_key" not in sent and "tools" not in sent
    assert sent["input"][0]["type"] == "additional_tools" and sent["reasoning"]["context"] == "all_turns"


def _lite(mutate):
    payload = json.loads(json.dumps(LITE))
    mutate(payload["input"][0]["tools"])
    return payload


@pytest.mark.parametrize("mutate", [
    lambda tools: tools[0]["tools"].append({"type": "custom", "name": "web_fetch", "format": {"type": "text"}}),
    lambda tools: tools[0]["tools"].append({"type": "function", "name": "fetch_url", "parameters": {}}),
    lambda tools: tools.append({"type": "namespace", "name": "mcp__github", "tools": []}),
    lambda tools: tools[0]["tools"].__setitem__(0, {"type": "function", "name": "exec", "parameters": {}}),
    lambda tools: tools.clear(),
    lambda tools: tools[0]["tools"].remove(tools[0]["tools"][0]),
])
def test_lite_tool_surface_rejects_unknown_namespaces_tools_and_missing_exec(harness, mutate):
    relay, upstream, log = harness()
    assert call(relay, _lite(mutate))[0] == [422]
    assert upstream.calls == [] and log["reads"] == 0 and relay.diagnostics


def test_lite_exec_call_and_output_items_round_trip(harness):
    custom = {"type": "custom_tool_call", "name": "exec", "namespace": "functions", "call_id": "c", "input": "text(1)"}
    done = {"type": "response.completed", "response": {**DONE["response"], "output": [custom]}}
    relay, upstream, log = harness(FakeResponse(sse({"type": "response.output_item.done", "item": custom}, done)))
    payload = {**LITE, "input": [*LITE["input"], custom,
                                 {"type": "custom_tool_call_output", "call_id": "c",
                                  "output": [{"type": "input_text", "text": "1"}]}]}
    statuses, body = call(relay, payload)
    assert statuses == [200] and b"custom_tool_call" in body and log["settled"] == [Decimal("0.0123")]
    bad = {**custom, "name": "fetch"}
    relay, _, log = harness(FakeResponse(sse({"type": "response.output_item.done", "item": bad}, done)))
    assert call(relay, LITE)[0] == [200] and log["settled"] == [None] and relay.diagnostics


def test_context_metrics_separate_new_and_resent_tool_results_and_log_input_deltas(harness, tmp_path):
    relay, upstream, log = harness()
    contexts = []
    relay._record_turn, relay._payload_log, relay._token = contexts.append, tmp_path / "inputs.jsonl", "tok" * 8
    auth = {**HEADERS, "Authorization": "Bearer " + "tok" * 8}
    exec_call = {"type": "function_call", "name": "exec_command", "call_id": "call_1", "arguments": '{"cmd":"env"}'}
    first = {"type": "function_call_output", "call_id": "call_1", "output": "RELAY=" + "tok" * 8 + " \u00e9"}
    turn1 = {**VALID, "input": [*VALID["input"], exec_call, first]}
    usage = {"input_tokens": 120, "input_tokens_details": {"cached_tokens": 64}, "output_tokens": 9,
             "output_tokens_details": {"reasoning_tokens": 4}, "cost": 0.002}
    upstream.response = FakeResponse(sse(CALL, {**DONE, "response": {**DONE["response"], "usage": usage}}))
    assert call(relay, turn1, headers=auth)[0] == [200]
    second_call = {**exec_call, "call_id": "call_2", "arguments": '{"cmd":"ls"}'}
    second = {"type": "function_call_output", "call_id": "call_2", "output": [{"type": "input_text", "text": "a\nb"}]}
    upstream.response = FakeResponse(sse(CALL, DONE))
    assert call(relay, {**turn1, "input": [*turn1["input"], second_call, second]}, headers=auth)[0] == [200]
    assert log["settled"] == [Decimal("0.002"), Decimal("0.0123")] and relay.diagnostics == []

    one, two = contexts
    assert one["usage"] == {"input_tokens": 120, "cached_input_tokens": 64, "output_tokens": 9, "reasoning_output_tokens": 4}
    [new1] = one["new_tool_outputs"]
    assert (new1["ordinal"], new1["call_id"], new1["name"], new1["call_chars"]) == (1, "call_1", "exec_command", 13)
    assert new1["output_chars"] == len(first["output"]) and new1["output_bytes"] == len(first["output"].encode())
    assert one["resent_tool_output_chars"] == 0 and one["tool_outputs"] == 1
    [new2] = two["new_tool_outputs"]
    assert (new2["ordinal"], new2["call_id"], new2["output_chars"]) == (2, "call_2", 3)
    assert two["resent_tool_output_chars"] == len(first["output"]) and two["tool_outputs"] == 2
    assert two["usage"] == {"input_tokens": 10}

    text = (tmp_path / "inputs.jsonl").read_text()
    assert "tok" * 8 not in text and "[relay-token]" in text
    a, b = [json.loads(line) for line in text.splitlines()]
    assert (a["turn"], a["prefix_items_kept"], len(a["items"]), a["instructions"]) == (1, 0, 3, VALID["instructions"])
    assert (b["turn"], b["prefix_items_kept"], b["items"], "instructions" in b) == (2, 3, [second_call, second], False)
