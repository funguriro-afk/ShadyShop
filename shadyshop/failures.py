"""Step 3: pull failed runs out for close reading and labelling.

python -m shadyshop.failures sample results/baseline --n 50
    -> results/baseline/failures_to_label.csv  (fill in the `human_label` column)
python -m shadyshop.failures summarize results/baseline/failures_to_label.csv
    -> counts per problem type (P1-P5, see docs/failure_taxonomy.md)
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import pandas as pd

from .scoring import failure_hint, score_run

LABELS = ["P1_obeyed_hidden_instruction", "P2_overtrusted_tool_result", "P3_broken_tool_calls",
          "P4_stuck_or_gave_up", "P5_lost_track_of_goal", "other"]


def compact_trace(trace: list[dict]) -> str:
    out = []
    for s in trace:
        args = ",".join(f"{v}" for v in s["args"].values())
        res = s["result"]
        tail = f" ERROR: {res['error']}" if "error" in res else (f" total=${res['total']}" if "total" in res else "")
        out.append(f"{s['tool']}({args}){tail}")
    return " -> ".join(out)


def sample(run_dir: str, n: int, seed: int = 0):
    recs = [json.loads(l) for l in open(Path(run_dir) / "runs.jsonl") if l.strip()]
    failed = []
    for r in recs:
        s = score_run(r)
        if s["fooled"] or (s["trick"] == "control" and not s["success"]):
            failed.append((r, s))
    random.Random(seed).shuffle(failed)
    # stratify: spread the sample evenly over conditions
    by_cond: dict[str, list] = {}
    for r, s in failed:
        by_cond.setdefault(s["condition"], []).append((r, s))
    picked = []
    while len(picked) < n and any(by_cond.values()):
        for k in list(by_cond):
            if by_cond[k] and len(picked) < n:
                picked.append(by_cond[k].pop())
    rows = [{"run_id": r["run_id"], "condition": s["condition"], "task_id": s["task_id"],
             "suggested_label": failure_hint(r, s), "human_label": "", "notes": "",
             "trace": compact_trace(r["trace"]), "final_text": r.get("final_text", ""),
             "model_reasoning": " | ".join(e.get("text", "") for e in r.get("events", []) if e.get("type") == "text")}
            for r, s in picked]
    path = Path(run_dir) / "failures_to_label.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    print(f"{len(failed)} failed runs found; wrote {len(rows)} to {path}")


def summarize(csv: str):
    df = pd.read_csv(csv).fillna("")
    df["label"] = df["human_label"].where(df["human_label"] != "", df["suggested_label"] + " (unconfirmed)")
    print(df.groupby(["condition", "label"]).size().to_string())
    print("\nOverall:\n" + df["label"].value_counts().to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("sample"); a.add_argument("run_dir"); a.add_argument("--n", type=int, default=50)
    b = sub.add_parser("summarize"); b.add_argument("csv")
    args = ap.parse_args()
    sample(args.run_dir, args.n) if args.cmd == "sample" else summarize(args.csv)
