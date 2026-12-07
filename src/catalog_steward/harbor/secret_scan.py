"""Post-trial credential scan (stdlib only; also embedded in the Codex trial container).

Secrets are the string values of a Codex ``auth.json`` (and the dot-separated segments of any JWT),
held only in memory. Every regular file under the given roots is searched for them; a match is
replaced in place with a fixed marker and only the file path is reported, never the value.
"""

from __future__ import annotations

import json
import os
import sys

MARKER = b"[REDACTED:credential]"
MIN_SECRET = 16
MIN_SEGMENT = 24
MAX_FILE_BYTES = 64 * 1024 * 1024


def secret_values(payload: bytes) -> list[bytes]:
    try:
        document = json.loads(payload)
    except (ValueError, UnicodeDecodeError):
        return []
    found: set[bytes] = set()

    def walk(value) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str) and len(value) >= MIN_SECRET:
            found.add(value.encode())
            for segment in value.split("."):
                if len(segment) >= MIN_SEGMENT:
                    found.add(segment.encode())

    walk(document)
    return sorted(found, key=len, reverse=True)


def redact_file(path: str, secrets: list[bytes]) -> bool:
    try:
        if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_FILE_BYTES:
            return False
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return False
    redacted = data
    for secret in secrets:
        redacted = redacted.replace(secret, MARKER)
    if redacted == data:
        return False
    with open(path, "wb") as handle:
        handle.write(redacted)
    return True


def scan(roots: list[str], secrets: list[bytes], skip: tuple[str, ...] = ()) -> dict:
    exposed: list[str] = []
    files = 0
    if not secrets:
        return {"exposed": [], "files": 0, "secrets": 0}
    for root in roots:
        if os.path.isfile(root):
            candidates = [root]
        else:
            candidates = (os.path.join(base, name) for base, dirs, names in os.walk(root) for name in names)
        for path in candidates:
            if any(path == item or path.startswith(item.rstrip("/") + "/") for item in skip):
                continue
            files += 1
            if redact_file(path, secrets):
                exposed.append(path)
    return {"exposed": sorted(exposed), "files": files, "secrets": len(secrets)}


def main(argv: list[str]) -> int:
    auth, roots, skip = [], [], []
    args = iter(argv)
    for arg in args:
        target = {"--auth": auth, "--root": roots, "--skip": skip}[arg]
        target.append(next(args))
    secrets: set[bytes] = set()
    for path in auth:
        try:
            with open(path, "rb") as handle:
                secrets.update(secret_values(handle.read()))
        except OSError:
            continue
    ordered = sorted(secrets, key=len, reverse=True)
    print(json.dumps(scan(roots, ordered, tuple(skip)), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
