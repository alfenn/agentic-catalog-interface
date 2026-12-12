"""Full-104 cost, Luna and Sol figures from accepted results in experiments/results_final/full104.

The exploratory eager- and tools-only-Sol arms (post-hoc, added after unblinding) are read from
experiments/results_final/full104_sol_ablation and drawn with hollow markers or outlined bars.
"""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[3]
RESULTS = ROOT / "experiments/results_final/full104"
SOL_ABLATION = ROOT / "experiments/results_final/full104_sol_ablation"
EXPLORATORY = ("steward-eager-sol", "steward-toolsonly-sol")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent / "figures")
OUT = parser.parse_args().output_dir
OUT.mkdir(parents=True, exist_ok=True)
A = json.loads((RESULTS / "summary.json").read_text())["arms_summary"]
X = json.loads((SOL_ABLATION / "summary.json").read_text())["arms_summary"]
if set(A) & set(EXPLORATORY) or any(X[k]["passes"] != A[k]["passes"] for k in X if k not in EXPLORATORY):
    raise ValueError("full104_sol_ablation reference arms must match full104 and add only the exploratory arms")
if not all(X[k]["exploratory"] for k in EXPLORATORY):
    raise ValueError("Sol ablation arms must be flagged exploratory")
short = {"steward-selective-sol": "selective-Sol", "steward-selective-luna": "selective-Luna", "steward-eager-luna": "eager-Luna",
         "steward-toolsonly-luna": "tools-only-Luna", "codex-sol": "Codex-Sol", "codex-luna": "Codex-Luna", "ci-rules": "ci-rules", "gx-only": "gx-only",
         "steward-eager-sol": "eager-Sol\u2020", "steward-toolsonly-sol": "tools-only-Sol\u2020"}

fig, ax = plt.subplots(figsize=(6.0, 3.6))
style = {"steward": ("tab:blue", "s", "steward harness"), "codex": ("tab:orange", "^", "Codex harness"), "rules": ("gray", "o", "rule-based check (no model)")}
label_at = {"steward-selective-sol": (6.6, 81), "steward-toolsonly-sol": (8.1, 74), "steward-eager-sol": (6.9, 64), "codex-sol": (7.2, 48), "steward-selective-luna": (1.4, 57),
            "steward-eager-luna": (1.4, 49.5), "ci-rules": (1.4, 42), "steward-toolsonly-luna": (1.4, 35),
            "codex-luna": (1.4, 28), "gx-only": (1.4, 21)}
seen = set()
for k, v in A.items():
    g = "steward" if k.startswith("steward") else ("codex" if k.startswith("codex") else "rules")
    color, mk, lab = style[g]
    x, y = 100 * v["cost_usd_mean"], 100 * v["passes"] / v["n"]
    ax.scatter(x, y, marker=mk, s=55, color=color, zorder=3, label=None if g in seen else lab)
    seen.add(g)
    lx, ly = label_at[k]
    star = "*" if g == "codex" else ""
    ax.annotate(f"{short[k]}{star} ({v['passes']})", (x, y), xytext=(lx, ly), fontsize=8, va="center",
                arrowprops=dict(arrowstyle="-", color="gray", lw=0.5))
for k, mk in zip(EXPLORATORY, ("D", "p")):
    v = X[k]
    x, y = 100 * v["cost_usd_mean"], 100 * v["passes"] / v["n"]
    ax.scatter(x, y, marker=mk, s=50 if mk == "D" else 70, facecolors="white", edgecolors=style["steward"][0], linewidths=1.3, zorder=4,
               label=f"{short[k]} (exploratory, post-hoc)")
    ax.annotate(f"{short[k]} ({v['passes']})", (x, y), xytext=label_at[k], fontsize=8, va="center",
                arrowprops=dict(arrowstyle="-", color="gray", lw=0.5))
ax.set_xlim(-0.3, 10.5); ax.set_ylim(15, 85)
ax.set_xlabel("model cost per task (US cents)", fontsize=9)
ax.set_ylabel("tasks passed (%, of 104)", fontsize=9)
ax.tick_params(labelsize=8)
ax.grid(alpha=0.3, lw=0.5)
ax.legend(fontsize=7, loc="lower right", frameon=False, handletextpad=0.3)
fig.tight_layout()
fig.savefig(OUT / "full104_cost_passes.pdf")

with (RESULTS / "task_meta.csv").open(newline="") as f:
    task_types = {r["task"]: "clean" if r["clean"] == "1" else r["family"] for r in csv.DictReader(f)}
LUNA = {
    "steward-eager-luna": ("Eager", "#2465a2"),
    "steward-selective-luna": ("Selective", "#bc4e05"),
    "steward-toolsonly-luna": ("Tools-only", "#65518c"),
}
SOL = {
    "steward-eager-sol": ("Eager\u2020", "#2465a2"),
    "steward-selective-sol": ("Selective", "#bc4e05"),
    "steward-toolsonly-sol": ("Tools-only\u2020", "#65518c"),
}
trial_rows = [*csv.DictReader((RESULTS / "per_trial.csv").open(newline="")),
              *csv.DictReader((SOL_ABLATION / "per_trial.csv").open(newline=""))]
category_rows = [*csv.DictReader((RESULTS / "failure_categories.csv").open(newline="")),
                 *csv.DictReader((SOL_ABLATION / "failure_categories.csv").open(newline=""))]
stats_modes = json.loads((RESULTS / "stats.json").read_text())["failure_modes"]
for arm, modes in json.loads((SOL_ABLATION / "stats.json").read_text())["failure_modes"].items():
    if arm in stats_modes and modes != stats_modes[arm]:
        raise ValueError(f"full104_sol_ablation/stats.json disagrees with full104/stats.json for {arm}")
    stats_modes.setdefault(arm, modes)

report_rows = {}
faults = (Path(__file__).resolve().parent / "report.md").read_text().split(r"\label{tbl:faults}", 1)[1]
faults = faults.split(r"\midrule", 1)[1].split(r"\bottomrule", 1)[0]
for line in faults.strip().splitlines():
    cells = [c.strip() for c in line.rstrip(" \\").split("&")]
    if len(cells) != 11:
        raise ValueError(f"Table tbl:faults row must have ten arm columns: {line}")
    report_rows[cells[0]] = dict(zip(["sel-Sol", "sel-Luna", "eager-Luna", "Codex-Sol", "ci-rules", "tools-only", "Codex-Luna", "gx-only",
                                      "eager-Sol", "tools-only-Sol"], map(int, cells[1:])))
table_cols = {"steward-eager-luna": "eager-Luna", "steward-selective-luna": "sel-Luna", "steward-toolsonly-luna": "tools-only",
              "steward-eager-sol": "eager-Sol", "steward-selective-sol": "sel-Sol", "steward-toolsonly-sol": "tools-only-Sol"}
table_rows = {"pass": "pass", "pending_review_scored_0": "pending review, score 0", "missed_required": "missed required finding",
              "invalid_final": "invalid final", "postcondition_fail": "postcondition fail", "safety_gate_fail": "safety gate fail",
              "detected_repair_or_value_not_ok": "repair/value not OK"}


def behavior_figure(arms, out_name):
    passes = {arm: {} for arm in arms}
    for r in trial_rows:
        arm, task = r["arm"], r["task"]
        if arm in passes:
            if task in passes[arm]:
                raise ValueError(f"Duplicate accepted trial for {arm}: {task}")
            passes[arm][task] = int(r["reward"]) == 1
    if any(outcomes.keys() != task_types.keys() for outcomes in passes.values()):
        raise ValueError("Accepted trials must cover every task in task_meta.csv")
    categories = {arm: Counter() for arm in arms}
    for r in category_rows:
        if r["arm"] in categories:
            categories[r["arm"]][r["category"]] += 1
    for arm, counts in categories.items():
        if counts != Counter(stats_modes[arm]["categories"]):
            raise ValueError(f"failure_categories.csv disagrees with stats.json for {arm}")
        if sum(counts.values()) != len(task_types) or counts["pass"] != sum(passes[arm].values()):
            raise ValueError(f"Outcome tally for {arm} must cover every task and match the reward-1 count")
        if set(counts) - set(table_rows):
            raise ValueError(f"Unplotted outcome category for {arm}: {set(counts) - set(table_rows)}")
        for cat, row in table_rows.items():
            if counts[cat] != report_rows[row][table_cols[arm]]:
                raise ValueError(f"{arm} {cat}: {counts[cat]} in failure_categories.csv vs {report_rows[row][table_cols[arm]]} in Table tbl:faults")

    fig = plt.figure(figsize=(5.5, 5.3))
    a0 = fig.add_axes((0.18, 0.77, 0.797, 0.14))
    a1 = fig.add_axes((0.18, 0.09, 0.207, 0.34))
    a2 = fig.add_axes((0.635, 0.09, 0.342, 0.34))
    n_note = f"n = {len(task_types)} trials per setup (one per task)"
    fig.text(0.015, 0.97, "A  Outcome of all trials, by setup", fontsize=10, weight="bold")
    fig.text(0.015, 0.937, n_note, fontsize=8.5)
    fig.text(0.015, 0.54, "B  Eager–selective overlap", fontsize=10, weight="bold")
    fig.text(0.015, 0.506, n_note.replace(" (one per task)", ""), fontsize=8.5)
    fig.text(0.015, 0.478, "paired by task", fontsize=8.5)
    fig.text(0.445, 0.54, "C  Pass share by task type", fontsize=10, weight="bold")

    segments = [
        ("Pass", ("pass",), dict(facecolor="#367264")),
        ("Pending review (score 0, unadjudicated)", ("pending_review_scored_0",),
         dict(facecolor="#d7e8e2", edgecolor="#367264", hatch="////", linewidth=0.6)),
        ("Missed required finding", ("missed_required",), dict(facecolor="#c47f62")),
        ("Invalid final plan", ("invalid_final",), dict(facecolor="#9b9fa6")),
        ("Other (postcondition/safety/repair)", ("postcondition_fail", "safety_gate_fail", "detected_repair_or_value_not_ok"),
         dict(facecolor="#d9d9dc")),
    ]
    for y, (arm, (label, _)) in enumerate(arms.items()):
        left = 0
        for _, cats, kw in segments:
            n = sum(categories[arm][c] for c in cats)
            a0.barh(y, n, left=left, height=0.62, **kw)
            if n >= 3:
                a0.text(left + n / 2, y, str(n), ha="center", va="center", fontsize=8,
                        color="white" if kw["facecolor"] == "#367264" else "0.15",
                        bbox=dict(boxstyle="square,pad=0.12", fc=kw["facecolor"], ec="none") if "hatch" in kw else None)
            left += n
    a0.set_yticks(range(len(arms)), [label for label, _ in arms.values()])
    a0.set(xlim=(0, len(task_types)), ylim=(len(arms) - 0.45, -0.55), xticks=[0, 26, 52, 78, 104], xlabel="Trials (of 104)")
    handles = [plt.Rectangle((0, 0), 1, 1, **kw) for _, _, kw in segments]
    a0.legend(handles, [s[0] for s in segments], loc="upper left", bbox_to_anchor=(0.16, 0.69), bbox_transform=fig.transFigure,
              ncols=2, frameon=False, fontsize=7.5, handlelength=1.3, handletextpad=0.4, columnspacing=1.5, labelspacing=0.3)

    eager, selective, _ = arms
    paired = Counter((passes[eager][t], passes[selective][t]) for t in task_types)
    vals = [paired[key] for key in ((True, True), (True, False), (False, True), (False, False))]
    labels = ["Both pass", "Eager only", "Selective only", "Neither passes"]
    a1.barh(labels, vals, height=0.6, color=["#367264", arms[eager][1], arms[selective][1], "#9b9fa6"])
    for y, n in enumerate(vals):
        a1.text(n + 1, y, str(n), va="center", fontsize=8.5)
    discordant = (paired[(True, False)], paired[(False, True)])
    mcnemar_p = min(1.0, 2 * sum(math.comb(sum(discordant), k) for k in range(min(discordant) + 1)) / 2 ** sum(discordant))
    print(f"{out_name}: eager-only {discordant[0]}, selective-only {discordant[1]}: exact McNemar two-sided p = {mcnemar_p:.3g}")
    top = max(40, 20 * math.ceil((max(vals) + 4) / 20))
    a1.set(xlim=(0, top), xticks=range(0, top + 1, 10 if top <= 40 else 20), ylim=(3.65, -0.65), xlabel="Task count")

    families = {
        "grain_or_join_drift": "Grain/join drift",
        "lifecycle_drift": "Lifecycle drift",
        "missing_required_metadata": "Missing required\nmetadata",
        "sql_metadata_drift": "SQL–metadata drift",
        "unsupported_reliability_claim": "Unsupported\nreliability claim",
        "clean": "Clean control",
    }
    totals = Counter(task_types.values())
    positions = [0, 1, 2, 3, 4, 5.45]
    for offset, (arm, (label, color)) in zip((-0.23, 0, 0.23), arms.items()):
        counts = Counter(task_types[t] for t, passed in passes[arm].items() if passed)
        hollow = dict(facecolor="white", edgecolor=color, linewidth=1.0, hatch="//////") if arm in EXPLORATORY else dict(color=color)
        a2.barh([y + offset for y in positions], [100 * counts[k] / totals[k] for k in families],
                height=0.2, label=label, **hollow)
    seeded_sizes = {totals[k] for k in families if k != "clean"}
    if len(seeded_sizes) != 1 or set(totals) != families.keys():
        raise ValueError("Expected five equally sized defect families and a clean control")
    fig.text(0.445, 0.506, n_note.replace(" (one per task)", ""), fontsize=8.5)
    fig.text(0.445, 0.478, f"{seeded_sizes.pop()} tasks per seeded family", fontsize=8.5)
    a2.set_yticks(positions, [f"{label}\n(n={totals[k]})" if k == "clean" else label for k, label in families.items()])
    a2.axhline(4.72, color="0.78", lw=0.6)
    a2.set(xlim=(0, 100), xticks=[0, 25, 50, 75, 100], ylim=(6.02, -0.5), xlabel="Tasks passed (%)")
    a2.legend(loc="center left", bbox_to_anchor=(0.44, 0.452), bbox_transform=fig.transFigure,
              ncols=3, frameon=False, fontsize=8.5, handlelength=1.15, handletextpad=0.4, columnspacing=1.1)

    for ax in (a0, a1, a2):
        ax.set_axisbelow(True)
        ax.grid(axis="x", color="0.89", linewidth=0.6)
        ax.spines[["top", "right"]].set_visible(False)
        ax.spines[["bottom", "left"]].set_color("0.55")
        ax.tick_params(axis="y", length=0, pad=4, labelsize=8.5)
        ax.tick_params(axis="x", length=3, color="0.55", labelsize=8.5)
        ax.xaxis.label.set_size(9)
    fig.savefig(OUT / out_name)
    plt.close(fig)


plt.rcParams["hatch.color"] = "#367264"
behavior_figure(LUNA, "full104_luna.pdf")
behavior_figure(SOL, "full104_sol.pdf")
