"""Workspace hash manifests (``sha256sum`` format) and the candidate-at-start vs after-run diff."""

from __future__ import annotations

import hashlib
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
        entries[name[2:] if name.startswith("./") else name] = digest
    return entries


def build_manifest(root: Path) -> str:
    """Same format the container collect hook writes, computed on a host directory."""

    lines = []
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix().encode()):
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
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
