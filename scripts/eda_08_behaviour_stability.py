"""EDA-02 step 3 - behaviour stability: does a vessel's past tell us its present?

For the same calendar months (configs/eda_02.yaml: stability_months) in consecutive years, per vessel:
  1. Where: share of this year's fishing points that fall in the K grid cells the SAME vessel fished last year,
     compared with the K cells most used by the REST of the fleet last year (same number of cells, fair comparison).
  2. Overlap: Jaccard similarity of fished cells, same vessel year-to-year vs the vessel and other vessels.
  3. How: a profile (median fishing speed, median depth, fishing centroid, fishing share); can the vessel be
     re-identified next year as the nearest profile among all of last year's profiles?
Fishing = declared fishing AND speed in the trawling band (src/ais_eda/features.py). Usable positions only.
Output: reports/figures/eda_02_deep/summary_stability.json and figures b1..b2.
"""
import json

import numpy as np
import polars as pl

from ais_eda import plotstyle as ps
from ais_eda.features import USABLE, state_expr
from ais_eda.paths import WORK_ROOT, figure_dir, load_config

plt = ps.plt
cfg = load_config("eda_02")
FIG = figure_dir(cfg["run_id"])
rng = np.random.default_rng(cfg["seed"])
g = cfg["grid_deg"]

pts = (pl.scan_parquet(str(WORK_ROOT / "clean_10min" / "*" / "*.parquet"))
         .filter(USABLE & (pl.col("timestamp").dt.date() >= pl.lit(cfg["continuous_start"]).str.to_date())
                 & pl.col("timestamp").dt.month().is_in(cfg["stability_months"]))
         .select("mmsi", "timestamp", "lat", "lon", "sog", "nav_status", "depth_m")
         .with_columns(state_expr(cfg), year=pl.col("timestamp").dt.year())
         .collect())
allp = pts.group_by("mmsi", "year").agg(n_all=pl.len())
fish = (pts.filter(pl.col("state") == "avcılık")
           .with_columns(cell=(pl.col("lat") / g).floor().cast(pl.Int32) * 10000 + (pl.col("lon") / g).floor().cast(pl.Int32)))
prof = (fish.group_by("mmsi", "year")
            .agg(n_fish=pl.len(), sog=pl.col("sog").median(), depth=(-pl.col("depth_m")).median(),
                 lat=pl.col("lat").median(), lon=pl.col("lon").median(), cells=pl.col("cell").unique())
            .join(allp, on=["mmsi", "year"])
            .with_columns(fish_share=pl.col("n_fish") / pl.col("n_all"))
            .filter(pl.col("n_fish") >= cfg["stability_min_fishing_points"]))
years = sorted(prof["year"].unique().to_list())

coverage, jac_self, jac_other, reid, pair_stats = [], [], [], [], []
FEAT = ["sog", "depth", "lat", "lon", "fish_share"]
for y0, y1 in zip(years[:-1], years[1:]):
    a = prof.filter(pl.col("year") == y0)
    b = prof.filter(pl.col("year") == y1)
    common = sorted(set(a["mmsi"]) & set(b["mmsi"]))
    if not common:
        continue
    cells_a = {r["mmsi"]: set(r["cells"]) for r in a.select("mmsi", "cells").iter_rows(named=True)}
    fleet_cells = {}
    for c in a["cells"].to_list():
        for x in c:
            fleet_cells[x] = fleet_cells.get(x, 0) + 1
    fb = fish.filter((pl.col("year") == y1) & pl.col("mmsi").is_in(common))
    for m in common:
        own = cells_a[m]
        rest = {x: k - (1 if x in own else 0) for x, k in fleet_cells.items()}
        others = [x for x, k in sorted(rest.items(), key=lambda t: (-t[1], t[0])) if k > 0][:len(own)]
        cur = fb.filter(pl.col("mmsi") == m)["cell"].to_numpy()
        coverage.append({"pair": f"{y0}-{y1}", "mmsi": m,
                         "own_history": float(np.isin(cur, list(own)).mean()),
                         "rest_of_fleet": float(np.isin(cur, list(others)).mean()),
                         "own_cells": len(own)})
        now = set(b.filter(pl.col("mmsi") == m)["cells"][0])
        jac_self.append(len(own & now) / len(own | now))
        o = rng.choice([x for x in cells_a if x != m])
        jac_other.append(len(cells_a[o] & now) / len(cells_a[o] | now))
    # re-identification by profile: standardise with last year's spread
    A = a.select(FEAT).to_numpy().astype(float)
    B = b.filter(pl.col("mmsi").is_in(common)).sort("mmsi").select(FEAT).to_numpy().astype(float)
    mu, sd = np.nanmean(A, 0), np.nanstd(A, 0)
    A, B = (A - mu) / sd, (B - mu) / sd
    ids_a = a["mmsi"].to_numpy()
    rank = []
    for i, m in enumerate(common):
        dist = np.sqrt(np.nansum((A - B[i]) ** 2, axis=1))
        order = ids_a[np.argsort(dist)]
        rank.append(int(np.where(order == m)[0][0]) + 1)
    rank = np.array(rank)
    reid.append({"pair": f"{y0}-{y1}", "vessels_both_years": len(common), "candidates": int(len(ids_a)),
                 "top1": float((rank == 1).mean()), "top5": float((rank <= 5).mean()),
                 "random_top1": 1 / len(ids_a), "median_rank": float(np.median(rank))})

cov = pl.DataFrame(coverage)
summary = {
    "months": cfg["stability_months"], "years": years,
    "vessel_years": prof.height,
    "coverage": {"median_own_history": float(cov["own_history"].median()),
                 "median_rest_of_fleet": float(cov["rest_of_fleet"].median()),
                 "share_vessels_own_ge_fleet": float((cov["own_history"] >= cov["rest_of_fleet"]).mean()),
                 "median_cells_k": float(cov["own_cells"].median()),
                 "pairs": cov.height},
    "jaccard": {"self_median": float(np.median(jac_self)), "other_median": float(np.median(jac_other))},
    "reidentification": reid,
}
(FIG / "summary_stability.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
print(json.dumps(summary, indent=1))

fig, ax = plt.subplots(figsize=(8.6, 4.2))
edges = np.linspace(0, 1, 26)
ax.hist(jac_self, edges, color=ps.BLUE, alpha=0.75, label=f"aynı gemi, ardışık yıl (medyan {np.median(jac_self):.2f})")
ax.hist(jac_other, edges, color=ps.ORANGE, alpha=0.6, label=f"rastgele başka gemi (medyan {np.median(jac_other):.2f})")
ax.set_xlabel("Avlanılan hücrelerin örtüşmesi (Jaccard, 0 = hiç, 1 = tamamen aynı)")
ax.set_ylabel("Gemi sayısı")
ax.legend()
ax.set_title("Gemi geçen yıl avlandığı yerlerde mi avlanıyor?")
ps.save(fig, FIG, "b1_ortusme", f"Mart–Temmuz, 0,1° hücre, {len(jac_self)} gemi-yıl çifti.")

fig, ax = plt.subplots(figsize=(6.4, 5.6))
ax.scatter(cov["rest_of_fleet"] * 100, cov["own_history"] * 100, s=14, alpha=0.6, color=ps.BLUE)
ax.plot([0, 100], [0, 100], color=ps.INK2, lw=1, ls="--")
ax.set_xlabel("Filonun geçen yıl en çok kullandığı K hücreye düşen pay (%)")
ax.set_ylabel("Geminin geçen yıl avlandığı K hücreye düşen pay (%)")
ax.set_title("Bu yılın avcılık noktaları nereye düşüyor?")
ps.save(fig, FIG, "b2_kapsam", "Her nokta bir gemi-yıl çifti; K = geminin geçen yılki hücre sayısı. Çizginin üstü: kendi geçmişi daha iyi tahmin ediyor.")
