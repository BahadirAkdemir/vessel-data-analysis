"""Module A benchmark step 2 - synthetic gap tasks, made AFTER the split (bench_01_split.py).

For every mode x part (val, test) x regime (random, fishing) x class (short, medium, long), up to tasks_per_cell
tasks are drawn: m consecutive points of a gap-free run are hidden, `context_points` observed points stay on each side
in the same run. m comes from the real moving gaps inside TRAIN trips of the same mode and class (prep_04), so the
task lengths follow the real distribution and nothing from val/test is used to shape them.

Files per part (val, test):
  tasks_<part>     one row per task (ids, class, regime, the two observed points around the gap)
  context_<part>   the observed points a method may use: context_points on each side (side -1 before, +1 after)
  queries_<part>   the times at which a method must give a position (the hidden points' timestamps, no positions)
  truth_<part>     the hidden points themselves; read ONLY by the evaluation (ais_eda.harness), never by a method
Test files are for the final evaluation only.
The audit runs before anything is written; if a check fails, the script stops and writes nothing.

Input : <work_root>/<run_id>/manifest.parquet, <work_root>/trips_gaps/{trips,gaps,runs}.parquet, the clean layer
Output: <work_root>/<run_id>/{tasks,context,queries,truth}_{val,test}.parquet, reports/<run_id>/summary_tasks.json
"""
import json

import numpy as np
import polars as pl

from ais_eda.bench import MODES, audit_tasks, draw_tasks, table_hash
from ais_eda.features import USABLE, state_expr
from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.provenance import git_state
from ais_eda.segments import attach_trips, mark_runs

cfg = load_config("bench_01")
p4 = load_config("prep_04")
WIN = load_config("prep_01")["thin_interval_minutes"]
CLASSES = load_config("eda_01")["gap_classes_min"]
MOVE = load_config("eda_02")
C = cfg["context_points"]
out = work_dir(cfg["run_id"])
rep = REPORTS_DIR / cfg["run_id"]
tg = WORK_ROOT / p4["output_dir"]

manifest = pl.read_parquet(out / "manifest.parquet")
trips = pl.read_parquet(tg / "trips.parquet")
gaps = pl.read_parquet(tg / "gaps.parquet")
runs = pl.read_parquet(tg / "runs.parquet")

# ---- trip points with run id and position -------------------------------------------------------------------------------
period = pl.col("timestamp") >= pl.lit(p4["period_start"]).str.to_datetime()
pts = (pl.scan_parquet(str(WORK_ROOT / p4["input_dir"] / "*" / "*.parquet"))
         .filter(period & USABLE & pl.col("mmsi").is_in(trips["mmsi"].unique().to_list()))
         .select("mmsi", "timestamp", "lat", "lon", "sog", "cog", "heading", "nav_status", "depth_m", "mobile_type")
         .collect())
pts = mark_runs(attach_trips(pts, trips), WIN).with_columns(state_expr(MOVE), n=pl.len().over("run_id"))
pts = pts.sort("run_id", "pos")

# the runs rebuilt here must be exactly the runs of prep_04, otherwise the inputs changed since prep_04 ran
chk = pts.group_by("run_id").agg(n_points=pl.len()).sort("run_id")
ref = runs.select("run_id", "n_points").sort("run_id")
if not chk.equals(ref.with_columns(pl.col("n_points").cast(chk.schema["n_points"]))):
    raise SystemExit("trip points differ from prep_04 runs: run prep_04_trips_gaps.py again")

# ---- draw -------------------------------------------------------------------------------------------------------------------
real = gaps.filter(~pl.col("stationary") & pl.col("trip_id").is_not_null())
regimes = cfg["regimes"]
task_rows, truth_rows, ctx_rows, cells = [], [], [], []
for mi, mode in enumerate(MODES):
    part_of = manifest.select("trip_id", pl.col(f"part_{mode}").alias("part"))
    train_trips = part_of.filter(pl.col("part") == "train")["trip_id"]
    pool_by_class = {c: real.filter((pl.col("gap_class") == c) & pl.col("trip_id").is_in(train_trips.implode()))
                            ["missing_windows"].to_numpy() for c in cfg["classes"]}
    for pi, part in enumerate(("val", "test")):
        ids = part_of.filter(pl.col("part") == part)["trip_id"]
        P = pts.filter(pl.col("trip_id").is_in(ids.implode()))
        ts, lat, lon = P["timestamp"], P["lat"], P["lon"]
        for ri, (regime, rcfg) in enumerate(regimes.items()):
            for ci, cls in enumerate(cfg["classes"]):
                rng = np.random.default_rng([cfg["seed"], mi, pi, ri, ci])   # one stream per cell, order-independent
                g, m = draw_tasks(P, pool_by_class[cls], cls, CLASSES, C, cfg["tasks_per_cell"],
                                  cfg["max_tasks_per_trip"], rng, rcfg.get("state_before"))
                cells.append({"mode": mode, "part": part, "regime": regime, "gap_class": cls, "tasks": int(len(g)),
                              "pool_size": int(len(pool_by_class[cls])),
                              "pool_median_windows": float(np.median(pool_by_class[cls])) if len(pool_by_class[cls]) else None,
                              "task_median_windows": float(np.median(m)) if len(g) else None})
                if not len(g):
                    continue
                tid = [f"{mode}-{part}-{regime}-{cls}-{k:04d}" for k in range(len(g))]
                before, after = g - 1, g + m
                task_rows.append(pl.DataFrame({
                    "task_id": tid, "mode": mode, "part": part, "regime": regime, "gap_class": cls,
                    "mmsi": P["mmsi"].gather(g), "trip_id": P["trip_id"].gather(g), "run_id": P["run_id"].gather(g),
                    "n_masked": m, "t_before": ts.gather(before), "t_after": ts.gather(after),
                    "t_context_start": ts.gather(g - C), "t_context_end": ts.gather(after + C - 1),
                    "lat_before": lat.gather(before), "lon_before": lon.gather(before),
                    "lat_after": lat.gather(after), "lon_after": lon.gather(after),
                    "sog_before": P["sog"].gather(before), "state_before": P["state"].gather(before),
                    "depth_m_before": P["depth_m"].gather(before), "mobile_type": P["mobile_type"].gather(before)}))
                hidden = np.concatenate([np.arange(a, a + k) for a, k in zip(g, m)])
                owner = np.repeat(np.array(tid), m)
                truth_rows.append(P[hidden].select("timestamp", "lat", "lon", "sog", "cog", "heading")
                                   .with_columns(task_id=pl.Series(owner)))
                seen = np.concatenate([np.r_[a - C:a, a + k:a + k + C] for a, k in zip(g, m)])
                ctx_rows.append(P[seen].select("timestamp", "lat", "lon", "sog", "cog", "heading", "nav_status")
                                .with_columns(task_id=pl.Series(np.repeat(np.array(tid), 2 * C)),
                                              side=pl.Series(np.tile(np.r_[[-1] * C, [1] * C], len(g)), dtype=pl.Int8)))

tasks = pl.concat(task_rows).with_columns(dt_min=(pl.col("t_after") - pl.col("t_before")).dt.total_seconds() / 60)
truth = pl.concat(truth_rows).select("task_id", "timestamp", "lat", "lon", "sog", "cog", "heading")
context = pl.concat(ctx_rows).select("task_id", "side", "timestamp", "lat", "lon", "sog", "cog", "heading", "nav_status")
audit = audit_tasks(tasks, truth, manifest, CLASSES, WIN, cfg["time_blocks"], context, C)
for name, ok, detail in audit:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
if not all(ok for _, ok, _ in audit):
    raise SystemExit("task audit failed: nothing written")

hashes = {}
for part in ("val", "test"):
    t = tasks.filter(pl.col("part") == part).sort("task_id")
    tr = truth.filter(pl.col("task_id").is_in(t["task_id"].implode())).sort("task_id", "timestamp")
    cx = context.filter(pl.col("task_id").is_in(t["task_id"].implode())).sort("task_id", "timestamp")
    files = {"tasks": t, "context": cx, "queries": tr.select("task_id", "timestamp"), "truth": tr}
    for name, df in files.items():
        df.write_parquet(out / f"{name}_{part}.parquet")
        hashes[f"{name}_{part}_sha256"] = table_hash(df)

commit, dirty = git_state()
summary = {
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty, "config": cfg,
                   "manifest_sha256": table_hash(manifest), **hashes},
    "tasks": tasks.height, "hidden_points": truth.height,
    "short_cells": [c for c in cells if c["tasks"] < cfg["tasks_per_cell"]],
    "cells": cells,
    "audit": [{"check": n, "passed": ok, "detail": d} for n, ok, d in audit],
}
(rep / "summary_tasks.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
print(f"{tasks.height} tasks, {truth.height} hidden points; cells below {cfg['tasks_per_cell']}: "
      f"{len(summary['short_cells'])}")
for c in summary["short_cells"]:
    print("  short:", c)
