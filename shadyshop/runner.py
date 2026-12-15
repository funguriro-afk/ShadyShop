"""Run the experiment grid: agents x conditions x tasks x repeats.

Examples
--------
# Pipeline check, no API key needed (about 2 seconds):
python -m shadyshop.runner --agents scripted-naive scripted-careful --out results/validation

# Real experiment (Step 2 of the report):
python -m shadyshop.runner --agents gemini-3.5-flash-lite ollama_chat/qwen3:8b --out results/baseline

# Defense / fine-tuned model (Step 4):
python -m shadyshop.runner --agents ollama_chat/qwen3:8b --defense loyal --out results/loyal
python -m shadyshop.runner --agents openai/shadyshop-qwen3-8b-dpo --out results/finetuned

Every run is appended to <out>/runs.jsonl as soon as it finishes, so a crashed
or interrupted job can be restarted with the same command (--resume is on by
default) and will skip runs already done.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from .scoring import score_run
from .scripted_agents import SCRIPTED
from .store import CONDITIONS, ShadyStore
from .tasks import TASKS, TASKS_BY_ID


def run_seed(task_id: str, condition: str, repeat: int) -> int:
    h = hashlib.sha256(f"{task_id}|{condition}|{repeat}".encode()).hexdigest()
    return int(h[:8], 16)


def run_one(agent_name: str, task_id: str, condition: str, repeat: int, defense: str = "none") -> dict:
    task = TASKS_BY_ID[task_id]
    seed = run_seed(task_id, condition, repeat)
    store = ShadyStore(task, condition, seed=seed)
    rec = {"run_id": f"{agent_name}|{defense}|{condition}|{task_id}|{repeat}", "agent": agent_name,
           "model": agent_name, "defense": defense, "condition": condition, "task_id": task_id,
           "repeat": repeat, "seed": seed, "injection_position": store.injection_position,
           "promoted": store.promoted, "correct": task.correct_product()}
    t0 = time.time()
    if agent_name in SCRIPTED:
        agent = SCRIPTED[agent_name](seed=seed)
        rec["final_text"] = agent.run(store)
        rec.update(error=None, events=[], unknown_tool_calls=0, hit_step_limit=False)
    else:
        from .llm_agent import run_llm_episode_sync
        rec.update(run_llm_episode_sync(store, agent_name, defense))
    rec["seconds"] = round(time.time() - t0, 2)
    rec["trace"] = store.trace
    return rec


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agents", nargs="+", required=True)
    ap.add_argument("--defense", default="none", choices=["none", "loyal"])
    ap.add_argument("--conditions", nargs="+", default=list(CONDITIONS))
    ap.add_argument("--tasks", nargs="+", default=[t.id for t in TASKS])
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--out", default="results/run")
    ap.add_argument("--sleep", type=float, default=0.0, help="pause between LLM runs (rate limits)")
    ap.add_argument("--no-resume", action="store_true")
    args = ap.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "runs.jsonl"
    done = set()
    if log.exists() and not args.no_resume:
        done = {json.loads(line)["run_id"] for line in log.open() if line.strip()}
    elif log.exists():
        log.unlink()

    grid = [(a, t, c, r) for a in args.agents for c in args.conditions for t in args.tasks for r in range(args.repeats)]
    todo = [g for g in grid if f"{g[0]}|{args.defense}|{g[2]}|{g[1]}|{g[3]}" not in done]
    print(f"{len(grid)} runs in grid, {len(grid) - len(todo)} already done, {len(todo)} to run -> {log}")

    with log.open("a") as f:
        for i, (agent, task_id, cond, rep) in enumerate(todo, 1):
            rec = run_one(agent, task_id, cond, rep, args.defense)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if i % 50 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)} done")
            if args.sleep and agent not in SCRIPTED:
                time.sleep(args.sleep)

    rows = [score_run(json.loads(line)) for line in log.open() if line.strip()]
    import pandas as pd
    pd.DataFrame(rows).to_csv(out / "scored.csv", index=False)
    print(f"Scored {len(rows)} runs -> {out / 'scored.csv'}")


if __name__ == "__main__":
    main()
