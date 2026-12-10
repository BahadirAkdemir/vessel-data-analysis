"""Preprocessing step 4 - trips and the gap inventory, on the clean layer (prep_03), continuous period.

  1. Usable points only (src/ais_eda/features.py: USABLE); records with an invalid MMSI (net buoys, markers) are
     left out. Unusable rows of a vessel (invalid / spike / frozen positions) are counted inside the gaps they fall in.
  2. Stops and port stays (src/ais_eda/segments.py; thresholds from eda_02.yaml, the same as the EDA-02 port map).
  3. Trips: the points between two port stays; a silence longer than the longest gap class also ends a trip.
  4. Gaps: consecutive usable points of a vessel with at least one empty 10-minute window between them, measured
     across midnight and across day files (EDA-01 measured within one day file only).
  5. Gap-free runs inside trips: the stretches where synthetic gaps can be cut later (benchmark, Module A).
Nothing is changed in the clean layer; this step only adds index tables.

Input : <work_root>/<input_dir>/<year>/*.parquet, <work_root>/<vessel_table>
Output: <work_root>/<output_dir>/{trips,gaps,runs}.parquet, reports/prep_04/summary_trips_gaps.json
"""
import json
import time

import numpy as np
import polars as pl

from ais_eda.features import USABLE, state_expr
from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.provenance import git_state
from ais_eda.segments import (assign_trips, empty_windows_between, find_gaps, gap_bins, gap_class_expr,
                              gap_free_runs, mark_port, mark_stops, window_index)

cfg = load_config("prep_04")
WIN = load_config("prep_01")["thin_interval_minutes"]
CLASSES = load_config("eda_01")["gap_classes_min"]
MOVE = load_config("eda_02")
VMAX = load_config("prep_03")["max_speed_kn"]
BREAK = max(hi for _, hi in CLASSES.values())        # longest gap class upper bound (360 min)
out = work_dir(cfg["output_dir"])
rep = REPORTS_DIR / "prep_04"
rep.mkdir(parents=True, exist_ok=True)
t_start = time.time()

# ---- 1. input ------------------------------------------------------------------------------------------------------------
period = pl.col("timestamp") >= pl.lit(cfg["period_start"]).str.to_datetime()
lf = pl.scan_parquet(str(WORK_ROOT / cfg["input_dir"] / "*" / "*.parquet")).filter(period)

# windows in which no vessel at all has a row: outages of the data source, not of a vessel
present = lf.select(w=window_index(WIN).unique()).collect()["w"].to_numpy()
all_w = np.arange(present.min(), present.max() + 1)
fleet_empty = np.setdiff1d(all_w, present)

vessels = pl.read_parquet(WORK_ROOT / cfg["vessel_table"], columns=["mmsi", "mmsi_valid", "identity_flags"])
valid = vessels.filter(pl.col("mmsi_valid")).select("mmsi", "identity_flags")
rows = (lf.join(valid.lazy().select("mmsi"), on="mmsi", how="semi")
          .select("mmsi", "timestamp", "lat", "lon", "sog", "nav_status", "mobile_type", "depth_m", "on_land",
                  "in_study_area", "pos_flag", "frozen_pos")
          .sort("mmsi", "timestamp")
          .with_columns(usable=USABLE)
          .with_columns(cum_unusable=(~pl.col("usable")).cast(pl.Int32).cum_sum().over("mmsi"))
          .collect())
n_rows_all = lf.select(pl.len()).collect().item()
dup = rows.select(pl.struct("mmsi", "timestamp").is_duplicated().any()).item()
if dup:
    raise ValueError("more than one row per vessel and timestamp: the input is not the prep_01/prep_03 layer")

# ---- 2.-3. stops, port stays, trips ---------------------------------------------------------------------------------------
u = rows.filter(pl.col("usable")).drop("usable", "pos_flag", "frozen_pos")
u = mark_stops(u, MOVE["stopped_max_kn"], MOVE["stop_min_points"], cfg["stop_link_max_min"])
u = mark_port(u, MOVE["port_min_elevation_m"])
u = assign_trips(u, BREAK, cfg["trip_min_points"], cfg["trip_min_moving_points"], MOVE["stopped_max_kn"])
u = u.with_columns(state_expr(MOVE))

# why each trip starts and ends: the neighbouring usable point is a port stay, a long silence, or there is none
dt_prev = (pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_seconds() / 60
dt_next = (pl.col("timestamp").shift(-1).over("mmsi") - pl.col("timestamp")).dt.total_seconds() / 60


def reason(dt, nb_port):
    return (pl.when(dt.is_null()).then(pl.lit("data_edge")).when(dt >= BREAK).then(pl.lit("silence"))
              .when(nb_port).then(pl.lit("port")).otherwise(pl.lit("other")))


u = u.with_columns(_start=reason(dt_prev, pl.col("in_port").shift(1).over("mmsi")),
                   _end=reason(dt_next, pl.col("in_port").shift(-1).over("mmsi")))
trips = (u.filter(pl.col("trip_id").is_not_null()).group_by("trip_id")
          .agg(mmsi=pl.col("mmsi").first(), start=pl.col("timestamp").first(), end=pl.col("timestamp").last(),
               n_points=pl.len(), start_reason=pl.col("_start").first(), end_reason=pl.col("_end").last(),
               lat_start=pl.col("lat").first(), lon_start=pl.col("lon").first(),
               lat_end=pl.col("lat").last(), lon_end=pl.col("lon").last(),
               mobile_type=pl.col("mobile_type").mode().sort().first(),
               fishing_share=(pl.col("state") == "avcılık").mean())
          .with_columns(hours=(pl.col("end") - pl.col("start")).dt.total_seconds() / 3600)
          .sort("mmsi", "start"))
u = u.drop("_start", "_end")

# ---- 4. gaps ------------------------------------------------------------------------------------------------------------------
g = find_gaps(u.select("mmsi", "timestamp", "lat", "lon", "sog", "state", "mobile_type", "depth_m", "in_port",
                       "on_land", "in_study_area", "trip_id", "cum_unusable"), WIN)
w0 = g.select(window_index(WIN, "t0")).to_series().to_numpy()
w1 = g.select(window_index(WIN, "t1")).to_series().to_numpy()
stopped = MOVE["stopped_max_kn"]
gaps = (g.with_columns(
            gap_class=gap_class_expr(pl.col("dt_min"), CLASSES),
            trip_id=pl.when(pl.col("trip_id0") == pl.col("trip_id1")).then(pl.col("trip_id0")),
            stationary=((pl.col("sog0") < stopped) & (pl.col("sog1") < stopped)
                        & (pl.col("dist_m") <= cfg["stationary_max_dist_m"])).fill_null(False),
            crosses_midnight=pl.col("t0").dt.date() != pl.col("t1").dt.date(),
            n_unusable_inside=pl.col("cum_unusable1") - pl.col("cum_unusable0"),
            fleet_empty_windows=pl.Series(empty_windows_between(w0, w1, fleet_empty), dtype=pl.Int64),
            implausible_speed=pl.col("implied_kn") > VMAX)
          .join(valid, on="mmsi", how="left")
          .with_columns(identity_flagged=pl.col("identity_flags").is_not_null())
          .select("mmsi", "t0", "t1", "dt_min", "missing_windows", "gap_class", "trip_id", "stationary",
                  "lat0", "lon0", "lat1", "lon1", "dist_m", "implied_kn", "implausible_speed",
                  "sog0", "sog1", "state0", "state1", "mobile_type0", "depth_m0", "depth_m1", "in_port0", "in_port1",
                  "in_study_area0", "in_study_area1", "crosses_midnight", "n_unusable_inside", "fleet_empty_windows",
                  "identity_flagged"))
trips = trips.join(gaps.filter(pl.col("trip_id").is_not_null()).group_by("trip_id").agg(n_gaps=pl.len()),
                   on="trip_id", how="left").with_columns(pl.col("n_gaps").fill_null(0))

# ---- 5. gap-free runs inside trips ----------------------------------------------------------------------------------------
runs = gap_free_runs(u, WIN)

# consistency checks: each must hold by construction
assert gaps["dt_min"].min() >= WIN, "a gap shorter than one window"
assert (gaps["missing_windows"] >= 1).all()
assert gaps.filter(pl.col("trip_id").is_not_null())["dt_min"].max() < BREAK, "a trip spans a silence >= BREAK"
assert runs["n_points"].sum() == u["trip_id"].is_not_null().sum(), "runs do not cover every trip point"
assert runs.height == trips.height + trips["n_gaps"].sum(), "runs != trips + gaps inside trips"

trips.write_parquet(out / "trips.parquet")
gaps.write_parquet(out / "gaps.parquet")
runs.write_parquet(out / "runs.parquet")


# ---- summary -------------------------------------------------------------------------------------------------------------------
def q(s, qs=(0.1, 0.5, 0.9)):
    return {str(x): round(float(s.quantile(x)), 2) for x in qs}


order = [b[0] for b in gap_bins(CLASSES)]
moving = ~pl.col("stationary")


def by_class(df):
    t = (df.group_by("gap_class")
           .agg(n=pl.len(),
                moving=moving.sum(),
                moving_in_trip=(moving & pl.col("trip_id").is_not_null()).sum(),
                fishing_before=(pl.col("state0") == "avcılık").sum(),
                class_b=(pl.col("mobile_type0") == "Class B").sum(),
                crosses_midnight=pl.col("crosses_midnight").sum(),
                with_unusable_rows=(pl.col("n_unusable_inside") > 0).sum(),
                during_fleet_outage=(pl.col("fleet_empty_windows") > 0).sum(),
                implausible_speed=pl.col("implausible_speed").sum(),
                identity_flagged_vessel=pl.col("identity_flagged").sum(),
                median_dist_km=(pl.col("dist_m").median() / 1000).round(2))
           .with_columns(pl.col("gap_class").cast(pl.Enum(order))).sort("gap_class")
           .with_columns(pl.col("gap_class").cast(pl.Utf8)))
    return t.to_dicts()


in_trip_moving = gaps.filter(moving & pl.col("trip_id").is_not_null())
commit, dirty = git_state()
summary = {
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty, "input": f"<work_root>/{cfg['input_dir']}",
                   "period_start": cfg["period_start"], "period_end": str(rows["timestamp"].max().date()),
                   "window_min": WIN, "gap_classes_min": CLASSES, "trip_break_gap_min": BREAK,
                   "config": cfg,
                   "movement": {k: MOVE[k] for k in ("stopped_max_kn", "fishing_band_kn", "steaming_min_kn",
                                                     "stop_min_points", "port_min_elevation_m")}},
    "input": {"rows_in_period": n_rows_all, "rows_valid_mmsi": rows.height,
              "rows_invalid_mmsi_left_out": n_rows_all - rows.height,
              "usable_rows": u.height, "vessels": u["mmsi"].n_unique(),
              "fleet_empty_windows": int(fleet_empty.size), "windows_in_period": int(all_w.size)},
    "trips": {"count": trips.height, "vessels": trips["mmsi"].n_unique(),
              "share_of_usable_points_in_trips": round(float(u["trip_id"].is_not_null().mean()), 4),
              "share_of_usable_points_in_port": round(float(u["in_port"].mean()), 4),
              "hours": q(trips["hours"]), "points": q(trips["n_points"]),
              "start_reason": dict(trips["start_reason"].value_counts().sort("start_reason").iter_rows()),
              "end_reason": dict(trips["end_reason"].value_counts().sort("end_reason").iter_rows()),
              "share_without_gaps": round(float((trips["n_gaps"] == 0).mean()), 4)},
    "gaps": {"count": gaps.height, "stationary": int(gaps["stationary"].sum()),
             "moving_in_trips": in_trip_moving.height,
             "share_crossing_midnight": round(float(gaps["crosses_midnight"].mean()), 4),
             "by_class": by_class(gaps)},
    "gap_free_runs": {"count": runs.height, "minutes": q(runs["minutes"]),
                      "count_at_least_min": {str(m): int((runs["minutes"] >= m).sum()) for m in (60, 120, 360, 720)},
                      "hours_in_runs_at_least_min": {str(m): round(float(runs.filter(pl.col("minutes") >= m)["minutes"]
                                                                         .sum() / 60), 1) for m in (120, 360, 720)}},
}
(rep / "summary_trips_gaps.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str),
                                             encoding="utf-8")
print(json.dumps(summary, indent=1, ensure_ascii=False, default=str))
print(f"done in {time.time() - t_start:.0f} s")
