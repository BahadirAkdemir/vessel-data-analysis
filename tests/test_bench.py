"""Checks for ais_eda.bench (split, leakage audit, tasks) on synthetic data (no data files needed). Run from the
repo folder:  python tests/test_bench.py
"""
from datetime import datetime, timedelta

import numpy as np
import polars as pl

from ais_eda.bench import (audit_split, audit_tasks, build_manifest, check_fractions, classify_minutes, draw_tasks,
                           hash_part, hash_unit, parse_blocks)
from ais_eda.segments import gap_class_expr

CLASSES = {"short": [10, 30], "medium": [40, 110], "long": [120, 360]}
FR = {"train": 0.7, "val": 0.15, "test": 0.15}
BLOCKS = {"train": ["2025-01-01", "2025-03-01"], "val": ["2025-03-01", "2025-04-01"], "test": ["2025-04-01", "2025-05-01"]}


def check(name, ok):
    print(("PASS " if ok else "FAIL ") + name)
    return ok


def raises(f):
    try:
        f()
    except ValueError:
        return True
    return False


def trips_table():
    """30 vessels, one trip per month (Jan-Apr) each, plus one trip that crosses the train/val border."""
    rows = []
    for v in range(1, 31):
        for mo in (1, 2, 3, 4):
            s = datetime(2025, mo, 5)
            rows.append((f"{v}_{mo}", v, s, s + timedelta(hours=20)))
    rows.append(("1_border", 1, datetime(2025, 2, 28, 12), datetime(2025, 3, 1, 6)))
    return pl.DataFrame(rows, schema=["trip_id", "mmsi", "start", "end"], orient="row")


def run():
    r = []

    # hashing -------------------------------------------------------------------------------------------------------------
    r.append(check("hash is fixed (same value on every computer; a change here would move vessels between parts)",
                   hash_unit(219000000, "bench_01") == 0.5714603474187752 and hash_unit("x", "s") == 0.7257693428743153))
    parts = [hash_part(k, "salt", FR) for k in range(20000)]
    share = {p: parts.count(p) / len(parts) for p in FR}
    r.append(check("hash parts follow the fractions (within 1.5 points)",
                   all(abs(share[p] - FR[p]) < 0.015 for p in FR)))
    r.append(check("fractions must sum to 1", raises(lambda: check_fractions({"train": .7, "val": .2, "test": .2}))))
    r.append(check("overlapping time blocks are refused", raises(lambda: parse_blocks(
        {"train": ["2025-01-01", "2025-03-02"], "val": ["2025-03-01", "2025-04-01"], "test": ["2025-04-01", "2025-05-01"]}))))

    # manifest ---------------------------------------------------------------------------------------------------------------
    t = trips_table()
    m = build_manifest(t, {30}, "salt", FR, BLOCKS)
    row = m.filter(pl.col("trip_id") == "1_border").row(0, named=True)
    r.append(check("a trip crossing a block border is excluded in the time and strict modes",
                   row["part_time"] == "excluded" and row["part_strict"] == "excluded"))
    tp = dict(m.filter(pl.col("mmsi") == 2).select("trip_id", "part_time").iter_rows())
    r.append(check("time parts follow the blocks",
                   [tp[f"2_{k}"] for k in (1, 2, 3, 4)] == ["train", "train", "val", "test"]))
    r.append(check("excluded vessel is in no part in any mode",
                   (m.filter(pl.col("mmsi") == 30).select(pl.col("^part_.*$") == "excluded").to_numpy()).all()))
    audit = audit_split(m, BLOCKS)
    r.append(check("audit passes on a correct manifest", all(ok for _, ok, _ in audit)))
    leaky = m.with_columns(part_vessel=pl.when(pl.col("trip_id") == "3_1").then(
        pl.when(pl.col("part_vessel") == "test").then(pl.lit("train")).otherwise(pl.lit("test")))
        .otherwise(pl.col("part_vessel")))
    r.append(check("audit catches a vessel placed in two parts",
                   not dict((n, ok) for n, ok, _ in audit_split(leaky, BLOCKS))["vessel: no vessel in two parts"]))
    shifted = m.with_columns(part_time=pl.when(pl.col("trip_id") == "4_3").then(pl.lit("train"))
                             .otherwise(pl.col("part_time")))
    r.append(check("audit catches a trip outside its time block",
                   not dict((n, ok) for n, ok, _ in audit_split(shifted, BLOCKS))
                   ["time: every trip lies inside its time block"]))

    # classes ----------------------------------------------------------------------------------------------------------------
    mins = np.array([10.0, 29.9, 30.0, 45.0, 115.0, 120.0, 359.9, 360.0, 5.0])
    a = classify_minutes(mins, CLASSES).tolist()
    b = pl.DataFrame({"m": mins}).select(gap_class_expr(pl.col("m"), CLASSES)).to_series().to_list()
    r.append(check("numpy and polars class rules agree", a == b))

    # task drawing -----------------------------------------------------------------------------------------------------------
    n = 40
    t0 = datetime(2025, 4, 10)
    states = ["avcılık" if 10 <= i < 20 else "seyir" for i in range(n)]
    P = pl.DataFrame({"run_id": ["r1"] * n + ["r2"] * n, "trip_id": ["a"] * n + ["b"] * n,
                      "timestamp": [t0 + timedelta(minutes=10 * i) for i in range(n)] * 2,
                      "pos": list(range(n)) * 2, "n": [n] * (2 * n), "state": states * 2})
    g, k = draw_tasks(P, np.array([1, 2]), "short", CLASSES, 6, 10, 1, np.random.default_rng(0))
    ts = P["timestamp"].dt.epoch("s").to_numpy()
    pos = P["pos"].to_numpy()
    r.append(check("one task per trip at most", len(g) == 2 and len(set(P["trip_id"].gather(g).to_list())) == 2))
    r.append(check("context stays inside the run on both sides",
                   bool((pos[g] >= 6).all() and (pos[g] + k + 6 <= n).all())))
    r.append(check("drawn tasks have the requested class",
                   (classify_minutes((ts[g + k] - ts[g - 1]) / 60, CLASSES) == "short").all()))
    gf, _ = draw_tasks(P, np.array([1, 2]), "short", CLASSES, 6, 10, 1, np.random.default_rng(0), "avcılık")
    r.append(check("fishing regime: the last observed point is fishing",
                   all(states[pos[x] - 1] == "avcılık" for x in gf) and len(gf) == 2))
    g2, k2 = draw_tasks(P, np.array([1, 2]), "short", CLASSES, 6, 10, 1, np.random.default_rng(0))
    r.append(check("same seed, same tasks", g.tolist() == g2.tolist() and k.tolist() == k2.tolist()))
    gl, _ = draw_tasks(P, np.array([30]), "long", CLASSES, 6, 10, 1, np.random.default_rng(0))
    r.append(check("a task longer than the run allows is never drawn", len(gl) == 0))

    # task audit -------------------------------------------------------------------------------------------------------------
    man = pl.DataFrame({"trip_id": ["a", "b"], "mmsi": [1, 2], "part_vessel": ["test", "test"],
                        "part_time": ["test", "test"], "part_strict": ["test", "test"], "part_trip": ["test", "test"]})
    gi, ki = int(g[0]), int(k[0])
    tid = "strict-test-random-short-0000"
    task = pl.DataFrame({"task_id": [tid], "mode": ["strict"], "part": ["test"], "gap_class": ["short"],
                         "mmsi": [1 if P["trip_id"][gi] == "a" else 2], "trip_id": [P["trip_id"][gi]],
                         "n_masked": [ki], "t_before": [P["timestamp"][gi - 1]], "t_after": [P["timestamp"][gi + ki]],
                         "t_context_start": [P["timestamp"][gi - 6]], "t_context_end": [P["timestamp"][gi + ki + 5]]})
    task = task.with_columns(dt_min=(pl.col("t_after") - pl.col("t_before")).dt.total_seconds() / 60)
    truth = P[gi:gi + ki].select("timestamp").with_columns(task_id=pl.lit(tid))
    ok_all = all(ok for _, ok, _ in audit_tasks(task, truth, man, CLASSES, 10, BLOCKS))
    r.append(check("task audit passes on a correct task", ok_all))
    res = dict((nm, ok) for nm, ok, _ in audit_tasks(task, truth.head(ki - 1) if ki > 1 else truth.clear(),
                                                    man, CLASSES, 10, BLOCKS))
    r.append(check("task audit catches a missing hidden point", not res["hidden point count = n_masked"]))
    man_leak = pl.concat([man, pl.DataFrame({"trip_id": ["c"], "mmsi": [task["mmsi"][0]], "part_vessel": ["train"],
                                             "part_time": ["train"], "part_strict": ["train"], "part_trip": ["train"]})])
    res = dict((nm, ok) for nm, ok, _ in audit_tasks(task, truth, man_leak, CLASSES, 10, BLOCKS))
    r.append(check("task audit catches a strict test vessel that also has a train trip",
                   not res["strict: no task vessel has a strict train trip"]))

    print(f"\n{sum(r)}/{len(r)} checks passed")
    return all(r)


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
