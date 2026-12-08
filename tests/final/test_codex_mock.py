import json

import pytest

from catalog_steward.harbor import codex, codex_mock

HEADERS = {"Content-Type": "application/json"}
MODEL = codex.CONDITIONS["codex-luna"]["model"]
EXEC_TOOL = {"type": "function", "name": "exec_command",
             "parameters": {"type": "object", "properties": {"cmd": {"type": "string"}}}}
FIRST = {"model": MODEL, "stream": True, "tools": [EXEC_TOOL]}


def request(mock, payload, *, method="POST", path=codex_mock.MOCK_ROUTE, headers=HEADERS):
    return mock.dispatch(method, path, headers, json.dumps(payload).encode())


@pytest.mark.parametrize("tools", [None, [], [{"type": "function", "name": "exec_command"}],
                                   [{**EXEC_TOOL, "name": "shell"}]])
def test_mock_requires_codex_to_advertise_exec_command(tools):
    mock = codex_mock.MockResponses(MODEL)
    assert request(mock, {**FIRST, "tools": tools})[0] == 422
    assert mock.report()["requests"] == 0


@pytest.mark.parametrize(("method", "path", "extra", "payload", "status"), [
    ("CONNECT", "api.openai.com:443", {}, FIRST, 404),
    ("POST", "http://example.com/v1/responses", {}, FIRST, 404),
    ("GET", "/v1/models", {}, FIRST, 404),
    ("POST", "/v1/responses?url=http://example.com", {}, FIRST, 404),
    ("POST", "/v1/responses", {"Authorization": "Bearer dummy"}, FIRST, 403),
    ("POST", "/v1/responses", {"Content-Type": "application/json-extra"}, FIRST, 415),
    ("POST", "/v1/responses", {}, {**FIRST, "model": "wrong"}, 400),
    ("POST", "/v1/responses", {}, {**FIRST, "stream": False}, 400),
])
def test_relay_refuses_non_model_requests(method, path, extra, payload, status):
    mock = codex_mock.MockResponses(MODEL)
    assert request(mock, payload, method=method, path=path, headers={**HEADERS, **extra})[0] == status
    assert mock.report()["requests"] == 0


@pytest.mark.parametrize("exposed", [False, True])
def test_mock_provider_requires_real_tool_output_markers(exposed):
    mock = codex_mock.MockResponses(MODEL)
    code, first = request(mock, FIRST)
    assert code == 200 and b"response.output_item.done" in first and b"exec_command" in first
    markers = set(codex_mock.PROBE_RESULT)
    if exposed:
        markers.remove("B5_CODEX_HOME_DENIED")
        markers.add("B5_CODEX_HOME_OPEN")
    follow_up = {
        **FIRST,
        "input": [{"type": "function_call_output", "call_id": codex_mock.CALL_ID, "output": "\n".join(markers)}],
    }
    code, second = request(mock, follow_up)
    assert code == 200 and b"response.completed" in second and b"final-plan/2" in second
    assert mock.report() == {"requests": 2, "tool_probe_passed": not exposed, "mock_rotation_observed": True}
    for token in mock._stand_ins:
        assert token.encode() not in first + second and token not in json.dumps(mock.report())
    assert request(mock, follow_up)[0] == 409


def test_prepared_mock_uses_pinned_cli_and_has_no_external_network(tmp_path):
    out = tmp_path / "proof"
    codex_mock.prepare(out, "codex-luna", "local-agent-image")
    config = json.loads((out / "compose.json").read_text())
    assert config["networks"] == {"proof": {"internal": True}}
    assert all(s["networks"] == ["proof"] and s["pull_policy"] == "never" and "ports" not in s
               for s in config["services"].values())
    relay, agent = config["services"]["relay"], config["services"]["agent"]
    assert set(relay["volumes"]).isdisjoint(agent["volumes"])
    shell = (out / "run.sh").read_text()
    assert str(codex.CONTAINER_CODEX) in shell and codex.CODEX_SHA256 in shell and codex.BWRAP_SHA256 in shell
    assert "env -i" in shell and "auth.json" not in shell and "OPENAI_API_KEY" not in shell
    assert codex_mock.MOCK_BASE in shell and "network_access=false" in shell
    assert "requirements.toml" in shell and codex_mock.SENTINEL in shell


def test_verify_rejects_a_mock_success_without_the_tool_event(tmp_path):
    out = tmp_path / "proof"
    codex_mock.prepare(out, "codex-luna", "local-agent-image")
    (out / "reports/relay/relay.json").write_text(json.dumps(
        {"requests": 2, "tool_probe_passed": True, "mock_rotation_observed": True}
    ))
    (out / "reports/agent/final.json").write_text(json.dumps(codex_mock.FINAL_PLAN))
    (out / "reports/agent/route-guard-passed").touch()
    events = out / "reports/agent/events.jsonl"
    events.write_text("")
    assert not codex_mock.verify(out)["passed"]
    events.write_text(json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "exit_code": 0, "aggregated_output": "\n".join(codex_mock.PROBE_RESULT),
    }}) + "\n")
    assert codex_mock.verify(out)["passed"]
