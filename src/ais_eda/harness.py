"""Evaluation of gap-filling predictions: the only module that reads the hidden points (truth).

Per task (errors are geodesic distances on WGS-84, in metres, between predicted and hidden positions):
  ade         mean error over the hidden points
  fde         error at the last hidden point (just before the gap's far end)
  max_err     largest error over the hidden points
  sq_sum      sum of squared errors (pooled into RMSE per group)
  speed_viol  the predicted path (observed end -> predictions -> observed end) needs a speed above vmax_kn somewhere
  on_land     at least one predicted point is on land (EMODnet, same rule as prep_03); null if no sampler is given
Per group: task count, vessel count, mean / median / 95th percentile of ADE, median FDE, pooled RMSE, violation
shares, and a vessel-level bootstrap interval for the mean ADE (tasks of one vessel are not independent).
"""
import numpy as np
import polars as pl
from pyproj import Geod

GEOD = Geod(ellps="WGS84")
KN = 0.514444


def check_predictions(pred: pl.DataFrame, queries: pl.DataFrame) -> None:
    """A prediction must answer every query exactly once, with finite coordinates."""
    need = queries.select("task_id", "timestamp")
    got = pred.select("task_id", "timestamp")
    if got.height != got.unique().height:
        raise ValueError("more than one prediction for a query")
    missing = need.join(got, on=["task_id", "timestamp"], how="anti").height
    extra = got.join(need, on=["task_id", "timestamp"], how="anti").height
    if missing or extra:
        raise ValueError(f"predictions do not match the queries: {missing} missing, {extra} extra")
    bad = pred.filter(~(pl.col("lat").is_finite() & pl.col("lon").is_finite() & pl.col("lat").abs().le(90))).height
    if bad:
        raise ValueError(f"{bad} predictions without a valid position")


def evaluate(pred: pl.DataFrame, truth: pl.DataFrame, tasks: pl.DataFrame, vmax_kn: float,
             depth_sampler=None) -> pl.DataFrame:
    """One row per task with the metrics above plus the task's grouping columns."""
    check_predictions(pred, truth)
    j = (truth.select("task_id", "timestamp", "lat", "lon")
              .join(pred.select("task_id", "timestamp", pl.col("lat").alias("plat"), pl.col("lon").alias("plon")),
                    on=["task_id", "timestamp"]).sort("task_id", "timestamp"))
    _, _, e = GEOD.inv(j["lon"].to_numpy(), j["lat"].to_numpy(), j["plon"].to_numpy(), j["plat"].to_numpy())
    j = j.with_columns(err=pl.Series(np.asarray(e, dtype=float)))
    if depth_sampler is not None:
        _, land = depth_sampler.sample(j["plat"].to_numpy(), j["plon"].to_numpy())
        j = j.with_columns(land=pl.Series(np.asarray(land, dtype=bool)))
    else:
        j = j.with_columns(land=pl.lit(None, dtype=pl.Boolean))

    # speeds along the predicted path, including the two observed ends
    ends = tasks.select("task_id", "t_before", "t_after", "lat_before", "lon_before", "lat_after", "lon_after")
    path = pl.concat([
        ends.select("task_id", timestamp=pl.col("t_before"), lat=pl.col("lat_before"), lon=pl.col("lon_before")),
        j.select("task_id", "timestamp", lat=pl.col("plat"), lon=pl.col("plon")),
        ends.select("task_id", timestamp=pl.col("t_after"), lat=pl.col("lat_after"), lon=pl.col("lon_after")),
    ]).sort("task_id", "timestamp")
    nxt = path.with_columns(lat1=pl.col("lat").shift(-1).over("task_id"), lon1=pl.col("lon").shift(-1).over("task_id"),
                            t1=pl.col("timestamp").shift(-1).over("task_id")).drop_nulls("t1")
    _, _, d = GEOD.inv(nxt["lon"].to_numpy(), nxt["lat"].to_numpy(), nxt["lon1"].to_numpy(), nxt["lat1"].to_numpy())
    dt = (nxt["t1"] - nxt["timestamp"]).dt.total_seconds().to_numpy()
    nxt = nxt.with_columns(kn=pl.Series(np.asarray(d) / dt / KN))
    viol = nxt.group_by("task_id").agg(speed_viol=(pl.col("kn") > vmax_kn).any(), max_kn=pl.col("kn").max())

    per = (j.group_by("task_id").agg(n_points=pl.len(), ade=pl.col("err").mean(), fde=pl.col("err").last(),
                                     max_err=pl.col("err").max(), sq_sum=(pl.col("err") ** 2).sum(),
                                     on_land=pl.col("land").any() if depth_sampler is not None
                                     else pl.lit(None, dtype=pl.Boolean))
             .join(viol, on="task_id", how="left"))
    keep = [c for c in ("task_id", "mode", "part", "regime", "gap_class", "mmsi", "state_before", "mobile_type",
                        "n_masked", "dt_min") if c in tasks.columns]
    return tasks.select(keep).join(per, on="task_id", how="left").sort("task_id")


def vessel_bootstrap(per_task: pl.DataFrame, col: str, n_boot: int, seed: int, level: float = 0.95) -> tuple:
    """Interval for the mean of `col`, resampling VESSELS with replacement (all tasks of a drawn vessel count)."""
    v = per_task.group_by("mmsi").agg(s=pl.col(col).sum(), n=pl.len()).sort("mmsi")
    s, n = v["s"].to_numpy(), v["n"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(v), size=(n_boot, len(v)))
    means = s[idx].sum(axis=1) / n[idx].sum(axis=1)
    a = (1 - level) / 2
    return float(np.quantile(means, a)), float(np.quantile(means, 1 - a))


def summarize(per_task: pl.DataFrame, by: list[str], n_boot: int = 1000, seed: int = 0) -> pl.DataFrame:
    """Group metrics (see module docstring), rounded to whole metres."""
    g = (per_task.group_by(by)
                 .agg(tasks=pl.len(), vessels=pl.col("mmsi").n_unique(),
                      ade_mean=pl.col("ade").mean(), ade_median=pl.col("ade").median(),
                      ade_p95=pl.col("ade").quantile(0.95), fde_median=pl.col("fde").median(),
                      rmse=(pl.col("sq_sum").sum() / pl.col("n_points").sum()).sqrt(),
                      speed_viol_share=pl.col("speed_viol").mean(), on_land_share=pl.col("on_land").mean())
                 .sort(by))
    lo, hi = [], []
    for key in g.select(by).iter_rows():
        sub = per_task.filter(pl.all_horizontal([pl.col(c) == k for c, k in zip(by, key)]))
        a, b = vessel_bootstrap(sub, "ade", n_boot, seed)
        lo.append(a)
        hi.append(b)
    g = g.with_columns(ade_mean_ci_lo=pl.Series(lo), ade_mean_ci_hi=pl.Series(hi))
    m = [c for c in g.columns if c.startswith(("ade", "fde", "rmse"))]
    return g.with_columns([pl.col(c).round(0) for c in m] + [pl.col(c).round(4) for c in ("speed_viol_share",
                                                                                          "on_land_share")])
