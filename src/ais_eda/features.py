"""Shared row-level features for analyses on the clean layer (computed on the fly, not stored)."""
import polars as pl

USABLE = ((pl.col("pos_flag").is_null() | (pl.col("pos_flag") == "fixed_spike")) & ~pl.col("frozen_pos"))


def state_expr(cfg: dict) -> pl.Expr:
    """Movement state: stopped / fishing (declared fishing AND speed in the trawling band) / steaming / other."""
    lo, hi = cfg["fishing_band_kn"]
    return (pl.when(pl.col("sog") < cfg["stopped_max_kn"]).then(pl.lit("durma"))
              .when((pl.col("nav_status") == "Engaged in fishing") & pl.col("sog").is_between(lo, hi))
              .then(pl.lit("avcılık"))
              .when(pl.col("sog") >= cfg["steaming_min_kn"]).then(pl.lit("seyir"))
              .otherwise(pl.lit("diğer"))).alias("state")


def region_expr(cfg: dict) -> pl.Expr:
    """Approximate sea region from the boxes in the config (first match wins)."""
    e = pl.lit("diğer")
    for r in reversed(cfg["regions"]):
        inside = pl.col("lat").is_between(*r["lat"]) & pl.col("lon").is_between(*r["lon"])
        e = pl.when(inside).then(pl.lit(r["name"])).otherwise(e)
    return e.alias("region")


def in_window(month_day_from: str, month_day_to: str) -> pl.Expr:
    """True when the date falls in a yearly window given as "MM-DD" (the window may cross the new year)."""
    md = pl.col("timestamp").dt.month().cast(pl.Int32) * 100 + pl.col("timestamp").dt.day().cast(pl.Int32)  # i8 would overflow
    a = int(month_day_from.replace("-", ""))
    b = int(month_day_to.replace("-", ""))
    return (md >= a) & (md < b) if a < b else (md >= a) | (md < b)
