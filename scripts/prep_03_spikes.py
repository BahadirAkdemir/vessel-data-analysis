"""Preprocessing step 3 - position and speed spikes on the thinned data (rules in src/ais_eda/spikes.py).

Vessels are processed in independent groups (neighbours are always within one vessel, so grouping by MMSI does
not change the result) to keep memory low. Days are linked across file boundaries, so a spike at midnight is
judged with its neighbours from the previous / next day.

Input : <work_root>/<input_dir>/<year>/*.parquet          (prep_01)
Output: <work_root>/<output_dir>/<year>/<same file name>   (same rows + lat_orig, lon_orig, sog_orig,
                                                             pos_flag, sog_flag, frozen_pos)
        reports/prep_03/summary_spikes.json
"""
import json
import time
from pathlib import Path

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.spikes import handle_spikes

N_GROUPS = 8

cfg = load_config("prep_03")
src = WORK_ROOT / cfg["input_dir"]
out_root = work_dir(cfg["output_dir"])
rep = REPORTS_DIR / "prep_03"
rep.mkdir(parents=True, exist_ok=True)
args = dict(vmax_kn=cfg["max_speed_kn"], neighbour_max_s=cfg["neighbour_max_gap_min"] * 60,
            frozen_min_points=cfg["frozen_min_points"], frozen_min_sog_kn=cfg["frozen_min_sog_kn"])

t0 = time.time()
lf = pl.scan_parquet(str(src / "*" / "*.parquet"), include_file_paths="src_file")
parts = []
for g in range(N_GROUPS):
    chunk = lf.filter(pl.col("mmsi") % N_GROUPS == g).collect()
    parts.append(handle_spikes(chunk, **args))
res = pl.concat(parts)

# write back one file per input file, same layout as the input
for (path,), part in res.partition_by("src_file", as_dict=True).items():
    p = Path(path)
    dst = out_root / p.parent.name / p.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    part.drop("src_file").sort(["mmsi", "timestamp"]).write_parquet(dst)

# --- summary -------------------------------------------------------------------------------------------------
def counts(col):
    return {k: int(v) for k, v in res[col].value_counts().drop_nulls(col).iter_rows()}


fixed = res.filter(pl.col("pos_flag") == "fixed_spike")
shift_km = np.abs(Geod(ellps="WGS84").inv(fixed["lon_orig"].to_numpy(), fixed["lat_orig"].to_numpy(),
                                          fixed["lon"].to_numpy(), fixed["lat"].to_numpy())[2]) / 1000
summary = {
    "max_speed_kn": cfg["max_speed_kn"], "neighbour_max_gap_min": cfg["neighbour_max_gap_min"],
    "rows": res.height,
    "pos_flag": counts("pos_flag"),
    "sog_flag": counts("sog_flag"),
    "frozen_pos_rows": int(res["frozen_pos"].sum()),
    "dup_conflict_rows": int(res["dup_conflict"].sum()),
    "dup_conflict_rows_by_pos_flag": {str(k): int(v) for k, v in
                                      res.filter(pl.col("dup_conflict"))["pos_flag"].value_counts().iter_rows()},
    # geodesic distance between the original spike position and its corrected position
    "fixed_spike_shift_km_quantiles": {str(q): float(np.quantile(shift_km, q)) for q in (0.5, 0.9, 1.0)}
    if fixed.height else {},
    "by_year": (res.with_columns(year=pl.col("timestamp").dt.year())
                   .group_by("year").agg(pl.len().alias("rows"),
                                         (pl.col("pos_flag").is_not_null()).sum().alias("pos_flagged"),
                                         (pl.col("sog_flag").is_not_null()).sum().alias("sog_flagged"))
                   .sort("year").to_dicts()),
    "seconds": round(time.time() - t0),
}
(rep / "summary_spikes.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "by_year"}, indent=2))
