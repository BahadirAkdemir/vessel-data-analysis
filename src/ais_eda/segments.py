"""Stops, port stays, trips, gaps and gap-free runs on 10-minute tracks.

Every function takes a DataFrame sorted by (mmsi, timestamp), with at most one row per vessel per reporting window
(prep_01 keeps one row per vessel per window), and works within each vessel only. Thresholds are passed in
explicitly; the scripts read them from configs/.

Terms
  window     fixed clock window of `window_min` minutes aligned to midnight (the BAGIS reporting rate)
  gap        two consecutive usable points of a vessel with at least one empty window between them
  stop       >= min_points consecutive points below stopped_max_kn, neighbours <= link_max_min apart
  port stay  a stop whose median seabed value is >= port_min_elevation_m (harbour basins read as land or very shallow)
  trip       the points of a vessel between two port stays; a silence of >= break_gap_min also ends a trip
  run        a gap-free stretch of a trip (no empty window between consecutive points)
"""
import numpy as np
import polars as pl
from pyproj import Geod

GEOD = Geod(ellps="WGS84")


def gap_bins(classes: dict) -> list[tuple[str, float, float]]:
    """Ordered [lo, hi) minute bins: the named classes plus the undefined bands between and around them.

    {"short": [10, 30], "medium": [40, 110], "long": [120, 360]} ->
    under_10, short, undefined_30_40, medium, undefined_110_120, long, over_360
    """
    ordered = sorted(classes.items(), key=lambda kv: kv[1][0])
    bins, prev = [], 0.0
    for name, (lo, hi) in ordered:
        if lo < prev:
            raise ValueError(f"gap classes overlap at {name}")
        if lo > prev:
            bins.append((f"undefined_{prev:g}_{lo:g}" if prev > 0 else f"under_{lo:g}", prev, lo))
        bins.append((name, lo, hi))
        prev = hi
    bins.append((f"over_{prev:g}", prev, np.inf))
    return bins


def gap_class_expr(minutes: pl.Expr, classes: dict) -> pl.Expr:
    """Class label of a gap duration in minutes (bins from gap_bins, lower bound inclusive)."""
    bins = gap_bins(classes)
    e = pl.lit(bins[-1][0])
    for name, _, hi in reversed(bins[:-1]):
        e = pl.when(minutes < hi).then(pl.lit(name)).otherwise(e)
    return e


def window_index(window_min: int, col: str = "timestamp") -> pl.Expr:
    """Index of the reporting window that holds the time in `col` (windows aligned to midnight)."""
    return pl.col(col).dt.epoch("s") // (window_min * 60)


def mark_stops(df: pl.DataFrame, stopped_max_kn: float, min_points: int, link_max_min: float) -> pl.DataFrame:
    """Add stop_run: id of the stop the row belongs to, null when the row is not in a stop of >= min_points."""
    stopped = pl.col("sog") < stopped_max_kn
    link = ((pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_minutes()
            <= link_max_min).fill_null(False)
    r = df.with_columns(_stopped=stopped, _link=link)
    r = r.with_columns(_new=(~pl.col("_stopped") | ~pl.col("_link")
                             | ~pl.col("_stopped").shift(1).over("mmsi").fill_null(False)))
    r = r.with_columns(_run=pl.col("_new").cum_sum())
    # a row that is not stopped always starts its own run, so a run of stopped rows holds stopped rows only
    in_stop = pl.col("_stopped").fill_null(False) & (pl.len().over("_run") >= min_points)
    return (r.with_columns(stop_run=pl.when(in_stop).then(pl.col("_run")))
             .drop("_stopped", "_link", "_new", "_run"))


def mark_port(df: pl.DataFrame, port_min_elevation_m: float) -> pl.DataFrame:
    """Add in_port: the row is in a stop (stop_run) whose median depth_m is >= port_min_elevation_m."""
    med = pl.col("depth_m").median().over("stop_run")
    return df.with_columns(in_port=(pl.col("stop_run").is_not_null() & (med >= port_min_elevation_m)).fill_null(False))


def assign_trips(df: pl.DataFrame, break_gap_min: float, min_points: int, min_moving_points: int,
                 stopped_max_kn: float) -> pl.DataFrame:
    """Add trip_id ("<mmsi>_<YYYYMMDDTHHMMSS of first point>"), null for port stays and dropped short trips.

    A trip starts at the first non-port row of a vessel, after a port stay, or after a silence >= break_gap_min.
    Trips with < min_points rows or < min_moving_points rows at or above stopped_max_kn are dropped (trip_id null).
    The id is built from the vessel and the first timestamp, so it stays the same when more data is added later.
    """
    dt = (pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_seconds() / 60
    prev_port = pl.col("in_port").shift(1).over("mmsi")
    # >= with second precision: the same boundary as the gap classes, so no gap of the open-ended class is in a trip
    start = ~pl.col("in_port") & (prev_port.is_null() | prev_port | (dt >= break_gap_min).fill_null(True))
    r = df.with_columns(_seg=start.cum_sum())
    keep = (~pl.col("in_port")
            & (pl.len().over("_seg", "in_port") >= min_points)
            & ((pl.col("sog") >= stopped_max_kn).fill_null(False).sum().over("_seg", "in_port") >= min_moving_points))
    first = pl.col("timestamp").min().over("_seg", "in_port")
    tid = pl.concat_str([pl.col("mmsi").cast(pl.Utf8), first.dt.strftime("%Y%m%dT%H%M%S")], separator="_")
    return r.with_columns(trip_id=pl.when(keep).then(tid)).drop("_seg")


def find_gaps(df: pl.DataFrame, window_min: int) -> pl.DataFrame:
    """One row per gap between consecutive rows of a vessel in df (pass usable rows only).

    Columns: mmsi, t0, t1, dt_min, missing_windows, lat0, lon0, lat1, lon1, dist_m, implied_kn, and every other
    column of df twice, with suffix 0 (point before the gap) and 1 (point after the gap).
    """
    cols = [c for c in df.columns if c != "mmsi"]
    w = window_index(window_min)
    g = (df.with_columns(_mw=w.shift(-1).over("mmsi") - w - 1,
                         *[pl.col(c).shift(-1).over("mmsi").alias(f"{c}1") for c in cols])
           .filter(pl.col("_mw") >= 1)          # shifts are taken BEFORE this filter: "1" = next row of the vessel
           .select("mmsi", missing_windows=pl.col("_mw"), *[pl.col(c).alias(f"{c}0") for c in cols],
                   *[f"{c}1" for c in cols])
           .rename({"timestamp0": "t0", "timestamp1": "t1"})
           .with_columns(dt_min=(pl.col("t1") - pl.col("t0")).dt.total_seconds() / 60))
    _, _, d = GEOD.inv(g["lon0"].to_numpy(), g["lat0"].to_numpy(), g["lon1"].to_numpy(), g["lat1"].to_numpy())
    g = g.with_columns(dist_m=pl.Series(np.asarray(d, dtype=float), dtype=pl.Float64))
    return g.with_columns(implied_kn=pl.col("dist_m") / (pl.col("dt_min") * 60) / 0.514444)


def attach_trips(points: pl.DataFrame, trips: pl.DataFrame) -> pl.DataFrame:
    """Add trip_id to usable points from a trips table (mmsi, trip_id, start, end); null outside every trip.

    A trip holds every usable point of its vessel from its first to its last timestamp, so an as-of join on the start
    time, then a check against the end time, gives back exactly the trip points of prep_04.
    """
    t = trips.select("mmsi", "trip_id", pl.col("start").alias("_start"), pl.col("end").alias("_end")).sort("_start")
    # both sides are sorted by time just above; polars cannot verify that itself when `by` is given
    r = points.sort("timestamp").join_asof(t, left_on="timestamp", right_on="_start", by="mmsi", strategy="backward",
                                           check_sortedness=False)
    return (r.with_columns(trip_id=pl.when(pl.col("timestamp") <= pl.col("_end")).then(pl.col("trip_id")))
             .drop("_start", "_end").sort("mmsi", "timestamp"))


def mark_runs(df: pl.DataFrame, window_min: int) -> pl.DataFrame:
    """Trip rows only, with run_id ("<mmsi>_<YYYYMMDDTHHMMSS of the run's first point>") and pos (0, 1, ... in run).

    A run is a gap-free stretch of a trip: consecutive rows lie in consecutive windows. The id, like trip_id, does not
    change when more data is added.
    """
    t = df.filter(pl.col("trip_id").is_not_null()).with_columns(_w=window_index(window_min))
    brk = (pl.col("_w") - pl.col("_w").shift(1).over("trip_id") != 1).fill_null(True)
    t = t.with_columns(_run=brk.cum_sum())
    first = pl.col("timestamp").min().over("_run")
    return (t.with_columns(run_id=pl.concat_str([pl.col("mmsi").cast(pl.Utf8), first.dt.strftime("%Y%m%dT%H%M%S")],
                                                separator="_"),
                           pos=pl.int_range(pl.len()).over("_run"))
             .drop("_w", "_run"))


def gap_free_runs(df: pl.DataFrame, window_min: int) -> pl.DataFrame:
    """One row per run: run_id, mmsi, trip_id, run_start, run_end, n_points, minutes (rows need trip_id)."""
    return (mark_runs(df, window_min).group_by("run_id")
            .agg(mmsi=pl.col("mmsi").first(), trip_id=pl.col("trip_id").first(),
                 run_start=pl.col("timestamp").min(), run_end=pl.col("timestamp").max(), n_points=pl.len())
            .with_columns(minutes=(pl.col("run_end") - pl.col("run_start")).dt.total_seconds() / 60)
            .sort("mmsi", "run_start"))


def empty_windows_between(w0: np.ndarray, w1: np.ndarray, empty: np.ndarray) -> np.ndarray:
    """For each (w0, w1) pair: how many windows strictly between them are in the sorted array `empty`."""
    empty = np.sort(np.asarray(empty))
    return np.searchsorted(empty, w1, side="left") - np.searchsorted(empty, w0, side="right")
