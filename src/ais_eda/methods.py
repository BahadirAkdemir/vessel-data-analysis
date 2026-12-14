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


METHODS = {"linear_geodesic": linear_geodesic, "hermite": hermite}
