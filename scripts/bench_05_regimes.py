"""Module A benchmark step 5 - results of every evaluated method by gap regime (project rule 5).

    python scripts/bench_05_regimes.py                # validation tasks -> reports/<run_id>/regimes_val.md
    python scripts/bench_05_regimes.py --part test    # after the final evaluation only

bench_04_compare.py splits by gap duration and by fishing / random. This script adds the other regimes the project
asks for, using what every task already records about the last observed point before the gap:
  motion   state_before (fishing, steaming, stopped, other); random-regime tasks only, because the fishing regime
           holds fishing starts by construction and would swamp the other states
  depth    seabed depth (coast / shelf / deep; zones in configs/bench_01.yaml regime_breakdown)
  class    AIS transponder class (Class A / Class B)
Each cell: mean ADE with a 95% vessel-bootstrap interval, per gap class, mode strict. Nothing here is tuned.
"""
import argparse
import json

import polars as pl

from ais_eda.harness import summarize
from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.provenance import git_state

ap = argparse.ArgumentParser()
ap.add_argument("--part", default="val", choices=["val", "test"])
ap.add_argument("--mode", default="strict")
args = ap.parse_args()
cfg = load_config("bench_01")
zones = cfg["regime_breakdown"]["depth_zones_m"]
res_dir = WORK_ROOT / cfg["run_id"] / "results"
methods = sorted(f.stem.rsplit("_", 1)[0] for f in res_dir.glob(f"*_{args.part}.parquet"))
if not methods:
    raise SystemExit("no results yet: run scripts/bench_03_evaluate.py first")

tasks = pl.read_parquet(work_dir(cfg["run_id"]) / f"tasks_{args.part}.parquet").select("task_id", "depth_m_before")
zone = pl.lit(None, dtype=pl.Utf8)
for name, (lo, hi) in zones.items():
    zone = (pl.when((pl.col("depth_m_before") >= lo) & (pl.col("depth_m_before") < hi)).then(pl.lit(name))
            .otherwise(zone))
groupings = {
    "motion": (pl.col("regime") == "random", pl.col("state_before")),
    "depth": (pl.lit(True), zone),
    "class": (pl.lit(True), pl.col("mobile_type")),
}
classes = cfg["classes"]
rows = []
for m in methods:
    pt = (pl.read_parquet(res_dir / f"{m}_{args.part}.parquet").filter(pl.col("mode") == args.mode)
          .join(tasks, on="task_id", how="left"))
    for gname, (keep, value) in groupings.items():
        sub = pt.filter(keep).with_columns(group=value).drop_nulls("group")
        for x in summarize(sub, ["group", "gap_class"], n_boot=1000, seed=cfg["seed"]).iter_rows(named=True):
            rows.append({"method": m, "grouping": gname, **x})
t = pl.DataFrame(rows)

commit, dirty = git_state()
rep = REPORTS_DIR / cfg["run_id"]
(rep / f"regimes_{args.part}.json").write_text(json.dumps({
    "part": args.part, "mode": args.mode, "depth_zones_m": zones,
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty},
    "rows": t.to_dicts()}, indent=2, ensure_ascii=False), encoding="utf-8")

lines = [f"# Module A benchmark by regime: {args.part} tasks, mode `{args.mode}`", "",
         "Mean ADE in metres (geodesic, WGS-84), with the 95% vessel-bootstrap interval. The regime is read at "
         "the last observed point before the gap. Motion: random-regime tasks only. Depth zones (m): "
         + ", ".join(f"{k} [{a}, {b})" for k, (a, b) in zones.items()) + ". Groups with few vessels have wide "
         "intervals: read them as indications, not results.", ""]
for gname in groupings:
    lines += [f"## {gname}", "", "| Group | Class | Tasks | Vessels | " + " | ".join(methods) + " |",
              "|---|---|---:|---:|" + "---|" * len(methods)]
    g = t.filter(pl.col("grouping") == gname)
    keys = sorted(g.select("group", "gap_class").unique().iter_rows(), key=lambda k: (k[0], classes.index(k[1])))
    for grp, cls in keys:
        c = g.filter((pl.col("group") == grp) & (pl.col("gap_class") == cls))
        first = c.row(0, named=True)
        cells = []
        for m in methods:
            r = c.filter(pl.col("method") == m).row(0, named=True)
            cells.append(f"{r['ade_mean']:,.0f} ({r['ade_mean_ci_lo']:,.0f}-{r['ade_mean_ci_hi']:,.0f})")
        lines.append(f"| {grp} | {cls} | {first['tasks']} | {first['vessels']} | " + " | ".join(cells) + " |")
    lines.append("")
lines += [f"Code version: `{commit}`" + (" (uncommitted changes)" if dirty else ""), ""]
(rep / f"regimes_{args.part}.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines))
