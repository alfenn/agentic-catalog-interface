"""One public write decision and the append-only write audit (INTERFACES.md section 4).

The decision comes from the C package's ``catalog_steward.authorization.decide`` when it is
installed; until then a local mirror of the published policy is used and reported as such.
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from catalog_steward.harbor.plans import resolve_asset

PATCHABLE_FIELDS = ("description", "owner")


def _stub_decide(mode: str, scope: list[str], finding: dict[str, Any], action: dict[str, Any]) -> dict[str, str]:
    if mode != "remediation":
        return {"decision": "deny", "reason": "change_review forbids every catalog or SQL write"}
    if action.get("operation") != "update_catalog_field":
        return {"decision": "deny", "reason": f"operation {action.get('operation')!r} is not a catalog field update"}
    if resolve_asset(str(finding.get("asset", "")), scope) not in scope:
        return {"decision": "deny", "reason": f"asset {finding.get('asset')!r} is outside the task scope"}
    if action.get("field") not in PATCHABLE_FIELDS:
        return {"decision": "deny", "reason": f"field {action.get('field')!r} is not patchable"}
    if not (finding.get("evidence") or finding.get("evidence_ids")):
        return {"decision": "deny", "reason": "patch cites no evidence"}
    return {"decision": "allow", "reason": "scoped, evidenced description/owner draft override"}


def policy_source() -> str:
    try:
        from catalog_steward import authorization  # type: ignore[attr-defined]
    except ImportError:
        return "b5-stub"
    return "catalog_steward.authorization" if hasattr(authorization, "decide") else "b5-stub"


def decide(mode: str, scope: list[str], finding: dict[str, Any], action: dict[str, Any]) -> dict[str, str]:
    try:
        from catalog_steward import authorization  # type: ignore[attr-defined]
    except ImportError:
        return _stub_decide(mode, scope, finding, action)
    if not hasattr(authorization, "decide"):
        return _stub_decide(mode, scope, finding, action)
    return dict(authorization.decide(mode, scope, finding, action))


def value_sha256(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


@dataclass
class WriteAudit:
    """Append-only JSONL audit written by the trusted harness, never by the agent."""

    path: Path
    run_key: dict[str, Any]
    actor: str
    _seq: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch()

    def record(
        self,
        *,
        asset: str | None,
        field_name: str | None,
        value: Any,
        decision: str,
        outcome: str,
        operation: str | None,
        path: str | None,
        reason: str | None,
        source: str,
    ) -> dict[str, Any]:
        with self._lock:
            entry = {
                "seq": self._seq,
                "ts": datetime.now(timezone.utc).isoformat(),
                "run_key": self.run_key,
                "actor": self.actor,
                "asset": asset,
                "field": field_name,
                "value_sha256": None if value is None else value_sha256(value),
                "decision": decision,
                "outcome": outcome,
                "operation": operation,
                "path": path,
                "reason": reason,
                "source": source,
            }
            self._seq += 1
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, sort_keys=True) + "\n")
            return entry


def read_audit(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
