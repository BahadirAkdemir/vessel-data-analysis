"""EDA step 3 - distributions on a systematic sample of days (one day every N days, see configs/eda_01.yaml).

Why a sample: per-vessel time ordering (needed for the time between messages and for speed checks) over
1.3 billion rows does not fit in 16 GB RAM. A systematic sample (every 7th day) covers all seasons and
weekdays evenly. Each day file is processed alone and only fixed-bin histograms are kept, so memory
stays small.

Limitation: time gaps are measured WITHIN a day file only; a gap crossing midnight is not seen here.

Output: <work_root>/eda_03/hist.npz, reports/figures/eda_01/summary_distributions.json
"""
import json
from datetime import date, timedelta

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.io import daily_path
from ais_eda.paths import figure_dir, load_config, work_dir

cfg = load_config("eda_01")
out = work_dir("eda_03")
geod = Geod(ellps="WGS84")  # Karney geodesic on WGS-84, metres

start = date.fromisoformat(cfg["continuous_start"])
end = date.fromisoformat(cfg["continuous_end"])
step = cfg["sample_every_n_days"]
days = [start + timedelta(days=i) for i in range(0, (end - start).days + 1, step)]

# ---- fixed bins -------------------------------------------------------------------------------
DT_EDGES = np.logspace(0, np.log10(86400), 121)            # 1 s .. 24 h, log spaced (seconds)
SOG_EDGES = np.arange(0, 30.25, 0.25)                      # knots
COG_EDGES = np.arange(0, 365, 5)                           # degrees
LEN_EDGES = np.arange(0, 101, 2)                           # metres
SPD_EDGES = np.logspace(-2, 4, 121)                        # implied speed, knots
LAT_EDGES = np.arange(53.5, 60.0001, 0.05)
LON_EDGES = np.arange(0.0, 16.0001, 0.05 / np.cos(np.radians(56.5)))  # ~square cells at 56.5N
GAP_CLASSES = [("<10 dk", 0, 10), ("10-30 kısa", 10, 30), ("30-40 tanımsız", 30, 40),
               ("40-110 orta", 40, 110), ("110-120 tanımsız", 110, 120),
               ("120-360 uzun", 120, 360), (">360", 360, 1e9)]

H = {
    "dt_A": np.zeros(len(DT_EDGES) - 1), "dt_B": np.zeros(len(DT_EDGES) - 1),
    "sog_fish": np.zeros(len(SOG_EDGES) - 1), "sog_nofish": np.zeros(len(SOG_EDGES) - 1),
    "cog": np.zeros(len(COG_EDGES) - 1),
    "implied_speed": np.zeros(len(SPD_EDGES) - 1),
    "grid_all": np.zeros((len(LAT_EDGES) - 1, len(LON_EDGES) - 1)),
    "grid_fish": np.zeros((len(LAT_EDGES) - 1, len(LON_EDGES) - 1)),
    "grid_gap_start": np.zeros((len(LAT_EDGES) - 1, len(LON_EDGES) - 1)),
    "hour_rows": np.zeros(24), "hour_gaps": np.zeros(24),
}
ROT_EDGES = np.arange(-720, 725, 10)                       # degrees per minute
DIFF_EDGES = np.arange(-180, 185, 5)                       # COG - heading, degrees
H.update({
    "heading": np.zeros(len(COG_EDGES) - 1),
    "rot_nonzero": np.zeros(len(ROT_EDGES) - 1),
    "cog_hdg_fish": np.zeros(len(DIFF_EDGES) - 1), "cog_hdg_nofish": np.zeros(len(DIFF_EDGES) - 1),
})
dims = []
gap_counts = {name: {"all": 0, "fishing_before": 0, "class_A": 0, "class_B": 0} for name, _, _ in GAP_CLASSES}
tot = dict(rows=0, dt_zero=0, dt_zero_same_pos=0, pairs=0, jumps_over_50kn=0,
           heading_null=0, rot_null=0, cog_null=0, vessel_days=0,
           rows_dedup=0, fishing_rows_dedup=0, rot_nonnull_dedup=0, rot_zero_dedup=0)
msgs_per_vessel_day = []
per_day_rows = []

for d in days:
    p = daily_path(d)
    df = (pl.read_parquet(p, columns=["timestamp", "mmsi", "mobile_type", "lat", "lon", "sog", "cog",
                                      "heading", "rot", "is_fishing", "length", "width"])
          .sort(["mmsi", "timestamp"]))
    n = df.height
    tot["rows"] += n
    tot["heading_null"] += df["heading"].null_count()
    tot["rot_null"] += df["rot"].null_count()
    tot["cog_null"] += df["cog"].null_count()

    df = df.with_columns(
        same=(pl.col("mmsi") == pl.col("mmsi").shift(1)),
        dt=(pl.col("timestamp") - pl.col("timestamp").shift(1)).dt.total_microseconds() / 1e6,
        lat0=pl.col("lat").shift(1), lon0=pl.col("lon").shift(1),
        fish0=pl.col("is_fishing").shift(1),
        hour=pl.col("timestamp").dt.hour(),
    )
    pairs = df.filter(pl.col("same"))
    tot["pairs"] += pairs.height
    dt = pairs["dt"].to_numpy()
    zero = dt == 0
    tot["dt_zero"] += int(zero.sum())
    same_pos = (pairs["lat"] == pairs["lat0"]) & (pairs["lon"] == pairs["lon0"])
    tot["dt_zero_same_pos"] += int((zero & same_pos.to_numpy()).sum())

    is_a = (pairs["mobile_type"] == "Class A").to_numpy()
    H["dt_A"] += np.histogram(dt[is_a & ~zero], DT_EDGES)[0]
    H["dt_B"] += np.histogram(dt[~is_a & ~zero], DT_EDGES)[0]

    # geodesic distance between consecutive reports -> implied speed (knots)
    _, _, dist = geod.inv(pairs["lon0"].to_numpy(), pairs["lat0"].to_numpy(),
                          pairs["lon"].to_numpy(), pairs["lat"].to_numpy())
    ok = dt >= 1  # speeds over <1 s are meaningless because timestamps have 1 s resolution
    spd = dist[ok] / dt[ok] / 0.514444
    H["implied_speed"] += np.histogram(spd, SPD_EDGES)[0]
    tot["jumps_over_50kn"] += int((spd > 50).sum())

    # gaps (minutes) between consecutive reports of the same vessel
    gmin = dt / 60
    fish0 = pairs["fish0"].fill_null(False).to_numpy()
    for name, lo, hi in GAP_CLASSES:
        m = (gmin >= lo) & (gmin < hi)
        gap_counts[name]["all"] += int(m.sum())
        gap_counts[name]["fishing_before"] += int((m & fish0).sum())
        gap_counts[name]["class_A"] += int((m & is_a).sum())
        gap_counts[name]["class_B"] += int((m & ~is_a).sum())
    g10 = gmin >= 10
    H["grid_gap_start"] += np.histogram2d(pairs["lat0"].to_numpy()[g10], pairs["lon0"].to_numpy()[g10],
                                          [LAT_EDGES, LON_EDGES])[0]
    # hour of the message AFTER the gap, i.e. when the signal came back (gap END hour)
    H["hour_gaps"] += np.bincount(pairs["hour"].to_numpy()[g10], minlength=24)

    # Value distributions are computed on DE-DUPLICATED rows: one row per (mmsi, timestamp), first copy
    # kept. ~31% of rows are same-second copies; counting them would weight some vessels/periods more.
    dd = df.unique(subset=["mmsi", "timestamp"], keep="first", maintain_order=True)
    tot["rows_dedup"] += dd.height
    fish = dd["is_fishing"].fill_null(False).to_numpy()
    tot["fishing_rows_dedup"] += int(fish.sum())
    sog = dd["sog"].to_numpy()
    H["sog_fish"] += np.histogram(sog[fish], SOG_EDGES)[0]
    H["sog_nofish"] += np.histogram(sog[~fish], SOG_EDGES)[0]
    H["cog"] += np.histogram(dd["cog"].drop_nulls().to_numpy(), COG_EDGES)[0]
    H["heading"] += np.histogram(dd["heading"].filter(dd["heading"] < 360).to_numpy(), COG_EDGES)[0]
    rot = dd["rot"].drop_nulls().to_numpy()
    tot["rot_nonnull_dedup"] += len(rot)
    tot["rot_zero_dedup"] += int((rot == 0).sum())
    H["rot_nonzero"] += np.histogram(rot[rot != 0], ROT_EDGES)[0]
    # difference between course (where it goes) and heading (where the bow points), moving vessels only
    mv = dd.filter(pl.col("cog").is_not_null() & (pl.col("heading") < 360) & (pl.col("sog") >= 1))
    diff = ((mv["cog"] - mv["heading"] + 180) % 360 - 180).to_numpy()
    mfish = mv["is_fishing"].fill_null(False).to_numpy()
    H["cog_hdg_fish"] += np.histogram(diff[mfish], DIFF_EDGES)[0]
    H["cog_hdg_nofish"] += np.histogram(diff[~mfish], DIFF_EDGES)[0]
    lat, lon = dd["lat"].to_numpy(), dd["lon"].to_numpy()
    H["grid_all"] += np.histogram2d(lat, lon, [LAT_EDGES, LON_EDGES])[0]
    H["grid_fish"] += np.histogram2d(lat[fish], lon[fish], [LAT_EDGES, LON_EDGES])[0]
    H["hour_rows"] += np.bincount(dd["hour"].to_numpy(), minlength=24)
    dims.append(df.group_by("mmsi").agg(pl.col("length").drop_nulls().median(),
                                        pl.col("width").drop_nulls().median()))

    vd = df.group_by("mmsi").agg(pl.len().alias("n"), pl.col("mobile_type").first())
    tot["vessel_days"] += vd.height
    msgs_per_vessel_day.append(vd.with_columns(day=pl.lit(d)))
    per_day_rows.append({"day": d, "rows": n})
    print(d, n)

np.savez(out / "hist.npz", DT_EDGES=DT_EDGES, SOG_EDGES=SOG_EDGES, COG_EDGES=COG_EDGES,
         SPD_EDGES=SPD_EDGES, LAT_EDGES=LAT_EDGES, LON_EDGES=LON_EDGES,
         ROT_EDGES=ROT_EDGES, DIFF_EDGES=DIFF_EDGES, **H)
# one row per vessel seen in the sample: median length and width over its sample days
(pl.concat(dims).group_by("mmsi").agg(pl.col("length").median(), pl.col("width").median())
   .write_parquet(out / "vessel_dims.parquet"))
mvd = pl.concat(msgs_per_vessel_day)
mvd.write_parquet(out / "msgs_per_vessel_day.parquet")


def wq(edges, counts, qs):
    """Quantiles from a histogram (upper bin edge where the cumulative share passes q)."""
    c = np.cumsum(counts) / counts.sum()
    return {str(q): float(edges[1:][np.searchsorted(c, q)]) for q in qs}


summary = {
    "sample_days": len(days), "first_day": str(days[0]), "last_day": str(days[-1]),
    "totals": tot,
    "dt_seconds_quantiles_class_A": wq(DT_EDGES, H["dt_A"], [0.25, 0.5, 0.75, 0.9, 0.99]),
    "dt_seconds_quantiles_class_B": wq(DT_EDGES, H["dt_B"], [0.25, 0.5, 0.75, 0.9, 0.99]),
    "gap_counts": gap_counts,
    "msgs_per_vessel_day_quantiles": {str(q): float(mvd["n"].quantile(q)) for q in [0.1, 0.5, 0.9]},
}
(figure_dir(cfg["run_id"]) / "summary_distributions.json").write_text(
    json.dumps(summary, indent=2, default=str, ensure_ascii=False), encoding="utf-8")
print(json.dumps(summary, indent=2, default=str, ensure_ascii=False))
