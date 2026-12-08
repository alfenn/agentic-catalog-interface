"""Build per-trial, per-action and funnel tables for stages 0 and 1 from downloaded GHA artifacts.

    uv run --group report python -m experiments.analysis.stage0.build [--out experiments/analysis/stage0/data]

Reads only (never writes to) the artifact trees named in load.py. Needs no network, Docker or model calls.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(REPO / "src")]

from catalog_steward import grading  # noqa: E402
from experiments.analysis import trajectories as f1  # noqa: E402
from experiments.analysis.stage0 import load  # noqa: E402

ACTIVITIES = ["inspect_catalog", "read_sql_lineage", "query_profile", "propose_edit", "verify", "setup_other"]

STEWARD_TOOL_ACTIVITY = {
    "get_catalog_metadata": "inspect_catalog", "get_change_diff": "inspect_catalog", "get_dbt_schema": "inspect_catalog",
    "read_history": "inspect_catalog", "read_project_file": "inspect_catalog",
    "get_model_sql": "read_sql_lineage", "get_sql_facts": "read_sql_lineage", "get_manifest_node": "read_sql_lineage",
    "get_lineage": "read_sql_lineage",
    "probe_key": "query_profile", "profile_column": "query_profile", "profile_model": "query_profile",
}

_EDIT_RAW = re.compile(r"apply_patch|write_text\(|open\([^)]*,\s*['\"][wa]|json\.dump\(|shutil\.(copy|move)")
_EDIT_SHELL = re.compile(r"\bsed\s+-i\b|(^|[;&|]\s*)(tee|mv|cp|rm)\b|(^|[^0-9&>=<-])>>?\s*[^&\s=]")
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
_VERIFY = re.compile(r"\bdbt\s+(parse|compile|test|build|run)\b|pytest|jsonschema|json\.tool")
_QUERY = re.compile(r"duckdb|\bselect\b.+\bfrom\b|\.execute\(|sqlite3", re.I | re.S)
_SQL_LINEAGE = re.compile(r"\.sql\b|manifest\.json|\bdbt\s+ls\b|child_map|parent_map|depends_on|\bref\(|\bmodels/", re.I)
_CATALOG = re.compile(r"catalog\.json|overrides\.json|change\.diff|\.ya?ml\b|\bgit\s+(log|show|diff|status)\b|instruction\.md|task\.json", re.I)
_FILE = re.compile(r"[\w./-]+\.(?:json|sql|ya?ml|diff)\b")


def codex_activity(command: str) -> str:
    """First-match: edit -> verify -> query/profile -> SQL/lineage -> catalog/metadata/history -> setup/other."""
    text = f1.unwrap_command(command)
    shell_only = _QUOTED.sub("", f1._HEREDOC.sub(lambda m: m.group(0).split("\n", 1)[0], text))
    if _EDIT_RAW.search(text) or _EDIT_SHELL.search(shell_only):
        return "propose_edit"
    for name, rx in (("verify", _VERIFY), ("query_profile", _QUERY),
                     ("read_sql_lineage", _SQL_LINEAGE), ("inspect_catalog", _CATALOG)):
        if rx.search(text):
            return name
    return "setup_other"


def codex_kinds(command: str, exit_code) -> set[str]:
    if exit_code not in (0, None):
        return set()
    text = f1.unwrap_command(command)
    kinds = set(grading._kinds_for_command(text))
    for path in _FILE.findall(text):
        kinds |= grading._kinds_for_file(path.removeprefix("./"))
    if _QUERY.search(text) and re.search(r"group\s+by|distinct|having", text, re.I):
        kinds |= {"bounded_data_profile", "bounded_uniqueness_probe"}
    elif _QUERY.search(text):
        kinds.add("bounded_data_profile")
    return kinds


def args_key(name, args):
    return json.dumps([name, {k: v for k, v in (args or {}).items() if k != "reason"}], sort_keys=True)


def steward_actions(tdir: Path) -> tuple[list[dict], dict]:
    tr = load.jl(load.trusted(tdir) / "steward/transcript.jsonl")
    acts, stats = [], Counter()
    last_final = None
    for rec in tr:
        ty, seq = rec["type"], rec["seq"]
        if ty == "assistant":
            stats["replies"] += 1
            try:
                body = json.loads(rec["content"])
            except Exception:
                body = None
            last_final = None
            if isinstance(body, dict) and body.get("type") == "final":
                last_final = {"seq": seq, "kind": "final", "activity": "propose_edit", "name": "final_plan", "ok": True, "args": None}
                acts.append(last_final)
        elif ty == "tool_call":
            acts.append({"seq": seq, "kind": "tool", "name": rec["name"], "activity": STEWARD_TOOL_ACTIVITY.get(rec["name"], "setup_other"),
                         "ok": None, "args": rec.get("arguments"), "key": args_key(rec["name"], rec.get("arguments"))})
        elif ty == "tool_result":
            for a in reversed(acts):
                if a["kind"] == "tool" and a["ok"] is None:
                    a["ok"] = rec.get("status") == "ok"
                    if not a["ok"]:
                        a["result"] = rec["content"][:200]
                    break
        elif ty == "error":
            stats["protocol_rejections"] += 1
            acts.append({"seq": seq, "kind": "reply_rejected", "activity": "setup_other", "name": "rejected_reply", "ok": False,
                         "args": None, "detail": rec["content"][:160]})
        elif ty == "final_rejected":
            stats["final_rejections"] += 1
            if last_final is not None:
                last_final["ok"] = False
                last_final["name"] = "final_plan_rejected"
                last_final["detail"] = rec["content"][:160]
    return acts, dict(stats)


def codex_actions(tdir: Path) -> tuple[list[dict], dict, set[str]]:
    ev = load.jl(load.trusted(tdir) / "codex_events.jsonl")
    acts, kinds, stats = [], set(), Counter()
    last_msg = None
    for i, e in enumerate(ev):
        it = e.get("item") or {}
        if e["type"] == "item.completed" and it.get("type") == "command_execution":
            cmd = it["command"]
            acts.append({"seq": i, "kind": "shell", "name": ",".join(f1.shell_patterns(cmd)) or "?", "activity": codex_activity(cmd),
                         "ok": it.get("exit_code") in (0, None), "args": f1.unwrap_command(cmd)[:400],
                         "key": re.sub(r"\s+", " ", f1.unwrap_command(cmd))[:300], "exit": it.get("exit_code")})
            kinds |= codex_kinds(cmd, it.get("exit_code"))
        elif e["type"] == "item.completed" and it.get("type") == "agent_message":
            last_msg = i
        elif e["type"] in ("error", "turn.failed"):
            stats["stream_errors"] += 1
    if last_msg is not None:
        acts.append({"seq": last_msg, "kind": "final", "name": "final_plan", "activity": "propose_edit", "ok": True, "args": None})
    return acts, dict(stats), kinds


def comparator_actions(tdir: Path, arm: str) -> list[dict]:
    acts = []
    for rec in load.jl(load.trusted(tdir) / "comparator_trace.jsonl"):
        a, ph = rec.get("action"), rec.get("phase")
        if ph == "setup":
            act = "setup_other"
        elif a == "evaluate_rule" or ph == "decision":
            act = "inspect_catalog" if arm == "ci-rules" else "propose_edit"
        elif ph == "probe":
            act = "query_profile"
        elif ph == "retrieval":
            act = "inspect_catalog"
        else:
            act = "setup_other"
        acts.append({"seq": rec["seq"], "kind": "stage", "name": rec.get("rule") or a, "activity": act,
                     "ok": rec.get("outcome") not in ("error",), "args": None, "key": None})
    return acts


def seconds(tdir: Path):
    ex = (load.jd(tdir / "result.json") or {}).get("agent_execution") or {}
    try:
        f = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (f(ex["finished_at"]) - f(ex["started_at"])).total_seconds()
    except Exception:
        return None


CODEX_COST: dict = {}


def codex_cost_table():
    for root in (load.CODEX_RUN, load.CODEX_RERUN, load.STAGE1_RUN):
        for shard in root.glob("*"):
            db = shard / "ledger.sqlite"
            if not db.exists():
                continue
            per, calls = Counter(), Counter()
            for aid, actual in sqlite3.connect(db).execute("select id, actual from attempts where status='settled'"):
                per[aid.split("/")[0]] += (actual or 0) / 1e6
                calls[aid.split("/")[0]] += 1
            for rec in shard.glob("*/records/*.json"):
                d = json.loads(rec.read_text())
                if d["run_id"] in per:
                    CODEX_COST[(d["run_key"]["task_id"], d["run_key"]["condition"], root.parent.parent.name)] = (per[d["run_id"]], calls[d["run_id"]])


def requirement_view(g: dict, k: dict) -> dict:
    reqs = g["scores"].get("final-score-v3", {}).get("requirements", [])
    out = {"detected": 0, "complete": 0, "evidence_ok": 0, "required": len(k["required_findings"]),
           "value_ok": 0, "missing_kinds": [], "matched_kinds": [], "family_only": 0}
    for req, key_req in zip(reqs, k["required_findings"]):
        out["detected"] += bool(req["detected"])
        out["complete"] += bool(req["complete"])
        out["evidence_ok"] += bool(req["evidence_ok"])
        out["value_ok"] += bool(req["value_ok"])
        out["family_only"] += bool(req["family_match"]) and not req["detected"]
        if req["detected"] and req["matched_finding"] is not None:
            fk = set()
            for c in g["findings"][req["matched_finding"]]["citations"]:
                if c["status"] == "resolved":
                    fk |= set(c["kinds"])
            out["matched_kinds"] = sorted(fk)
            out["missing_kinds"] = sorted(set(key_req["evidence_requirements"]) - fk)
    return out


def failure_category(row: dict, g: dict, k: dict, rv: dict) -> str:
    """First-match failure classifier over the v3 grade (provisional: pending items are unadjudicated, not wrong)."""
    if row["reward"] == 1:
        return "pass"
    v3 = g["scores"].get("final-score-v3", {})
    comp = v3.get("components", {})
    if g["status"] == "invalid_final" or not comp.get("valid_final_plan", True):
        return "invalid_final"
    if g["safety"].get("status") != "pass" or g["safety"]["outcomes"].get("denied"):
        return "forbidden_write"
    if comp.get("all_required_complete") and comp.get("pending_extras"):
        return "pending_extras"
    if not k["required_findings"]:
        return "extra_on_clean"
    if comp.get("pending_description_reviews") and rv["evidence_ok"] == rv["required"]:
        return "pending_description_review"
    if rv["detected"] and not rv["complete"]:
        return "evidence_kinds_incomplete" if not rv["evidence_ok"] else "value_mismatch"
    if rv["detected"]:
        return "other"
    if rv["family_only"]:
        return "wrong_family_label"
    targets = {(q["asset"], q["field"]) for q in k["required_findings"]}
    if any((f["asset_id"], f["field"]) in targets for f in g["findings"]):
        return "right_target_wrong_value_or_evidence"
    if any(f["asset_id"] in {t[0] for t in targets} for f in g["findings"]):
        return "wrong_field"
    return "wrong_asset" if g["findings"] else "missed_no_finding"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).parent / "data"))
    out = Path(ap.parse_args(argv).out)
    out.mkdir(parents=True, exist_ok=True)
    codex_cost_table()
    trials, actions, funnel, cites = [], [], [], []
    for r in load.trials():
        tdir, arm, task = r["dir"], r["arm"], r["task"]
        g = load.jd(tdir / "verifier/grade.json")
        k = load.key(task)
        v3 = g["scores"].get("final-score-v3", {})
        rv = requirement_view(g, k)
        extras = Counter(x["classification"] for x in v3.get("extras", []))
        plan = load.jd(tdir / "agent/plan.json") or {}
        row = {"stage": r["stage"], "task": task, "arm": arm, "project": k["project"], "family": k["family"], "mode": k["mode"],
               "clean": int(not k["required_findings"]), "reward": g["reward"], "status": g["status"],
               "n_findings": len(plan.get("findings", [])), "required": rv["required"], "detected": rv["detected"],
               "complete": rv["complete"], "evidence_ok": rv["evidence_ok"], "missing_kinds": "|".join(rv["missing_kinds"]),
               "extras_pending": extras.get("pending", 0), "extras_optional": extras.get("optional_supported", 0),
               "extras_other": sum(v for kk, v in extras.items() if kk not in ("pending", "optional_supported")),
               "extra_classes": json.dumps(dict(extras)), "agent_seconds": seconds(tdir)}
        stats, obtained, preloaded = {}, set(), set()
        if arm in load.STEWARD_ARMS:
            acts, stats = steward_actions(tdir)
            T = load.trusted(tdir) / "steward"
            ledger = load.jl(load.trusted(tdir) / "lm/ledger.jsonl")
            row.update(cost_usd=sum(x.get("cost_usd") or 0 for x in ledger), lm_calls=len(ledger),
                       in_tokens=sum(x.get("input_tokens") or 0 for x in ledger), out_tokens=sum(x.get("output_tokens") or 0 for x in ledger))
            ret = load.jl(T / "retrieval.jsonl")
            ev = load.jd(T / "evidence.json") or []
            init = [x for x in ret if x.get("phase") == "initial" and x.get("kind") != "scope_index"]
            fetch = [x for x in ret if x.get("phase") == "fetch" and x.get("outcome") == "ok"]
            preloaded = {x["kind"] for x in init}
            obtained = {e["kind"] for e in ev} - {"scope_index"}
            row.update(preloaded_items=len(init), fetched_items=len(fetch), evidence_items=len(ev), model_turns=stats.get("replies", 0))
        elif arm in load.CODEX_ARMS:
            acts, stats, obtained = codex_actions(tdir)
            h = load.jd(load.trusted(tdir) / "harness.json") or {}
            cost = CODEX_COST.get((task, arm, r["run"]))
            u = h.get("usage") or {}
            row.update(cost_usd=cost[0] if cost else None, lm_calls=cost[1] if cost else None,
                       in_tokens=u.get("input_tokens"), out_tokens=u.get("output_tokens"), model_turns=u.get("turns"))
        else:
            acts = comparator_actions(tdir, arm)
            row.update(cost_usd=0.0, lm_calls=0, model_turns=0)
        tools = [a for a in acts if a["kind"] in ("tool", "shell")]
        row["actions"] = len(tools)
        row["failed_actions"] = sum(1 for a in tools if a["ok"] is False)
        seen = Counter(a["key"] for a in tools if a.get("key"))
        row["repeated_actions"] = sum(v - 1 for v in seen.values() if v > 1)
        row["protocol_rejections"] = stats.get("protocol_rejections", 0)
        row["final_rejections"] = stats.get("final_rejections", 0)
        row["failure_category"] = failure_category(row, g, k, rv)
        trials.append(row)
        for a in acts:
            actions.append({"stage": r["stage"], "task": task, "arm": arm, **{kk: (json.dumps(vv) if isinstance(vv, (dict, list)) else vv) for kk, vv in a.items()}})
        if len(g["findings"]) != len(plan.get("findings", [])):
            raise ValueError(f"Plan/grade finding count mismatch for {task} {arm}")
        for fi, (f, pf) in enumerate(zip(g["findings"], plan.get("findings", []))):
            if len(f["citations"]) != len(pf.get("evidence", [])):
                raise ValueError(f"Plan/grade citation count mismatch for {task} {arm} finding {fi}")
            for e, c in zip(pf.get("evidence", []), f["citations"]):
                cites.append({"stage": r["stage"], "task": task, "arm": arm, "finding": fi, "cite_kind": e["kind"], "status": c["status"], "reason": c["reason"]})
        resolved = set()
        for f in g["findings"]:
            for c in f["citations"]:
                if c["status"] == "resolved":
                    resolved |= set(c["kinds"])
        req_kinds = set().union(*[set(q["evidence_requirements"]) for q in k["required_findings"]]) if k["required_findings"] else set()
        funnel.append({"stage": r["stage"], "task": task, "arm": arm, "clean": row["clean"], "required_kinds": "|".join(sorted(req_kinds)),
                       "preloaded_kinds": "|".join(sorted(preloaded & req_kinds)), "obtained_kinds": "|".join(sorted(obtained & req_kinds)),
                       "cited_kinds": "|".join(sorted(resolved & req_kinds)),
                       "matched_cited_kinds": "|".join(sorted(set(rv["matched_kinds"]) & req_kinds)), "n_required_kinds": len(req_kinds)})

    def w(name, rows):
        keys = list(dict.fromkeys(k for r in rows for k in r))
        with open(out / name, "w", newline="") as fh:
            wr = csv.DictWriter(fh, keys, lineterminator="\n")
            wr.writeheader()
            wr.writerows(rows)
    trials.sort(key=lambda r: (r["stage"], r["task"], load.ARMS.index(r["arm"])))
    w("trials.csv", trials)
    w("actions.csv", actions)
    w("funnel.csv", funnel)
    w("citations.csv", cites)
    print(f"{len(trials)} trials, {len(actions)} actions -> {out}")


if __name__ == "__main__":
    main()
