"""Position and speed spike handling on a per-vessel time series (thinned data).

Rules (speeds in knots, distances geodesic on WGS-84):
  * Neighbours: the previous / next point of the same vessel, only if at most `neighbour_max_s` away in time.
  * Position, single spike: the point is implausibly far from BOTH neighbours (speed in and out > vmax), the two
    neighbours are consistent with each other (speed prev -> next <= vmax) and both neighbours look normal
    themselves (isolated spike). The position is replaced by the time-weighted geodesic point between the
    neighbours; pos_flag = "fixed_spike"; original kept. Non-isolated candidates are set aside as "jump".
  * Position, edge spike: first (last) point of a neighbour chain that is implausibly far from its only
    neighbour while that neighbour is consistent with the next (previous) one. Cannot be interpolated;
    pos_flag = "edge_spike" (set aside, not changed).
  * Position, jump: any other point reached at speed > vmax that is not explained by a spike next to it;
    pos_flag = "jump" (set aside, not changed).
  * SOG, single spike: SOG > vmax while both neighbours are <= vmax. Replaced by the mean of the two neighbours;
    sog_flag = "fixed_spike"; original kept.
  * SOG, high: any other SOG > vmax; sog_flag = "high" (set aside, not changed).
  * Frozen (stale) position: a run of >= frozen_min_points consecutive identical positions while SOG >= frozen_min_sog
    (the device repeats its last fix). frozen_pos = true on the repeats only; the first point (the last real fix)
    stays unflagged. Values are not changed; flagged repeats are not new measurements.
No row is removed.
"""
import numpy as np
import polars as pl
from pyproj import Geod

_GEOD = Geod(ellps="WGS84")
_KN = 0.514444  # m/s per knot


def _speed_kn(lat1, lon1, t1, lat2, lon2, t2, max_dt_s):
    """Geodesic speed between two points; NaN where a point is missing or the time step is invalid."""
    dt = (t2 - t1).dt.total_seconds().to_numpy().astype(float)
    a = [s.to_numpy().astype(float) for s in (lat1, lon1, lat2, lon2)]
    ok = ~np.isnan(dt) & (dt > 0) & (dt <= max_dt_s) & ~np.any(np.isnan(a), axis=0)
    _, _, d = _GEOD.inv(np.nan_to_num(a[1]), np.nan_to_num(a[0]), np.nan_to_num(a[3]), np.nan_to_num(a[2]))
    return np.where(ok, np.abs(d) / np.where(ok, dt, 1.0) / _KN, np.nan)


def handle_spikes(df: pl.DataFrame, vmax_kn: float, neighbour_max_s: float,
                  frozen_min_points: int, frozen_min_sog_kn: float) -> pl.DataFrame:
    """Flag and, where safe, fix position and SOG spikes. `df` must contain mmsi, timestamp, lat, lon, sog."""
    d = df.sort(["mmsi", "timestamp"])
    sh = {}
    for c in ("lat", "lon", "timestamp", "sog"):
        for k, s in ((1, "p"), (-1, "n"), (2, "pp"), (-2, "nn")):
            sh[f"{c}_{s}"] = pl.col(c).shift(k).over("mmsi")
    d = d.with_columns(**sh)

    # neighbour links (time gap <= neighbour_max_s)
    def gap_ok(t1, t2):
        dt = (d[t2] - d[t1]).dt.total_seconds().to_numpy().astype(float)
        return ~np.isnan(dt) & (dt <= neighbour_max_s)

    has_p, has_n = gap_ok("timestamp_p", "timestamp"), gap_ok("timestamp", "timestamp_n")
    has_pp = has_p & gap_ok("timestamp_pp", "timestamp_p")
    has_nn = has_n & gap_ok("timestamp_n", "timestamp_nn")

    big = 10 * neighbour_max_s
    v_in = _speed_kn(d["lat_p"], d["lon_p"], d["timestamp_p"], d["lat"], d["lon"], d["timestamp"], big)
    v_out = _speed_kn(d["lat"], d["lon"], d["timestamp"], d["lat_n"], d["lon_n"], d["timestamp_n"], big)
    v_skip = _speed_kn(d["lat_p"], d["lon_p"], d["timestamp_p"], d["lat_n"], d["lon_n"], d["timestamp_n"], big)
    v_pp = _speed_kn(d["lat_pp"], d["lon_pp"], d["timestamp_pp"], d["lat_p"], d["lon_p"], d["timestamp_p"], big)
    v_nn = _speed_kn(d["lat_n"], d["lon_n"], d["timestamp_n"], d["lat_nn"], d["lon_nn"], d["timestamp_nn"], big)
    fast_in, fast_out = has_p & (v_in > vmax_kn), has_n & (v_out > vmax_kn)

    candidate = fast_in & fast_out & (v_skip <= vmax_kn)
    # Fix only ISOLATED spikes: both neighbours must look normal themselves (not a candidate, previous neighbour
    # not reached at high speed, next neighbour not left at high speed). Two adjacent candidates would otherwise be
    # corrected with each other's wrong positions; such stretches are set aside as "jump" instead.
    prev_ = lambda a: np.concatenate([[False], a[:-1]])
    next_ = lambda a: np.concatenate([a[1:], [False]])
    single = candidate & ~(has_p & (prev_(candidate) | prev_(fast_in))) & ~(has_n & (next_(candidate) | next_(fast_out)))
    edge_first = ~has_p & fast_out & has_nn & (v_nn <= vmax_kn)
    edge_last = ~has_n & fast_in & has_pp & (v_pp <= vmax_kn)
    edge = edge_first | edge_last
    # a fast step caused by a spike next to it is not a jump of this point
    prev_spike = prev_(single | edge_first) & has_p
    jump = (fast_in & ~single & ~edge & ~prev_spike) | (candidate & ~single)

    pos_flag = np.full(d.height, None, dtype=object)
    pos_flag[jump] = "jump"
    pos_flag[edge] = "edge_spike"
    pos_flag[single] = "fixed_spike"

    # time-weighted geodesic interpolation between the neighbours for single spikes
    lat_new, lon_new = d["lat"].to_numpy().copy(), d["lon"].to_numpy().copy()
    if single.any():
        i = np.where(single)[0]
        tp, t, tn = (d[c].dt.epoch("us").to_numpy()[i].astype(float) for c in ("timestamp_p", "timestamp", "timestamp_n"))
        frac = (t - tp) / (tn - tp)
        az, _, dist = _GEOD.inv(d["lon_p"].to_numpy()[i], d["lat_p"].to_numpy()[i],
                                d["lon_n"].to_numpy()[i], d["lat_n"].to_numpy()[i])
        lon_new[i], lat_new[i], _ = _GEOD.fwd(d["lon_p"].to_numpy()[i], d["lat_p"].to_numpy()[i], az, dist * frac)

    # SOG spikes
    sog = d["sog"].to_numpy().astype(float)
    sog_p, sog_n = d["sog_p"].to_numpy().astype(float), d["sog_n"].to_numpy().astype(float)
    sog_high = sog > vmax_kn
    sog_single = sog_high & has_p & has_n & (sog_p <= vmax_kn) & (sog_n <= vmax_kn)
    sog_flag = np.full(d.height, None, dtype=object)
    sog_flag[sog_high] = "high"
    sog_flag[sog_single] = "fixed_spike"
    sog_new = np.where(sog_single, (sog_p + sog_n) / 2, sog)

    # frozen (stale) positions: the device repeats its last fix while SOG says the vessel moves. The first point
    # of such a run is the last real fix and stays unflagged; only the repeats are flagged (not new measurements).
    same_as_prev = has_p & (d["lat"].to_numpy() == d["lat_p"].to_numpy()) & (d["lon"].to_numpy() == d["lon_p"].to_numpy())
    moving = sog >= frozen_min_sog_kn
    step = same_as_prev & moving                       # this point repeats the previous position while moving
    run_id = np.cumsum(~step)                          # a run = one real fix followed by its repeats
    n_steps = pl.DataFrame({"r": run_id, "s": step}).select(pl.col("s").sum().over("r")).to_series().to_numpy()
    frozen = (n_steps + 1 >= frozen_min_points) & step

    return (d.select(df.columns)
             .with_columns(lat_orig=pl.when(pl.Series(single)).then(pl.col("lat")),
                           lon_orig=pl.when(pl.Series(single)).then(pl.col("lon")),
                           sog_orig=pl.when(pl.Series(sog_single)).then(pl.col("sog")))
             .with_columns(lat=pl.Series(lat_new), lon=pl.Series(lon_new), sog=pl.Series(sog_new),
                           pos_flag=pl.Series(pos_flag.tolist(), dtype=pl.Utf8),
                           sog_flag=pl.Series(sog_flag.tolist(), dtype=pl.Utf8),
                           frozen_pos=pl.Series(frozen)))
