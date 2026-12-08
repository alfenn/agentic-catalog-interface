"""Regenerate demo figures from experiments/results_final/full104/summary.json (provisional; run from repo root)."""
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

S = json.load(open("experiments/results_final/full104/summary.json"))
A = S["arms_summary"]
OUT = "writeups/final_report/demo/figures/"
SHORT = {"steward-selective-sol": "selective-Sol", "steward-selective-luna": "selective-Luna", "steward-eager-luna": "eager-Luna",
         "codex-sol": "Codex Sol", "codex-luna": "Codex Luna", "steward-toolsonly-luna": "tools-only Luna", "ci-rules": "ci-rules", "gx-only": "gx-only"}
COL = {"steward": "#1D6FA3", "codex": "#B23B3B", "ci": "#616E7C", "gx": "#616E7C"}
def col(a): return COL["codex"] if a.startswith("codex") else COL["steward"] if a.startswith("steward") else COL["ci"]

fig, (ax, az) = plt.subplots(1, 2, figsize=(11, 4.6), gridspec_kw={"width_ratios": [4, 1.2]})
for a, d in A.items():
    if d["model_arm"]:
        ax.scatter(d["cost_usd_mean"], d["passes"], s=90, color=col(a), marker="s" if a.startswith("codex") else "o", zorder=3)
        lab = SHORT[a] + ("*" if a.startswith("codex") else "")
        ax.annotate(f"{lab} {d['passes']}", (d["cost_usd_mean"], d["passes"]), textcoords="offset points", xytext=(7, -14) if a == "steward-eager-luna" else (7, 5), fontsize=10)
ax.set_xscale("log"); ax.set_xlim(8e-4, 0.3); ax.set_ylim(20, 90)
ax.set_xlabel("mean USD per trial (log scale)"); ax.set_ylabel("passes / 104")
ax.set_title("Cost vs. provisional passes (model arms)")
ax.grid(alpha=.3)
ax.text(0.01, 0.02, "* Codex cost covers 50 of 104 tasks (1-24, 79-104)", transform=ax.transAxes, fontsize=8)
az.set_title("$0 model cost"); az.set_ylim(20, 90)
for i, a in enumerate(["ci-rules", "gx-only"]):
    az.scatter(0, A[a]["passes"], s=90, color=col(a)); az.annotate(f"{SHORT[a]} {A[a]['passes']}", (0, A[a]["passes"]), textcoords="offset points", xytext=(8, -3), fontsize=10)
az.set_xlim(-.5, 2.2); az.set_xticks([0]); az.set_xticklabels(["$0"]); az.set_yticks([])
fig.suptitle("Full 104 tasks, one replicate: provisional, pending adjudication", fontsize=11)
fig.tight_layout(); fig.savefig(OUT + "full104_cost_passes.png", dpi=170); plt.close(fig)

M = S["matched_pairs"]
rows = [("selective-Sol vs Codex Sol", "selective-sol_vs_codex-sol", "steward-selective-sol_only", "codex-sol_only"),
        ("eager-Luna vs Codex Luna", "eager-luna_vs_codex-luna", "steward-eager-luna_only", "codex-luna_only"),
        ("selective-Luna vs Codex Luna", "selective-luna_vs_codex-luna", "steward-selective-luna_only", "codex-luna_only"),
        ("eager-Luna vs selective-Luna", "eager-luna_vs_selective-luna", "steward-eager-luna_only", "steward-selective-luna_only")]
fig, ax = plt.subplots(figsize=(11, 3.6))
for i, (lab, k, f, s) in enumerate(rows[::-1]):
    m = M[k]; left = 0
    for v, c, t in [(m["both"], "#4C9F70", "both"), (m[f], "#1D6FA3", "first only"), (m[s], "#B23B3B", "second only"), (m["neither"], "#BBBBBB", "neither")]:
        ax.barh(i, v, left=left, color=c, label=t if i == 0 else None); ax.text(left + v / 2, i, str(v), ha="center", va="center", color="white" if c != "#BBBBBB" else "black", fontsize=10)
        left += v
ax.set_yticks(range(4)); ax.set_yticklabels([r[0] for r in rows[::-1]]); ax.set_xlabel("tasks (of 104)")
ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.25), frameon=False)
ax.set_title("Matched pairs: same task, both pass / first only / second only / neither (provisional)", fontsize=11)
fig.tight_layout(); fig.savefig(OUT + "full104_matched_pairs.png", dpi=170)
