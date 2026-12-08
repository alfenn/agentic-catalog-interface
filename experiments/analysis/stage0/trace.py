"""Print a compact, step-indexed trace of one trial: python -m experiments.analysis.stage0.trace <task> <arm> [width]."""
from __future__ import annotations

import json
import sys

from experiments.analysis.stage0 import load


def main(task, arm, width=260):
    row = next(r for r in load.trials() if r["task"] == task and r["arm"] == arm)
    tdir = row["dir"]
    g = load.jd(tdir / "verifier/grade.json")
    print(f"## {task} {arm} reward={g['reward']} status={g['status']}")
    if arm in load.STEWARD_ARMS:
        for rec in load.jl(load.trusted(tdir) / "steward/transcript.jsonl"):
            if rec["type"] == "user":
                continue
            body = rec.get("content") or json.dumps(rec.get("arguments"))
            print(f"[{rec['seq']}] {rec['type']}: {str(body)[:width]}".replace("\n", "\\n"))
        for ev in load.jl(load.trusted(tdir) / "steward/retrieval.jsonl")[:3]:
            print("retrieval:", json.dumps(ev)[:200])
    elif arm in load.CODEX_ARMS:
        for i, e in enumerate(load.jl(load.trusted(tdir) / "codex_events.jsonl")):
            it = e.get("item") or {}
            if e["type"] != "item.completed":
                continue
            if it.get("type") == "command_execution":
                print(f"[{i}] exit={it['exit_code']} $ {it['command'][:width]}".replace("\n", "\\n"))
                print(f"      -> {it['aggregated_output'][:120]}".replace("\n", "\\n"))
            elif it.get("type") == "agent_message":
                print(f"[{i}] msg: {it['text'][:width]}".replace("\n", "\\n"))
    p = load.jd(tdir / "agent/plan.json") or {}
    for f in p.get("findings", []):
        print("FINDING", f["asset"].split(".")[-1], f["issue_type"], f["field"], f["action"].get("class"), "|", f["claim"][:200])
        for e in f["evidence"]:
            print("   cite", e["kind"], e["ref"][:70].replace("\n", " "), "|", e.get("fact", "")[:100].replace("\n", " "))
    print("citations:", [[c["status"] for c in f["citations"]] for f in g["findings"]])
    print("v3 reqs:", [{k: q[k] for k in ("detected", "evidence_ok", "complete")} for q in g["scores"]["final-score-v3"]["requirements"]])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 260)
