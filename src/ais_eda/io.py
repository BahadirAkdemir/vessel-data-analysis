"""Finding and reading the AIS Parquet files."""
import re
from datetime import date
from pathlib import Path

import polars as pl

from ais_eda.paths import AIS_DIR, MANIFEST

# aisdk-2025-06-15.parquet (daily), aisdk-2019-03.parquet or all_sources_2017-04.parquet (one day, monthly name)
_DAILY = re.compile(r"(\d{4})-(\d{2})-(\d{2})\.parquet$")
_MONTHLY = re.compile(r"(\d{4})-(\d{2})\.parquet$")


def list_files() -> pl.DataFrame:
    """One row per Parquet file: path, name, year, naming scheme and (for daily files) the date."""
    rows = []
    for p in sorted(AIS_DIR.glob("*/*.parquet")):
        m = _DAILY.search(p.name)
        if m:
            d = date(int(m[1]), int(m[2]), int(m[3]))
            rows.append({"path": str(p), "file": p.name, "year": d.year, "naming": "daily", "file_date": d})
            continue
        m = _MONTHLY.search(p.name)
        rows.append({"path": str(p), "file": p.name, "year": int(m[1]), "naming": "monthly", "file_date": None})
    return pl.DataFrame(rows, schema_overrides={"file_date": pl.Date})


def read_manifest() -> pl.DataFrame:
    """The package's own per-file summary (_manifest.tsv), used to cross-check our counts."""
    return pl.read_csv(MANIFEST, separator="\t")


def daily_path(d: date) -> Path:
    return AIS_DIR / str(d.year) / f"aisdk-{d.isoformat()}.parquet"
