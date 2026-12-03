"""EDA step 2 - column profile over ALL 1.33 billion rows, using DuckDB directly on the Parquet files.

What it computes (one pass per query, nothing is loaded into Python memory):
  * SUMMARIZE: min, max, null % (exact) and mean, std, quartiles, approx distinct (approximate: they can differ
    slightly between runs because of parallel summation and approximate quantiles; the report uses only the exact ones)
  * value counts of the categorical columns (mobile_type, nav_status, ship_type, is_fishing)
  * per-day rows / vessels / fishing share (for the coverage-over-time figure)
  * per-vessel totals (for the "is the data balanced across vessels?" question)
  * static-field consistency: how many different names / ship types / lengths one MMSI reports

Output: <work_root>/eda_02/*.parquet and reports/figures/eda_01/summary_profile.json
"""
import json
import time

import duckdb
import polars as pl

from ais_eda.paths import AIS_DIR, figure_dir, load_config, work_dir

cfg = load_config("eda_01")
out = work_dir("eda_02")
glob = (AIS_DIR / "*" / "*.parquet").as_posix()

con = duckdb.connect()
con.execute(f"SET memory_limit = '{cfg['duckdb_memory_limit']}'")  # per machine, see configs/eda_01.yaml
con.execute(f"CREATE VIEW ais AS SELECT * FROM read_parquet('{glob}')")


def save(name: str, sql: str):
    """Run a query and store the result. If the result file already exists, reuse it (resume after a crash)."""
    f = out / f"{name}.parquet"
    if f.exists():
        print(f"{name}: reused existing file")
        return pl.read_parquet(f)
    t = time.time()
    df = con.sql(sql).pl()
    df.write_parquet(out / f"{name}.parquet")
    print(f"{name}: {df.height} rows in {time.time() - t:.0f}s")
    return df


summ = save("summarize", "SUMMARIZE ais")

cats = {}
for col in ["mobile_type", "nav_status", "ship_type", "is_fishing"]:
    df = save(f"counts_{col}", f"SELECT {col} AS value, count(*) AS n FROM ais GROUP BY 1 ORDER BY n DESC")
    cats[col] = df.to_dicts()

per_day = save("per_day", """
    SELECT CAST(timestamp AS DATE) AS day,
           count(*) AS rows,
           count(DISTINCT mmsi) AS vessels,
           avg(CAST(is_fishing AS INT)) AS fishing_share,
           avg(CASE WHEN mobile_type = 'Class B' THEN 1 ELSE 0 END) AS class_b_share
    FROM ais GROUP BY 1 ORDER BY 1""")

# Per-vessel summary in two stages, because one GROUP BY with DISTINCT/median over 1.3 billion rows
# ran out of memory (first attempt, 2026-12-02). Stage 1: one small row per vessel per FILE (one file =
# one day). Stage 2: combine those rows per vessel. Each stage only ever holds one file in memory.
vd_file = out / "per_vessel_day.parquet"
if vd_file.exists():
    per_vessel_day = pl.read_parquet(vd_file)
else:
    t = time.time()
    parts = []
    for p in sorted(AIS_DIR.glob("*/*.parquet")):
        parts.append(con.sql(f"""
            SELECT mmsi, CAST(min(timestamp) AS DATE) AS day, count(*) AS rows,
                   min(timestamp) AS first_ts, max(timestamp) AS last_ts,
                   list_sort(list(DISTINCT name) FILTER (WHERE name IS NOT NULL)) AS names,
                   list_sort(list(DISTINCT ship_type) FILTER (WHERE ship_type IS NOT NULL)) AS ship_types,
                   list_sort(list(DISTINCT mobile_type) FILTER (WHERE mobile_type IS NOT NULL)) AS mobile_types,
                   list_sort(list(DISTINCT length) FILTER (WHERE length IS NOT NULL)) AS lengths,
                   sum(CAST(is_fishing AS INT)) AS fishing_rows
            FROM read_parquet('{p.as_posix()}') GROUP BY mmsi""").pl())
    per_vessel_day = pl.concat(parts)
    per_vessel_day.write_parquet(vd_file)
    print(f"per_vessel_day: {per_vessel_day.height} rows in {time.time() - t:.0f}s")

# Determinism: DISTINCT lists are sorted in SQL, and mode() ties (e.g. a vessel seen as Class A on half of its
# days and Class B on the other half) are broken alphabetically with .sort().first(). Without this, 35 vessels
# got a different mobile_type on each run (found by the rerun check on 2026-12-02).
per_vessel = (
    per_vessel_day.group_by("mmsi").agg(
        pl.col("rows").sum(),
        pl.col("day").n_unique().alias("days"),
        pl.col("first_ts").min().alias("first_seen"),
        pl.col("last_ts").max().alias("last_seen"),
        pl.col("names").explode().drop_nulls().n_unique().alias("n_names"),
        pl.col("ship_types").explode().drop_nulls().n_unique().alias("n_ship_types"),
        pl.col("mobile_types").explode().drop_nulls().n_unique().alias("n_mobile_types"),
        pl.col("lengths").explode().drop_nulls().n_unique().alias("n_lengths"),
        pl.col("mobile_types").explode().drop_nulls().mode().sort().first().alias("mobile_type"),
        pl.col("ship_types").explode().drop_nulls().mode().sort().first().alias("ship_type"),
        pl.col("lengths").explode().drop_nulls().median().alias("length"),
        (pl.col("fishing_rows").sum() / pl.col("rows").sum()).alias("fishing_share"),
    )
)
per_vessel.write_parquet(out / "per_vessel.parquet")
print(f"per_vessel: {per_vessel.height} vessels")

# Same-second duplicates per file: rows that repeat an (mmsi, timestamp) pair already seen.
dup_file = out / "duplicates_per_file.parquet"
if dup_file.exists():
    dups = pl.read_parquet(dup_file)
else:
    rows_ = []
    for p in sorted(AIS_DIR.glob("*/*.parquet")):
        r = con.sql(f"""SELECT count(*) AS rows,
                               (SELECT count(*) FROM (SELECT DISTINCT mmsi, timestamp FROM read_parquet('{p.as_posix()}'))) AS uniq
                        FROM read_parquet('{p.as_posix()}')""").fetchall()[0]
        rows_.append({"file": p.name, "rows": r[0], "unique_mmsi_ts": r[1]})
    dups = pl.DataFrame(rows_)
    dups.write_parquet(dup_file)
print("same-second duplicate share (all data):", 1 - dups["unique_mmsi_ts"].sum() / dups["rows"].sum())

# Range checks on values that are physically or by-definition impossible
checks = con.sql(f"""
    SELECT
      count(*) FILTER (WHERE lat < -90 OR lat > 90 OR lon < -180 OR lon > 180) AS bad_latlon,
      count(*) FILTER (WHERE lat < 53 OR lat > 60 OR lon < 0 OR lon > 16)      AS outside_study_box,
      count(*) FILTER (WHERE sog > 30)                                          AS sog_over_30kn,
      count(*) FILTER (WHERE sog = 0)                                           AS sog_zero,
      count(*) FILTER (WHERE length <= 0 OR width <= 0)                         AS nonpositive_dims,
      count(*) FILTER (WHERE mmsi < 100000000 OR mmsi > 999999999)              AS mmsi_not_9_digits
    FROM ais""").pl().to_dicts()[0]
print(checks)

mmsi_mid = save("mmsi_country_prefix", """
    SELECT CAST(mmsi // 1000000 AS INT) AS mid, count(DISTINCT mmsi) AS vessels, count(*) AS rows
    FROM ais GROUP BY 1 ORDER BY vessels DESC""")

summary = {
    # local file paths are never written to the summary (an older cached summarize table may still hold them)
    "summarize": summ.filter(~pl.col("column_name").str.starts_with("filename")).to_dicts(),
    "categorical_counts": cats,
    "range_checks": checks,
    "n_vessels": per_vessel.height,
    "n_days": per_day.height,
    "static_inconsistency": {
        "vessels_with_more_than_one_name": int((per_vessel["n_names"] > 1).sum()),
        "vessels_with_more_than_one_ship_type": int((per_vessel["n_ship_types"] > 1).sum()),
        "vessels_with_both_class_a_and_b": int((per_vessel["n_mobile_types"] > 1).sum()),
        "vessels_with_more_than_one_length": int((per_vessel["n_lengths"] > 1).sum()),
    },
    "top_mid": mmsi_mid.head(10).to_dicts(),
    "rows_total": int(dups["rows"].sum()),
    "rows_unique_mmsi_ts": int(dups["unique_mmsi_ts"].sum()),
}
(figure_dir(cfg["run_id"]) / "summary_profile.json").write_text(
    json.dumps(summary, indent=2, default=str), encoding="utf-8")
print(json.dumps(summary["static_inconsistency"], indent=2))
