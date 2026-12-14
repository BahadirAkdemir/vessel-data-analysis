"""Module A benchmark: the split manifest, its leakage audit, and synthetic gap tasks.

Split modes (one part per trip in each: train / val / test / excluded)
  vessel   every trip of a vessel in the part given by the vessel's hash
  time     the time block that holds the whole trip; trips crossing a block border are excluded
  strict   the vessel part where it equals the time part, else excluded (unseen vessels in an unseen period)
  trip     the part given by the trip's own hash (leaky on purpose: the same vessel is on both sides)

Task: hide m consecutive points of a gap-free run, keep `context` observed points on each side in the same run.
"""
import hashlib
from datetime import datetime

import numpy as np
import polars as pl

from ais_eda.segments import gap_bins

PARTS = ("train", "val", "test")
MODES = ("vessel", "time", "strict", "trip")


# ---- split -------------------------------------------------------------------------------------------------------------
def check_fractions(fractions: dict) -> None:
    if set(fractions) != set(PARTS) or any(v <= 0 for v in fractions.values()):
        raise ValueError(f"fractions must give a positive share for each of {PARTS}")
    if abs(sum(fractions.values()) - 1) > 1e-9:
        raise ValueError("fractions must sum to 1")


def hash_unit(key, salt: str) -> float:
    """A number in [0, 1) from SHA-256 of "<salt>:<key>": the same on every computer and Python version."""
    h = hashlib.sha256(f"{salt}:{key}".encode("utf-8")).hexdigest()
    return int(h[:15], 16) / 16 ** 15


def hash_part(key, salt: str, fractions: dict) -> str:
    u, acc = hash_unit(key, salt), 0.0
    for p in PARTS:
        acc += fractions[p]
        if u < acc:
            return p
    return PARTS[-1]


def parse_blocks(blocks: dict) -> dict:
    """{"train": ["2024-03-01", "2025-09-01"], ...} -> datetimes; blocks must be ordered and must not overlap."""
    if set(blocks) != set(PARTS):
        raise ValueError(f"time_blocks must define {PARTS}")
    b = {p: (datetime.fromisoformat(blocks[p][0]), datetime.fromisoformat(blocks[p][1])) for p in PARTS}
    for p in PARTS:
        if b[p][0] >= b[p][1]:
            raise ValueError(f"time block {p} is empty")
    for p, q in zip(PARTS, PARTS[1:]):
        if b[p][1] > b[q][0]:
            raise ValueError(f"time blocks {p} and {q} overlap")
    return b


def build_manifest(trips: pl.DataFrame, excluded_vessels: set, salt: str, fractions: dict, blocks: dict) -> pl.DataFrame:
    """One row per trip: trip_id, mmsi, start, end, part_<mode> for every mode, vessel_excluded."""
    check_fractions(fractions)
    b = parse_blocks(blocks)
    vessels = trips["mmsi"].unique().sort().to_list()
    vpart = pl.DataFrame({"mmsi": vessels, "part_vessel": [hash_part(v, salt, fractions) for v in vessels]},
                         schema={"mmsi": trips.schema["mmsi"], "part_vessel": pl.Utf8})
    tids = trips["trip_id"].to_list()
    tpart = pl.DataFrame({"trip_id": tids, "part_trip": [hash_part(t, salt, fractions) for t in tids]})
    time_part = pl.lit("excluded")
    for p in reversed(PARTS):
        a, z = b[p]
        time_part = pl.when((pl.col("start") >= a) & (pl.col("end") < z)).then(pl.lit(p)).otherwise(time_part)
    m = (trips.select("trip_id", "mmsi", "start", "end")
              .join(vpart, on="mmsi", how="left").join(tpart, on="trip_id", how="left")
              .with_columns(part_time=time_part)
              .with_columns(part_strict=pl.when(pl.col("part_vessel") == pl.col("part_time"))
                                          .then(pl.col("part_vessel")).otherwise(pl.lit("excluded")),
                            vessel_excluded=pl.col("mmsi").is_in(sorted(excluded_vessels))))
    parts = [f"part_{x}" for x in MODES]
    m = m.with_columns([pl.when(pl.col("vessel_excluded")).then(pl.lit("excluded")).otherwise(pl.col(c)).alias(c)
                        for c in parts])
    return m.select("trip_id", "mmsi", "start", "end", *parts, "vessel_excluded").sort("trip_id")


def _all(s: pl.Series) -> bool:
    """True only if every value is true; a missing value (null) counts as false, unlike Series.all()."""
    return bool(s.fill_null(False).all())


def audit_split(m: pl.DataFrame, blocks: dict) -> list[tuple[str, bool, str]]:
    """Leakage checks on a manifest. Each item: (check, passed, detail)."""
    b = parse_blocks(blocks)
    out = []

    def add(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    nulls = int(m.select(pl.all().null_count()).sum_horizontal().item())
    add("manifest has no missing values", nulls == 0, f"{nulls} missing")
    add("every trip appears once", m["trip_id"].is_unique().all())
    for mode in ("vessel", "strict"):
        c = f"part_{mode}"
        k = m.filter(pl.col(c) != "excluded").group_by("mmsi").agg(pl.col(c).n_unique().alias("k"))
        bad = k.filter(pl.col("k") > 1).height
        add(f"{mode}: no vessel in two parts", bad == 0, f"{bad} vessels in more than one part")
    for mode in ("time", "strict"):
        c, bad = f"part_{mode}", 0
        for p in PARTS:
            a, z = b[p]
            bad += m.filter((pl.col(c) == p) & ((pl.col("start") < a) | (pl.col("end") >= z))).height
        add(f"{mode}: every trip lies inside its time block", bad == 0, f"{bad} trips outside their block")
    s = m.filter(pl.col("part_strict") != "excluded")
    add("strict = vessel part AND time part",
        _all((s["part_strict"] == s["part_vessel"]) & (s["part_strict"] == s["part_time"])))
    ex = m.filter(pl.col("vessel_excluded"))
    add("excluded vessels are in no part",
        all((ex[f"part_{x}"] == "excluded").all() for x in MODES), f"{ex['mmsi'].n_unique()} vessels")
    tr = set(m.filter(pl.col("part_trip") == "train")["mmsi"].to_list())
    te = m.filter(pl.col("part_trip") == "test")
    seen = float(te["mmsi"].is_in(sorted(tr)).mean()) if te.height else 0.0
    add("trip: leaky by design (reported, not a failure)", True,
        f"{seen:.1%} of test trips belong to a vessel that also has train trips")
    return out


def table_hash(df: pl.DataFrame) -> str:
    """SHA-256 of the table as CSV: two computers built the same table if the hashes match."""
    return hashlib.sha256(df.write_csv().encode("utf-8")).hexdigest()


# ---- tasks ---------------------------------------------------------------------------------------------------------------
def classify_minutes(minutes: np.ndarray, classes: dict) -> np.ndarray:
    """Gap class name for each duration (same bins as segments.gap_class_expr)."""
    bins = gap_bins(classes)
    edges = np.array([hi for _, _, hi in bins[:-1]])
    names = np.array([name for name, _, _ in bins])
    return names[np.searchsorted(edges, minutes, side="right")]


def draw_tasks(points: pl.DataFrame, m_pool: np.ndarray, cls: str, classes: dict, context: int, n_tasks: int,
               max_per_trip: int, rng: np.random.Generator, state_before: str | None = None,
               oversample: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """Draw up to n_tasks tasks of one class. Returns (g, m): row index of the first hidden point and the count.

    points: rows of eligible runs, sorted by (run_id, pos), with run_id, trip_id, timestamp, pos, n (run length),
    state. A candidate is valid when `context` rows stay on each side inside the run, the row before the hidden span
    has state_before (if given), and the real duration from the last observed to the next observed row falls in cls.
    """
    if len(m_pool) == 0 or points.height == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)
    pos = points["pos"].to_numpy()
    n = points["n"].to_numpy()
    ts = points["timestamp"].dt.epoch("s").to_numpy()
    trip = points["trip_id"].to_numpy()
    ok_first = pos >= context
    if state_before is not None:
        st = points["state"].to_numpy()
        prev = np.empty_like(st)
        prev[1:] = st[:-1]
        prev[0] = None
        ok_first &= prev == state_before          # pos >= context >= 1, so the previous row is in the same run
    eligible = np.flatnonzero(ok_first)
    if eligible.size == 0:
        return np.array([], dtype=np.int64), np.array([], dtype=np.int64)
    k = n_tasks * oversample
    g = rng.choice(eligible, size=k, replace=True)
    m = rng.choice(np.asarray(m_pool, dtype=np.int64), size=k, replace=True)
    fits = pos[g] + m + context <= n[g]
    g, m = g[fits], m[fits]
    dt = (ts[g + m] - ts[g - 1]) / 60
    keep = classify_minutes(dt, classes) == cls
    g, m = g[keep], m[keep]
    taken, used, out_g, out_m = {}, set(), [], []
    for gi, mi in zip(g.tolist(), m.tolist()):
        t = trip[gi]
        if taken.get(t, 0) >= max_per_trip or (gi, mi) in used:
            continue
        taken[t] = taken.get(t, 0) + 1
        used.add((gi, mi))
        out_g.append(gi)
        out_m.append(mi)
        if len(out_g) == n_tasks:
            break
    return np.array(out_g, dtype=np.int64), np.array(out_m, dtype=np.int64)


def audit_tasks(tasks: pl.DataFrame, truth: pl.DataFrame, manifest: pl.DataFrame, classes: dict, window_min: int,
                blocks: dict, context: pl.DataFrame | None = None, context_points: int = 0) -> list[tuple[str, bool, str]]:
    """Leakage and construction checks on tasks, hidden points and (if given) the context points a method may read.
    Each item: (check, passed, detail)."""
    b = parse_blocks(blocks)
    out = []

    def add(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    add("task ids are unique", tasks["task_id"].is_unique().all())
    add("no task in train or excluded", tasks["part"].is_in(["val", "test"]).all())
    bad = 0
    for mode in MODES:
        t = tasks.filter(pl.col("mode") == mode).join(manifest.select("trip_id", pl.col(f"part_{mode}").alias("mp")),
                                                     on="trip_id", how="left")
        bad += t.filter(pl.col("mp").is_null() | (pl.col("mp") != pl.col("part"))).height
    add("every task's trip is in the task's part for its mode", bad == 0, f"{bad} tasks")
    cnt = truth.group_by("task_id").agg(k=pl.len(), lo=pl.col("timestamp").min(), hi=pl.col("timestamp").max(),
                                        w_span=(pl.col("timestamp").dt.epoch("s") // (window_min * 60)).max()
                                        - (pl.col("timestamp").dt.epoch("s") // (window_min * 60)).min())
    j = tasks.join(cnt, on="task_id", how="left")    # a task without hidden points gets nulls -> fails below
    orphans = truth.filter(~pl.col("task_id").is_in(tasks["task_id"].implode())).height
    add("every hidden point belongs to a task", orphans == 0, f"{orphans} points")
    add("hidden point count = n_masked", _all(j["k"] == j["n_masked"]))
    add("hidden points lie strictly inside the gap", _all((j["lo"] > j["t_before"]) & (j["hi"] < j["t_after"])))
    wb = j["t_before"].dt.epoch("s") // (window_min * 60)
    wa = j["t_after"].dt.epoch("s") // (window_min * 60)
    add("hidden points fill consecutive windows and the gap is exactly n_masked windows",
        _all((j["w_span"] == j["n_masked"] - 1) & (wa - wb - 1 == j["n_masked"])))
    real = classify_minutes(j["dt_min"].to_numpy(), classes)
    add("gap class matches the real duration", bool((real == j["gap_class"].to_numpy()).all()))
    add("observed context on both sides of the gap",
        _all((j["t_context_start"] <= j["t_before"]) & (j["t_context_end"] >= j["t_after"])))
    if context is not None:
        c = context.join(tasks.select("task_id", "t_before", "t_after"), on="task_id", how="left")
        inside = c.filter((pl.col("timestamp") > pl.col("t_before")) & (pl.col("timestamp") < pl.col("t_after"))).height
        add("no context point lies inside the gap (a method never sees a hidden point)", inside == 0, f"{inside} points")
        both = truth.select("task_id", "timestamp").join(context.select("task_id", "timestamp"),
                                                         on=["task_id", "timestamp"], how="inner").height
        add("context and hidden points share no timestamp", both == 0, f"{both} points")
        k = c.group_by("task_id").agg(n=pl.len(), before=(pl.col("side") == -1).sum(),
                                      edge_b=pl.col("timestamp").filter(pl.col("side") == -1).max(),
                                      edge_a=pl.col("timestamp").filter(pl.col("side") == 1).min())
        k = tasks.select("task_id", "t_before", "t_after").join(k, on="task_id", how="left")
        add("each task has context_points observed points on each side, ending at the gap",
            _all((k["n"] == 2 * context_points) & (k["before"] == context_points)
                 & (k["edge_b"] == k["t_before"]) & (k["edge_a"] == k["t_after"])))
    st = tasks.filter(pl.col("mode") == "strict")
    other = set(manifest.filter(pl.col("part_strict").is_in(["train"]))["mmsi"].to_list())
    leak = st.filter(pl.col("mmsi").is_in(sorted(other))).height
    add("strict: no task vessel has a strict train trip", leak == 0, f"{leak} tasks")
    bad = 0
    for p in ("val", "test"):
        a, z = b[p]
        bad += st.filter((pl.col("part") == p) & ((pl.col("t_context_start") < a) | (pl.col("t_context_end") >= z))).height
    add("strict: task and context lie inside the part's time block", bad == 0, f"{bad} tasks")
    return out
