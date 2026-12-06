"""Per-vessel activity span and identity-consistency checks, added to the vessel table (one row per MMSI).

Activity: on how many days a vessel appears and how those days are spread. Run statistics use only the continuous
daily period (before it, files hold one day per month, so "consecutive days" cannot be measured).

Identity: signs that one MMSI may stand for more than one transmitter or that its static data is unreliable.
Each sign is a reason code in `identity_flags` (comma-separated, null when none); nothing is removed.
  two_positions   same-second copies more than 100 m apart on many rows (two devices sending the same MMSI)
  jumps           many implausible position jumps (track alternates between places)
  dimensions      valid lengths differ by more than a factor (different hulls reported)
  device_class    Class A and Class B messages on the same day, on several days (a one-time device change is normal)
  ship_type       the most frequent ship type is not "Fishing"
  names           many different names
"""
from datetime import date

import polars as pl


def activity_stats(df: pl.DataFrame, continuous_start: date) -> pl.DataFrame:
    """n_days (all data); first/last day, span, active share, number of runs and longest run in the continuous period."""
    days = df.select("mmsi", day=pl.col("timestamp").dt.date()).unique()
    total = days.group_by("mmsi").agg(n_days=pl.len())
    cont = (days.filter(pl.col("day") >= continuous_start).sort("mmsi", "day")
                .with_columns(new_run=(pl.col("day").diff().over("mmsi") != pl.duration(days=1)).fill_null(True))
                .with_columns(run=pl.col("new_run").cum_sum().over("mmsi")))
    runs = cont.group_by("mmsi", "run").agg(run_len=pl.len())
    per = cont.group_by("mmsi").agg(n_days_cont=pl.len(), first_day_cont=pl.col("day").min(),
                                    last_day_cont=pl.col("day").max())
    per = (per.join(runs.group_by("mmsi").agg(n_runs_cont=pl.len(), longest_run_days=pl.col("run_len").max()), on="mmsi")
              .with_columns(span_days_cont=(pl.col("last_day_cont") - pl.col("first_day_cont")).dt.total_days() + 1)
              .with_columns(active_share_cont=pl.col("n_days_cont") / pl.col("span_days_cont")))
    return total.join(per, on="mmsi", how="left")


def identity_counts(cleaned: pl.DataFrame, max_length_m: float) -> pl.DataFrame:
    """Per-vessel counts used by the identity rules, from the cleaned track rows plus the raw dimensions."""
    valid_len = pl.when((pl.col("length") > 0) & (pl.col("length") < max_length_m)).then(pl.col("length"))
    both = (cleaned.group_by("mmsi", pl.col("timestamp").dt.date()).agg(k=pl.col("mobile_type").n_unique())
                   .group_by("mmsi").agg(n_days_both_class=(pl.col("k") > 1).sum()))
    return cleaned.with_columns(length=valid_len).group_by("mmsi").agg(
        n_dup_conflict=pl.col("dup_conflict").sum(),
        n_jump=(pl.col("pos_flag") == "jump").sum(),
        length_min=pl.col("length").min(), length_max=pl.col("length").max()).join(both, on="mmsi")


def identity_flags(v: pl.DataFrame, rules: dict) -> pl.DataFrame:
    """Add identity_flags to the vessel table `v` (which must already hold the identity_counts columns)."""
    per_1000 = lambda c: pl.col(c) * 1000 / pl.col("n_rows")
    reasons = {
        "two_positions": (pl.col("n_dup_conflict") >= rules["min_rows"]) & (per_1000("n_dup_conflict") >= rules["per_1000_rows"]),
        "jumps": (pl.col("n_jump") >= rules["min_rows"]) & (per_1000("n_jump") >= rules["per_1000_rows"]),
        "dimensions": pl.col("length_max") > rules["length_ratio"] * pl.col("length_min"),
        "device_class": pl.col("n_days_both_class") >= rules["min_days_both_class"],
        "ship_type": pl.col("ship_type").is_not_null() & (pl.col("ship_type") != "Fishing"),
        "names": pl.col("n_name") >= rules["min_names"],
    }
    parts = [pl.when(cond.fill_null(False)).then(pl.lit(name)) for name, cond in reasons.items()]
    return v.with_columns(identity_flags=pl.concat_str(parts, separator=",", ignore_nulls=True))\
            .with_columns(identity_flags=pl.when(pl.col("identity_flags") != "").then(pl.col("identity_flags")))
