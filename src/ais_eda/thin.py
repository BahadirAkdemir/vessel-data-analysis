"""Thinning: reduce a high-rate AIS stream to one real message per vessel per fixed time window."""
import numpy as np
import polars as pl
from pyproj import Geod

_GEOD = Geod(ellps="WGS84")
_KEY = ["mmsi", "window_start"]


def _dist_m(lon1, lat1, lon2, lat2) -> np.ndarray:
    return np.abs(_GEOD.inv(np.asarray(lon1), np.asarray(lat1), np.asarray(lon2), np.asarray(lat2))[2])


def thin_first_in_window(df: pl.DataFrame, minutes: int, conflict_threshold_m: float = 100.0) -> pl.DataFrame:
    """Keep one real message per vessel per fixed clock window of `minutes`.

    The kept message is from the FIRST second of the window that has a message. If several messages share that
    second (same-second copies), the copy is chosen by:
      1. majority: the position (lat, lon) given by the most copies;
      2. on a tie: the tied position with the smallest total geodesic distance to all copies (medoid);
      3. on a further tie: the smallest (lat, lon), so the result is deterministic.
    No value is interpolated or averaged: every output row is a row of the input.

    Added columns:
      window_start   start of the clock window
      n_in_window    raw messages of the vessel in the window (including same-second copies)
      n_copies       messages in the kept second
      n_positions    distinct positions among those copies
      dup_spread_m   largest geodesic distance from the kept position to another copy (0 if all agree)
      dup_conflict   dup_spread_m > conflict_threshold_m (copies disagree by more than GPS noise)
    """
    d = (df.with_columns(window_start=pl.col("timestamp").dt.truncate(f"{minutes}m"))
           .with_columns(n_in_window=pl.len().over(_KEY).cast(pl.UInt32)))
    # all copies of the first second in each window
    cand = d.filter(pl.col("timestamp") == pl.col("timestamp").min().over(_KEY))

    # votes per distinct position
    pos = (cand.group_by([*_KEY, "lat", "lon"]).agg(pl.len().alias("votes"))
               .with_columns(n_positions=pl.len().over(_KEY).cast(pl.UInt32),
                             n_copies=pl.col("votes").sum().over(_KEY).cast(pl.UInt32)))

    multi = pos.filter(pl.col("n_positions") > 1)
    if multi.height:
        # every pair of distinct positions within a window (small: only conflicting windows)
        pairs = multi.join(multi.select(*_KEY, pl.col("lat").alias("lat_o"), pl.col("lon").alias("lon_o"),
                                        pl.col("votes").alias("votes_o")), on=_KEY)
        pairs = pairs.with_columns(d_m=pl.Series(_dist_m(pairs["lon"], pairs["lat"], pairs["lon_o"], pairs["lat_o"])))
        score = pairs.group_by([*_KEY, "lat", "lon"]).agg(
            (pl.col("d_m") * pl.col("votes_o")).sum().alias("total_dist_m"),
            pl.col("d_m").max().alias("dup_spread_m"))
        pos = pos.join(score, on=[*_KEY, "lat", "lon"], how="left")
    else:
        pos = pos.with_columns(total_dist_m=pl.lit(None, pl.Float64), dup_spread_m=pl.lit(None, pl.Float64))

    chosen = (pos.with_columns(pl.col("total_dist_m").fill_null(0.0), pl.col("dup_spread_m").fill_null(0.0))
                 .sort([*_KEY, "votes", "total_dist_m", "lat", "lon"], descending=[False, False, True, False, False, False])
                 .unique(subset=_KEY, keep="first", maintain_order=True)
                 .select(*_KEY, "lat", "lon", "n_copies", "n_positions", "dup_spread_m"))

    other_cols = [c for c in cand.columns if c not in (*_KEY, "lat", "lon")]
    return (cand.join(chosen, on=[*_KEY, "lat", "lon"], how="inner")
                .sort([*_KEY, *other_cols], nulls_last=True)       # deterministic among identical positions
                .unique(subset=_KEY, keep="first", maintain_order=True)
                .with_columns(dup_conflict=pl.col("dup_spread_m") > conflict_threshold_m)
                .select(*df.columns, "window_start", "n_in_window", "n_copies", "n_positions",
                        "dup_spread_m", "dup_conflict")
                .sort(["mmsi", "timestamp"]))
