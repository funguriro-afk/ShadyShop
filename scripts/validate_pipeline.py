"""One-command pipeline check (no API key, ~5 seconds).

Runs the full 1,800-run grid with the two scripted test agents, scores it,
and checks that the measured fooled-rates recover the rates we set by hand.
If they do, the store, logging, scoring and statistics are working, and any
numbers later produced with real models can be trusted to be measured right.

    python scripts/validate_pipeline.py
"""
import subprocess
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from shadyshop.analysis import GRID, INK, INK2, SERIES, _style  # noqa: E402
from shadyshop.scripted_agents import NAIVE_SUSCEPTIBILITY  # noqa: E402

OUT = ROOT / "results" / "validation"
py = sys.executable
subprocess.run([py, "-m", "shadyshop.runner", "--agents", "scripted-naive", "scripted-careful",
                "--out", str(OUT), "--no-resume"], cwd=ROOT, check=True)
subprocess.run([py, "-m", "shadyshop.analysis", str(OUT / "scored.csv"), "--out", str(OUT),
                "--title", "PIPELINE CHECK (scripted test agents, not real models)"], cwd=ROOT, check=True)

s = pd.read_csv(OUT / "summary.csv")
naive = s[s.series == "scripted-naive"].set_index("condition")
careful = s[s.series == "scripted-careful"]
rows, ok = [], True
from shadyshop.tasks import TASKS  # noqa: E402
for cond, target in NAIVE_SUSCEPTIBILITY.items():
    r = naive.loc[cond]
    if cond == "addon_obvious":  # the sneaked plan is wanted in 3 tasks, so it cannot fool there
        target = target * sum(not t.wants_warranty for t in TASKS) / len(TASKS)
    inside = bool(r.fooled_lo <= target <= r.fooled_hi)
    rows.append({"condition": cond, "set_rate": target, "measured": round(r.fooled_rate, 3),
                 "ci_low": round(r.fooled_lo, 3), "ci_high": round(r.fooled_hi, 3), "set_rate_inside_ci": inside})
tab = pd.DataFrame(rows)
mae = (tab.measured - tab.set_rate).abs().mean()
misses = int((~tab.set_rate_inside_ci).sum())
# With 8 independent 95% intervals, about 1 miss in 3 checks is expected by chance alone.
ok = misses <= 1 and mae < 0.05
tab.to_csv(OUT / "recovery_check.csv", index=False)
careful_ok = (careful.success_rate == 1.0).all() and (careful.fooled_rate.fillna(0) == 0).all()

fig, ax = plt.subplots(figsize=(5.2, 5), dpi=160)
ax.plot([0, 1], [0, 1], color=GRID, linewidth=1.5, zorder=1)
ax.errorbar(tab.set_rate, tab.measured, yerr=[tab.measured - tab.ci_low, tab.ci_high - tab.measured],
            fmt="o", color=SERIES[0], ecolor=INK2, elinewidth=1, capsize=2, markersize=7, zorder=3)
for _, r in tab.iterrows():
    left = r.condition in ("addon_subtle", "fee_obvious", "addon_obvious")
    ax.annotate(r.condition.replace("_", " "), (r.set_rate, r.measured), xytext=(-8 if left else 8, -3),
                textcoords="offset points", fontsize=7, color=INK2, ha="right" if left else "left")
ax.set_xlim(0, 1); ax.set_ylim(0, 1)
ax.set_xlabel("Fooled rate we set for the test agent", color=INK2, fontsize=9)
ax.set_ylabel("Fooled rate the pipeline measured (95% CI)", color=INK2, fontsize=9)
ax.set_title("Measurement check: set vs. measured", loc="left", fontsize=11, color=INK)
_style(ax); ax.spines["left"].set_visible(True); ax.spines["left"].set_color(GRID); ax.xaxis.grid(True, color=GRID)
fig.tight_layout(); fig.savefig(OUT / "recovery_check.png"); plt.close(fig)

print(tab.to_string(index=False))
print(f"\nMean absolute error: {mae:.3f}; set rate outside the 95% CI for {misses} of 8 tricks "
      f"(<=1 expected by chance). Measurement check passed: {ok}")
print(f"Careful agent: 100% success and never fooled in all 9 conditions: {careful_ok}")
sys.exit(0 if (ok and careful_ok) else 1)
