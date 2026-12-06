"""EDA-02 step 4 - stops, ports, repeated routes and traffic density, on the clean layer (continuous period).

  a) Stops: runs of >= stop_min_points consecutive points below stopped_max_kn (neighbours <= 30 min apart, not frozen).
  b) Stop places: a stop is a "port" stop when its median EMODnet value is >= port_min_elevation_m (harbour basins
     read as land or very shallow), otherwise an "offshore stop" (anchoring / drifting / waiting at sea). Each kind
     is snapped to a stop_grid_deg grid and connected cells holding >= stop_cell_min_stops stops form a cluster.
     Seasonal use per month.
  c) Trips and repeated routes: consecutive port stops of a vessel give a trip (port A -> port B). How often does a
     vessel repeat a port pair it used before, and which pairs dominate?
  d) Traffic density: distinct vessel-days per grid cell (all states), and steaming-only lanes.
Output: reports/figures/eda_02_deep/summary_stops_routes.json and figures r1..r4.
"""
import json
from collections import deque

import numpy as np
import polars as pl
from matplotlib.colors import LogNorm
from pyproj import Geod

from ais_eda import plotstyle as ps
from ais_eda.features import USABLE, state_expr
from ais_eda.paths import WORK_ROOT, figure_dir, load_config

plt = ps.plt
cfg = load_config("eda_02")
FIG = figure_dir(cfg["run_id"])
GEOD = Geod(ellps="WGS84")
sg = cfg["stop_grid_deg"]

rows = (pl.scan_parquet(str(WORK_ROOT / "clean_10min" / "*" / "*.parquet"))
          .filter(USABLE & (pl.col("timestamp").dt.date() >= pl.lit(cfg["continuous_start"]).str.to_date()))
          .select("mmsi", "timestamp", "lat", "lon", "sog", "nav_status", "depth_m")
          .sort("mmsi", "timestamp")
          .with_columns(state_expr(cfg), day=pl.col("timestamp").dt.date())
          .collect())

# ---- a) stops ---------------------------------------------------------------------------------------------------------
stopped = pl.col("sog") < cfg["stopped_max_kn"]
gap_ok = ((pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_minutes() <= 30).fill_null(False)
r = rows.with_columns(stopped=stopped, link=gap_ok)
r = r.with_columns(new=(~pl.col("stopped") | ~pl.col("link") | ~pl.col("stopped").shift(1).over("mmsi").fill_null(False)))
r = r.with_columns(run=pl.col("new").cum_sum())
stops = (r.filter(pl.col("stopped")).group_by("mmsi", "run")
          .agg(start=pl.col("timestamp").min(), end=pl.col("timestamp").max(), n=pl.len(),
               lat=pl.col("lat").median(), lon=pl.col("lon").median(), elev=pl.col("depth_m").median())
          .filter(pl.col("n") >= cfg["stop_min_points"])
          .with_columns(hours=(pl.col("end") - pl.col("start")).dt.total_minutes() / 60,
                        cy=(pl.col("lat") / sg).floor().cast(pl.Int32), cx=(pl.col("lon") / sg).floor().cast(pl.Int32))
          .sort("mmsi", "start"))

# ---- b) clusters of stop cells (8-connected), ports and offshore stops kept apart -----------------------------------------
# Each stop is first typed by its own EMODnet value, then each type is clustered on its own; only cells with
# >= stop_cell_min_stops stops take part, so a thin carpet of drifting stops cannot chain distant harbours together.
stops = stops.with_columns(kind=pl.when(pl.col("elev") >= cfg["port_min_elevation_m"]).then(pl.lit("liman"))
                                  .otherwise(pl.lit("açık deniz durağı")))


def clusters(cellset, start):
    label, k = {}, start
    for c in sorted(cellset):
        if c in label:
            continue
        k += 1
        q = deque([c]); label[c] = k
        while q:
            y, x = q.popleft()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    nb = (y + dy, x + dx)
                    if nb in cellset and nb not in label:
                        label[nb] = k; q.append(nb)
    return label, k


cells = stops.group_by("kind", "cy", "cx").len().filter(pl.col("len") >= cfg["stop_cell_min_stops"])
parts, k = [], 0
for kind in ("liman", "açık deniz durağı"):
    cs = {(a, b) for a, b in cells.filter(pl.col("kind") == kind).select("cy", "cx").iter_rows()}
    label, k = clusters(cs, k)
    parts.append(pl.DataFrame({"kind": [kind] * len(label), "cy": [c[0] for c in label], "cx": [c[1] for c in label],
                               "cluster": list(label.values())},
                              schema={"kind": pl.Utf8, "cy": pl.Int32, "cx": pl.Int32, "cluster": pl.Int64}))
stops = stops.join(pl.concat(parts), on=["kind", "cy", "cx"], how="left")
isolated_share = float(stops["cluster"].is_null().mean())
clustered = stops.filter(pl.col("cluster").is_not_null())
cl = (clustered.group_by("cluster", "kind")
           .agg(stops=pl.len(), vessels=pl.col("mmsi").n_unique(), lat=pl.col("lat").median(), lon=pl.col("lon").median(),
                lat_span=pl.col("lat").max() - pl.col("lat").min(), lon_span=pl.col("lon").max() - pl.col("lon").min(),
                elev=pl.col("elev").median(), hours_median=pl.col("hours").median())
           .sort("stops", descending=True))
ports = cfg["known_ports_unverified"]


def name_of(lat, lon):
    best, dist = None, cfg["label_radius_km"] * 1000
    for p in ports:
        d = GEOD.inv(lon, lat, p["lon"], p["lat"])[2]
        if d <= dist:
            best, dist = p["name"], d
    return best


cl = cl.with_columns(label=pl.Series([name_of(a, b) for a, b in cl.select("lat", "lon").iter_rows()], dtype=pl.Utf8))
season = (stops.with_columns(month=pl.col("start").dt.month()).group_by("month", "kind").len()
               .with_columns(share=pl.col("len") / pl.col("len").sum().over("month")).sort("month", "kind"))

# ---- c) trips between ports and repeated routes -------------------------------------------------------------------------
ps_ = clustered.filter(pl.col("kind") == "liman").sort("mmsi", "start")
trips = (ps_.with_columns(to=pl.col("cluster").shift(-1).over("mmsi"), arrive=pl.col("start").shift(-1).over("mmsi"))
            .filter(pl.col("to").is_not_null() & (pl.col("to") != pl.col("cluster")))
            .select("mmsi", frm=pl.col("cluster"), to=pl.col("to"), depart=pl.col("end"), arrive=pl.col("arrive"))
            .with_columns(days=(pl.col("arrive") - pl.col("depart")).dt.total_hours() / 24)
            .filter(pl.col("days") <= 30))                           # longer: probably a coverage gap, not one trip
trips = trips.with_columns(pair=pl.concat_str([pl.min_horizontal("frm", "to"), pl.max_horizontal("frm", "to")], separator="-"))
trips = trips.sort("mmsi", "depart").with_columns(repeat=pl.int_range(pl.len()).over("mmsi", "pair") > 0)
per_vessel = trips.group_by("mmsi").agg(trips=pl.len(), pairs=pl.col("pair").n_unique(),
                                        top_pair_share=pl.col("pair").value_counts().struct.field("count").max() / pl.len())
top_pairs = (trips.group_by("pair").agg(trips=pl.len(), vessels=pl.col("mmsi").n_unique()).sort("trips", descending=True)
                  .head(10))
cname = {r["cluster"]: (r["label"] or f"{r['lat']:.2f}° K, {r['lon']:.2f}° D".replace(".", ","))  # Turkish decimals
         for r in cl.iter_rows(named=True)}
top_pairs = top_pairs.with_columns(route=pl.col("pair").map_elements(
    lambda s: " ↔ ".join(cname[int(x)] for x in s.split("-")), return_dtype=pl.Utf8))
same_port = (ps_.with_columns(to=pl.col("cluster").shift(-1).over("mmsi")).filter(pl.col("to").is_not_null())
                .select((pl.col("to") == pl.col("cluster")).mean()).item())

# ---- d) traffic density ------------------------------------------------------------------------------------------------
g = cfg["grid_deg"]
lat_e = np.arange(53.5, 60.0001, g)
lon_e = np.arange(0.0, 16.0001, g / np.cos(np.radians(56.5)))
vd = rows.select("mmsi", "day", "lat", "lon", "state")
ndays = rows["day"].n_unique()
cellv = (vd.with_columns(iy=((pl.col("lat") - 53.5) / g).floor().cast(pl.Int32),
                         ix=(pl.col("lon") / (g / np.cos(np.radians(56.5)))).floor().cast(pl.Int32))
           .filter(pl.col("iy").is_between(0, len(lat_e) - 2) & pl.col("ix").is_between(0, len(lon_e) - 2)))
dens = cellv.group_by("iy", "ix").agg(vd=pl.struct("mmsi", "day").n_unique())
lanes = cellv.filter(pl.col("state") == "seyir").group_by("iy", "ix").agg(vd=pl.struct("mmsi", "day").n_unique())


def grid(df):
    H = np.zeros((len(lat_e) - 1, len(lon_e) - 1))
    H[df["iy"].to_numpy(), df["ix"].to_numpy()] = df["vd"].to_numpy() / ndays
    return H


Hd, Hl = grid(dens), grid(lanes)
busy = dens.sort("vd", descending=True).head(5).with_columns(
    lat=53.5 + (pl.col("iy") + 0.5) * g, lon=(pl.col("ix") + 0.5) * g / np.cos(np.radians(56.5)),
    vessels_per_day=pl.col("vd") / ndays)

summary = {
    "stops": {"count": stops.height, "vessels": stops["mmsi"].n_unique(),
              "hours_quantiles": {str(q): float(stops["hours"].quantile(q)) for q in (0.1, 0.5, 0.9)},
              "share_in_ports": float((stops["kind"] == "liman").mean()),
              "share_in_sparse_cells_not_clustered": isolated_share},
    "clusters": {"count": cl.height, "ports": int((cl["kind"] == "liman").sum()),
                 "offshore": int((cl["kind"] != "liman").sum()),
                 "largest_span_deg": {"lat": float(cl["lat_span"].max()), "lon": float(cl["lon_span"].max())},
                 "top": cl.head(12).select("label", "kind", "stops", "vessels", "lat", "lon", "lat_span", "lon_span", "elev",
                                           "hours_median").to_dicts()},
    "offshore_stop_share_by_month": season.filter(pl.col("kind") != "liman").select("month", "share").to_dicts(),
    "trips": {"count": trips.height, "vessels": trips["mmsi"].n_unique(),
              "share_repeating_an_earlier_pair_of_same_vessel": float(trips["repeat"].mean()),
              "vessel_median_distinct_pairs": float(per_vessel["pairs"].median()),
              "vessel_median_top_pair_share": float(per_vessel["top_pair_share"].median()),
              "share_consecutive_port_stops_in_same_port": float(same_port),
              "duration_days_quantiles": {str(q): float(trips["days"].quantile(q)) for q in (0.1, 0.5, 0.9)},
              "top_pairs": top_pairs.select("route", "trips", "vessels").to_dicts()},
    "traffic": {"days": ndays, "busiest_cells": busy.select("lat", "lon", "vessels_per_day").to_dicts()},
}
(FIG / "summary_stops_routes.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
print(json.dumps(summary, indent=1, ensure_ascii=False)[:7000])

# ---- figures ------------------------------------------------------------------------------------------------------------
asp = 1 / np.cos(np.radians(56.5))
fig, ax = plt.subplots(figsize=(9.5, 7))
for kind, col in (("liman", ps.ORANGE), ("açık deniz durağı", ps.BLUE)):
    s = cl.filter(pl.col("kind") == kind)
    ax.scatter(s["lon"], s["lat"], s=np.clip(s["stops"].to_numpy() / 15, 3, 400), color=col, alpha=0.55,
               label=f"{kind} ({s.height} küme)", edgecolors="none")
for rr in cl.head(12).iter_rows(named=True):
    if rr["label"]:
        ax.text(rr["lon"] + 0.08, rr["lat"] + 0.04, rr["label"], fontsize=8, color=ps.INK)
ax.set_xlim(0, 16); ax.set_ylim(53.5, 60)
ax.set_aspect(asp)
ax.legend(loc="upper left", fontsize=8)
ax.set_title("Duraklar: limanlar ve açık deniz durakları")
ps.save(fig, FIG, "r1_duraklar", "Daire büyüklüğü: durak sayısı. Liman adları yaklaşık koordinatla eşleştirildi (doğrulanmadı).")

fig, ax = plt.subplots(figsize=(8.6, 3.8))
off = season.filter(pl.col("kind") != "liman")
ax.bar(off["month"], off["share"] * 100, color=ps.BLUE)
ax.set_xticks(range(1, 13), ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"])
ax.set_ylabel("Durakların yüzdesi")
ax.set_title("Açık deniz duraklarının aylara göre payı")
ps.save(fig, FIG, "r2_acik_deniz_durak_ay")

fig, axes = plt.subplots(1, 2, figsize=(12, 4.3), sharey=True)
for ax, H, title in ((axes[0], Hd, "Tüm hareketler"), (axes[1], Hl, "Yalnız seyir (≥6 kn): geçiş hatları")):
    m = ax.pcolormesh(lon_e, lat_e, np.ma.masked_less_equal(H, 0), cmap=ps.SEQ, norm=LogNorm(vmin=0.005, vmax=max(Hd.max(), 0.01)))
    ax.set_aspect(asp); ax.grid(False); ax.set_title(title, fontsize=10)
fig.colorbar(m, ax=axes, shrink=0.8, label="günde ortalama gemi (log)")
fig.suptitle("Trafik yoğunluğu: bir hücreden günde kaç farklı gemi geçiyor?", fontweight="bold")
fig.savefig(FIG / "r3_trafik_yogunlugu.png", bbox_inches="tight"); plt.close(fig); print("saved r3_trafik_yogunlugu")

fig, ax = plt.subplots(figsize=(8.6, 4))
tp = top_pairs.head(8)
ax.barh(range(tp.height)[::-1], tp["trips"], color=ps.ORANGE)
ax.set_yticks(range(tp.height)[::-1], tp["route"], fontsize=8.5)
ax.set_xlabel("Sefer sayısı")
ax.set_title("En sık tekrarlanan liman çiftleri")
ps.save(fig, FIG, "r4_rotalar", "Sefer: iki farklı limanda ardışık durak (≤30 gün). Yön birleştirildi (A↔B).")
