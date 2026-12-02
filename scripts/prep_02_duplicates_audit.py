"""Preprocessing step 2 (audit) - same-second duplicates behind the thinned rows.

For every row kept by prep_01 the raw day file is checked for other messages of the same vessel in the same
second. Per row it records how many copies there were, how many distinct positions they gave and the largest
geodesic distance (WGS-84) from the kept copy to the other copies. No data is changed.

Output: <work_root>/prep_02/duplicates_per_row.parquet   (only rows that had same-second copies)
        reports/prep_02/summary_duplicates.json
"""
import json
import time

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.io import list_files
from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir

cfg = load_config("prep_02")
geod = Geod(ellps="WGS84")
thin_root = WORK_ROOT / cfg["thin_dir"]
out = work_dir("prep_02")
rep = REPORTS_DIR / "prep_02"
rep.mkdir(parents=True, exist_ok=True)
bins = cfg["distance_bins_m"]
COMPARE = ["lat", "lon", "sog", "cog", "heading", "nav_status"]

parts, per_file = [], []
t0 = time.time()
for r in list_files().iter_rows(named=True):
    thin = pl.read_parquet(thin_root / str(r["year"]) / r["file"], columns=["mmsi", "timestamp", *COMPARE])
    raw = pl.read_parquet(r["path"], columns=["mmsi", "timestamp", *COMPARE])
    # raw copies that share the exact second of a kept row
    copies = raw.join(thin.select("mmsi", "timestamp"), on=["mmsi", "timestamp"], how="semi")
    grp = copies.group_by(["mmsi", "timestamp"]).agg(
        pl.len().alias("n_copies"),
        pl.struct("lat", "lon").n_unique().alias("n_positions"),
        *[pl.col(c).n_unique().alias(f"n_{c}") for c in ["sog", "cog", "heading", "nav_status"]],
    )
    dup = grp.filter(pl.col("n_copies") > 1)
    # largest distance from the kept copy to the other copies (only where positions differ)
    conf = dup.filter(pl.col("n_positions") > 1).select("mmsi", "timestamp")
    if conf.height:
        pairs = (copies.join(conf, on=["mmsi", "timestamp"])
                       .join(thin.select("mmsi", "timestamp", pl.col("lat").alias("lat_k"), pl.col("lon").alias("lon_k")),
                             on=["mmsi", "timestamp"]))
        _, _, d = geod.inv(pairs["lon_k"].to_numpy(), pairs["lat_k"].to_numpy(),
                           pairs["lon"].to_numpy(), pairs["lat"].to_numpy())
        dmax = (pairs.with_columns(d_m=pl.Series(np.abs(d)))
                     .group_by(["mmsi", "timestamp"]).agg(pl.col("d_m").max().alias("max_dist_m")))
        dup = dup.join(dmax, on=["mmsi", "timestamp"], how="left")
    else:
        dup = dup.with_columns(max_dist_m=pl.lit(None, dtype=pl.Float64))
    dup = dup.with_columns(max_dist_m=pl.col("max_dist_m").fill_null(0.0), year=pl.lit(r["year"]))
    parts.append(dup)
    per_file.append({"file": r["file"], "year": r["year"], "kept_rows": thin.height,
                     "rows_with_copies": dup.height,
                     "rows_with_conflicting_position": int((dup["n_positions"] > 1).sum())})

d = pl.concat(parts, how="diagonal_relaxed")
d.write_parquet(out / "duplicates_per_row.parquet")
pf = pl.DataFrame(per_file)
kept = int(pf["kept_rows"].sum())
conf = d.filter(pl.col("n_positions") > 1)
edges = bins + [float("inf")]
dist_bins = {f"{edges[i]}-{edges[i + 1]} m": int(conf["max_dist_m"].is_between(edges[i], edges[i + 1], closed="left").sum())
             for i in range(len(edges) - 1)}
summary = {
    "kept_rows": kept,
    "rows_with_same_second_copies": d.height,
    "share_with_copies": d.height / kept,
    "rows_with_conflicting_position": conf.height,
    "share_with_conflicting_position": conf.height / kept,
    "copies_per_row_quantiles": {str(q): float(d["n_copies"].quantile(q)) for q in (0.5, 0.9, 0.99)},
    "max_copies": int(d["n_copies"].max()),
    "conflict_distance_bins": dist_bins,
    "conflict_distance_m_quantiles": {str(q): float(conf["max_dist_m"].quantile(q)) for q in (0.5, 0.9, 0.99)}
    if conf.height else {},
    "copies_with_different_value": {c: int((d[f"n_{c}"] > 1).sum()) for c in ["sog", "cog", "heading", "nav_status"]},
    "by_year": pf.group_by("year").agg(pl.col("kept_rows").sum(), pl.col("rows_with_copies").sum(),
                                       pl.col("rows_with_conflicting_position").sum()).sort("year").to_dicts(),
    "seconds": round(time.time() - t0),
}
(rep / "summary_duplicates.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "by_year"}, indent=2))
