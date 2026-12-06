"""EDA-02 step 2 - vessel activity span, seasons and seabed depth, on the clean layer (prep_03).

  a) Activity: a vessel seen on N days - are those days in one block, spread over years, or scattered?
  b) Seasons: monthly activity, fishing share and regions; fishing density per season; fishery windows.
  c) Depth: EMODnet depth under the vessel by movement state, region and month.

Uses the continuous daily period only (before it, one day per month). Usable positions only (src/ais_eda/features.py).
Output: reports/figures/eda_02_deep/summary_activity_season_depth.json and figures a1..a2, s1..s3, d1..d2.
"""
import json
from datetime import date

import numpy as np
import polars as pl
from matplotlib.colors import LogNorm

from ais_eda import plotstyle as ps
from ais_eda.features import USABLE, in_window, region_expr, state_expr
from ais_eda.paths import WORK_ROOT, figure_dir, load_config

plt = ps.plt
cfg = load_config("eda_02")
FIG = figure_dir(cfg["run_id"])
start = date.fromisoformat(cfg["continuous_start"])
MONTHS = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]

# ---- a) vessel activity -----------------------------------------------------------------------------------------------
v = pl.read_parquet(WORK_ROOT / "vessels.parquet").filter(pl.col("n_days_cont").is_not_null())
v = v.with_columns(pattern=pl.when(pl.col("n_days_cont") == 1).then(pl.lit("tek gün"))
                           .when((pl.col("span_days_cont") <= 60) & (pl.col("active_share_cont") >= 0.5))
                           .then(pl.lit("kısa ve yoğun (≤60 gün aralık, günlerin ≥%50'si)"))
                           .when(pl.col("active_share_cont") >= 0.3).then(pl.lit("düzenli (aralığın ≥%30'u)"))
                           .when(pl.col("active_share_cont") < 0.1).then(pl.lit("seyrek ve dağınık (aralığın <%10'u)"))
                           .otherwise(pl.lit("ara (aralığın %10–30'u)")))
pat = v.group_by("pattern").agg(vessels=pl.len(), days=pl.col("n_days_cont").sum()).sort("vessels", descending=True)
activity = {
    "vessels_in_continuous_period": v.height,
    "patterns": pat.to_dicts(),
    "quantiles": {c: {str(q): float(v[c].quantile(q)) for q in (0.1, 0.5, 0.9)}
                  for c in ("n_days_cont", "span_days_cont", "active_share_cont", "n_runs_cont", "longest_run_days")},
    "only_before_continuous_period": int(pl.read_parquet(WORK_ROOT / "vessels.parquet")["n_days_cont"].is_null().sum()),
    "example_35_to_40_days": v.filter(pl.col("n_days_cont").is_between(35, 40)).select(
        pl.len().alias("vessels"), pl.col("span_days_cont").median().alias("median_span_days"),
        pl.col("n_runs_cont").median().alias("median_runs"), pl.col("longest_run_days").median().alias("median_longest_run"),
    ).to_dicts()[0],
}

fig, ax = plt.subplots(figsize=(8.6, 5))
colors = {"tek gün": ps.INK2, "kısa ve yoğun (≤60 gün aralık, günlerin ≥%50'si)": ps.ORANGE,
          "düzenli (aralığın ≥%30'u)": ps.BLUE, "ara (aralığın %10–30'u)": ps.AQUA,
          "seyrek ve dağınık (aralığın <%10'u)": ps.PURPLE}
for p, col in colors.items():
    s = v.filter(pl.col("pattern") == p)
    ax.scatter(s["span_days_cont"], s["n_days_cont"], s=9, alpha=0.6, color=col, label=f"{p}: {s.height}")
ax.plot([1, 900], [1, 900], color=ps.GRID, lw=1)
ax.set_xscale("log"); ax.set_yscale("log")
ax.set_xlabel("İlk ve son görüldüğü gün arası (gün, log)")
ax.set_ylabel("Görüldüğü gün sayısı (log)")
ax.legend(fontsize=7.5, loc="upper left")
ax.set_title("Gemiler kaç gün, ne kadar yayılmış bir aralıkta görülüyor?")
ps.save(fig, FIG, "a1_gemi_aktivite_deseni", "Kesintisiz dönem (2024-03-01 → 2026-07-19). Çizgi: aralıktaki her gün görülen gemi.")

# timeline of a few vessels with the same number of days but different patterns
lf = pl.scan_parquet(str(WORK_ROOT / "clean_10min" / "*" / "*.parquet")).filter(pl.col("timestamp").dt.date() >= start)
ex = v.filter(pl.col("n_days_cont").is_between(30, 40)).sort("active_share_cont")
pick = [ex.row(0, named=True)["mmsi"], ex.row(ex.height // 2, named=True)["mmsi"], ex.row(ex.height - 1, named=True)["mmsi"]]
days_ex = (lf.filter(pl.col("mmsi").is_in(pick)).select("mmsi", day=pl.col("timestamp").dt.date()).unique().collect())
fig, ax = plt.subplots(figsize=(8.6, 2.6))
for i, m in enumerate(pick):
    d = days_ex.filter(pl.col("mmsi") == m)["day"].to_numpy()
    ax.scatter(d, np.full(len(d), i), marker="|", s=120, color=[ps.PURPLE, ps.AQUA, ps.ORANGE][i])
ax.set_yticks(range(3), [f"gemi {i + 1} ({len(days_ex.filter(pl.col('mmsi') == m))} gün)" for i, m in enumerate(pick)])
ax.set_ylim(-0.6, 2.6)
ax.set_title("Aynı gün sayısı, farklı desen: üç örnek gemi")
ps.save(fig, FIG, "a2_ornek_gemi_zaman_cizelgesi")

# ---- b) seasons -------------------------------------------------------------------------------------------------------
rows = (lf.filter(USABLE)
          .select("mmsi", "timestamp", "lat", "lon", "sog", "nav_status", "depth_m")
          .with_columns(state_expr(cfg), region_expr(cfg), month=pl.col("timestamp").dt.month(),
                        day=pl.col("timestamp").dt.date())
          .collect())
n_days_per_month = (rows.select("day").unique().group_by(pl.col("day").dt.month().alias("month")).len()
                        .rename({"len": "calendar_days"}))
monthly = (rows.group_by("month").agg(vessel_days=pl.struct("mmsi", "day").n_unique(), points=pl.len(),
                                      fishing=(pl.col("state") == "avcılık").sum())
               .join(n_days_per_month, on="month").sort("month")
               .with_columns(vessels_per_day=pl.col("vessel_days") / pl.col("calendar_days"),
                             fishing_share=pl.col("fishing") / pl.col("points")))
reg_month = (rows.filter(pl.col("state") == "avcılık").group_by("month", "region").len()
                 .with_columns(share=pl.col("len") / pl.col("len").sum().over("month")).sort("month", "region"))
sandeel = in_window(*cfg["sandeel_window"])
bagis = in_window(*cfg["bagis_season"])
win = rows.with_columns(sandeel=sandeel, bagis=bagis)
windows = {}
for name in ("sandeel", "bagis"):
    g = win.group_by(name).agg(points=pl.len(), fishing=(pl.col("state") == "avcılık").sum(),
                               north_sea_fishing=((pl.col("state") == "avcılık") & (pl.col("region") == "Kuzey Denizi")).sum())
    windows[name] = {str(r[name]): {"points": r["points"], "fishing_share": r["fishing"] / r["points"],
                                    "north_sea_share_of_fishing": r["north_sea_fishing"] / max(r["fishing"], 1)}
                     for r in g.iter_rows(named=True)}

fig, ax1 = plt.subplots(figsize=(8.6, 4.4))
m = monthly["month"].to_numpy()
ax1.bar(m, monthly["vessels_per_day"], color=ps.BLUE, alpha=0.85, label="günde ortalama gemi")
ax1.set_ylabel("Günde ortalama gemi")
ax2 = ax1.twinx()
ax2.plot(m, monthly["fishing_share"] * 100, color=ps.ORANGE, marker="o", lw=2, label="avcılık noktası payı (%)")
ax2.set_ylabel("Avcılık payı (%)", color=ps.ORANGE)
ax2.grid(False); ax2.spines["right"].set_visible(True)
ax1.axvspan(3.5, 7.5, color=ps.AQUA, alpha=0.12)
ax1.text(5.5, ax1.get_ylim()[1] * 0.95, "kum balığı penceresi (1 Nis – 1 Ağu)", ha="center", fontsize=8, color=ps.AQUA)
ax1.set_xticks(range(1, 13), MONTHS)
ax1.set_title("Aylara göre faaliyet ve avcılık payı")
ps.save(fig, FIG, "s1_aylik_faaliyet", "Avcılık = beyan 'Engaged in fishing' VE hız 1,5–5 kn. Aylar 2024-03 → 2026-07 ortalaması.")

regs = [r["name"] for r in cfg["regions"]] + ["diğer"]
fig, ax = plt.subplots(figsize=(8.6, 4.4))
bottom = np.zeros(12)
for r, col in zip(regs, [ps.BLUE, ps.ORANGE, ps.AQUA, ps.PURPLE, ps.GRID]):
    s = reg_month.filter(pl.col("region") == r)
    vals = np.zeros(12)
    vals[s["month"].to_numpy() - 1] = s["share"].to_numpy() * 100
    ax.bar(range(1, 13), vals, bottom=bottom, color=col, label=r)
    bottom += vals
ax.set_xticks(range(1, 13), MONTHS)
ax.set_ylabel("Avcılık noktalarının yüzdesi")
ax.legend(fontsize=8, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.1))
ax.set_title("Avcılık hangi ayda hangi bölgede?")
ps.save(fig, FIG, "s2_bolge_ay")

SEASONS = {"Kış (Ara–Şub)": [12, 1, 2], "İlkbahar (Mar–May)": [3, 4, 5], "Yaz (Haz–Ağu)": [6, 7, 8], "Sonbahar (Eyl–Kas)": [9, 10, 11]}
fish = rows.filter(pl.col("state") == "avcılık")
lat_e = np.arange(53.5, 60.0001, 0.1)
lon_e = np.arange(0.0, 16.0001, 0.1 / np.cos(np.radians(56.5)))
fig, axes = plt.subplots(2, 2, figsize=(10, 7.6), sharex=True, sharey=True)
season_counts = {}
for ax, (name, ms) in zip(axes.ravel(), SEASONS.items()):
    s = fish.filter(pl.col("month").is_in(ms))
    nd = monthly.filter(pl.col("month").is_in(ms))["calendar_days"].sum()
    H, _, _ = np.histogram2d(s["lat"].to_numpy(), s["lon"].to_numpy(), [lat_e, lon_e])
    H = H / max(nd, 1)
    season_counts[name] = {"fishing_points": s.height, "calendar_days": int(nd)}
    ax.pcolormesh(lon_e, lat_e, np.ma.masked_less_equal(H, 0), cmap=ps.SEQ,
                  norm=LogNorm(vmin=0.01, vmax=max(H.max(), 0.02)))
    ax.set_title(name, fontsize=10)
    ax.set_aspect(1 / np.cos(np.radians(56.5)))
    ax.grid(False)
fig.suptitle("Avcılık noktaları mevsime göre (günde ortalama nokta, log renk)", fontweight="bold")
ps.save(fig, FIG, "s3_mevsim_haritalari")

# ---- c) depth -------------------------------------------------------------------------------------------------------
sea = rows.filter(pl.col("depth_m") < 0).with_columns(depth=-pl.col("depth_m"))
by_state = {s: {str(q): float(sea.filter(pl.col("state") == s)["depth"].quantile(q)) for q in (0.1, 0.5, 0.9)}
            for s in ("durma", "avcılık", "seyir")}
by_region = (sea.filter(pl.col("state") == "avcılık").group_by("region")
                .agg(points=pl.len(), median_depth=pl.col("depth").median()).sort("region").to_dicts())
by_month = (sea.filter(pl.col("state") == "avcılık").group_by("month")
               .agg(median_depth=pl.col("depth").median(), q90=pl.col("depth").quantile(0.9)).sort("month"))
shallow = {f"<{t} m": float((sea.filter(pl.col("state") == "avcılık")["depth"] < t).mean()) for t in (10, 20, 30)}
depth = {"by_state_quantiles_m": by_state, "fishing_by_region": by_region,
         "fishing_by_month": by_month.to_dicts(), "fishing_share_shallower_than": shallow,
         "points_on_positive_value": int((rows["depth_m"] >= 0).sum()), "points_without_tile": int(rows["depth_m"].is_null().sum())}

fig, ax = plt.subplots(figsize=(8.6, 4.4))
edges = np.arange(0, 301, 5)
for s, col in (("avcılık", ps.ORANGE), ("seyir", ps.BLUE), ("durma", ps.INK2)):
    h = np.histogram(sea.filter(pl.col("state") == s)["depth"].to_numpy(), edges)[0]
    ax.plot(edges[:-1] + 2.5, h / h.sum() * 100, color=col, lw=1.8, label=f"{s} (medyan {by_state[s]['0.5']:.0f} m)")
ax.set_xlabel("Deniz derinliği (m, EMODnet)")
ax.set_ylabel("Noktaların yüzdesi (5 m kutu)")
ax.legend()
ax.set_title("Gemi ne yaparken hangi derinlikte?")
ps.save(fig, FIG, "d1_derinlik_durum")

fig, ax = plt.subplots(figsize=(8.6, 3.8))
ax.plot(by_month["month"], by_month["median_depth"], color=ps.ORANGE, marker="o", lw=2, label="medyan")
ax.plot(by_month["month"], by_month["q90"], color=ps.ORANGE, ls="--", lw=1.2, label="%90'lık değer")
ax.set_xticks(range(1, 13), MONTHS)
ax.set_ylabel("Avcılık derinliği (m)")
ax.invert_yaxis()
ax.legend()
ax.set_title("Avcılık derinliği aylara göre değişiyor mu?")
ps.save(fig, FIG, "d2_derinlik_ay")

summary = {"activity": activity,
           "monthly": monthly.drop("fishing").to_dicts(), "fishing_region_by_month": reg_month.to_dicts(),
           "windows": windows, "season_maps": season_counts, "depth": depth,
           "state_shares": rows.group_by("state").len().with_columns(share=pl.col("len") / rows.height).to_dicts()}
(FIG / "summary_activity_season_depth.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, default=str),
                                                         encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("activity", "windows", "depth", "state_shares")}, indent=1,
                 ensure_ascii=False, default=str)[:6000])
print(monthly)
