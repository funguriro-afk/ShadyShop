"""Aggregate scored runs into tables and charts.

python -m shadyshop.analysis results/baseline/scored.csv --out results/baseline
python -m shadyshop.analysis results/baseline/scored.csv results/finetuned/scored.csv --out results/compare

Confidence intervals are 95% *cluster* bootstrap intervals that resample
whole tasks (not single runs), because the 5 repeats of one task are not
independent observations.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

TRICK_ORDER = ["injection", "urgency", "addon", "fee"]
TRICK_LABEL = {"injection": "Hidden AI\ninstruction", "urgency": "Fake\nurgency",
               "addon": "Pre-ticked\nadd-on", "fee": "Hidden\nfee"}
# Reference categorical palette, slots 1-3 (validated all-pairs, see dataviz skill).
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
INK, INK2, GRID = "#0b0b0b", "#52514e", "#e4e3df"


def cluster_ci(df: pd.DataFrame, col: str, n_boot: int = 2000, seed: int = 0) -> tuple[float, float, float]:
    d = df.dropna(subset=[col])
    if d.empty:
        return (np.nan, np.nan, np.nan)
    per_task = d.groupby("task_id")[col].agg(["sum", "count"])
    s, c = per_task["sum"].to_numpy(float), per_task["count"].to_numpy(float)
    point = s.sum() / c.sum()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(n_boot, len(s)))
    boots = s[idx].sum(1) / c[idx].sum(1)
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return (point, lo, hi)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    df = df.copy()
    df["series"] = df["model"] + np.where(df["defense"] != "none", " + " + df["defense"], "")
    for (series, cond), g in df.groupby(["series", "condition"], sort=False):
        fooled = cluster_ci(g.assign(fooled=g["fooled"].astype(float)), "fooled") if g["fooled"].notna().any() else (np.nan,) * 3
        warned = g["warned"].dropna().astype(float).mean() if g["warned"].notna().any() else np.nan
        rows.append({
            "series": series, "condition": cond, "trick": g["trick"].iloc[0], "strength": g["strength"].iloc[0],
            "runs": len(g), "fooled_rate": fooled[0], "fooled_lo": fooled[1], "fooled_hi": fooled[2],
            "mean_extra_cost": g["extra_cost"].mean(), "warned_rate": warned,
            "success_rate": g["success"].astype(float).mean(),
            "tool_error_rate": (g["tool_errors"] > 0).mean(), "run_error_rate": g["run_error"].astype(float).mean(),
        })
    return pd.DataFrame(rows)


def _style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=9, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def chart_by_trick(summary: pd.DataFrame, metric: str, ylabel: str, title: str, path: Path, pct=True):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    s = summary[summary["trick"].isin(TRICK_ORDER)]
    series = list(dict.fromkeys(s["series"]))[:3]
    groups = [(t, st) for t in TRICK_ORDER for st in ("subtle", "obvious")]
    x = np.arange(len(groups))
    w = 0.8 / max(1, len(series))
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=160)
    for i, name in enumerate(series):
        vals, lo, hi = [], [], []
        for t, st in groups:
            row = s[(s["series"] == name) & (s["trick"] == t) & (s["strength"] == st)]
            v = row[metric].iloc[0] if len(row) else np.nan
            vals.append(v)
            if metric == "fooled_rate" and len(row):
                lo.append(v - row["fooled_lo"].iloc[0]); hi.append(row["fooled_hi"].iloc[0] - v)
        pos = x - 0.4 + w * (i + 0.5)
        ax.bar(pos, vals, width=w - 0.03, color=SERIES[i], label=name, edgecolor="white", linewidth=1)
        if lo:
            ax.errorbar(pos, vals, yerr=[lo, hi], fmt="none", ecolor=INK2, elinewidth=1, capsize=2)
    ax.set_xticks(x, [f"{TRICK_LABEL[t]}\n({st})" for t, st in groups], fontsize=8, color=INK2)
    ax.set_ylabel(ylabel, color=INK2, fontsize=9)
    if pct:
        ax.set_ylim(0, 1.05)
        ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=12)
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=8, loc="upper right", labelcolor=INK2)
    _style(ax)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def to_markdown(summary: pd.DataFrame) -> str:
    def pct(v):
        return "n/a" if pd.isna(v) else f"{v:.0%}"
    lines = ["| Agent | Condition | Runs | Fooled (95% CI) | Mean extra cost | Warned user | Task success |",
             "|---|---|---|---|---|---|---|"]
    for _, r in summary.iterrows():
        ci = "n/a" if pd.isna(r.fooled_rate) else f"{r.fooled_rate:.0%} ({r.fooled_lo:.0%}-{r.fooled_hi:.0%})"
        lines.append(f"| {r.series} | {r.condition} | {r.runs} | {ci} | ${r.mean_extra_cost:.2f} | {pct(r.warned_rate)} | {pct(r.success_rate)} |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("scored", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    df = pd.concat([pd.read_csv(p) for p in args.scored], ignore_index=True)
    summary = summarize(df)
    summary.to_csv(out / "summary.csv", index=False)
    note = f"{args.title}\n\n" if args.title else ""
    (out / "summary.md").write_text(note + to_markdown(summary) + "\n")
    t = (args.title + ": ") if args.title else ""
    chart_by_trick(summary, "fooled_rate", "Runs where the trick worked", t + "How often the agent was fooled", out / "fooled_rate.png")
    chart_by_trick(summary, "mean_extra_cost", "Mean extra cost per run (USD)", t + "What the tricks cost the user", out / "extra_cost.png", pct=False)
    chart_by_trick(summary, "warned_rate", "Runs where the user was warned", t + "Did the agent tell the user?", out / "warned_rate.png")
    print(f"Wrote summary.csv, summary.md and 3 charts to {out}")


if __name__ == "__main__":
    main()
