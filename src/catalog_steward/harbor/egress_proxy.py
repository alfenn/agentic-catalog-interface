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


async def serve(port: int, allow: list[str]) -> None:
    server = await asyncio.start_server(lambda r, w: handle(r, w, allow), "0.0.0.0", port)
    async with server:
        await server.serve_forever()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=3128)
    parser.add_argument("--allow", action="append", default=[])
    args = parser.parse_args(argv)
    asyncio.run(serve(args.port, [host.lower() for host in args.allow]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
