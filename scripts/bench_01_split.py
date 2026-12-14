"""Module A benchmark step 1 - the split manifest: one part (train / val / test / excluded) per trip in each mode.

Modes and rules: src/ais_eda/bench.py and configs/bench_01.yaml. The leakage audit runs before anything is written;
if a check fails, the script stops and writes nothing.

Input : <work_root>/trips_gaps/trips.parquet (prep_04), <work_root>/vessels.parquet (prep_03)
Output: <work_root>/<run_id>/manifest.parquet, reports/<run_id>/summary_split.json
"""
import json

import polars as pl

from ais_eda.bench import MODES, PARTS, audit_split, build_manifest, table_hash
from ais_eda.paths import REPORTS_DIR, WORK_ROOT, load_config, work_dir
from ais_eda.provenance import git_state

cfg = load_config("bench_01")
p4 = load_config("prep_04")
p3 = load_config("prep_03")
out = work_dir(cfg["run_id"])
rep = REPORTS_DIR / cfg["run_id"]
rep.mkdir(parents=True, exist_ok=True)

trips = pl.read_parquet(WORK_ROOT / p4["output_dir"] / "trips.parquet")
vessels = pl.read_parquet(WORK_ROOT / p3["vessel_table"], columns=["mmsi", "identity_flags"])
flags = cfg["exclude_identity_flags"]
excluded = set(vessels.filter(pl.col("identity_flags").str.split(",").list.set_intersection(flags).list.len() > 0)
                      ["mmsi"].to_list())

manifest = build_manifest(trips, excluded, cfg["salt"], cfg["fractions"], cfg["time_blocks"])
audit = audit_split(manifest, cfg["time_blocks"])
for name, ok, detail in audit:
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
if not all(ok for _, ok, _ in audit):
    raise SystemExit("leakage audit failed: nothing written")

manifest.write_parquet(out / "manifest.parquet")


def part_table(mode):
    c = f"part_{mode}"
    t = (manifest.group_by(c).agg(trips=pl.len(), vessels=pl.col("mmsi").n_unique(),
                                  hours=((pl.col("end") - pl.col("start")).dt.total_seconds().sum() / 3600).round(0))
                 .rename({c: "part"}))
    rows = {r["part"]: {k: r[k] for k in ("trips", "vessels", "hours")} for r in t.iter_rows(named=True)}
    return {p: rows[p] for p in (*PARTS, "excluded") if p in rows}


commit, dirty = git_state()
summary = {
    "provenance": {"code_commit": commit, "uncommitted_changes": dirty,
                   "input": f"<work_root>/{p4['output_dir']}/trips.parquet", "config": cfg,
                   "manifest_sha256": table_hash(manifest)},
    "trips": manifest.height, "vessels": manifest["mmsi"].n_unique(),
    "excluded_vessels": len(excluded & set(manifest["mmsi"].to_list())),
    "parts": {mode: part_table(mode) for mode in MODES},
    "audit": [{"check": n, "passed": ok, "detail": d} for n, ok, d in audit],
}
(rep / "summary_split.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("trips", "vessels", "excluded_vessels", "parts")}, indent=1))
print("manifest sha256:", summary["provenance"]["manifest_sha256"])
