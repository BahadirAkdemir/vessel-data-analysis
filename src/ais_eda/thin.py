"""Thinning: reduce a high-rate AIS stream to one real message per vessel per fixed time window."""
import polars as pl


def thin_first_in_window(df: pl.DataFrame, minutes: int) -> pl.DataFrame:
    """Keep, for every vessel and every fixed clock window of `minutes`, the first message in that window.

    Adds:
      window_start  start of the clock window (e.g. 10:20:00 for messages from 10:20:00 to 10:29:59)
      n_in_window   how many raw messages the vessel had in that window, including same-second copies

    Ties (several messages in the same second) are broken by lat, lon so the result is deterministic.
    No value is interpolated or averaged: every output row is a row of the input.
    """
    return (
        df.with_columns(window_start=pl.col("timestamp").dt.truncate(f"{minutes}m"))
          .with_columns(n_in_window=pl.len().over(["mmsi", "window_start"]).cast(pl.UInt32))
          .sort(["mmsi", "timestamp", "lat", "lon"])
          .unique(subset=["mmsi", "window_start"], keep="first", maintain_order=True)
    )
