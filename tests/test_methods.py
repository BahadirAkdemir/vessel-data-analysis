"""Checks for ais_eda.methods and ais_eda.harness on synthetic tracks with known answers (no data files needed).
Run from the repo folder:  python tests/test_methods.py
"""
from datetime import datetime, timedelta

import numpy as np
import polars as pl
from pyproj import Geod

from ais_eda.harness import (check_predictions, evaluate, evaluate_uncertainty, gauss2_scores, summarize,
                             vessel_bootstrap)
from ais_eda.methods import hermite, kalman_rts, linear_geodesic

GEOD = Geod(ellps="WGS84")
T0 = datetime(2025, 6, 1)
C = 3   # context points per side


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    return ok


def raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


def make_task(tid, lats, lons, sogs, cogs, n_hidden):
    """A task from a full synthetic track: C context points, n_hidden hidden points, C context points."""
    n = len(lats)
    assert n == 2 * C + n_hidden
    ts = [T0 + timedelta(minutes=10 * i) for i in range(n)]
    pts = pl.DataFrame({"timestamp": ts, "lat": lats, "lon": lons, "sog": sogs, "cog": cogs,
                        "heading": [None] * n, "nav_status": [None] * n},
                       schema_overrides={"heading": pl.Float64, "nav_status": pl.Utf8})
    hid = pts[C:C + n_hidden]
    ctx = pl.concat([pts[:C], pts[C + n_hidden:]]).with_columns(
        task_id=pl.lit(tid), side=pl.Series([-1] * C + [1] * C, dtype=pl.Int8))
    b, a = pts.row(C - 1, named=True), pts.row(C + n_hidden, named=True)
    task = pl.DataFrame({"task_id": [tid], "mode": ["strict"], "regime": ["random"], "gap_class": ["medium"],
                         "mmsi": [1], "t_before": [b["timestamp"]], "t_after": [a["timestamp"]],
                         "lat_before": [b["lat"]], "lon_before": [b["lon"]], "lat_after": [a["lat"]],
                         "lon_after": [a["lon"]]})
    truth = hid.select("timestamp", "lat", "lon").with_columns(task_id=pl.lit(tid))
    return task, ctx, truth.select("task_id", "timestamp"), truth


def straight(tid, n_hidden=5, kn=5.0, az=60.0):
    """Constant speed on a geodesic from 56N 8E (heading az): every point known exactly."""
    n = 2 * C + n_hidden
    dist = np.arange(n) * kn * 0.514444 * 600
    lon, lat, back = GEOD.fwd(np.full(n, 8.0), np.full(n, 56.0), np.full(n, az), dist)
    cog = (np.asarray(back) + 180) % 360          # direction of travel at each point
    return make_task(tid, list(lat), list(lon), [kn] * n, list(cog), n_hidden)


def circle(tid, n_hidden=9, radius_m=5000.0, kn=4.0):
    """Constant speed on a circle (a trawler turning ~140 deg across the gap): a straight line cannot follow it."""
    n = 2 * C + n_hidden
    w = kn * 0.514444 / radius_m                   # rad/s
    ang = w * 600 * np.arange(n)
    x, y = radius_m * np.sin(ang), radius_m * (1 - np.cos(ang))
    az = np.degrees(np.arctan2(x, y))
    lon, lat, _ = GEOD.fwd(np.full(n, 8.0), np.full(n, 56.0), az, np.hypot(x, y))
    cog = (90 - np.degrees(ang)) % 360             # tangent direction, clockwise from north
    return make_task(tid, list(lat), list(lon), [kn] * n, list(cog), n_hidden)


def run():
    r = []
    task, ctx, q, truth = straight("s")

    p = linear_geodesic(task, ctx, q)
    e = evaluate(p, truth, task, 30)
    r.append(check("linear: constant speed on a geodesic is reproduced exactly (< 1 mm)", e["max_err"][0] < 1e-3))
    p = hermite(task, ctx, q)
    e = evaluate(p, truth, task, 30)
    # a geodesic is not exactly straight in the local projection: a few metres over ~10 km is the expected size
    r.append(check(f"hermite: the same straight track within 5 m ({e['max_err'][0]:.1f} m)", e["max_err"][0] < 5.0))

    oracle = evaluate(truth, truth, task, 30)
    r.append(check("harness: perfect predictions give zero error and no violation",
                   oracle["ade"][0] == 0 and oracle["sq_sum"][0] == 0
                   and not oracle["speed_viol"][0]))
    shifted = truth.with_columns(lat=pl.col("lat") + 0.01)          # ~1,113 m north at 56 N
    e = evaluate(shifted, truth, task, 30)
    r.append(check("harness: a 0.01 deg latitude shift is ~1,113 m (geodesic, not degrees)",
                   abs(e["ade"][0] - 1113) < 5))
    far = truth.with_columns(lat=pl.col("lat") + 1.0)               # 111 km away and back within 10 minutes
    r.append(check("harness: an impossible jump is flagged as a speed violation",
                   evaluate(far, truth, task, 30)["speed_viol"][0]))

    r.append(check("harness: a missing prediction is refused", raises(lambda: check_predictions(truth.head(4), q))))
    r.append(check("harness: a duplicate prediction is refused",
                   raises(lambda: check_predictions(pl.concat([truth, truth.head(1)]), q))))
    r.append(check("harness: a NaN position is refused",
                   raises(lambda: check_predictions(truth.with_columns(lat=pl.lit(float("nan"))), q))))

    task, ctx, q, truth = circle("c")
    el = evaluate(linear_geodesic(task, ctx, q), truth, task, 30)["ade"][0]
    eh = evaluate(hermite(task, ctx, q), truth, task, 30)["ade"][0]
    r.append(check(f"turning track: hermite uses the end velocities and beats the straight line ({eh:.0f} m < {el:.0f} m)",
                   eh < el))

    task, ctx2, q, truth = straight("s2")
    no_sog = ctx2.with_columns(sog=pl.lit(None, dtype=pl.Float64), cog=pl.lit(None, dtype=pl.Float64))
    e = evaluate(hermite(task, no_sog, q), truth, task, 30)
    r.append(check(f"hermite: without SOG/COG it falls back to the context points' own motion "
                   f"({e['max_err'][0]:.1f} m < 5 m)", e["max_err"][0] < 5.0))

    # --- kalman_rts: the same tracks, plus the cases a filter is built for (gaps in the context, a bad report)
    task, ctx, q, truth = straight("k1")
    e = evaluate(kalman_rts(task, ctx, q), truth, task, 30)
    r.append(check(f"kalman_rts: straight track within 5 m ({e['max_err'][0]:.1f} m)", e["max_err"][0] < 5.0))
    task, ctx, q, truth = circle("k2")
    ek = evaluate(kalman_rts(task, ctx, q), truth, task, 30)["ade"][0]
    el = evaluate(linear_geodesic(task, ctx, q), truth, task, 30)["ade"][0]
    r.append(check(f"kalman_rts: turning track beats the straight line ({ek:.0f} m < {el:.0f} m)", ek < el))
    task, ctx, q, truth = straight("k3")
    no_sog = ctx.with_columns(sog=pl.lit(None, dtype=pl.Float64), cog=pl.lit(None, dtype=pl.Float64))
    e = evaluate(kalman_rts(task, no_sog, q), truth, task, 30)
    r.append(check(f"kalman_rts: without SOG/COG it uses positions only ({e['max_err'][0]:.1f} m < 5 m)",
                   e["max_err"][0] < 5.0))
    task, ctx, q, truth = straight("k4")
    drop = ctx.sort("timestamp")["timestamp"][[1, 4]].implode()         # one inner context point on each side
    e = evaluate(kalman_rts(task, ctx.filter(~pl.col("timestamp").is_in(drop)), q), truth, task, 30)
    r.append(check(f"kalman_rts: uneven time steps in the context ({e['max_err'][0]:.1f} m < 5 m)",
                   e["max_err"][0] < 5.0))
    task, ctx, q, truth = straight("k5")
    t_end = ctx.filter(pl.col("side") == -1)["timestamp"].max()        # the last report before the gap ...
    bad = ctx.with_columns(cog=pl.when(pl.col("timestamp") == t_end).then((pl.col("cog") + 90) % 360)
                           .otherwise(pl.col("cog")))                   # ... has a COG 90 degrees off
    ek = evaluate(kalman_rts(task, bad, q), truth, task, 30)["ade"][0]
    eh = evaluate(hermite(task, bad, q), truth, task, 30)["ade"][0]
    r.append(check(f"kalman_rts: one wrong COG at the gap end hurts less than in hermite, which trusts the end "
                   f"velocity alone ({ek:.0f} m < {eh:.0f} m)", ek < eh))

    # --- uncertainty: the scores themselves, then the covariance kalman_rts returns
    rng = np.random.default_rng(0)
    cov = np.array([[400.0, 150.0], [150.0, 100.0]])                    # m^2, correlated east / north
    e = rng.multivariate_normal([0, 0], cov, size=20000)
    d2, nll = gauss2_scores(e[:, 0], e[:, 1], cov[0, 0], cov[1, 1], cov[0, 1])
    share = float(np.mean(d2 <= -2 * np.log(0.05)))
    expect = 1 + 0.5 * np.log(np.linalg.det(cov)) + np.log(2 * np.pi)   # E[d2] = 2 for 2-D
    r.append(check(f"uncertainty: errors drawn from the predicted Gaussian fall in its 95% ellipse {share:.1%} of "
                   f"the time, with the expected mean NLL", 0.94 < share < 0.96 and abs(nll.mean() - expect) < 0.03))
    r.append(check("uncertainty: a covariance that is not positive definite is refused",
                   raises(lambda: gauss2_scores(np.ones(1), np.ones(1), 1.0, 1.0, 2.0))))
    task, ctx, q, truth = straight("u1", n_hidden=9)
    p = kalman_rts(task, ctx, q)
    sd = np.sqrt(p["var_e"].to_numpy() + p["var_n"].to_numpy())
    r.append(check(f"kalman_rts: returns a covariance per point, largest mid-gap ({sd.max():.0f} m) and smaller near "
                   f"the ends ({sd[0]:.0f} m, {sd[-1]:.0f} m)", np.all(sd > 0) and np.argmax(sd) == 4
                   and sd[4] > sd[0] and sd[4] > sd[-1]))
    perfect = truth.with_columns(var_e=pl.lit(100.0), var_n=pl.lit(100.0), cov_en=pl.lit(0.0))
    u = evaluate_uncertainty(perfect, truth)
    r.append(check("uncertainty: perfect positions are all inside the ellipse, NLL = log(2 pi sigma^2)",
                   u["cover95"][0] == 1.0 and abs(u["nll"][0] - np.log(2 * np.pi * 100.0)) < 1e-9))

    pt = pl.DataFrame({"mmsi": [1, 1, 2, 3], "ade": [10.0, 10.0, 10.0, 10.0]})
    lo, hi = vessel_bootstrap(pt, "ade", 200, 0)
    r.append(check("bootstrap: equal values give a zero-width interval", lo == hi == 10.0))
    pt = pl.DataFrame({"mmsi": [1] * 50 + [2], "ade": [0.0] * 50 + [100.0], "n_points": [1] * 51,
                       "sq_sum": [0.0] * 51, "fde": [0.0] * 51, "speed_viol": [False] * 51,
                       "on_land": [None] * 51, "g": ["x"] * 51}, schema_overrides={"on_land": pl.Boolean})
    s = summarize(pt, ["g"], n_boot=500, seed=0)
    r.append(check("bootstrap resamples vessels, not tasks: two vessels give a wide interval",
                   s["ade_mean_ci_lo"][0] == 0 and s["ade_mean_ci_hi"][0] >= 50))

    print(f"\n{sum(r)}/{len(r)} checks passed")
    return all(r)


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
