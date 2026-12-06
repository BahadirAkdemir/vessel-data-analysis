"""Field validity rules and the per-vessel static table.

Track rows keep only per-message (dynamic) fields. Static fields (name, call sign, IMO, ship type, dimensions),
which AIS repeats on every row, are reduced to one row per vessel in the vessel table.
"""
import json
from pathlib import Path

import polars as pl

STATIC_COLS = ["name", "callsign", "imo", "ship_type", "length", "width"]
_MID_FILE = Path(__file__).resolve().parent / "reference" / "itu_mid.json"


def load_mid_table() -> dict:
    """MID (first three MMSI digits) -> country, from the ITU table stored in the package."""
    return json.loads(_MID_FILE.read_text(encoding="utf-8"))["mid"]


# nav_status texts that are not a navigational status (ITU-R M.1371-6, Table 46, field "Navigational status"):
# 9-13 are reserved codes, 15 = "not defined = default" (written by DMA as "Unknown value").
NAV_STATUS_NOT_DEFINED = ["Reserved for future amendment [HSC]", "Reserved for future amendment [WIG]",
                          "Reserved for future use", "Reserved for future use [11]", "Reserved for future use [13]",
                          "Unknown value"]
# ROT_AIS +-126 = "turning at 708 deg/min or higher", +-127/-128 = no turn information: a category, not a rate.
ROT_SENTINEL_ABS = 708.7


def apply_row_validity(df: pl.DataFrame) -> pl.DataFrame:
    """Row-level sentinel rules (ITU-R M.1371-6, Table 46): the value is a code, not a measurement -> null.

    heading 360-510 ("should not be used"); |rot| >= 708.7 (scale end / not available); nav_status reserved codes
    and "not defined". SOG >= 102.3, COG >= 360 and heading 511 were already set to null by the data provider.
    """
    return df.with_columns(heading=pl.when(pl.col("heading") < 360).then(pl.col("heading")),
                           rot=pl.when(pl.col("rot").abs() < ROT_SENTINEL_ABS).then(pl.col("rot")),
                           nav_status=pl.when(~pl.col("nav_status").is_in(NAV_STATUS_NOT_DEFINED))
                                        .then(pl.col("nav_status")))


def invalid_position(df: pl.DataFrame) -> pl.Series:
    """Positions that cannot be real: outside the lat/lon range or the (0, 0) "null island" placeholder."""
    return df.select((pl.col("lat").abs() > 90) | (pl.col("lon").abs() > 180)
                     | ((pl.col("lat") == 0) & (pl.col("lon") == 0))).to_series()


def flag_study_area(df: pl.DataFrame, area: dict) -> pl.DataFrame:
    """Scope flag: position inside the study box. Apply to FINAL positions (after spike fixes)."""
    return df.with_columns(in_study_area=(pl.col("lat").is_between(area["lat_min"], area["lat_max"])
                                          & pl.col("lon").is_between(area["lon_min"], area["lon_max"])))


def _mode(col: str) -> pl.Expr:
    """Most frequent non-null value; ties broken by the smallest value (deterministic)."""
    return pl.col(col).drop_nulls().mode().sort().first().alias(col)


def build_vessel_table(df: pl.DataFrame, max_length_m: float, max_width_m: float) -> pl.DataFrame:
    """One row per MMSI with the most frequent static values, how many distinct values were seen, and validity.

    Dimension values at or above the AIS maximum codes (length >= max_length_m, width >= max_width_m) or <= 0 are
    not valid measurements and are ignored. The vessel's length/width is the median of its valid values.
    """
    mid = load_mid_table()
    valid_len = pl.when((pl.col("length") > 0) & (pl.col("length") < max_length_m)).then(pl.col("length"))
    valid_wid = pl.when((pl.col("width") > 0) & (pl.col("width") < max_width_m)).then(pl.col("width"))
    v = (df.with_columns(length=valid_len, width=valid_wid)
           .group_by("mmsi")
           .agg(_mode("name"), _mode("callsign"), _mode("imo"), _mode("ship_type"), _mode("mobile_type"),
                pl.col("length").drop_nulls().median().alias("length"),
                pl.col("width").drop_nulls().median().alias("width"),
                *[pl.col(c).drop_nulls().n_unique().alias(f"n_{c}") for c in [*STATIC_COLS, "mobile_type"]],
                pl.len().alias("n_rows"),
                pl.col("timestamp").min().alias("first_seen"),
                pl.col("timestamp").max().alias("last_seen")))
    return (v.with_columns(mid=pl.when(pl.col("mmsi").is_between(100_000_000, 999_999_999))
                              .then((pl.col("mmsi") // 1_000_000).cast(pl.Utf8)))
             .with_columns(flag_country=pl.col("mid").replace_strict(mid, default=None),
                           mmsi_valid=pl.col("mid").is_in(list(mid)).fill_null(False))
             .sort("mmsi"))
