"""Checks for ais_eda.segments on small synthetic tracks (no data files needed). Run from the repo folder:
    python tests/test_segments.py
"""
from datetime import datetime, timedelta

import numpy as np
import polars as pl

from ais_eda.segments import (assign_trips, attach_trips, empty_windows_between, find_gaps, gap_bins,
                              gap_class_expr, gap_free_runs, mark_port, mark_runs, mark_stops)

CLASSES = {"short": [10, 30], "medium": [40, 110], "long": [120, 360]}
T0 = datetime(2025, 6, 1)


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    return ok


def track(mmsi, minutes, sog=5.0, depth=-20.0, lat0=56.0, lon0=8.0):
    """One vessel; minutes after T0; positions step 0.001 deg north per point."""
    n = len(minutes)
    sog = sog if isinstance(sog, list) else [sog] * n
    depth = depth if isinstance(depth, list) else [depth] * n
    return pl.DataFrame({"mmsi": [mmsi] * n, "timestamp": [T0 + timedelta(minutes=m) for m in minutes],
                         "lat": [lat0 + 0.001 * i for i in range(n)], "lon": [lon0] * n,
                         "sog": sog, "depth_m": depth},
                        schema_overrides={"sog": pl.Float64, "depth_m": pl.Float64})


def run():
    r = []

    # gap classes -----------------------------------------------------------------------------------------------------
    names = [b[0] for b in gap_bins(CLASSES)]
    r.append(check("gap bins include the undefined bands",
                   names == ["under_10", "short", "undefined_30_40", "medium", "undefined_110_120", "long", "over_360"]))
    mins = [10.0, 29.9, 30.0, 45.0, 115.0, 120.0, 359.9, 360.0, 1000.0]
    got = pl.DataFrame({"m": mins}).select(gap_class_expr(pl.col("m"), CLASSES)).to_series().to_list()
    r.append(check("gap class bounds: lower inclusive, upper exclusive",
                   got == ["short", "short", "undefined_30_40", "medium", "undefined_110_120", "long", "long",
                           "over_360", "over_360"]))

    # gaps --------------------------------------------------------------------------------------------------------------
    # vessel 1: two gaps; the second point after a gap must be the NEXT point of the vessel, not the next gap's start
    a = track(1, [0, 30, 40, 70])
    b = track(2, [0, 19, 50])        # 0 -> 19 min: adjacent windows, no gap; 19 -> 50: windows 1 -> 5, 3 empty
    g = find_gaps(pl.concat([a, b]), 10).sort("mmsi", "t0")
    r.append(check("one row per gap, never across vessels", g.height == 3 and g["mmsi"].to_list() == [1, 1, 2]))
    r.append(check("the point after a gap is the next point of the same vessel",
                   g["t1"].to_list()[:2] == [T0 + timedelta(minutes=30), T0 + timedelta(minutes=70)]))
    r.append(check("missing windows counted on the 10-minute clock", g["missing_windows"].to_list() == [2, 2, 3]))
    edge = track(3, [9 + 59 / 60, 20])  # 00:09:59 -> 00:20:00: one empty window although only ~10 min apart
    ge = find_gaps(edge, 10)
    r.append(check("a gap is an empty window, not a fixed duration",
                   ge.height == 1 and ge["missing_windows"][0] == 1 and abs(ge["dt_min"][0] - (10 + 1 / 60)) < 1e-9))
    eq = pl.DataFrame({"mmsi": [4, 4], "timestamp": [T0, T0 + timedelta(minutes=60)], "lat": [0.0, 1.0],
                       "lon": [0.0, 0.0]})
    d = find_gaps(eq, 10)["dist_m"][0]
    r.append(check("distance is geodesic on WGS-84 (1 deg latitude at the equator = 110,574 m)", abs(d - 110574) < 2))

    # stops and ports ----------------------------------------------------------------------------------------------------
    s = mark_stops(track(5, [0, 10, 20, 30, 40, 50, 60, 70], sog=[5, .1, .1, .1, 5, .1, .1, 5]), 0.5, 3, 30)
    r.append(check("stop needs >= 3 consecutive stopped points",
                   s["stop_run"].is_not_null().to_list() == [False, True, True, True, False, False, False, False]))
    s = mark_stops(track(6, [0, 10, 20, 60, 70, 80], sog=0.1), 0.5, 3, 30)
    r.append(check("a silence longer than the link limit splits a stop",
                   s["stop_run"].is_not_null().all() and s["stop_run"].n_unique() == 2))
    s = mark_stops(track(7, [0, 10, 20, 30], sog=[.1, None, .1, .1]), 0.5, 3, 30)
    r.append(check("missing speed breaks a stop", s["stop_run"].is_null().all()))

    # trips -----------------------------------------------------------------------------------------------------------------
    port = list(range(0, 30, 10))                       # 3 stopped points in a harbour (depth +1)
    sea1 = list(range(30, 110, 10))                     # 8 moving points
    sea2 = list(range(510, 590, 10))                    # 8 moving points after a 410-minute silence
    port2 = list(range(590, 620, 10))
    mins = port + sea1 + sea2 + port2
    sog = [.1] * 3 + [5] * 16 + [.1] * 3
    dep = [1.0] * 3 + [-20.0] * 16 + [0.0] * 3
    t = assign_trips(mark_port(mark_stops(track(8, mins, sog=sog, depth=dep), 0.5, 3, 30), -2.0), 360, 6, 3, 0.5)
    ids = t["trip_id"].to_list()
    r.append(check("port stays are not trip points", all(x is None for x in ids[:3] + ids[-3:])))
    r.append(check("a silence longer than the longest gap class ends a trip",
                   len(set(ids[3:11])) == 1 and len(set(ids[11:19])) == 1 and ids[3] != ids[11]))
    r.append(check("trip id = vessel + first timestamp (stable when data is added)", ids[3] == "8_20250601T003000"))
    edge = [0, 10, 20, 30, 40, 50, 410, 420, 430, 440, 450, 460]   # 50 -> 410: exactly 360 minutes
    e = assign_trips(mark_port(mark_stops(track(12, edge), 0.5, 3, 30), -2.0), 360, 6, 3, 0.5)["trip_id"]
    r.append(check("a silence of exactly 360 min (class over_360) also ends a trip", e[5] != e[6]))
    short = assign_trips(mark_port(mark_stops(track(9, [0, 10, 20], sog=5), 0.5, 3, 30), -2.0), 360, 6, 3, 0.5)
    r.append(check("pieces shorter than trip_min_points are not trips", short["trip_id"].is_null().all()))
    drift = assign_trips(mark_port(mark_stops(track(10, list(range(0, 80, 10)), sog=0.1), 0.5, 3, 30), -2.0),
                         360, 6, 3, 0.5)
    r.append(check("a motionless piece at sea is not a trip", drift["trip_id"].is_null().all()))

    # gap-free runs --------------------------------------------------------------------------------------------------------
    tt = assign_trips(mark_port(mark_stops(track(11, [0, 10, 20, 50, 60, 70, 80]), 0.5, 3, 30), -2.0), 360, 6, 3, 0.5)
    runs = gap_free_runs(tt, 10)
    r.append(check("a gap inside a trip splits it into two runs",
                   runs["n_points"].to_list() == [3, 4] and runs["minutes"].to_list() == [20.0, 30.0]))

    r.append(check("run id = vessel + first timestamp of the run", runs["run_id"].to_list()
                   == ["11_20250601T000000", "11_20250601T005000"]))
    mr = mark_runs(tt, 10)
    r.append(check("position inside a run counts from 0", mr["pos"].to_list() == [0, 1, 2, 0, 1, 2, 3]))

    # trip points back from the trips table -----------------------------------------------------------------------------
    raw = pl.concat([tt.drop("trip_id", "stop_run", "in_port"), track(13, [0, 10, 20])])   # vessel 13 has no trip
    trips = (tt.filter(pl.col("trip_id").is_not_null()).group_by("trip_id")
               .agg(mmsi=pl.col("mmsi").first(), start=pl.col("timestamp").min(), end=pl.col("timestamp").max()))
    back = attach_trips(raw, trips)
    r.append(check("attach_trips gives back exactly the trip of every point",
                   back.filter(pl.col("mmsi") == 11)["trip_id"].to_list() == tt["trip_id"].to_list()
                   and back.filter(pl.col("mmsi") == 13)["trip_id"].is_null().all()))

    # data-source outages ----------------------------------------------------------------------------------------------------
    n = empty_windows_between(np.array([0, 10]), np.array([5, 12]), np.array([2, 3, 11, 20]))
    r.append(check("empty fleet windows are counted strictly inside a gap", n.tolist() == [2, 1]))

    print(f"\n{sum(r)}/{len(r)} checks passed")
    return all(r)


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
