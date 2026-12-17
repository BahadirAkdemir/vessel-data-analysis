"""Module A benchmark step 3b - calibrate a probabilistic method's uncertainty on the validation tasks (never test).

    python scripts/bench_03_calibrate.py --method kalman_rts

A method that returns a covariance (var_e, var_n, cov_en) is calibrated when its 95% ellipse holds about 95% of the
hidden points. A covariance that is right in shape but wrong in size is fixed by one factor s (Sigma -> s * Sigma).
With d2 the squared Mahalanobis distance of each hidden point, the mean negative log-likelihood is
    NLL(s) = mean(d2) / (2 s) + log(s) + constant,
which is lowest at s = mean(d2) / 2: the factor has a closed form, no search is needed. The script also gives the
factor that would make the 95% coverage exact (95th percentile of d2 / 5.991) for comparison, and both scores per
cell before and after. It only reports: copy the chosen cov_scale into method_params in configs/bench_01.yaml.

Positions do not change, so ADE does not change. Run it after bench_03_tune.py, with the tuned parameters.
Output: reports/<run_id>/tuning/<method>_calibration_val.md and .json
"""
import argparse
import json

import numpy as np
import polars as pl

from ais_eda.harness import CHI2_2_95, GEOD, UNCERTAINTY, check_predictions, gauss2_scores
from ais_eda.methods import METHODS
from ais_eda.paths import REPORTS_DIR, load_config, work_dir
from ais_eda.provenance import git_state

ap = argparse.ArgumentParser()
ap.add_argument("--method", required=True, choices=sorted(METHODS))
args = ap.parse_args()
cfg = load_config("bench_01")
mode = cfg["tuning"]["mode"]
params = {k: v for k, v in cfg.get("method_params", {}).get(args.method, {}).items() if k != "cov_scale"}

d = work_dir(cfg["run_id"])
tasks = pl.read_parquet(d / "tasks_val.parquet").filter(pl.col("mode") == mode)   # validation only, by design
ids = tasks["task_id"].implode()
context = pl.read_parquet(d / "context_val.parquet").filter(pl.col("task_id").is_in(ids))
queries = pl.read_parquet(d / "queries_val.parquet").filter(pl.col("task_id").is_in(ids))
truth = pl.read_parquet(d / "truth_val.parquet").filter(pl.col("task_id").is_in(ids))

pred = METHODS[args.method](tasks, context, queries, **params)          # cov_scale = 1: the raw covariance
if not all(c in pred.columns for c in UNCERTAINTY):
    raise SystemExit(f"{args.method} returns no covariance: nothing to calibrate")
check_predictions(pred, truth)
j = (truth.select("task_id", "timestamp", "lat", "lon")
          .join(pred.rename({"lat": "plat", "lon": "plon"}), on=["task_id", "timestamp"])
          .join(tasks.select("task_id", "regime", "gap_class"), on="task_id"))
az, _, dist = GEOD.inv(j["plon"].to_numpy(), j["plat"].to_numpy(), j["lon"].to_numpy(), j["lat"].to_numpy())
az = np.radians(np.asarray(az))
de, dn = np.asarray(dist) * np.sin(az), np.asarray(dist) * np.cos(az)
cov = [j[c].to_numpy() for c in UNCERTAINTY]
d2, _ = gauss2_scores(de, dn, *cov)
s_nll = float(np.mean(d2) / 2)
s_cov = float(np.quantile(d2, 0.95) / CHI2_2_95)


def scores(s):
    d2s, nll = gauss2_scores(de, dn, *(c * s for c in cov[:2]), cov[2] * s)
    return j.select("regime", "gap_class").with_columns(inside=pl.Series(d2s <= CHI2_2_95), nll=pl.Series(nll))


rows = []
for name, s in (("raw", 1.0), ("NLL-optimal", s_nll), ("95%-exact", s_cov)):
    sc = scores(s)
    by = sc.group_by("regime", "gap_class").agg(cover95=pl.col("inside").mean(), nll=pl.col("nll").mean())
    rows.append({"name": name, "cov_scale": s, "cover95": float(sc["inside"].mean()), "nll": float(sc["nll"].mean()),
                 "cells": by.sort("regime", "gap_class").to_dicts()})
    print(f"{name:12s} cov_scale {s:.4g}  cover95 {rows[-1]['cover95']:.3f}  nll {rows[-1]['nll']:.3f}")

commit, dirty = git_state()
out = REPORTS_DIR / cfg["run_id"] / "tuning"
out.mkdir(parents=True, exist_ok=True)
(out / f"{args.method}_calibration_val.json").write_text(json.dumps({
    "method": args.method, "part": "val", "mode": mode, "params": params, "points": j.height,
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty}, "candidates": rows},
    indent=2, ensure_ascii=False), encoding="utf-8")
order = [(c["regime"], c["gap_class"]) for c in rows[0]["cells"]]
lines = [f"# Calibrating `{args.method}` on validation tasks (mode `{mode}`, {j.height:,} hidden points)", "",
         "cov_scale multiplies the predicted covariance. Coverage: share of hidden points inside the 95% ellipse "
         "(calibrated: 0.95). NLL: mean negative log-likelihood per point (lower is better).", "",
         "| Candidate | cov_scale | Coverage | NLL | " + " | ".join(f"{r} {g} (cov / NLL)" for r, g in order) + " |",
         "|---|---:|---:|---:|" + "---:|" * len(order)]
for r in rows:
    cells = {(c["regime"], c["gap_class"]): c for c in r["cells"]}
    lines.append(f"| {r['name']} | {r['cov_scale']:.4g} | {r['cover95']:.3f} | {r['nll']:.3f} | "
                 + " | ".join(f"{cells[o]['cover95']:.3f} / {cells[o]['nll']:.2f}" for o in order) + " |")
lines += ["", f"Code version: `{commit}`" + (" (uncommitted changes)" if dirty else ""), ""]
(out / f"{args.method}_calibration_val.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
