"""Preprocessing step 3 - clean the thinned data.

Order of operations (rules in src/ais_eda/validity.py and src/ais_eda/spikes.py):
  1. field validity: sentinel codes that are not measurements -> null (heading 360-510, |rot| >= 708.7,
     reserved / "not defined" nav_status); impossible positions get pos_flag = "invalid"
  2. position and speed spikes: isolated spikes fixed, others flagged; frozen positions reported
     then, on the final (corrected) positions: the in_study_area scope flag, seabed depth_m and the on_land flag
     (src/ais_eda/depth.py; on_land only if no sea cell lies within land_margin_cells)
  3. normalisation: static vessel attributes go to ONE vessel table instead of being repeated on every row;
     columns that can be derived from others are not stored:
       window_start = timestamp truncated to 10 minutes,  is_fishing = (nav_status == "Engaged in fishing")
     the vessel table also gets activity statistics and identity-consistency flags (src/ais_eda/vessel_profile.py)

Vessels are processed in independent groups (all rules work within one vessel, so grouping by MMSI does not change
the result) to keep memory low. Days are linked across file boundaries.

Input : <work_root>/<input_dir>/<year>/*.parquet               (prep_01)
Output: <work_root>/<output_dir>/<year>/<same file name>        (cleaned track rows)
        <work_root>/<vessel_table>                              (one row per vessel)
        reports/prep_03/summary_clean.json
"""
import json
import time
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.depth import DepthSampler
from ais_eda.paths import RAW_ROOT, REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.spikes import handle_spikes
from ais_eda.validity import STATIC_COLS, apply_row_validity, build_vessel_table, flag_study_area, invalid_position
from ais_eda.vessel_profile import activity_stats, identity_counts, identity_flags

N_GROUPS = 8
DERIVABLE_COLS = ["window_start", "is_fishing"]

cfg = load_config("prep_03")
src = WORK_ROOT / cfg["input_dir"]
out_root = work_dir(cfg["output_dir"])
rep = REPORTS_DIR / "prep_03"
rep.mkdir(parents=True, exist_ok=True)
spike_args = dict(vmax_kn=cfg["max_speed_kn"], neighbour_max_s=cfg["neighbour_max_gap_min"] * 60,
                  frozen_min_points=cfg["frozen_min_points"], frozen_min_sog_kn=cfg["frozen_min_sog_kn"])

depth = DepthSampler(RAW_ROOT / cfg["bathymetry_dir"], cfg["land_margin_cells"])


def add_depth(df: pl.DataFrame) -> pl.DataFrame:
    d, land = depth.sample(df["lat"].to_numpy(), df["lon"].to_numpy())
    return df.with_columns(depth_m=pl.Series(d).fill_nan(None).cast(pl.Float32), on_land=pl.Series(land))


t0 = time.time()
lf = pl.scan_parquet(str(src / "*" / "*.parquet"), include_file_paths="src_file")
tracks, vessels = [], []
nulled = {"heading": 0, "rot": 0, "nav_status": 0}
cont_start = date.fromisoformat(cfg["continuous_period_start"])
for g in range(N_GROUPS):
    chunk = lf.filter(pl.col("mmsi") % N_GROUPS == g).collect()
    checked = apply_row_validity(chunk)
    for c in nulled:
        nulled[c] += int((chunk[c].is_not_null() & checked[c].is_null()).sum())
    cleaned = handle_spikes(checked, **spike_args)
    cleaned = cleaned.with_columns(pos_flag=pl.when(invalid_position(cleaned)).then(pl.lit("invalid"))
                                             .otherwise(pl.col("pos_flag")))
    vt = (build_vessel_table(chunk, cfg["max_length_m"], cfg["max_width_m"])
          .join(activity_stats(chunk, cont_start), on="mmsi", how="left")
          .join(identity_counts(cleaned, cfg["max_length_m"]), on="mmsi", how="left"))
    vessels.append(identity_flags(vt, cfg["identity"]))
    tracks.append(add_depth(flag_study_area(cleaned, cfg["study_area"])).drop(STATIC_COLS + DERIVABLE_COLS))
res = pl.concat(tracks)
vessel_table = pl.concat(vessels).sort("mmsi")
vessel_table.write_parquet(WORK_ROOT / cfg["vessel_table"])

# write back one file per input file, same layout as the input
for (path,), part in res.partition_by("src_file", as_dict=True).items():
    p = Path(path)
    dst = out_root / p.parent.name / p.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    part.drop("src_file").sort(["mmsi", "timestamp"]).write_parquet(dst)


# --- summary -----------------------------------------------------------------------------------------------------
def counts(col, frame=None):
    """Value counts as a dict with keys in a fixed (sorted) order, so reruns give identical summaries."""
    vc = (res if frame is None else frame)[col].value_counts().with_columns(pl.col(col).cast(pl.Utf8).fill_null("None"))
    return {k: int(v) for k, v in vc.sort(col).iter_rows()}


fixed = res.filter(pl.col("pos_flag") == "fixed_spike")
shift_km = np.abs(Geod(ellps="WGS84").inv(fixed["lon_orig"].to_numpy(), fixed["lat_orig"].to_numpy(),
                                          fixed["lon"].to_numpy(), fixed["lat"].to_numpy())[2]) / 1000
summary = {
    "rows": res.height,
    "track_columns": res.drop("src_file").columns,
    "validity": {
        "sentinel_values_nulled": nulled,
        "invalid_positions": int((res["pos_flag"] == "invalid").sum()),
        "rows_outside_study_area": int((~res["in_study_area"]).sum()),
    },
    "depth": {
        "land_margin_cells": cfg["land_margin_cells"],
        "rows_without_tile": int(res["depth_m"].is_null().sum()),
        "rows_positive_value": int((res["depth_m"] > 0).sum()),
        "rows_on_land": int(res["on_land"].sum()),
        "on_land_by_moving": counts("moving", res.filter(pl.col("on_land")).with_columns(moving=pl.col("sog") >= 0.5)),
    },
    "spikes": {
        "max_speed_kn": cfg["max_speed_kn"], "neighbour_max_gap_min": cfg["neighbour_max_gap_min"],
        "pos_flag": {k: v for k, v in counts("pos_flag").items() if k != "None"},
        "sog_flag": {k: v for k, v in counts("sog_flag").items() if k != "None"},
        "frozen_pos_rows": int(res["frozen_pos"].sum()),
        "dup_conflict_rows_by_pos_flag": counts("pos_flag", res.filter(pl.col("dup_conflict"))),
        # geodesic distance between the original spike position and its corrected position
        "fixed_spike_shift_km_quantiles": {str(q): float(np.quantile(shift_km, q)) for q in (0.5, 0.9, 1.0)}
        if fixed.height else {},
    },
    "vessel_table": {
        "vessels": vessel_table.height,
        "mmsi_invalid": int((~vessel_table["mmsi_valid"]).sum()),
        "rows_of_invalid_mmsi": int(vessel_table.filter(~pl.col("mmsi_valid"))["n_rows"].sum()),
        "vessels_with_several_values": {c: int((vessel_table[f"n_{c}"] > 1).sum())
                                        for c in [*STATIC_COLS, "mobile_type"]},
        "vessels_without_valid_length": int(vessel_table["length"].is_null().sum()),
        "identity_flag_vessels": {k: int(vessel_table["identity_flags"].str.contains(k).sum())
                                  for k in ["two_positions", "jumps", "dimensions", "device_class", "ship_type", "names"]},
        "vessels_with_any_identity_flag": int(vessel_table["identity_flags"].is_not_null().sum()),
        "rows_of_flagged_vessels": int(vessel_table.filter(pl.col("identity_flags").is_not_null())["n_rows"].sum()),
        "n_days_quantiles": {str(q): float(vessel_table["n_days"].quantile(q)) for q in (0.1, 0.5, 0.9)},
    },
    "by_year": (res.with_columns(year=pl.col("timestamp").dt.year())
                   .group_by("year").agg(pl.len().alias("rows"),
                                         (pl.col("pos_flag").is_not_null()).sum().alias("pos_flagged"),
                                         (pl.col("sog_flag").is_not_null()).sum().alias("sog_flagged"))
                   .sort("year").to_dicts()),
    "seconds": round(time.time() - t0),
}
(rep / "summary_clean.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k != "by_year"}, indent=2))
