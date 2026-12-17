"""Module A benchmark step 3a - choose a method's parameters on the validation tasks (never on test).

    python scripts/bench_03_tune.py --method kalman_rts

Runs the method for every combination in configs/bench_01.yaml `tuning.<method>` on the validation tasks of one mode
(`tuning.mode`, the main benchmark: strict). Score of a combination: its mean ADE divided by the geodesic line's mean
ADE in each regime x class cell, averaged over the cells. Dividing by the line puts short and long gaps on the same
scale, so long gaps (errors in km) do not decide alone. Lower is better; 1.0 = as good as the line.

The script only reports. Copy the chosen values into `method_params` in the config yourself, then run
bench_03_evaluate.py: the choice stays visible in the config and in git.

Output: reports/<run_id>/tuning/<method>_val.json (every combination, per cell) and <method>_val.md (ranked table)
"""
import argparse
import itertools
import json
import time

import polars as pl

from ais_eda.bench import table_hash
from ais_eda.harness import evaluate
from ais_eda.methods import METHODS, linear_geodesic
from ais_eda.paths import REPORTS_DIR, load_config, work_dir
from ais_eda.provenance import git_state

cfg = load_config("bench_01")
grids = {k: v for k, v in cfg.get("tuning", {}).items() if k != "mode"}
ap = argparse.ArgumentParser()
ap.add_argument("--method", required=True, choices=sorted(grids))
args = ap.parse_args()
mode, grid = cfg["tuning"]["mode"], grids[args.method]
base = cfg.get("method_params", {}).get(args.method, {})
vmax = load_config("prep_03")["max_speed_kn"]

d = work_dir(cfg["run_id"])
tasks = pl.read_parquet(d / "tasks_val.parquet").filter(pl.col("mode") == mode)   # validation only, by design
ids = tasks["task_id"].implode()
context = pl.read_parquet(d / "context_val.parquet").filter(pl.col("task_id").is_in(ids))
queries = pl.read_parquet(d / "queries_val.parquet").filter(pl.col("task_id").is_in(ids))
truth = pl.read_parquet(d / "truth_val.parquet").filter(pl.col("task_id").is_in(ids))
cells = ["regime", "gap_class"]


def cell_ade(pred: pl.DataFrame) -> pl.DataFrame:
    return evaluate(pred, truth, tasks, vmax).group_by(cells).agg(ade=pl.col("ade").mean())


line = cell_ade(linear_geodesic(tasks, context, queries)).rename({"ade": "line_ade"})
keys = list(grid)
rows = []
for values in itertools.product(*(grid[k] for k in keys)):
    params = {**base, **dict(zip(keys, values))}
    t0 = time.time()
    c = cell_ade(METHODS[args.method](tasks, context, queries, **params)).join(line, on=cells)
    score = float((c["ade"] / c["line_ade"]).mean())
    rows.append({"params": params, "score": score, "seconds": round(time.time() - t0, 1),
                 "cells": c.sort(cells).to_dicts()})
    print(f"{params}  score {score:.3f}  ({rows[-1]['seconds']} s)")

rows.sort(key=lambda r: r["score"])
commit, dirty = git_state()
out_dir = REPORTS_DIR / cfg["run_id"] / "tuning"
out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / f"{args.method}_val.json").write_text(json.dumps({
    "method": args.method, "part": "val", "mode": mode, "tasks": tasks.height,
    "score": "mean over regime x class cells of (method mean ADE / geodesic line mean ADE); lower is better",
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty, "tasks_sha256": table_hash(tasks)},
    "ranked": rows}, indent=2, ensure_ascii=False), encoding="utf-8")

order = sorted({(c["regime"], c["gap_class"]) for c in rows[0]["cells"]})
head = " | ".join(f"{r} {g}" for r, g in order)
lines = [f"# Tuning `{args.method}` on validation tasks (mode `{mode}`, {tasks.height} tasks)", "",
         "Score: mean ADE / geodesic line mean ADE, averaged over the regime x class cells (lower is better). "
         "Cells: mean ADE in metres.", "",
         "| Rank | " + " | ".join(keys) + f" | Score | {head} |",
         "|---:|" + "---:|" * len(keys) + "---:|" + "---:|" * len(order)]
for i, r in enumerate(rows, 1):
    by = {(c["regime"], c["gap_class"]): c["ade"] for c in r["cells"]}
    lines.append(f"| {i} | " + " | ".join(f"{r['params'][k]:g}" for k in keys) + f" | {r['score']:.3f} | "
                 + " | ".join(f"{by[o]:,.0f}" for o in order) + " |")
line_by = {(c["regime"], c["gap_class"]): c["line_ade"] for c in rows[0]["cells"]}
lines.append("| line | " + " | ".join("" for _ in keys) + " | 1.000 | "
             + " | ".join(f"{line_by[o]:,.0f}" for o in order) + " |")
lines += ["", f"Code version: `{commit}`" + (" (uncommitted changes)" if dirty else ""), ""]
(out_dir / f"{args.method}_val.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
print(f"best: {rows[0]['params']} -> copy into method_params.{args.method} in configs/bench_01.yaml")
