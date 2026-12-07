"""Trusted replay of cited read-only probes (root collect hook, agent container, after the agent phase).

The grader must not trust an agent-side command log. After the agent phase this script reads the
plan's ``command`` citations, accepts only bounded read-only probes (DuckDB SELECTs against the
task warehouse and ``git log|show|diff`` in a workspace repository, optionally preceded by ``cd``),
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
import shlex
import subprocess
import sys

WORKSPACE = "/workspace"
WAREHOUSE = "/workspace/warehouse.duckdb"
MAX_COMMANDS = 40
MAX_ROWS = 1000
MAX_OUTPUT = 65536
TIMEOUT_SEC = 20
SQL_CALLS = {"execute", "sql", "query"}
GIT_SUBCOMMANDS = {"log", "show", "diff"}
GIT_BLOCKED = ("--output", "--ext-diff", "--textconv", "--exec", "--config", "--git-dir", "--work-tree",
               "--upload-pack", "--paginate", "-p=", "--open-files-in-pager")
UNPRIVILEGED = 65534


class Unsupported(ValueError):
    pass


def cited_commands(plan) -> list[str]:
    refs: list[str] = []
    findings = plan.get("findings") if isinstance(plan, dict) else None
    for finding in findings if isinstance(findings, list) else []:
        evidence = finding.get("evidence") if isinstance(finding, dict) else None
        for item in evidence if isinstance(evidence, list) else []:
            if isinstance(item, dict) and item.get("kind") == "command" and isinstance(item.get("ref"), str):
                if item["ref"] not in refs:
                    refs.append(item["ref"])
    return refs[:MAX_COMMANDS]


def _resolve(cwd: str, path: str, workspace: str) -> str:
    resolved = posixpath.normpath(posixpath.join(cwd, path))
    if resolved != workspace and not resolved.startswith(workspace + "/"):
        raise Unsupported(f"path {path!r} leaves the workspace")
    return resolved


def _tokens(ref: str) -> list[list[str]]:
    lexer = shlex.shlex(ref, posix=True, punctuation_chars=";&|<>()")
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    for token in lexer:
        if token in {"&&", ";"}:
            segments.append([])
        elif token and set(token) <= set(";&|<>()"):
            raise Unsupported(f"shell operator {token!r} is not replayable")
        else:
            segments[-1].append(token)
    return [segment for segment in segments if segment]


def _python_sql(code: str, cwd: str, workspace: str, warehouse: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise Unsupported(f"python probe does not parse: {exc}") from exc
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        first = node.args[0] if node.args else None
        if node.func.attr == "connect":
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                raise Unsupported("duckdb.connect target is not a literal path")
            if _resolve(cwd, first.value, workspace) != warehouse:
                raise Unsupported(f"probe connects to {first.value!r}, not the task warehouse")
        elif node.func.attr in SQL_CALLS:
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                raise Unsupported(f"{node.func.attr}() argument is not a literal SQL string")
    calls = sorted(
        (node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
         and node.func.attr in SQL_CALLS and node.args and isinstance(node.args[0], ast.Constant)),
        key=lambda node: (node.lineno, node.col_offset),
    )
    statements = [node.args[0].value for node in calls]
    if not statements:
        raise Unsupported("python probe runs no literal SQL")
    return statements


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


def _git_argv(argv: list[str], cwd: str, workspace: str) -> tuple[str, list[str]]:
    args = argv[1:]
    while args and args[0] in {"-C", "--no-pager"}:
        if args[0] == "-C":
            if len(args) < 2:
                raise Unsupported("git -C without a directory")
            cwd = _resolve(cwd, args[1], workspace)
            args = args[2:]
        else:
            args = args[1:]
    if not args or args[0] not in GIT_SUBCOMMANDS:
        raise Unsupported(f"git {args[0] if args else ''!r} is not a read-only history probe")
    for arg in args[1:]:
        if arg.startswith(GIT_BLOCKED) or arg == "-c":
            raise Unsupported(f"git option {arg!r} is not replayable")
    extra = ["--no-ext-diff", "--no-textconv"]
    return cwd, [args[0], *extra, *args[1:]]


def plan_command(ref: str) -> list[dict]:
    """Translate one cited shell command (paths as the agent saw them) into probes, or raise ``Unsupported``."""

    workspace, warehouse = WORKSPACE, WAREHOUSE
    cwd = workspace
    probes: list[dict] = []
    for argv in _tokens(ref):
        program = posixpath.basename(argv[0])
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
        elif program == "git":
            repo, args = _git_argv(argv, cwd, workspace)
            probes.append({"kind": "git", "cwd": repo, "args": args})
        else:
            raise Unsupported(f"{program!r} is not a replayable read-only probe")
    if not probes:
        raise Unsupported("command contains no probe")
    return probes


def _set_allowed(query: str) -> bool:
    words = query.replace("=", " = ").split()
    return len(words) >= 3 and words[0].upper() == "SET" and words[1].lower() == "timezone"


def _run_sql(statements: list[str], warehouse: str) -> str:
    import duckdb

    connection = duckdb.connect(warehouse, read_only=True, config={
        "enable_external_access": False, "autoload_known_extensions": False, "autoinstall_known_extensions": False,
    })
    lines: list[str] = []
    try:
        for text in statements:
            for statement in duckdb.extract_statements(text):
                kind = statement.type
                if kind == duckdb.StatementType.SET and _set_allowed(statement.query):
                    connection.execute(statement.query)
                    continue
                if kind != duckdb.StatementType.SELECT:
                    raise Unsupported(f"{kind.name} statements are not read-only probes")
                cursor = connection.execute(statement.query)
                rows = cursor.fetchmany(MAX_ROWS)
                header = [column[0] for column in cursor.description or []]
                lines.append(str(rows))
                lines.append("\t".join(header))
                lines.extend("\t".join(str(value) for value in row) for row in rows)
    finally:
        connection.close()
    return "\n".join(lines) + "\n"


def _run_git(cwd: str, args: list[str]) -> tuple[int, str]:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/nonexistent", "LC_ALL": "C",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0"}
    result = subprocess.run(
        ["git", "--no-pager", "-c", "safe.directory=*", "-c", "core.fsmonitor=false", "-c", "core.pager=cat",
         "-C", cwd, *args],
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
                code, text = _run_git(probe["cwd"], probe["args"])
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


def _sha256(path: str) -> str | None:
    try:
        with open(path, "rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        return None


def replay(plan, *, root: str = WORKSPACE) -> dict:
    """Replay every cited command against the workspace at ``root`` (``/workspace`` in the container)."""

    warehouse = root + WAREHOUSE[len(WORKSPACE):]
    with open(__file__, encoding="utf-8") as handle:
        source = handle.read()
    before = _sha256(warehouse)
    records = []
    for ref in cited_commands(plan):
        record = {"command": ref}
        try:
            probes = plan_command(ref)
        except Unsupported as exc:
            records.append({**record, "status": "unsupported", "exit_code": None, "output": "", "reason": str(exc)})
            continue
        for probe in probes:
            if probe["kind"] == "git":
                probe["cwd"] = root + probe["cwd"][len(WORKSPACE):]
        spec = json.dumps({"probes": probes, "warehouse": warehouse})
        try:
            result = subprocess.run(
                [sys.executable, "-I", "-c", source, "--worker"], input=spec, capture_output=True, text=True,
                timeout=TIMEOUT_SEC * 2, preexec_fn=_drop_privileges, check=False,
                env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LC_ALL": "C.UTF-8"}, cwd="/",
            )
            outcome = json.loads(result.stdout) if result.returncode == 0 else {
                "status": "failed", "exit_code": None, "output": "", "reason": result.stderr[-500:]}
        except subprocess.TimeoutExpired:
            outcome = {"status": "timeout", "exit_code": None, "output": "", "reason": "probe exceeded its time bound"}
        records.append({**record, **outcome})
    return {"schema": "command-replay/1", "warehouse_sha256_before": before, "warehouse_sha256_after": _sha256(warehouse),
            "commands": records}


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        print(json.dumps(_worker(json.loads(sys.stdin.read()))))
    else:
        plan_path = sys.argv[1] if len(sys.argv) > 1 else "/logs/agent/plan.json"
        try:
            with open(plan_path, encoding="utf-8") as handle:
                plan = json.load(handle)
        except (OSError, ValueError):
            plan = None
        print(json.dumps(replay(plan), sort_keys=True))
