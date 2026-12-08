"""Allowlisting HTTP(S) egress proxy for Codex trials (stdlib only; runs in its own sidecar container).

The agent container sits on an internal-only Docker network whose single way out is this proxy.
HTTPS uses CONNECT, so only the destination host and port are visible: hosts outside the allowlist
are refused and every request is logged as one JSON line. ``GET /__egress_log`` returns the log.

Harbor's own egress control needs nftables ``fib inet`` support, which Docker Desktop's kernel
lacks (CONFIG_NFT_FIB_INET unset), so this proxy enforces the model-endpoint-only policy instead.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time

LOG: list[dict] = []


def allowed(host: str, allow: list[str]) -> bool:
    host = host.lower().rstrip(".")
    return any(host == entry or (entry.startswith("*.") and host.endswith(entry[1:])) for entry in allow)


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> int:
    total = 0
    try:
        while chunk := await reader.read(65536):
            total += len(chunk)
            writer.write(chunk)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()
    return total


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, allow: list[str]) -> None:
    started = time.time()
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        writer.close()
        return
    request_line = head.split(b"\r\n", 1)[0].decode("latin-1")
    method, _, rest = request_line.partition(" ")
    target = rest.rsplit(" ", 1)[0]
    if method == "GET" and target == "/__egress_log":
        body = "\n".join(json.dumps(entry, sort_keys=True) for entry in LOG).encode() + b"\n"
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        await writer.drain()
        writer.close()
        return
    if method != "CONNECT":
        LOG.append({"ts": started, "method": method, "target": target[:200], "decision": "deny", "reason": "only CONNECT"})
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    host, _, port = target.rpartition(":")
    entry = {"ts": started, "method": method, "host": host, "port": port}
    if not allowed(host, allow) or port != "443":
        LOG.append({**entry, "decision": "deny"})
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    try:
        upstream_reader, upstream_writer = await asyncio.open_connection(host, int(port))
    except OSError as exc:
        LOG.append({**entry, "decision": "allow", "error": str(exc)})
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await writer.drain()
    sent, received = await asyncio.gather(pipe(reader, upstream_writer), pipe(upstream_reader, writer))
    LOG.append({**entry, "decision": "allow", "bytes_up": sent, "bytes_down": received, "t_end": time.time()})


async def forward(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, host: str, port: int) -> None:
    """Plain TCP hop to one fixed host relay (the Codex OpenRouter relay); the relay checks its token."""
    started = time.time()
    entry = {"ts": started, "method": "FORWARD", "host": host, "port": str(port)}
    try:
        upstream_reader, upstream_writer = await asyncio.open_connection(host, port)
    except OSError as exc:
        LOG.append({**entry, "decision": "allow", "error": str(exc)})
        writer.close()
        return
    sent, received = await asyncio.gather(pipe(reader, upstream_writer), pipe(upstream_reader, writer))
    LOG.append({**entry, "decision": "allow", "bytes_up": sent, "bytes_down": received, "t_end": time.time()})


def parse_forward(spec: str) -> tuple[int, str, int]:
    listen, _, target = spec.partition("=")
    host, _, port = target.rpartition(":")
    if not listen.isdecimal() or not port.isdecimal() or not host:
        raise argparse.ArgumentTypeError("expected LISTEN_PORT=HOST:PORT")
    return int(listen), host, int(port)


async def serve(port: int, allow: list[str], forwards: list[tuple[int, str, int]] = ()) -> None:
    servers = [await asyncio.start_server(lambda r, w: handle(r, w, allow), "0.0.0.0", port)]
    for listen, host, target in forwards:
        servers.append(await asyncio.start_server(
            lambda r, w, host=host, target=target: forward(r, w, host, target), "0.0.0.0", listen))
    await asyncio.gather(*(server.serve_forever() for server in servers))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=3128)
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--forward", action="append", type=parse_forward, default=[], metavar="LISTEN_PORT=HOST:PORT")
    args = parser.parse_args(argv)
    asyncio.run(serve(args.port, [host.lower() for host in args.allow], args.forward))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
