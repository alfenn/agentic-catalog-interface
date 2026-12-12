"""Render the four F5 figures from the normalized F1 run and event tables."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from experiments.analysis import trajectories as f1

ACTIVITY = dict(zip(f1.CATEGORIES, ("Inspect", "Query/profile", "Edit/propose", "Verify", "Setup/other")))
PANELS = {
    "steward_tool": ("Steward tools", "tool invocations"),
    "shell_pattern": ("Codex shell patterns", "shell invocations"),
    "ci_rule": ("CI rules", "rule evaluations"),
    "gx_expectation": ("GX expectations", "expectation evaluations"),
}
ACTOR_PANEL = dict(zip(("steward", "codex", "ci", "gx"), PANELS))
OUTCOMES = ("success", "failure", "timeout", "unknown", "unscored")
OUTCOME_COLORS = dict(zip(OUTCOMES, ("#177c6a", "#bb4e59", "#ac6600", "#797e86", "#653ba1")))
MARKS = {
    "new_read": ("o", "#177c6a"),
    "repeat_same_output": ("s", "#2a5db0"),
    "repeat_changed_output": ("D", "#653ba1"),
    "repeat_error": ("X", "#bb4e59"),
    "repeat_unknown_output": ("P", "#797e86"),
    "failure": ("x", "#bb4e59"),
    "incomplete": ("v", "#ac6600"),
    "repair": ("^", "#ac6600"),
    "final": ("*", "#181e29"),
    "missing_final": ("v", "#bb4e59"),
    "other": (".", "#797e86"),
}
METRICS = {
    "steward_replies": ("Steward model replies", {"steward"}),
    "codex_cli_turns": ("Codex CLI turns", {"codex"}),
    "shell_calls": ("Codex shell invocations", {"codex"}),
    "steps": ("Deterministic workflow steps", {"ci", "gx"}),
    "environment_setup_seconds": ("Environment setup (s)", None),
    "agent_setup_seconds": ("Agent setup (s)", None),
    "agent_phase_seconds": ("Agent phase (s)", None),
    "verifier_seconds": ("External verifier (s)", None),
    "archive_seconds": ("Archived runner time (s; pilot only)", None),
    "calls_to_first_finding": ("Calls to first evidence-backed finding", {"steward", "codex"}),
    "seconds_to_first_finding": ("Seconds to first evidence-backed finding", {"steward", "codex"}),
    "assets_read": ("Distinct assets read", None),
    "assets_cited": ("Distinct assets cited", None),
    "evidence_read": ("Distinct evidence delivered", None),
    "cited_items": ("Distinct evidence IDs cited", None),
    "repairs": ("Plan rejections (repair opportunities)", {"steward"}),
}
TIMED_PHASES = ("environment_setup", "agent_setup", "agent_phase", "verifier")
CALL_EVENTS = {"tool_call", "shell_call", "file_change", "web_search", "mcp_tool_call"}
FAILURES = {"error", "failed", "timeout", "denied", "refused", "invalid_args", "unknown_tool"}
TERMINAL_FAILURES = {"invalid_final", "cancelled", "provider_error", "context_limit", "output_limit"}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _batched(values: list[Any], size: int) -> list[list[Any]]:
    return [values[index:index + size] for index in range(0, len(values), size)] or [[]]


def _coverage(rows: list[dict[str, Any]], available) -> dict[str, int]:
    return {"n_available": len({row["run_id"] for row in rows if available(row)}),
            "n_eligible": len({row["run_id"] for row in rows})}


def _event_locator(event: dict[str, Any]) -> dict[str, Any]:
    source = event["source"]
    return {"run_id": event["run_id"], "seq": event["seq"], "source_artifact": source["artifact"],
            "source_line": source["line"]}


def _run_locator(run: dict[str, Any]) -> dict[str, Any]:
    return {"run_id": run["run_id"], "seq": None, "source_artifact": run["artifact"], "source_line": None}


LOCATOR_FIELDS = ["run_id", "seq", "source_artifact", "source_line"]


def load_tables(root: Path, cohort: str) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Load one and only one study from an F1 export; never discover or grade trials."""
    study = {"pilot": "midway", "heldout": "final-v1"}[cohort]
    source_runs = _read_csv(root / "runs.csv")
    if not source_runs or {row["study"] for row in source_runs} != {study}:
        raise ValueError(f"{cohort} requires a nonempty F1 export exclusively of {study}")
    runs = []
    seen = set()
    for line, row in enumerate(source_runs, start=2):
        if row["run_id"] in seen:
            raise ValueError(f"duplicate run_id: {row['run_id']}")
        seen.add(row["run_id"])
        runs.append({**row, "facet": row["project"] or "project unavailable", "normalized_line": line})
    events: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with (root / "events.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            event = json.loads(line)
            if event["run_id"] not in seen:
                raise ValueError(f"event for unknown run_id: {event['run_id']}")
            events[event["run_id"]].append(event)
    for items in events.values():
        items.sort(key=lambda event: event["seq"])
        if len(items) != len({event["seq"] for event in items}):
            raise ValueError(f"duplicate event seq for {items[0]['run_id']}")
    return runs, events


def _pilot_outcomes(runs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    outcomes = {}
    archive = f1.RESULTS.resolve()
    for run in runs:
        receipt = (f1.REPO_ROOT / run["artifact"]).resolve()
        if not receipt.is_relative_to(archive) or not receipt.is_file():
            continue
        score = json.loads(receipt.read_text(encoding="utf-8")).get("score") or {}
        if isinstance(score.get("episode_success"), bool):
            outcomes[run["run_id"]] = {
                "outcome": "success" if score["episode_success"] else "failure",
                "score_version": score.get("scoring_version") or "midway archive",
                "required_missed": score.get("false_negatives"),
                "source_artifact": run["artifact"],
                "source_line": None,
            }
    return outcomes


def outcomes_for(runs: list[dict[str, Any]], cohort: str, scores: Path | None) -> dict[str, dict[str, Any]]:
    """Preserve terminal failures; don't turn completed execution or a frozen reward into a v3 pass."""
    provided = _pilot_outcomes(runs) if cohort == "pilot" and scores is None else {}
    if scores is not None:
        for row in _read_csv(scores):
            if row["run_id"] in provided:
                raise ValueError(f"duplicate score for {row['run_id']}")
            expected = "midpoint-score-v1" if cohort == "pilot" else "final-score-v3"
            if row["score_version"] != expected or row["outcome"] not in {"success", "failure"} or not row["source_artifact"]:
                raise ValueError(f"invalid score row for {row['run_id']}: need {expected}, a scored outcome and locator")
            if row.get("required_missed") and not row["required_missed"].isdecimal():
                raise ValueError(f"required_missed must be a nonnegative integer: {row['run_id']}")
            provided[row["run_id"]] = row
        if set(provided) - {run["run_id"] for run in runs}:
            raise ValueError("score CSV includes runs outside the selected cohort")
    outcomes = {}
    for run in runs:
        info = {"outcome": "unknown", "score_version": None, "source_artifact": run["artifact"], "source_line": None}
        if run["status"] == "timeout":
            info["outcome"] = "timeout"
        elif run["status"] == "infra_error" or run["accepted"].lower() == "false":
            info["outcome"] = "unscored"
        elif run["status"] in TERMINAL_FAILURES:
            info["outcome"] = "failure"
        else:
            info = provided.get(run["run_id"], info)
        outcomes[run["run_id"]] = info
    return outcomes


def _trace_available(run: dict[str, Any], items: list[dict[str, Any]]) -> bool:
    actor = run["actor"]
    if actor == "steward":
        return any(event["actor"] == actor and event["action"] in {"prompt", "model_reply", "tool_call"} for event in items)
    if actor == "codex":
        return any(event["source"]["artifact"].endswith(("events.jsonl", "codex_events.jsonl")) and
                   event["action"] != "unknown" for event in items)
    return any(event["actor"] == actor and event["action"] != "unknown" for event in items)


def activity_data(runs, events):
    counts = Counter()
    members = defaultdict(list)
    telemetry_runs = defaultdict(set)
    sources = []
    for run in runs:
        run_id, actor = run["run_id"], run["actor"]
        if actor not in ACTOR_PANEL:
            continue
        items = events.get(run_id, [])
        panel = "deterministic steps" if actor in {"ci", "gx"} else "agent calls"
        group = (panel, run["condition"], run["facet"])
        members[group].append({**run, "trace_available": _trace_available(run, items)})
        for event in items:
            if event["action"] == "unknown":
                continue
            category = f1.event_category(event)
            target = group
            if event["phase"] == "preload":
                target, category = ("separate telemetry", *group[1:]), "preload_event"
            elif event["actor"] == "verifier" and event["action"] == "verifier":
                target, category = ("separate telemetry", *group[1:]), "external_verifier_event"
            if category not in ACTIVITY and target == group:
                continue
            if target != group:
                telemetry_runs[target, category].add(run_id)
            failed = (event.get("detail") or {}).get("category") == f1.TOOL_FAILURE
            counts[target, category] += 1
            counts[target, category, "failed"] += failed
            sources.append({**_event_locator(event), **_group_columns(target), "category": category, "failed": failed})
    output = []
    for group, rows in sorted(members.items()):
        total = sum(counts[group, name] for name in ACTIVITY)
        coverage = _coverage(rows, lambda row: row["trace_available"])
        for name in ACTIVITY:
            output.append({**_group_columns(group), **coverage, "category": name,
                           "numerator": counts[group, name], "denominator": total,
                           "share": counts[group, name] / total if total else None,
                           "failed": counts[group, name, "failed"]})
        separate = ("separate telemetry", *group[1:])
        for name in ("preload_event", "external_verifier_event"):
            output.append({**_group_columns(separate), "n_available": len(telemetry_runs[separate, name]),
                           "n_eligible": len(rows),
                           "category": name, "numerator": counts[separate, name], "denominator": None, "share": None,
                           "failed": counts[separate, name, "failed"]})
    return output, sources


def _group_columns(group: tuple[str, str, str]) -> dict[str, str]:
    panel, condition, facet = group
    return {"panel": panel, "condition": condition, "facet": facet}


def popularity_data(runs, events):
    groups, names = defaultdict(list), defaultdict(set)
    totals, counts = Counter(), Counter()
    sources = []
    for run in runs:
        panel = ACTOR_PANEL.get(run["actor"])
        if panel is None:
            continue
        items = events.get(run["run_id"], [])
        group = (panel, run["condition"], run["facet"])
        groups[group].append({**run, "trace_available": _trace_available(run, items)})
        for event in items:
            action, rule = event["action"], event.get("rule")
            if panel == "steward_tool" and action == "tool_call":
                patterns = [event.get("tool")]
            elif panel == "shell_pattern" and action == "shell_call":
                patterns = (event.get("detail") or {}).get("patterns") or []
            elif panel == "ci_rule" and action == "evaluate_rule":
                patterns = [rule]
            elif panel == "gx_expectation" and action == "gx_expectation":
                patterns = [rule]
            else:
                continue
            totals[group] += 1
            source = {**_event_locator(event), **_group_columns(group)}
            sources.append({**source, "contribution": "denominator", "pattern": None})
            for pattern in sorted(set(filter(None, patterns))):
                counts[group, pattern] += 1
                names[panel].add(pattern)
                sources.append({**source, "contribution": "numerator", "pattern": pattern})
    rows = []
    for group, members in sorted(groups.items()):
        coverage = _coverage(members, lambda row: row["trace_available"])
        for pattern in sorted(names[group[0]]) or [None]:
            rows.append({**_group_columns(group), **coverage, "pattern": pattern, "numerator": counts[group, pattern],
                         "denominator": totals[group],
                         "share": counts[group, pattern] / totals[group] if totals[group] and pattern else None})
    return rows, sources


def _lane_events(run, items):
    has_plan_marker = any(event["action"] == "final_plan" for event in items)
    for event in items:
        action = event["action"]
        if action == "final_plan" or (not has_plan_marker and action == "reward" and event["actor"] == "verifier"):
            yield event
        elif event["actor"] == run["actor"] and (
            action in CALL_EVENTS or action == "final_rejected" or
            (run["actor"] in {"ci", "gx"} and action != "unknown" and f1.event_category(event) is not None)
        ):
            yield event


def _failed(event):
    return event["outcome"] in FAILURES or (event.get("detail") or {}).get("category") == f1.TOOL_FAILURE


def timeline_data(runs, events, outcomes, task_id, run_ids=()):
    if run_ids and len(set(run_ids)) != len(run_ids):
        raise ValueError("duplicate --run-id")
    selected = [run for run in runs if run["task_id"] == task_id and (not run_ids or run["run_id"] in run_ids)]
    if not selected or (run_ids and len(selected) != len(run_ids)):
        raise ValueError("timeline runs must exist and share the specified task")
    if len(selected) > 24:
        raise ValueError("select at most 24 timeline runs with --run-id")
    pairs = {(run["project"], run["task_revision"], run["input_hash"]) for run in selected}
    if len(pairs) != 1:
        raise ValueError("timeline runs must share the same project, task revision and input hash")
    rows = []
    for run in sorted(selected, key=lambda run: (run["condition"], run["replicate"], run["attempt"], run["run_id"])):
        run_id = run["run_id"]
        items = events.get(run_id, [])
        previous = {}
        ordinal = 0
        base = {"task_id": task_id, "condition": run["condition"], "replicate": run["replicate"],
                "attempt": run["attempt"], "outcome": outcomes[run_id]["outcome"],
                "outcome_source_artifact": outcomes[run_id]["source_artifact"],
                "outcome_source_line": outcomes[run_id].get("source_line"),
                "required_missed": outcomes[run_id].get("required_missed"),
                "trace_available": _trace_available(run, items)}
        for event in _lane_events(run, items):
            action, mark, prior = event["action"], "other", None
            identity = (event["tool"], event["input_fp"])
            if action in {"final_plan", "reward"}:
                mark = "missing_final" if event["outcome"] == "missing" else "final"
            elif action == "final_rejected":
                mark = "repair"
            else:
                if event["outcome"] == "incomplete":
                    mark = "incomplete"
                elif _failed(event):
                    mark = "failure"
                elif event["phase"] in {"retrieval", "probe"}:
                    mark = "new_read" if event["input_fp"] else "other"
                if event["input_fp"] and identity in previous:
                    prior = previous[identity]
                    if _failed(event) and _failed(prior):
                        mark = "repeat_error"
                    elif not _failed(event) and not _failed(prior) and mark != "incomplete":
                        output, prior_output = event["output_fp"], prior["output_fp"]
                        mark = ("repeat_same_output" if output == prior_output else "repeat_changed_output"
                                ) if output and prior_output else "repeat_unknown_output"
                if event["input_fp"] and event["outcome"] != "incomplete":
                    previous[identity] = event
            if mark not in {"final", "missing_final", "repair"}:
                ordinal += 1
            rows.append({**base, **_event_locator(event), "ordinal": ordinal, "mark": mark, "action": action,
                         "tool": event["tool"], "input_fp": event["input_fp"], "output_fp": event["output_fp"],
                         "event_outcome": event["outcome"], "previous_seq": prior["seq"] if prior else None,
                         "failed": _failed(event)})
        if not any(row["run_id"] == run_id for row in rows):
            rows.append({**base, **_run_locator(run)})
    return rows


def _phase_time(items, name):
    matches = [event for event in items if event["action"] == name and event["actor"] in {"harness", "verifier"}]
    if len(matches) != 1:
        return None, None
    event = matches[0]
    start, end = _number(event["t_start"]), _number(event["t_end"])
    return (end - start if start is not None and end is not None and end >= start else None), event


def distribution_data(runs, events, outcomes, cohort):
    rows = []
    for run in runs:
        actor = run["actor"]
        if actor not in ACTOR_PANEL:
            continue
        run_id = run["run_id"]
        items = events.get(run_id, [])
        available = _trace_available(run, items)
        for metric, (_, actors) in METRICS.items():
            if (actors is not None and actor not in actors) or (metric == "archive_seconds" and cohort != "pilot"):
                continue
            event = None
            if metric.removesuffix("_seconds") in TIMED_PHASES:
                value, event = _phase_time(items, metric.removesuffix("_seconds"))
            elif metric in {"steward_replies", "codex_cli_turns"}:
                expected = "steward_replies" if actor == "steward" else "codex_cli_turns"
                value = _number(run["model_turns"]) if available and run["turn_unit"] == expected else None
            elif metric in {"shell_calls", "steps", "repairs"}:
                value = _number(run[metric]) if available else None
            elif metric == "archive_seconds":
                value = _number(run["agent_seconds"])
            elif metric == "evidence_read":
                value = _distinct_evidence_read(run, items, available)
            else:
                value = _number(run.get(metric))
            info = outcomes[run_id]
            rows.append({**(_event_locator(event) if event is not None else _run_locator(run)),
                         "normalized_run_line": run.get("normalized_line"), "condition": run["condition"],
                         "outcome": info["outcome"], "metric": metric, "value": value,
                         "score_version": info["score_version"], "outcome_source_artifact": info["source_artifact"],
                         "outcome_source_line": info.get("source_line")})
    return rows


def _distinct_evidence_read(run, items, available):
    preloaded, fetched = _number(run["preloaded_items"]), _number(run["fetched_items"])
    if not available or preloaded is None or fetched is None:
        return None
    if run["source"] == "midway-steward" or not min(preloaded, fetched):
        return preloaded + fetched
    initial_ids = {event["evidence_id"] for event in items if event["action"] == "preload_evidence" and event["evidence_id"]}
    fetched_ids = {event["evidence_id"] for event in items if event["action"] == "evidence_fetch" and event["evidence_id"]
                   and not (event.get("detail") or {}).get("duplicate_of")}
    return len(initial_ids | fetched_ids) if len(initial_ids) == preloaded and len(fetched_ids) == fetched else None


def distribution_coverage(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["metric"], row["condition"], row["outcome"]].append(row)
    return [{"metric": key[0], "condition": key[1], "outcome": key[2], **_coverage(members, lambda row: row["value"] is not None)}
            for key, members in sorted(groups.items())]


def _activity_plot(plt, rows, title):
    panels = ("agent calls", "deterministic steps", "separate telemetry")
    colors = ("#237a8a", "#553598", "#ba5c18", "#317244", "#687282")
    height = max(10, max((sum(row["panel"] == panel for row in rows) / 5 for panel in panels[:2]), default=0) * 1.9)
    fig, axes = plt.subplots(3, 1, figsize=(13, height), layout="constrained")
    fig.suptitle(f"{title} · Activity frequency (not elapsed effort)")
    for ax, panel in zip(axes, panels):
        entries = defaultdict(list)
        for row in rows:
            if row["panel"] == panel:
                entries[row["condition"], row["facet"]].append(row)
        ax.set_title(panel.capitalize())
        if not entries:
            ax.text(.5, .5, "No eligible runs", ha="center", transform=ax.transAxes)
            ax.set_axis_off()
            continue
        labels = []
        for y, ((condition, facet), group) in enumerate(sorted(entries.items())):
            suffix = ""
            if panel == "separate telemetry":
                coverage = [f"{row['n_available']}/{row['n_eligible']}" for row in group]
                suffix = f"\n(preload {coverage[0]} · verifier {coverage[1]})"
                for index, row in enumerate(group):
                    ax.barh(y + (.16 if index else -.16), row["numerator"], height=.28, color=colors[index])
                    ax.text(row["numerator"], y + (.16 if index else -.16), f" {row['numerator']}", va="center",
                            fontsize=8)
            else:
                suffix = f" · {group[0]['n_available']}/{group[0]['n_eligible']} traced"
                offset = 0
                for index, row in enumerate(group):
                    share = row["share"] or 0
                    ax.barh(y, share, left=offset, color=colors[index], height=.66)
                    if share >= .11:
                        ax.text(offset + share / 2, y, f"{row['numerator']} · {share:.0%}",
                                ha="center", va="center", color="white", fontsize=8)
                    offset += share
                ax.text(1.01 if offset else .015, y,
                        f"n={group[0]['denominator']}; {sum(row['failed'] for row in group)} failed" if offset else
                        "No observed activity denominator", va="center", fontsize=8)
                if offset:
                    labels_by_category = "   ·   ".join(
                        f"{ACTIVITY[row['category']]} {row['numerator']}/{row['denominator']} ({row['share']:.1%})"
                        for row in group
                    )
                    ax.text(.005, y + .48, labels_by_category, va="center", fontsize=7)
            labels.append(condition + (f" / {facet}" if facet != "project unavailable" else "") + suffix)
        ax.set_yticks(range(len(labels)), labels, fontsize=8)
        ax.set_ylim(-.52, len(labels) - .26)
        ax.invert_yaxis()
        if panel == "separate telemetry":
            ax.set_xlabel("Logged events (not included in activity shares)")
            ax.legend([plt.Rectangle((0, 0), 1, 1, color=color) for color in colors[:2]],
                      ["Preloaded evidence", "External verifier"], loc="upper right", fontsize=8)
        else:
            ax.set_xlim(0, 1.22)
            ax.set_xticks([0, .25, .5, .75, 1], ["0%", "25%", "50%", "75%", "100%"])
            ax.legend([plt.Rectangle((0, 0), 1, 1, color=color) for color in colors],
                      list(ACTIVITY.values()), loc="upper center", bbox_to_anchor=(.5, -.18), ncol=5, fontsize=8)
    return fig


def _popularity_plot(plt, rows, title):
    by_panel = defaultdict(list)
    for row in rows:
        by_panel[row["panel"]].append(row)
    pages = []
    for panel in PANELS:
        entries = by_panel[panel]
        patterns = sorted({row["pattern"] for row in entries if row["pattern"]})
        pages.extend((panel, page) for page in _batched(patterns, 18))
    for offset in range(0, len(pages), 4):
        batch = pages[offset:offset + 4]
        fig, axes = plt.subplots(2, 2, figsize=(15, 12), layout="constrained")
        fig.suptitle(f"{title} · Popularity per invocation (rows may overlap)")
        for ax, (panel, patterns) in zip(axes.flat, batch):
            entries = by_panel[panel]
            label, unit = PANELS[panel]
            ax.set_title(label)
            if not patterns:
                ax.text(.5, .5, "No patterns observed", ha="center", transform=ax.transAxes)
                ax.set_axis_off()
                continue
            index = {(row["condition"], row["facet"], row["pattern"]): row for row in entries}
            columns = sorted({(row["condition"], row["facet"]) for row in entries})
            matrix = [[index[(*col, pattern)]["share"] for col in columns] for pattern in patterns]
            ax.imshow([[v if v is not None else math.nan for v in row] for row in matrix],
                      vmin=0, vmax=1, cmap="Blues", aspect="auto")
            ax.set_facecolor("#eceff2")
            for i, row in enumerate(matrix):
                for j, value in enumerate(row):
                    source = index[(*columns[j], patterns[i])]
                    text = "—" if value is None else f"{source['numerator']}/{source['denominator']}\n{value:.0%}"
                    ax.text(j, i, text, ha="center", va="center", fontsize=7,
                            color="white" if value is not None and value > .57 else "#181e29")
            labels = []
            for col in columns:
                coverage = index[(*col, patterns[0])]
                labels.append(f"{col[0]}" + (f" / {col[1]}" if col[1] != "project unavailable" else "") +
                              f"\n{coverage['n_available']}/{coverage['n_eligible']} traced")
            ax.set_xticks(range(len(labels)), labels, rotation=22, ha="right", fontsize=8)
            ax.set_yticks(range(len(patterns)), patterns, fontsize=8)
            ax.set_xlabel(f"Denominator: {unit}")
        for ax in list(axes.flat)[len(batch):]:
            ax.set_axis_off()
        yield fig


def _timeline_plot(plt, rows, title):
    groups = defaultdict(list)
    for row in rows:
        groups[row["run_id"]].append(row)
    coverage = _coverage(rows, lambda row: row["trace_available"])
    fig, ax = plt.subplots(figsize=(13, max(4, 2.7 + .65 * len(groups))), layout="constrained")
    task = rows[0]["task_id"]
    ax.set_title(f"{title} · Paired trajectories: {task}\n"
                 f"{coverage['n_available']}/{coverage['n_eligible']} runs with native traces")
    labels = []
    for y, (run_id, group) in enumerate(groups.items()):
        first = group[0]
        label = f"{first['condition']} r{first['replicate']} a{first['attempt']} · {first['outcome']}"
        if _number(first.get("required_missed")):
            label += f" · missed {first['required_missed']}"
        labels.append(f"{label} · {run_id[:7]}")
        x = [row["ordinal"] for row in group if row.get("ordinal") is not None]
        ax.hlines(y, 0, max(x, default=0), color="#c6cbd4", linewidth=1)
        if not first["trace_available"]:
            ax.text(0, y + .17, "No native trace", fontsize=8)
        for row in group:
            if row.get("ordinal") is None:
                continue
            mark = row["mark"]
            marker, color = MARKS[mark]
            y_mark = y - .13 if mark == "repair" else y + .13 if mark in {"final", "missing_final"} else y
            ax.scatter(row["ordinal"], y_mark, marker=marker, color=color, s=45, zorder=3)
    ax.set_yticks(range(len(labels)), labels, fontsize=8)
    ax.set_xlabel("Within-stream call/step ordinal; repair and final markers do not increment it")
    from matplotlib.ticker import MaxNLocator

    ax.xaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(-.55, len(labels) - .45)
    ax.invert_yaxis()
    ax.grid(axis="x", color="#eee")
    from matplotlib.lines import Line2D

    ax.legend([Line2D([], [], marker=marker, color=color, linestyle="none") for marker, color in MARKS.values()],
              [mark.replace("_", " ") for mark in MARKS], loc="upper center", bbox_to_anchor=(.5, -.2),
              ncol=4, fontsize=8)
    return fig


def _distribution_plot(plt, rows, coverage, title):
    bins = defaultdict(list)
    cover = defaultdict(list)
    for row in rows:
        if row["value"] is not None:
            bins[row["metric"], row["condition"], row["outcome"]].append(row["value"])
    for row in coverage:
        cover[row["metric"]].append(row)
    metrics = [name for name in METRICS if name in cover]
    for batch in _batched(metrics, 4):
        height = max(8.5, max((len(cover[name]) for name in batch), default=0) * .35 + 2)
        fig, axes = plt.subplots(2, 2, figsize=(15, height), layout="constrained")
        fig.suptitle(f"{title} · Per-attempt distributions by outcome (observed / eligible)")
        for ax, name in zip(axes.flat, batch):
            ax.set_title(METRICS[name][0])
            labels = []
            entries = sorted(cover[name], key=lambda row: (row["condition"], OUTCOMES.index(row["outcome"])))
            for y, row in enumerate(entries):
                condition, outcome = row["condition"], row["outcome"]
                values = bins[name, condition, outcome]
                if values:
                    positions = [y] if len(values) == 1 else [y - .19 + .38 * i / (len(values) - 1)
                                                               for i in range(len(values))]
                    ax.scatter(sorted(values), positions, color=OUTCOME_COLORS[outcome], s=20, alpha=.7)
                labels.append(f"{condition} · {outcome} · {row['n_available']}/{row['n_eligible']}")
            if not any(bins[name, row["condition"], row["outcome"]] for row in entries):
                ax.text(.5, .5, "No observations", ha="center", transform=ax.transAxes)
                ax.set_xticks([])
            ax.set_yticks(range(len(labels)), labels, fontsize=7)
            ax.set_ylim(-.5, len(labels) - .5)
            ax.invert_yaxis()
            ax.grid(axis="x", color="#eee")
        for ax in list(axes.flat)[len(batch):]:
            ax.set_axis_off()
        yield fig


def _save_pages(figures, target, plt):
    from matplotlib.backends.backend_pdf import PdfPages

    with PdfPages(target) as pdf:
        for fig in figures:
            pdf.savefig(fig)
            plt.close(fig)


def render(tables: Path, output: Path, *, cohort: str, task_id: str, run_ids=(), scores: Path | None = None):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    runs, events = load_tables(tables, cohort)
    outcomes = outcomes_for(runs, cohort, scores)
    activity, activity_sources = activity_data(runs, events)
    popularity, popularity_sources = popularity_data(runs, events)
    timeline = timeline_data(runs, events, outcomes, task_id, run_ids)
    distributions = distribution_data(runs, events, outcomes, cohort)
    coverage = distribution_coverage(distributions)
    output = output / cohort
    output.mkdir(parents=True, exist_ok=True)
    group = ["panel", "condition", "facet"]
    totals = ["n_available", "n_eligible", "numerator", "denominator", "share"]
    scored = ["outcome", "outcome_source_artifact", "outcome_source_line"]
    timeline_columns = ["task_id", "condition", "replicate", "attempt", *scored, "required_missed", "trace_available", "ordinal",
                        "mark", "action", "tool", "input_fp", "output_fp", "event_outcome", "previous_seq", "failed"]
    for filename, rows, columns in (
        ("activity", activity, [*group, "category", *totals, "failed"]),
        ("activity_sources", activity_sources, [*LOCATOR_FIELDS, *group, "category", "failed"]),
        ("popularity", popularity, [*group, "pattern", *totals]),
        ("popularity_sources", popularity_sources, [*LOCATOR_FIELDS, *group, "contribution", "pattern"]),
        ("timeline", timeline, [*LOCATOR_FIELDS, *timeline_columns]),
        ("distributions", distributions, [*LOCATOR_FIELDS, "normalized_run_line", "condition", "metric", "value",
                                           "score_version", *scored]),
        ("distribution_coverage", coverage, ["metric", "condition", "outcome", "n_available", "n_eligible"]),
    ):
        _write_csv(output / f"{filename}.csv", rows, columns)
    title = "Midway pilot (not evaluation tasks)" if cohort == "pilot" else "Evaluation · normalized traces"
    for name, figures in (
        ("activity", [_activity_plot(plt, activity, title)]),
        ("popularity", _popularity_plot(plt, popularity, title)),
        ("timeline", [_timeline_plot(plt, timeline, title)]),
        ("distributions", _distribution_plot(plt, distributions, coverage, title)),
    ):
        _save_pages(figures, output / f"{name}.pdf", plt)
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tables", type=Path, required=True, help="F1 export directory")
    parser.add_argument("--out", type=Path, required=True, help="parent directory for pilot/ or heldout/")
    parser.add_argument("--cohort", required=True, choices=["pilot", "heldout"])
    parser.add_argument("--task-id", required=True, help="common task for the paired timeline")
    parser.add_argument("--run-id", action="append", default=[], help="restrict the timeline to specific runs")
    parser.add_argument("--scores", type=Path, help="optional CSV of adjudicated outcomes with provenance")
    args = parser.parse_args(argv)
    try:
        output = render(args.tables, args.out, cohort=args.cohort, task_id=args.task_id, run_ids=args.run_id,
                        scores=args.scores)
    except (KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
