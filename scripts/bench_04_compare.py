"""Module A benchmark step 4 - side-by-side table of every evaluated method on one part (default: validation).

    python scripts/bench_04_compare.py            # reports/<run_id>/comparison_val.md
    python scripts/bench_04_compare.py --part test

Reads reports/<run_id>/results/<method>_<part>.json (bench_03_evaluate.py) and the per-task tables, and adds the
paired comparison against the geodesic line: on how many of the SAME tasks a method has the lower ADE.
"""
import argparse
import json

import polars as pl

from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config

ap = argparse.ArgumentParser()
ap.add_argument("--part", default="val", choices=["val", "test"])
ap.add_argument("--mode", default="strict")
args = ap.parse_args()
cfg = load_config("bench_01")
rep = REPORTS_DIR / cfg["run_id"]
BASE = "linear_geodesic"

files = sorted((rep / "results").glob(f"*_{args.part}.json"))
if not files:
    raise SystemExit("no results yet: run scripts/bench_03_evaluate.py first")
rows, commits = [], {}
for f in files:
    r = json.loads(f.read_text(encoding="utf-8"))
    commits[r["method"]] = r["provenance"]["code_commit"] + (" (uncommitted changes)" if r["provenance"][
        "uncommitted_changes"] else "")
    for x in r["by_mode_regime_class"]:
        if x["mode"] == args.mode:
            rows.append({"method": r["method"], **x})
t = pl.DataFrame(rows)
for c in ("cover95", "nll_mean"):
    if c not in t.columns:
        t = t.with_columns(pl.lit(None, dtype=pl.Float64).alias(c))

base = pl.read_parquet(WORK_ROOT / cfg["run_id"] / "results" / f"{BASE}_{args.part}.parquet").select(
    "task_id", base_ade="ade")
wins = []
for m in t["method"].unique().sort():
    pt = pl.read_parquet(WORK_ROOT / cfg["run_id"] / "results" / f"{m}_{args.part}.parquet")
    w = (pt.filter(pl.col("mode") == args.mode).join(base, on="task_id")
           .group_by("regime", "gap_class").agg(beats_line=(pl.col("ade") < pl.col("base_ade")).mean())
           .with_columns(method=pl.lit(m)))
    wins.append(w)
t = t.join(pl.concat(wins), on=["method", "regime", "gap_class"], how="left")
order = {c: i for i, c in enumerate(cfg["classes"])}
t = t.with_columns(o=pl.col("gap_class").replace_strict(order, return_dtype=pl.Int32)).sort("regime", "o", "method")

lines = [f"# Module A benchmark: {args.part} tasks, mode `{args.mode}`", "",
         "Errors in metres (geodesic, WGS-84). ADE: mean error over the hidden points of a task. CI: 95% vessel "
         "bootstrap of the mean ADE. P95: 95th percentile of task ADE. Beats line: share of the same tasks on which "
         "the method has a lower ADE than the geodesic line. Speed: share of tasks whose predicted path needs "
         "> 30 kn. Land: share of tasks with a predicted point on land. Cover95 and NLL only for methods that "
         "return a covariance: share of hidden points inside the predicted 95% ellipse (calibrated: 95%), and the "
         "mean negative log-likelihood per point (lower is better).", "",
         "| Regime | Class | Method | Tasks | Vessels | Mean ADE (CI) | Median ADE | P95 ADE | RMSE | Beats line "
         "| Speed | Land | Cover95 | NLL |", "|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
for x in t.iter_rows(named=True):
    lines.append(f"| {x['regime']} | {x['gap_class']} | {x['method']} | {x['tasks']} | {x['vessels']} | "
                 f"{x['ade_mean']:,.0f} ({x['ade_mean_ci_lo']:,.0f}-{x['ade_mean_ci_hi']:,.0f}) | "
                 f"{x['ade_median']:,.0f} | {x['ade_p95']:,.0f} | {x['rmse']:,.0f} | {x['beats_line']:.0%} | "
                 f"{x['speed_viol_share']:.1%} | {x['on_land_share']:.1%} | "
                 + ("-" if x["cover95"] is None else f"{x['cover95']:.1%}") + " | "
                 + ("-" if x["nll_mean"] is None else f"{x['nll_mean']:.2f}") + " |")
lines += ["", "Code version of each result: " + ", ".join(f"`{k}` {v}" for k, v in sorted(commits.items())), ""]
out = rep / f"comparison_{args.part}.md"
out.write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
