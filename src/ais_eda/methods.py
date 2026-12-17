"""Gap-filling methods for the Module A benchmark.

Every method has the same signature:  method(tasks, context, queries) -> DataFrame(task_id, timestamp, lat, lon)
  tasks    one row per task (ais_eda.bench / bench_02_tasks.py): t_before, t_after, lat/lon_before, lat/lon_after
  context  the observed points around each gap (side -1 before, +1 after); the rows at t_before and t_after are the
           gap's two ends
  queries  the times (task_id, timestamp) at which a position is needed
A method never receives the hidden points (truth files); only ais_eda.harness reads those.
Distances and directions are geodesic on WGS-84 or in a local metric projection, never on raw lat/lon.
"""
import numpy as np
import polars as pl
from pyproj import Geod, Transformer

GEOD = Geod(ellps="WGS84")
KN = 0.514444  # m/s per knot


def _frac(q: pl.DataFrame) -> np.ndarray:
    """Share of the gap duration elapsed at each query time (0 at t_before, 1 at t_after)."""
    return ((q["timestamp"] - q["t_before"]).dt.total_seconds() / (q["t_after"] - q["t_before"]).dt.total_seconds()
            ).to_numpy()


def linear_geodesic(tasks: pl.DataFrame, context: pl.DataFrame, queries: pl.DataFrame) -> pl.DataFrame:
    """Constant speed along the shortest path on the ellipsoid between the two observed ends of the gap."""
    q = queries.join(tasks.select("task_id", "t_before", "t_after", "lat_before", "lon_before", "lat_after",
                                  "lon_after"), on="task_id", how="left")
    lon0, lat0 = q["lon_before"].to_numpy(), q["lat_before"].to_numpy()
    az, _, dist = GEOD.inv(lon0, lat0, q["lon_after"].to_numpy(), q["lat_after"].to_numpy())
    lon, lat, _ = GEOD.fwd(lon0, lat0, az, np.asarray(dist) * _frac(q))
    return q.select("task_id", "timestamp").with_columns(lat=pl.Series(lat), lon=pl.Series(lon))


def _end_velocity(context: pl.DataFrame, tasks: pl.DataFrame) -> pl.DataFrame:
    """Velocity (east, north; m/s) at both ends of each gap from reported SOG/COG.

    If SOG or COG is missing at an end, the velocity comes from the two nearest observed points on that side
    (geodesic distance and azimuth over their time difference).
    """
    c = context.sort("task_id", "timestamp")
    ends = []
    for side, pick in ((-1, "last"), (1, "first")):
        s = c.filter(pl.col("side") == side)
        g = s.group_by("task_id", maintain_order=True)
        end = g.agg(pl.col("timestamp", "lat", "lon", "sog", "cog").last() if pick == "last"
                    else pl.col("timestamp", "lat", "lon", "sog", "cog").first())
        nb = g.agg(pl.col("timestamp", "lat", "lon").get(-2) if pick == "last"
                   else pl.col("timestamp", "lat", "lon").get(1)).rename({"timestamp": "t_nb", "lat": "lat_nb",
                                                                           "lon": "lon_nb"})
        e = end.join(nb, on="task_id")
        # finite difference, direction of travel: neighbour -> end before the gap, end -> neighbour after it
        a_lon, a_lat, b_lon, b_lat = ((e["lon_nb"], e["lat_nb"], e["lon"], e["lat"]) if side == -1
                                      else (e["lon"], e["lat"], e["lon_nb"], e["lat_nb"]))
        az, _, d = GEOD.inv(a_lon.to_numpy(), a_lat.to_numpy(), b_lon.to_numpy(), b_lat.to_numpy())
        dt = np.abs((e["timestamp"] - e["t_nb"]).dt.total_seconds().to_numpy())
        v_fd = np.asarray(d) / dt
        has = (e["sog"].is_not_null() & e["cog"].is_not_null()).to_numpy()
        v = np.where(has, e["sog"].fill_null(0).to_numpy() * KN, v_fd)
        ang = np.radians(np.where(has, e["cog"].fill_null(0).to_numpy(), np.asarray(az)))
        ends.append(pl.DataFrame({"task_id": e["task_id"], f"ve{side:+d}": v * np.sin(ang),
                                  f"vn{side:+d}": v * np.cos(ang)}))
    return tasks.select("task_id").join(ends[0], on="task_id").join(ends[1], on="task_id")


def hermite(tasks: pl.DataFrame, context: pl.DataFrame, queries: pl.DataFrame) -> pl.DataFrame:
    """Cubic Hermite curve between the two ends, matching position AND velocity (SOG/COG) at both ends.

    Computed in metres in an azimuthal equidistant projection centred on the gap, then converted back to lat/lon.
    """
    v = _end_velocity(context, tasks)
    t = tasks.select("task_id", "t_before", "t_after", "lat_before", "lon_before", "lat_after", "lon_after").join(
        v, on="task_id")
    q = queries.join(t, on="task_id", how="left").sort("task_id", "timestamp")
    out = []
    for (tid,), g in q.group_by("task_id", maintain_order=True):
        r = g.row(0, named=True)
        lat_c, lon_c = (r["lat_before"] + r["lat_after"]) / 2, (r["lon_before"] + r["lon_after"]) / 2
        fwd = Transformer.from_crs("EPSG:4326", f"+proj=aeqd +lat_0={lat_c} +lon_0={lon_c} +datum=WGS84 +units=m",
                                   always_xy=True)
        x0, y0 = fwd.transform(r["lon_before"], r["lat_before"])
        x1, y1 = fwd.transform(r["lon_after"], r["lat_after"])
        T = (r["t_after"] - r["t_before"]).total_seconds()
        s = _frac(g)
        h00, h10, h01, h11 = 2 * s**3 - 3 * s**2 + 1, s**3 - 2 * s**2 + s, -2 * s**3 + 3 * s**2, s**3 - s**2
        x = h00 * x0 + h10 * T * r["ve-1"] + h01 * x1 + h11 * T * r["ve+1"]
        y = h00 * y0 + h10 * T * r["vn-1"] + h01 * y1 + h11 * T * r["vn+1"]
        lon, lat = fwd.transform(x, y, direction="INVERSE")
        out.append(pl.DataFrame({"task_id": tid, "timestamp": g["timestamp"], "lat": np.asarray(lat, dtype=float),
                                 "lon": np.asarray(lon, dtype=float)}))
    return pl.concat(out)


def _cv_model(dt: float, q: float) -> tuple[np.ndarray, np.ndarray]:
    """Constant-velocity model for the state [x, y, vx, vy] (metres, m/s) over dt seconds.

    F moves the state forward; Q is the process noise of a white-noise acceleration of density q (m^2/s^3),
    i.e. how far the vessel may drift from a straight constant-speed line.
    """
    f1 = np.array([[1.0, dt], [0.0, 1.0]])
    q1 = q * np.array([[dt**3 / 3, dt**2 / 2], [dt**2 / 2, dt]])
    return np.kron(f1, np.eye(2)), np.kron(q1, np.eye(2))


def _kf_update(x: np.ndarray, P: np.ndarray, z: np.ndarray, H: np.ndarray, R: np.ndarray):
    """Kalman measurement update (S is symmetric, so K = P H' S^-1 is solved, not inverted)."""
    S = H @ P @ H.T + R
    K = np.linalg.solve(S, H @ P).T
    x = x + K @ (z - H @ x)
    P = (np.eye(len(x)) - K @ H) @ P
    return x, (P + P.T) / 2


def _kalman_rts_track(t: np.ndarray, z: np.ndarray, has_pos: np.ndarray, has_vel: np.ndarray, q: float,
                      pos_sigma: float, vel_sigma: float) -> np.ndarray:
    """Forward Kalman filter then backward Rauch-Tung-Striebel smoother on one task's timeline.

    t        seconds, sorted; context times and query times together
    z        (n, 4) measured [x, y, vx, vy]; rows without a measurement are ignored
    has_pos  a position was observed at t[k] (context point); False at query times (prediction only)
    has_vel  SOG and COG were also reported at t[k]
    Returns the smoothed states (n, 4) and their covariances (n, 4, 4).
    """
    n = len(t)
    H_pos, H_all = np.eye(4)[:2], np.eye(4)
    R_pos = np.eye(2) * pos_sigma**2
    R_all = np.diag([pos_sigma**2, pos_sigma**2, vel_sigma**2, vel_sigma**2])
    xp, Pp, xf, Pf, Fs = (np.zeros((n, 4)), np.zeros((n, 4, 4)), np.zeros((n, 4)), np.zeros((n, 4, 4)),
                          np.zeros((n, 4, 4)))
    # prior at the first point: its position, unknown velocity (+-15 m/s covers any vessel)
    x, P = np.r_[z[0, :2], 0.0, 0.0], np.diag([pos_sigma**2, pos_sigma**2, 15.0**2, 15.0**2])
    for k in range(n):
        if k > 0:
            F, Q = _cv_model(t[k] - t[k - 1], q)    # step length varies: F and Q are rebuilt at every step
            x, P = F @ x, F @ P @ F.T + Q
            Fs[k] = F
        xp[k], Pp[k] = x, P
        if has_pos[k]:
            x, P = (_kf_update(x, P, z[k], H_all, R_all) if has_vel[k]
                    else _kf_update(x, P, z[k, :2], H_pos, R_pos))
        xf[k], Pf[k] = x, P
    xs = xf.copy()
    Ps = Pf.copy()
    for k in range(n - 2, -1, -1):
        C = np.linalg.solve(Pp[k + 1], Fs[k + 1] @ Pf[k]).T     # = Pf[k] F' Pp[k+1]^-1 (Pp is symmetric)
        xs[k] = xf[k] + C @ (xs[k + 1] - xp[k + 1])
        Ps[k] = Pf[k] + C @ (Ps[k + 1] - Pp[k + 1]) @ C.T
    return xs, Ps


def kalman_rts(tasks: pl.DataFrame, context: pl.DataFrame, queries: pl.DataFrame, q: float = 1e-3,
               pos_sigma_m: float = 10.0, vel_sigma_ms: float = 0.5, cov_scale: float = 1.0) -> pl.DataFrame:
    """Constant-velocity Kalman filter + RTS smoother over all context points on both sides of the gap.

    Each task is solved in metres in an azimuthal equidistant projection centred on the gap (as in hermite).
    Measurements: position at every context point, plus velocity from SOG/COG where both are reported
    (east = SOG sin COG, north = SOG cos COG; the projection's grid north is true north at its centre).
    Query times get no measurement: the filter only predicts there, and the smoother pulls the track towards the
    context after the gap. Parameters: q process noise (m^2/s^3), pos_sigma_m AIS position error (m),
    vel_sigma_ms SOG/COG velocity error (m/s). Tune them on validation tasks only.

    Besides lat/lon it returns the smoothed position covariance of every prediction in square metres: var_e (east),
    var_n (north) and cov_en. The projection's axes are east and north at its centre; a few km away they turn by a
    fraction of a degree, which is small next to the uncertainty itself. ais_eda.harness scores these columns
    (coverage of the 95% region, negative log-likelihood). cov_scale multiplies the returned covariance only (the
    positions do not change): a calibration factor chosen on validation tasks (bench_03_calibrate.py).
    """
    ends = tasks.select("task_id", "lat_before", "lon_before", "lat_after", "lon_after")
    obs = context.select("task_id", "timestamp", "lat", "lon", "sog", "cog").with_columns(is_query=pl.lit(False))
    qry = queries.select("task_id", "timestamp").with_columns(
        lat=pl.lit(None, dtype=pl.Float64), lon=pl.lit(None, dtype=pl.Float64), sog=pl.lit(None, dtype=pl.Float64),
        cog=pl.lit(None, dtype=pl.Float64), is_query=pl.lit(True))
    line = (pl.concat([obs.cast({"sog": pl.Float64, "cog": pl.Float64}), qry])
              .join(ends, on="task_id", how="inner").sort("task_id", "timestamp"))
    out = []
    for (tid,), g in line.group_by("task_id", maintain_order=True):
        r = g.row(0, named=True)
        lat_c, lon_c = (r["lat_before"] + r["lat_after"]) / 2, (r["lon_before"] + r["lon_after"]) / 2
        proj = Transformer.from_crs("EPSG:4326", f"+proj=aeqd +lat_0={lat_c} +lon_0={lon_c} +datum=WGS84 +units=m",
                                    always_xy=True)
        is_q = g["is_query"].to_numpy()
        x, y = proj.transform(g["lon"].fill_null(lon_c).to_numpy(), g["lat"].fill_null(lat_c).to_numpy())
        has_vel = (~is_q) & (g["sog"].is_not_null() & g["cog"].is_not_null()).to_numpy()
        v = g["sog"].fill_null(0).to_numpy() * KN
        ang = np.radians(g["cog"].fill_null(0).to_numpy())
        z = np.column_stack([x, y, v * np.sin(ang), v * np.cos(ang)])
        t = (g["timestamp"] - g["timestamp"][0]).dt.total_seconds().to_numpy()
        xs, Ps = _kalman_rts_track(t, z, ~is_q, has_vel, q, pos_sigma_m, vel_sigma_ms)
        lon, lat = proj.transform(xs[is_q, 0], xs[is_q, 1], direction="INVERSE")
        out.append(pl.DataFrame({"task_id": tid, "timestamp": g["timestamp"].filter(pl.Series(is_q)),
                                 "lat": np.asarray(lat, dtype=float), "lon": np.asarray(lon, dtype=float),
                                 "var_e": cov_scale * Ps[is_q, 0, 0], "var_n": cov_scale * Ps[is_q, 1, 1],
                                 "cov_en": cov_scale * Ps[is_q, 0, 1]}))
    return pl.concat(out)


METHODS = {"linear_geodesic": linear_geodesic, "hermite": hermite, "kalman_rts": kalman_rts}
