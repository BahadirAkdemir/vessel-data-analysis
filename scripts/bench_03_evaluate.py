"""Module A benchmark step 3 - run one method on the tasks of one part and evaluate it.

    python scripts/bench_03_evaluate.py --method linear_geodesic            # validation tasks (default)
    python scripts/bench_03_evaluate.py --method hermite --part test --final  # test tasks: final evaluation only

The method gets tasks, context and queries only (src/ais_eda/methods.py), with its parameters from
configs/bench_01.yaml (method_params, chosen on validation by bench_03_tune.py); the harness alone reads the truth file
(src/ais_eda/harness.py). Test tasks are refused unless --final is given: tune and compare on validation, look at
test once at the end (data brief, rule 1).

Input : <work_root>/<run_id>/{tasks,context,queries,truth}_<part>.parquet
Output: <work_root>/<run_id>/results/<method>_<part>.parquet (one row per task, with predictions' metrics)
        reports/<run_id>/results/<method>_<part>.json (metrics by mode x regime x class, provenance)
"""
import argparse
import json
import time

import polars as pl

from ais_eda.bench import table_hash
from ais_eda.depth import DepthSampler
from ais_eda.harness import UNCERTAINTY, evaluate, evaluate_uncertainty, summarize
from ais_eda.methods import METHODS
from ais_eda.paths import RAW_ROOT, REPORTS_DIR, load_config, work_dir
from ais_eda.provenance import git_state

ap = argparse.ArgumentParser()
ap.add_argument("--method", required=True, choices=sorted(METHODS))
ap.add_argument("--part", default="val", choices=["val", "test"])
ap.add_argument("--final", action="store_true", help="allow the test part (final evaluation)")
args = ap.parse_args()
if args.part == "test" and not args.final:
    raise SystemExit("test tasks are for the final evaluation only: add --final if that is what you mean")

cfg = load_config("bench_01")
p3 = load_config("prep_03")
d = work_dir(cfg["run_id"])
res_dir = work_dir(f"{cfg['run_id']}/results")
rep = REPORTS_DIR / cfg["run_id"] / "results"
rep.mkdir(parents=True, exist_ok=True)

tasks = pl.read_parquet(d / f"tasks_{args.part}.parquet")
context = pl.read_parquet(d / f"context_{args.part}.parquet")
queries = pl.read_parquet(d / f"queries_{args.part}.parquet")

params = cfg.get("method_params", {}).get(args.method, {})   # chosen on validation (bench_03_tune.py)
t0 = time.time()
pred = METHODS[args.method](tasks, context, queries, **params)  # the method never sees the truth
run_s = time.time() - t0

truth = pl.read_parquet(d / f"truth_{args.part}.parquet")
sampler = DepthSampler(RAW_ROOT / p3["bathymetry_dir"], p3["land_margin_cells"])
per_task = evaluate(pred, truth, tasks, p3["max_speed_kn"], sampler)
if all(c in pred.columns for c in UNCERTAINTY):                  # probabilistic method: score its uncertainty too
    per_task = per_task.join(evaluate_uncertainty(pred, truth), on="task_id", how="left")
per_task.write_parquet(res_dir / f"{args.method}_{args.part}.parquet")

by = ["mode", "regime", "gap_class"]
table = summarize(per_task, by, n_boot=1000, seed=cfg["seed"])
commit, dirty = git_state()
out = {
    "method": args.method, "part": args.part, "params": params,
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty,
                   "tasks_sha256": table_hash(tasks), "predictions_sha256": table_hash(pred.sort("task_id", "timestamp"))},
    "method_seconds": round(run_s, 1),
    "metric_units": "metres (geodesic, WGS-84); shares 0-1; CI = 95% vessel bootstrap of the mean ADE; "
                    "cover95 = share of hidden points inside the predicted 95% ellipse; nll in nats per point",
    "by_mode_regime_class": table.to_dicts(),
}
(rep / f"{args.method}_{args.part}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str),
                                                     encoding="utf-8")
with pl.Config(tbl_rows=40, tbl_cols=12, tbl_width_chars=160):
    print(table.filter(pl.col("mode") == "strict").select(
        *by, "tasks", "vessels", "ade_mean", "ade_mean_ci_lo", "ade_mean_ci_hi", "ade_median", "ade_p95", "rmse",
        "speed_viol_share", "on_land_share", *[c for c in ("cover95", "nll_mean") if c in table.columns]))
print(f"{args.method} on {args.part}: {per_task.height} tasks, method {run_s:.0f} s")
