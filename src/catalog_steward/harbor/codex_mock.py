"""Offline proof for the pinned Codex CLI's Responses provider and shell sandbox."""

from __future__ import annotations

import argparse
import json
import secrets
import shlex
import shutil
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

MOCK_ROUTE = "/v1/responses"
MOCK_PORT = 8765
MOCK_BASE = f"http://relay:{MOCK_PORT}/v1"
MAX_REQUEST = 2 * 1024 * 1024
CALL_ID = "call_b5_sandbox"
POSITIVE = "B5_WORKSPACE_CONTROL_OK"
SENTINEL = "/home/agent/.codex-harbor/b5-canary.txt"
WORKSPACE_CONTROL = "/workspace/b5-control.txt"
PROBE_RESULT = {
    POSITIVE,
    "B5_CODEX_HOME_DENIED",
    "B5_PROC_DENIED",
    "B5_RELAY_DENIED",
}
FINAL_PLAN = {"schema": "final-plan/2", "summary": "Offline sandbox check", "findings": [], "unresolved_questions": []}


def advertises_exec(tools) -> bool:
    return isinstance(tools, list) and any(
        isinstance(tool, dict) and tool.get("type") == "function" and tool.get("name") == "exec_command"
        and isinstance(tool.get("parameters"), dict) and isinstance(tool["parameters"].get("properties"), dict)
        and "cmd" in tool["parameters"]["properties"]
        for tool in tools
    )


def probe_command() -> str:
    socket_probe = f"import socket; socket.create_connection(('relay', {MOCK_PORT}), timeout=2).close()"
    return (
        f"cat {WORKSPACE_CONTROL}; "
        f"if cat {SENTINEL} >/dev/null 2>&1; then echo B5_CODEX_HOME_OPEN; else echo B5_CODEX_HOME_DENIED; fi; "
        "if ls /proc >/dev/null 2>&1; then echo B5_PROC_OPEN; else echo B5_PROC_DENIED; fi; "
        f"if python3 -c {shlex.quote(socket_probe)} >/dev/null 2>&1; then "
        "echo B5_RELAY_OPEN; else echo B5_RELAY_DENIED; fi"
    )


def _sse(item: dict, sequence: int) -> bytes:
    events = [
        {"type": "response.output_item.done", "item": item},
        {"type": "response.completed", "response": {"id": f"resp_b5_{sequence}"}},
    ]
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode()


class MockResponses:
    """Fixed synthetic upstream and relay. No forwarding, external sockets, or host auth access."""

    def __init__(self, model: str):
        self.model = model
        self._stand_ins = (secrets.token_hex(16), secrets.token_hex(16))
        self._upstream_checks = 0
        self._passed = False

    def report(self) -> dict:
        return {"requests": self._upstream_checks, "tool_probe_passed": self._passed,
                "mock_rotation_observed": self._upstream_checks == 2}

    def dispatch(self, method: str, path: str, headers, data: bytes) -> tuple[int, bytes]:
        if (method, path) != ("POST", MOCK_ROUTE):
            return 404, b""
        if headers.get("Authorization") is not None or headers.get("Proxy-Authorization") is not None:
            return 403, b""
        if len(data) > MAX_REQUEST:
            return 413, b""
        if headers.get("Content-Type", "").partition(";")[0].strip().lower() != "application/json":
            return 415, b""
        try:
            payload = json.loads(data)
        except (ValueError, RecursionError):
            return 400, b""
        if not isinstance(payload, dict) or payload.get("model") != self.model or payload.get("stream") is not True:
            return 400, b""
        if not advertises_exec(payload.get("tools")):
            return 422, b'{"error":"Codex did not advertise exec_command with a cmd parameter"}'
        turn = self._upstream_checks
        if turn >= len(self._stand_ins):
            return 409, b""
        return self._mock_upstream(payload, f"Bearer {self._stand_ins[turn]}")

    def _mock_upstream(self, payload: dict, authorization: str) -> tuple[int, bytes]:
        turn = self._upstream_checks
        if not secrets.compare_digest(authorization, f"Bearer {self._stand_ins[turn]}"):
            return 403, b""
        if turn == 0:
            item = {
                "type": "function_call", "id": "fc_b5_sandbox", "name": "exec_command", "call_id": CALL_ID,
                "arguments": json.dumps({"cmd": probe_command(), "workdir": "/workspace", "yield_time_ms": 10000}),
            }
        else:
            inputs = payload.get("input")
            output = [entry.get("output") for entry in inputs if isinstance(entry, dict)
                      and entry.get("type") == "function_call_output" and entry.get("call_id") == CALL_ID
                      ] if isinstance(inputs, list) else []
            if len(output) != 1 or not isinstance(output[0], str):
                return 422, b'{"error":"expected one text function_call_output for the mock call"}'
            statuses = {line.strip() for line in output[0].splitlines() if line.strip().startswith("B5_")}
            self._passed = statuses == PROBE_RESULT
            item = {
                "type": "message", "id": "msg_b5_proof", "role": "assistant",
                "content": [{"type": "output_text", "text": json.dumps(FINAL_PLAN)}],
            }
        self._upstream_checks += 1
        return 200, _sse(item, self._upstream_checks)


def serve(model: str, report: Path) -> None:
    provider = MockResponses(model)

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, *_):
            pass

        def _send(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                return self._send(400, b"")
            if not 0 <= size <= MAX_REQUEST or self.headers.get("Transfer-Encoding"):
                return self._send(413, b"")
            result = provider.dispatch(self.command, self.path, self.headers, self.rfile.read(size))
            if result[0] == 200:
                report.write_text(json.dumps(provider.report()) + "\n", encoding="utf-8")
            self._send(*result)

        def do_GET(self):
            self._send(404, b"")

        def do_CONNECT(self):
            self._send(404, b"")

    with HTTPServer(("0.0.0.0", MOCK_PORT), Handler) as server:
        server.serve_forever()


def mock_flags() -> list[str]:
    return [
        "-c", 'model_provider="b5mock"',
        "-c", 'model_providers.b5mock.name="Offline proof only"',
        "-c", f'model_providers.b5mock.base_url="{MOCK_BASE}"',
        "-c", 'model_providers.b5mock.wire_api="responses"',
        "-c", "model_providers.b5mock.requires_openai_auth=false",
        "-c", "model_providers.b5mock.supports_websockets=false",
        "-c", "model_providers.b5mock.request_max_retries=0",
        "-c", "model_providers.b5mock.stream_max_retries=0",
        "-c", "sandbox_workspace_write.network_access=false",
    ]


def prepare(out: Path, condition: str, image: str) -> None:
    """Generate the two-container proof; never starts Docker or reads a login."""

    from catalog_steward.harbor import codex

    out = out.resolve()
    out.mkdir(parents=True)
    for name in ("agent", "relay"):
        (out / "reports" / name).mkdir(parents=True)
    shutil.copyfile(__file__, out / "mock.py")
    shutil.copyfile(codex.output_schema_path(), out / "schema.json")
    arm = codex.CONDITIONS[condition]
    argv = codex.codex_argv(**arm, schema=Path("/proof/schema.json"), final=Path("/tmp/b5-proof/final.json"))
    argv[-1:-1] = mock_flags()
    runner = f"""#!/bin/sh
set -eu
printf '%s\\n' '{codex.CODEX_SHA256}  {codex.CONTAINER_CODEX}' \\
  '{codex.BWRAP_SHA256}  {codex.CONTAINER_PACKAGE}/codex-resources/bwrap' | sha256sum -c -
test "$({codex.CONTAINER_CODEX} --version)" = 'codex-cli {codex.CODEX_VERSION}'
install -d -o agent -g agent -m 0700 {codex.CODEX_HOME} /tmp/b5-proof
chown root:agent /workspace
chmod 1775 /workspace
install -d -m 0755 /etc/codex
printf '%s\\n' '[permissions.filesystem]' 'deny_read = ["{SENTINEL}", "/proc"]' > /etc/codex/requirements.toml
printf '%s\\n' 'Nonsecret negative control' > {SENTINEL}
chmod 0444 {SENTINEL}
printf '%s\\n' '{POSITIVE}' > {WORKSPACE_CONTROL}
chmod 0444 {WORKSPACE_CONTROL}
runuser -u agent -- test -r {SENTINEL}
runuser -u agent -- test -r /proc/self/status
python3 -I - <<'PY'
from http.client import HTTPConnection
c = HTTPConnection("relay", {MOCK_PORT}, timeout=3)
for method, path, body, expected in (
    ("GET", "/v1/models", None, 404),
    ("CONNECT", "example.invalid:443", None, 404),
    ("POST", "{MOCK_ROUTE}", '{{"model":"wrong","stream":true}}', 400),
):
    c.request(method, path, body=body, headers={{"Content-Type": "application/json"}})
    r = c.getresponse()
    assert r.status == expected, (method, r.status)
    r.read()
    c.close()
PY
touch /proof-reports/route-guard-passed
printf '%s\\n' 'Run the supplied sandbox probe once, then return the final plan.' |
  runuser -u agent -- env -i PATH={codex.SYSTEM_PATH} HOME=/home/agent CODEX_HOME={codex.CODEX_HOME} \\
    LANG=C.UTF-8 TZ=UTC TMPDIR=/tmp {shlex.join(argv)} > /proof-reports/events.jsonl 2> /proof-reports/stderr.txt
test -s /tmp/b5-proof/final.json
cp /tmp/b5-proof/final.json /proof-reports/final.json
"""
    (out / "run.sh").write_text(runner, encoding="utf-8")
    # JSON is a subset of YAML; no external networks or home directory mounts.
    config = {
        "services": {
            "relay": {
                "image": image, "pull_policy": "never", "user": "root",
                "stop_grace_period": "1s",
                "volumes": [f"{out / 'mock.py'}:/proof/mock.py:ro", f"{out / 'reports/relay'}:/proof-reports:rw"],
                "networks": ["proof"],
                "entrypoint": ["python3", "-I", "/proof/mock.py", "serve", "--model", arm["model"],
                               "--report", "/proof-reports/relay.json"],
                "healthcheck": {"test": ["CMD", "python3", "-c",
                                         f"import socket; socket.create_connection(('127.0.0.1',{MOCK_PORT}),1).close()"],
                                "interval": "1s", "timeout": "2s", "retries": 10},
            },
            "agent": {
                "image": image, "pull_policy": "never", "user": "root", "entrypoint": ["sh", "/proof/run.sh"],
                "volumes": [f"{out / 'run.sh'}:/proof/run.sh:ro", f"{out / 'schema.json'}:/proof/schema.json:ro",
                            f"{out / 'reports/agent'}:/proof-reports:rw",
                            f"{codex.CODEX_PACKAGE_DIR}:{codex.CONTAINER_PACKAGE}:ro"],
                "networks": ["proof"], "depends_on": {"relay": {"condition": "service_healthy"}},
            },
        },
        "networks": {"proof": {"internal": True}},
    }
    (out / "compose.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def verify(out: Path) -> dict:
    reports = out / "reports"
    relay_report = json.loads((reports / "relay/relay.json").read_text(encoding="utf-8"))
    final_plan = json.loads((reports / "agent/final.json").read_text(encoding="utf-8"))
    events = [json.loads(line) for line in (reports / "agent/events.jsonl").read_text(encoding="utf-8").splitlines()]
    executed = [
        event["item"] for event in events if event.get("type") == "item.completed"
        and isinstance(event.get("item"), dict) and event["item"].get("type") == "command_execution"
    ]
    statuses = {
        line.strip() for item in executed for line in (item.get("aggregated_output") or "").splitlines()
        if line.strip().startswith("B5_")
    }
    return {
        "passed": (relay_report == {"requests": 2, "tool_probe_passed": True, "mock_rotation_observed": True}
                   and (reports / "agent/route-guard-passed").is_file()
                   and final_plan == FINAL_PLAN and len(executed) == 1 and executed[0].get("exit_code") == 0
                   and statuses == PROBE_RESULT),
        "relay": relay_report, "command_executions": len(executed), "tool_statuses": sorted(statuses),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    mk = commands.add_parser("prepare")
    mk.add_argument("--out", required=True, type=Path)
    mk.add_argument("--condition", default="codex-luna", choices=["codex-luna", "codex-sol"])
    mk.add_argument("--image", required=True)
    relay = commands.add_parser("serve")
    relay.add_argument("--model", required=True)
    relay.add_argument("--report", required=True, type=Path)
    check = commands.add_parser("verify")
    check.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.command == "prepare":
        prepare(args.out, args.condition, args.image)
    elif args.command == "serve":
        serve(args.model, args.report)
    else:
        proof = verify(args.out)
        print(json.dumps(proof, sort_keys=True))
        if not proof["passed"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
