"""Preprocessing step 3 - clean the thinned data.

Order of operations (rules in src/ais_eda/validity.py and src/ais_eda/spikes.py):
  1. field validity: heading 360-510 -> null
  2. position and speed spikes: isolated spikes fixed, others flagged; frozen positions reported
     then the in_study_area scope flag, on the final (corrected) positions
  3. normalisation: static vessel attributes go to ONE vessel table instead of being repeated on every row;
     columns that can be derived from others are not stored:
       window_start = timestamp truncated to 10 minutes,  is_fishing = (nav_status == "Engaged in fishing")

Vessels are processed in independent groups (all rules work within one vessel, so grouping by MMSI does not change
the result) to keep memory low. Days are linked across file boundaries.

Input : <work_root>/<input_dir>/<year>/*.parquet               (prep_01)
Output: <work_root>/<output_dir>/<year>/<same file name>        (cleaned track rows)
        <work_root>/<vessel_table>                              (one row per vessel)
        reports/prep_03/summary_clean.json
"""
import json
import time
from pathlib import Path

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.spikes import handle_spikes
from ais_eda.validity import STATIC_COLS, apply_row_validity, build_vessel_table, flag_study_area

N_GROUPS = 8
DERIVABLE_COLS = ["window_start", "is_fishing"]

cfg = load_config("prep_03")
src = WORK_ROOT / cfg["input_dir"]
out_root = work_dir(cfg["output_dir"])
rep = REPORTS_DIR / "prep_03"
rep.mkdir(parents=True, exist_ok=True)
spike_args = dict(vmax_kn=cfg["max_speed_kn"], neighbour_max_s=cfg["neighbour_max_gap_min"] * 60,
                  frozen_min_points=cfg["frozen_min_points"], frozen_min_sog_kn=cfg["frozen_min_sog_kn"])

t0 = time.time()
lf = pl.scan_parquet(str(src / "*" / "*.parquet"), include_file_paths="src_file")
tracks, vessels, heading_nulled = [], [], 0
for g in range(N_GROUPS):
    chunk = lf.filter(pl.col("mmsi") % N_GROUPS == g).collect()
    vessels.append(build_vessel_table(chunk, cfg["max_length_m"], cfg["max_width_m"]))
    checked = apply_row_validity(chunk)
    heading_nulled += int((chunk["heading"].is_not_null() & checked["heading"].is_null()).sum())
    cleaned = handle_spikes(checked, **spike_args)
    tracks.append(flag_study_area(cleaned, cfg["study_area"]).drop(STATIC_COLS + DERIVABLE_COLS))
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
        "heading_360_510_nulled": heading_nulled,
        "rows_outside_study_area": int((~res["in_study_area"]).sum()),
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
