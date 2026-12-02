"""Preprocessing step 1 - thin every day file to one message per vessel per 10-minute window (BAGIS rate).

Input : raw Parquet files (read-only)
Output: <work_root>/<output_dir>/<year>/<same file name>.parquet   (same columns + window_start, n_in_window)
        reports/prep_01/summary_thin.json                         (row counts and interval check)

The raw ~10 s data is not modified and remains the reference track for evaluating imputation.
"""
import json
import time

import polars as pl

from ais_eda.io import list_files
from ais_eda.paths import REPORTS_DIR, load_config, work_dir
from ais_eda.thin import thin_first_in_window

cfg = load_config("prep_01")
minutes = cfg["thin_interval_minutes"]
out_root = work_dir(cfg["output_dir"])
rep_dir = REPORTS_DIR / "prep_01"
rep_dir.mkdir(parents=True, exist_ok=True)

files = list_files()
stats = []
t0 = time.time()
for r in files.iter_rows(named=True):
    raw = pl.read_parquet(r["path"])
    thin = thin_first_in_window(raw, minutes, cfg["dup_conflict_threshold_m"])
    out = out_root / str(r["year"]) / r["file"]
    out.parent.mkdir(parents=True, exist_ok=True)
    thin.write_parquet(out)
    # interval between kept messages of the same vessel within the day (minutes)
    dt = (thin.sort(["mmsi", "timestamp"])
              .select(dt=(pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_seconds() / 60)
              .drop_nulls()["dt"])
    stats.append({"file": r["file"], "year": r["year"], "rows_raw": raw.height, "rows_thin": thin.height,
                  "vessels": thin["mmsi"].n_unique(), "n_intervals": dt.len(),
                  "n_9_11": int(dt.is_between(9, 11).sum()), "n_lt_9": int((dt < 9).sum()),
                  "n_gt_11": int((dt > 11).sum()),
                  "rows_with_copies": int((thin["n_copies"] > 1).sum()),
                  "rows_multi_position": int((thin["n_positions"] > 1).sum()),
                  "rows_dup_conflict": int(thin["dup_conflict"].sum())})

s = pl.DataFrame(stats)
s.write_parquet(out_root / "_stats_per_file.parquet")
tot = {k: int(s[k].sum()) for k in ["rows_raw", "rows_thin", "n_intervals", "n_9_11", "n_lt_9", "n_gt_11",
                                    "rows_with_copies", "rows_multi_position", "rows_dup_conflict"]}
summary = {
    "thin_interval_minutes": minutes,
    "method": "first second with a message per vessel per fixed clock window; copies resolved by majority position",
    "dup_conflict_threshold_m": cfg["dup_conflict_threshold_m"],
    "files": s.height,
    **tot,
    "kept_share": tot["rows_thin"] / tot["rows_raw"],
    "share_intervals_9_11_min": tot["n_9_11"] / tot["n_intervals"],
    "share_intervals_lt_9_min": tot["n_lt_9"] / tot["n_intervals"],
    "share_intervals_gt_11_min": tot["n_gt_11"] / tot["n_intervals"],
    "by_year": s.group_by("year").agg(pl.col("rows_raw").sum(), pl.col("rows_thin").sum()).sort("year").to_dicts(),
    "seconds": round(time.time() - t0),
}
(rep_dir / "summary_thin.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "by_year"}, indent=2))
