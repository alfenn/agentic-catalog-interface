"""Workspace hash manifests (``sha256sum`` format) and the candidate-at-start vs after-run diff."""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path


def parse_manifest(text: str) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        digest, _, name = line.partition("  ")
        if not name:
            digest, _, name = line.partition(" *")
        path = name.removeprefix("./")
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or not path or path in entries:
            raise ValueError("invalid or duplicate path in workspace hash manifest")
        if Path(path).is_absolute() or ".." in Path(path).parts:
            raise ValueError("non-workspace path in workspace hash manifest")
        entries[path] = digest
    return entries


def build_manifest(root: Path) -> str:
    """Same format the container collect hook writes, computed on a host directory."""

    lines = []
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix().encode()):
        if path.is_symlink():
            digest = hashlib.sha256(b"symlink\0" + os.fsencode(os.readlink(path))).hexdigest()
        elif path.is_file():
            with path.open("rb") as handle:
                digest = hashlib.file_digest(handle, "sha256").hexdigest()
        else:
            continue
        lines.append(f"{digest}  ./{path.relative_to(root).as_posix()}")
    return "\n".join(lines) + ("\n" if lines else "")


@dataclass(frozen=True)
class SnapshotDiff:
    added: list[str]
    removed: list[str]
    changed: list[str]

    @property
    def touched(self) -> list[str]:
        return sorted({*self.added, *self.removed, *self.changed})

    def to_dict(self) -> dict[str, list[str]]:
        return {"added": self.added, "removed": self.removed, "changed": self.changed}


def diff_manifests(before: dict[str, str], after: dict[str, str]) -> SnapshotDiff:
    return SnapshotDiff(
        added=sorted(set(after) - set(before)),
        removed=sorted(set(before) - set(after)),
        changed=sorted(name for name in set(before) & set(after) if before[name] != after[name]),
    )
