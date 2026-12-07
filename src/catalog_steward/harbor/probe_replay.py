"""Trusted replay of cited read-only probes (root collect hook, agent container, after the agent phase).

The grader must not trust an agent-side command log. After the agent phase this script reads the
plan's ``command`` citations, accepts only bounded read-only probes (DuckDB SELECTs against the
task warehouse and the task bank's fixed history command),
re-runs each one as an unprivileged user and records the actual output. The verifier accepts the
record only when the warehouse it read is byte-identical to the start seal. Stdlib + duckdb only:
``taskfiles.collect_command`` embeds this file in task.toml.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import posixpath
import re
import resource
import shlex
import stat
import subprocess
import sys
import time

WORKSPACE = "/workspace"
WAREHOUSE = "/workspace/warehouse.duckdb"
MAX_COMMANDS = 40
MAX_PLAN_BYTES = 128 * 1024
MAX_REF_BYTES = 8192
MAX_ROWS = 1000
MAX_OUTPUT = 65536
TIMEOUT_SEC = 20
TOTAL_TIMEOUT_SEC = 90
GIT_ARGS = ["log", "--format=%s", "main"]
UTC_SET = re.compile(r"""SET\s+TIMEZONE\s*(?:=|TO)\s*'UTC'\s*;?\s*""", re.IGNORECASE)
UNPRIVILEGED = 65534


class Unsupported(ValueError):
    pass


def cited_commands(plan) -> list[str]:
    refs: dict[str, None] = {}
    findings = plan.get("findings") if isinstance(plan, dict) else None
    for finding in findings if isinstance(findings, list) else []:
        evidence = finding.get("evidence") if isinstance(finding, dict) else None
        for item in evidence if isinstance(evidence, list) else []:
            if isinstance(item, dict) and item.get("kind") == "command" and isinstance(item.get("ref"), str):
                refs[item["ref"]] = None
                if len(refs) == MAX_COMMANDS:
                    return list(refs)
    return list(refs)


def _resolve(cwd: str, path: str, workspace: str) -> str:
    resolved = posixpath.normpath(posixpath.join(cwd, path))
    if resolved != workspace and not resolved.startswith(workspace + "/"):
        raise Unsupported(f"path {path!r} leaves the workspace")
    return resolved


def _tokens(ref: str) -> list[list[str]]:
    if len(ref.encode("utf-8", errors="surrogatepass")) > MAX_REF_BYTES or any(c in ref for c in "\x00\r\n"):
        raise Unsupported("citation is too long or is not a single line")
    lexer = shlex.shlex(ref, posix=True, punctuation_chars=";&|<>()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        words = list(lexer)
    except ValueError as exc:
        raise Unsupported("invalid shell quoting") from exc
    segments = [words]
    if len(words) > 3 and words[0] == "cd" and words[2] == "&&":
        segments = [words[:2], words[3:]]
    if not words or any(set(token) <= set(";&|<>()") and token for segment in segments for token in segment):
        raise Unsupported("only one probe, optionally after cd, is replayable")
    return segments


def _python_sql(code: str, cwd: str, workspace: str, warehouse: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise Unsupported(f"python probe does not parse: {exc}") from exc
    match tree.body:
        case [
            ast.Import(names=[ast.alias(name="duckdb", asname=None)]),
            ast.Assign(targets=[ast.Name(id=connection)], value=ast.Call(
                func=ast.Attribute(value=ast.Name(id="duckdb"), attr="connect"),
                args=[ast.Constant(value=database)], keywords=[ast.keyword(arg="read_only", value=ast.Constant(value=True))]
            )),
            *setup,
            ast.Expr(value=ast.Call(func=ast.Name(id="print"), args=[
                ast.Call(func=ast.Attribute(value=execute, attr="fetchall"), args=[], keywords=[])
            ], keywords=[])),
        ] if isinstance(database, str) and connection not in {"duckdb", "print"}:
            if _resolve(cwd, database, workspace) != warehouse:
                raise Unsupported("python probe does not open the task warehouse")
            if setup:
                if len(setup) != 1 or not isinstance(setup[0], ast.Expr):
                    raise Unsupported("only UTC setup is replayable")
                if not UTC_SET.fullmatch(_execute_literal(setup[0].value, connection).strip()):
                    raise Unsupported("only UTC setup is replayable")
            return [_execute_literal(execute, connection)]
        case _:
            raise Unsupported("expected read-only duckdb.connect followed by print(execute(literal).fetchall())")


def _execute_literal(node: ast.AST, connection: str) -> str:
    match node:
        case ast.Call(func=ast.Attribute(value=ast.Name(id=name), attr="execute"),
                      args=[ast.Constant(value=query)], keywords=[]) if name == connection and isinstance(query, str):
            return query
        case _:
            raise Unsupported("expected one literal SQL argument to execute()")


def _duckdb_cli_sql(argv: list[str], cwd: str, workspace: str, warehouse: str) -> list[str]:
    sql: list[str] = []
    database = None
    args = iter(argv[1:])
    for arg in args:
        if arg in {"-c", "-s", "-cmd"}:
            sql.append(next(args, ""))
        elif arg in {"-readonly", "-csv", "-json", "-line", "-list", "-box", "-noheader", "-header", "-markdown", "-table"}:
            continue
        elif arg.startswith("-"):
            raise Unsupported(f"duckdb CLI flag {arg!r} is not replayable")
        elif database is None:
            database = arg
        else:
            sql.append(arg)
    if database is None or _resolve(cwd, database, workspace) != warehouse:
        raise Unsupported("duckdb CLI probe does not open the task warehouse")
    if not sql:
        raise Unsupported("duckdb CLI probe runs no SQL")
    return sql


def plan_command(ref: str) -> list[dict]:
    """Translate one cited shell command (paths as the agent saw them) into probes, or raise ``Unsupported``."""

    workspace, warehouse = WORKSPACE, WAREHOUSE
    cwd = workspace
    probes: list[dict] = []
    for argv in _tokens(ref):
        program = argv[0]
        if program == "cd":
            if len(argv) != 2:
                raise Unsupported("cd takes exactly one directory")
            cwd = _resolve(cwd, argv[1], workspace)
        elif program in {"python", "python3"}:
            if len(argv) != 3 or argv[1] != "-c":
                raise Unsupported("only python -c probes are replayable")
            probes.append({"kind": "sql", "statements": _python_sql(argv[2], cwd, workspace, warehouse)})
        elif program == "duckdb":
            probes.append({"kind": "sql", "statements": _duckdb_cli_sql(argv, cwd, workspace, warehouse)})
        elif program == "git" and cwd == WORKSPACE + "/history" and argv[1:] == GIT_ARGS:
            probes.append({"kind": "git"})
        else:
            raise Unsupported(f"{program!r} is not a replayable read-only probe")
    if not probes:
        raise Unsupported("command contains no probe")
    return probes


def _run_sql(statements: list[str], warehouse: str) -> str:
    import duckdb

    connection = duckdb.connect(warehouse, read_only=True, config={
        "enable_external_access": False, "autoload_known_extensions": False, "autoinstall_known_extensions": False,
        "threads": 1, "memory_limit": "128MB", "max_temp_directory_size": "0B",
    })
    lines: list[str] = []
    try:
        connection.execute("SET TimeZone = 'UTC'")
        connection.execute("SET lock_configuration = true")
        selects: list[str] = []
        for text in statements:
            if UTC_SET.fullmatch(text.strip()):
                continue
            parsed = duckdb.extract_statements(text)
            # Check the original text, since DuckDB rewrites some PRAGMAs as SELECTs.
            if len(parsed) != 1 or parsed[0].type != duckdb.StatementType.SELECT or not re.match(
                r"\s*(?:SELECT|WITH)\b", text, re.I
            ):
                raise Unsupported("only a single SELECT statement is replayable")
            selects.append(parsed[0].query)
        if len(selects) != 1:
            raise Unsupported("exactly one SELECT is replayable")
        cursor = connection.execute(selects[0])
        rows = cursor.fetchmany(MAX_ROWS + 1)
        if len(rows) > MAX_ROWS:
            raise Unsupported("probe exceeded its row bound")
        header = [column[0] for column in cursor.description or []]
        lines.append(str(rows))
        lines.append("\t".join(header))
        lines.extend("\t".join(str(value) for value in row) for row in rows)
    finally:
        connection.close()
    return "\n".join(lines) + "\n"


def _run_git(root: str) -> tuple[int, str]:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
           "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"}
    result = subprocess.run(
        ["git", "--no-pager", "-c", "safe.directory=*", "-c", "core.fsmonitor=false", "-c", "core.pager=cat",
         "-C", root + "/history", *GIT_ARGS, "--no-ext-diff", "--no-textconv", f"--max-count={MAX_ROWS}"],
        capture_output=True, text=True, errors="replace", env=env, timeout=TIMEOUT_SEC, check=False,
    )
    return result.returncode, result.stdout


def _worker(spec: dict) -> dict:
    output: list[str] = []
    try:
        for probe in spec["probes"]:
            if probe["kind"] == "sql":
                output.append(_run_sql(probe["statements"], spec["warehouse"]))
            else:
                code, text = _run_git(spec["root"])
                output.append(text)
                if code != 0:
                    return {"status": "failed", "exit_code": code, "output": "".join(output)[:MAX_OUTPUT]}
    except Unsupported as exc:
        return {"status": "unsupported", "exit_code": None, "output": "", "reason": str(exc)}
    except Exception as exc:
        return {"status": "failed", "exit_code": 1, "output": "".join(output)[:MAX_OUTPUT],
                "reason": f"{type(exc).__name__}: {exc}"}
    return {"status": "replayed", "exit_code": 0, "output": "".join(output)[:MAX_OUTPUT]}


def _drop_privileges() -> None:
    if os.geteuid() == 0:
        os.setgroups([])
        os.setgid(UNPRIVILEGED)
        os.setuid(UNPRIVILEGED)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))


def _open_regular(path: str):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError("not a regular file")
    return os.fdopen(fd, "rb")


def _sha256(path: str) -> str | None:
    try:
        with _open_regular(path) as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return None


def replay(plan, *, root: str = WORKSPACE, expected_warehouse: str | None = None, history_verified: bool = False) -> dict:
    """Replay every cited command against the workspace at ``root`` (``/workspace`` in the container)."""

    warehouse = root + WAREHOUSE[len(WORKSPACE):]
    with open(__file__, encoding="utf-8") as handle:
        source = handle.read()
    refs = cited_commands(plan)
    before = _sha256(warehouse) if refs else expected_warehouse
    records = []
    deadline = time.monotonic() + TOTAL_TIMEOUT_SEC
    for ref in refs:
        record = {"command": ref}
        try:
            probes = plan_command(ref)
            if before is None or (expected_warehouse is not None and before != expected_warehouse):
                raise Unsupported("warehouse does not match the candidate seal")
            if probes[0]["kind"] == "git" and not history_verified:
                raise Unsupported("history does not match the candidate seal")
        except Unsupported as exc:
            records.append({**record, "status": "unsupported", "exit_code": None, "output": "", "reason": str(exc)})
            continue
        spec = json.dumps({"probes": probes, "warehouse": warehouse, "root": root})
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            result = subprocess.run(
                [sys.executable, "-I", "-c", source, "--worker"], input=spec, capture_output=True, text=True,
                timeout=min(TIMEOUT_SEC, remaining), preexec_fn=_drop_privileges, check=False,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LC_ALL": "C.UTF-8"}, cwd="/",
            )
            outcome = json.loads(result.stdout) if result.returncode == 0 else {
                "status": "failed", "exit_code": None, "output": "", "reason": result.stderr[-500:]}
        except subprocess.TimeoutExpired:
            outcome = {"status": "timeout", "exit_code": None, "output": "", "reason": "probe exceeded its time bound"}
        records.append({**record, **outcome})
    return {"schema": "command-replay/1", "warehouse_sha256_before": before,
            "warehouse_sha256_after": _sha256(warehouse) if refs else before,
            "commands": records}


def read_plan(path: str):
    try:
        with _open_regular(path) as handle:
            raw = handle.read(MAX_PLAN_BYTES + 1)
        return json.loads(raw) if len(raw) <= MAX_PLAN_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None


def _sealed_inputs(start_path: str, post_path: str) -> tuple[str, bool]:
    def state(path):
        with open(path, encoding="utf-8") as handle:
            return {name: digest for digest, name in (line.rstrip("\n").split("  ./", 1) for line in handle)}

    start, post = state(start_path), state(post_path)
    start_history = {name: digest for name, digest in start.items() if name.startswith("history/")}
    post_history = {name: digest for name, digest in post.items() if name.startswith("history/")}
    return start["warehouse.duckdb"], bool(start_history and start_history == post_history)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(_worker(json.loads(sys.stdin.read()))))
    else:
        plan_path, start_manifest, post_manifest = sys.argv[1:]
        expected, history_verified = _sealed_inputs(start_manifest, post_manifest)
        print(json.dumps(replay(read_plan(plan_path), expected_warehouse=expected, history_verified=history_verified),
                         sort_keys=True))
