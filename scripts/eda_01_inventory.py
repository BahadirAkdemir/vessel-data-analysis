"""EDA step 1 - inventory: what files exist, what is their schema, what time span does each really hold?

Reads only Parquet *metadata* (the file footer), not the data itself, so it runs over all 1,038 files
in seconds. Cross-checks row counts with the package's own _manifest.tsv.

Output: <work_root>/eda_01/inventory.parquet, reports/figures/eda_01/summary_inventory.json
"""
import json
from datetime import date, timedelta

import polars as pl
import pyarrow.parquet as pq

from ais_eda.io import list_files, read_manifest
from ais_eda.paths import figure_dir, load_config, work_dir

cfg = load_config("eda_01")
out = work_dir(cfg["run_id"])

files = list_files()
rows, schemas = [], {}
for r in files.iter_rows(named=True):
    pf = pq.ParquetFile(r["path"])
    md = pf.metadata
    schema = pf.schema_arrow
    key = tuple((f.name, str(f.type)) for f in schema)
    schemas.setdefault(key, []).append(r["file"])
    # min / max timestamp from the row-group statistics stored in the footer
    ts_idx = schema.get_field_index("timestamp")
    mins, maxs = [], []
    for g in range(md.num_row_groups):
        st = md.row_group(g).column(ts_idx).statistics
        if st is not None and st.has_min_max:
            mins.append(st.min)
            maxs.append(st.max)
    rows.append({
        **r,
        "rows": md.num_rows,
        "row_groups": md.num_row_groups,
        "size_bytes": sum(md.row_group(g).total_byte_size for g in range(md.num_row_groups)),
        "ts_min": min(mins) if mins else None,
        "ts_max": max(maxs) if maxs else None,
    })

inv = pl.DataFrame(rows, infer_schema_length=None).with_columns(
    span_hours=(pl.col("ts_max") - pl.col("ts_min")).dt.total_minutes() / 60,
    data_date=pl.col("ts_min").dt.date(),
)
man = read_manifest().select("file", pl.col("rows").alias("manifest_rows"),
                             "vessels_kept", "vessels_total", "fishing_rows")
inv = inv.join(man, on="file", how="left")
inv.write_parquet(out / "inventory.parquet")

# --- checks -------------------------------------------------------------------------------
row_mismatch = inv.filter(pl.col("rows") != pl.col("manifest_rows")).height
daily = inv.filter(pl.col("naming") == "daily")
expected = {date(2024, 3, 1) + timedelta(days=i) for i in range((date(2026, 7, 19) - date(2024, 3, 1)).days + 1)}
missing_days = sorted(expected - set(daily["file_date"].to_list()))
date_name_mismatch = daily.filter(pl.col("data_date") != pl.col("file_date")).height
monthly = inv.filter(pl.col("naming") == "monthly")

schema_list = [{"columns": [f"{n}: {t}" for n, t in k], "n_files": len(v)} for k, v in schemas.items()]

by_year = (inv.group_by("year").agg(pl.len().alias("files"), pl.col("rows").sum(),
                                    pl.col("vessels_kept").sum().alias("vessel_days"))
           .sort("year"))

summary = {
    "n_files": inv.height,
    "n_daily_files": daily.height,
    "n_monthly_named_files": monthly.height,
    "total_rows": int(inv["rows"].sum()),
    "total_bytes_uncompressed_rowgroups": int(inv["size_bytes"].sum()),
    "rows_mismatch_vs_manifest": row_mismatch,
    "missing_days_in_continuous_period": [d.isoformat() for d in missing_days],
    "daily_files_whose_data_date_differs_from_name": date_name_mismatch,
    "monthly_files_span_hours_max": float(monthly["span_hours"].max()),
    "monthly_files_day_of_month_counts": monthly["data_date"].dt.day().value_counts().sort("data_date").to_dicts(),
    "daily_files_span_hours_min_median_max": [float(daily["span_hours"].min()),
                                              float(daily["span_hours"].median()),
                                              float(daily["span_hours"].max())],
    "n_distinct_schemas": len(schemas),
    "schemas": schema_list,
    "by_year": by_year.to_dicts(),
}
(figure_dir(cfg["run_id"]) / "summary_inventory.json").write_text(
    json.dumps(summary, indent=2, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in summary.items() if k not in ("schemas", "by_year")}, indent=2, default=str))
print(by_year)
