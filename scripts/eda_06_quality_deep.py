"""EDA-02 step 1 - data quality in depth, on the raw data (systematic sample of days, see configs/eda_02.yaml).

  a) Missing-value PATTERNS: which columns are missing together (co-missingness), the most frequent combinations,
     and whether static fields are missing for a whole vessel-day (the provider copies them from static messages).
  b) Sentinel hypothesis: is the last message before a silence (>= silence_min) different from normal messages,
     e.g. an abnormally high speed written just before switching off?
  c) Duplicates in depth: same-second copies that differ only by rounding (from prep_02), and redundant columns.

Output: reports/figures/eda_02_deep/summary_quality.json and figures q1..q4.
"""
import json
from datetime import date, timedelta

import numpy as np
import polars as pl

from ais_eda import plotstyle as ps
from ais_eda.io import daily_path
from ais_eda.paths import WORK_ROOT, figure_dir, load_config
from ais_eda.validity import NAV_STATUS_NOT_DEFINED, ROT_SENTINEL_ABS

plt = ps.plt
cfg = load_config("eda_02")
FIG = figure_dir(cfg["run_id"])
COLS = cfg["missing_columns"]
STATIC = ["name", "callsign", "imo", "ship_type", "length", "width"]
start, end = date.fromisoformat(cfg["continuous_start"]), date.fromisoformat(cfg["continuous_end"])
days = [start + timedelta(days=i) for i in range(0, (end - start).days + 1, cfg["sample_every_n_days"])]
SOG_EDGES = np.append(np.arange(0, 30.5, 0.5), [1e9])
silence_s = cfg["silence_min"] * 60


def missing_flags(df: pl.DataFrame) -> pl.DataFrame:
    m = {c: pl.col(c).is_null() for c in COLS}
    m["heading"] = pl.col("heading").is_null() | (pl.col("heading") >= 360)
    m["rot"] = pl.col("rot").is_null() | (pl.col("rot").abs() >= ROT_SENTINEL_ABS)
    m["nav_status"] = pl.col("nav_status").is_null() | pl.col("nav_status").is_in(NAV_STATUS_NOT_DEFINED)
    return df.with_columns(**{f"m_{c}": e for c, e in m.items()}, moving=pl.col("sog") >= cfg["stopped_max_kn"])


patterns, static_mixed, static_vd = [], {c: 0 for c in STATIC}, 0
hist = {k: np.zeros(len(SOG_EDGES) - 1) for k in ("all", "before", "after")}
nav_before, nav_all = [], []
redund = {"rows": 0, "is_fishing_equals_nav": 0, "moving_both": 0, "cog_eq_heading": 0, "cog_heading_5deg": 0}

for d in days:
    df = missing_flags(pl.read_parquet(daily_path(d)))
    patterns.append(df.group_by("mobile_type", "moving", *[f"m_{c}" for c in COLS]).len())
    # static fields: missing for the whole vessel-day or only for part of it?
    vd = df.group_by("mmsi").agg(*[pl.col(f"m_{c}").mean().alias(c) for c in STATIC])
    static_vd += vd.height
    for c in STATIC:
        static_mixed[c] += int(((vd[c] > 0) & (vd[c] < 1)).sum())
    # silences: one row per (vessel, second), time to the next message of the same vessel
    u = (df.unique(["mmsi", "timestamp"], keep="first").sort("mmsi", "timestamp")
           .with_columns(dt_next=(pl.col("timestamp").shift(-1).over("mmsi") - pl.col("timestamp")).dt.total_seconds(),
                         dt_prev=(pl.col("timestamp") - pl.col("timestamp").shift(1).over("mmsi")).dt.total_seconds()))
    for key, frame in (("all", u), ("before", u.filter(pl.col("dt_next") >= silence_s)),
                       ("after", u.filter(pl.col("dt_prev") >= silence_s))):
        hist[key] += np.histogram(frame["sog"].to_numpy(), SOG_EDGES)[0]
    nav_before.append(u.filter(pl.col("dt_next") >= silence_s).group_by("nav_status").len())
    nav_all.append(u.group_by("nav_status").len())
    # redundant columns
    mv = u.filter(pl.col("moving") & pl.col("cog").is_not_null() & pl.col("heading").is_not_null()
                  & (pl.col("heading") < 360))
    diff = ((mv["cog"] - mv["heading"] + 180) % 360 - 180).abs()
    redund["rows"] += u.height
    redund["is_fishing_equals_nav"] += int((u["is_fishing"] == (u["nav_status"] == "Engaged in fishing")).sum())
    redund["moving_both"] += mv.height
    redund["cog_eq_heading"] += int((diff == 0).sum())
    redund["cog_heading_5deg"] += int((diff <= 5).sum())
    print(d, end=" ", flush=True)
print()

# ---- a) missing-value patterns --------------------------------------------------------------------------------------
P = pl.concat(patterns).group_by("mobile_type", "moving", *[f"m_{c}" for c in COLS]).agg(pl.col("len").sum())
N = int(P["len"].sum())
w = P["len"].to_numpy().astype(float)
M = np.column_stack([P[f"m_{c}"].to_numpy() for c in COLS]).astype(float)
miss_share = {c: float((M[:, i] * w).sum() / N) for i, c in enumerate(COLS)}
both = (M * w[:, None]).T @ M                                   # rows where col i AND col j are missing
cond = both / np.maximum(np.diag(both)[:, None], 1)              # P(j missing | i missing)
mean = (M * w[:, None]).sum(0) / N
cov = both / N - np.outer(mean, mean)
sd = np.sqrt(np.diag(cov))
phi = cov / np.maximum(np.outer(sd, sd), 1e-12)                  # correlation of the missing indicators

combo = (P.group_by(*[f"m_{c}" for c in COLS]).agg(pl.col("len").sum()).sort("len", descending=True)
          .with_columns(share=pl.col("len") / N))
top = []
for r in combo.head(10).iter_rows(named=True):
    top.append({"missing": [c for c in COLS if r[f"m_{c}"]] or ["(none)"], "rows": int(r["len"]),
                "share": float(r["share"])})


def share_by(key):
    g = P.group_by(key).agg(*[(pl.col(f"m_{c}").cast(pl.Float64) * pl.col("len")).sum().alias(c) for c in COLS],
                            pl.col("len").sum().alias("n"))
    return {str(r[key]): {c: float(r[c] / r["n"]) for c in COLS} for r in g.sort(key).iter_rows(named=True)}


# ---- c) near-duplicates (copies of the kept second, from prep_02) ---------------------------------------------------
dup = pl.read_parquet(WORK_ROOT / "prep_02" / "duplicates_per_row.parquet")
cp = dup.filter(pl.col("n_copies") > 1)
mp = cp.filter(pl.col("n_positions") > 1)
tol = cfg["rounding_tolerance_m"]
same_all = cp.filter((pl.col("n_positions") == 1) & (pl.col("n_sog") <= 1) & (pl.col("n_cog") <= 1)
                     & (pl.col("n_heading") <= 1) & (pl.col("n_nav_status") <= 1)).height

nav_b = pl.concat(nav_before).group_by("nav_status").agg(pl.col("len").sum())
nav_a = pl.concat(nav_all).group_by("nav_status").agg(pl.col("len").sum())
nav_cmp = (nav_a.join(nav_b, on="nav_status", how="left", suffix="_before").fill_null(0)
                .with_columns(share_all=pl.col("len") / pl.col("len").sum(),
                              share_before=pl.col("len_before") / pl.col("len_before").sum())
                .sort("len", descending=True))


def sog_summary(h):
    tot = h.sum()
    return {"messages": int(tot), "share_stopped_lt_0_5": float(h[0] / tot), "share_ge_30": float(h[-1] / tot),
            "share_ge_15": float(h[30:].sum() / tot)}


summary = {
    "sample_days": len(days), "rows": N,
    "missing": {
        "share_by_column": miss_share,
        "share_by_column_and_device": share_by("mobile_type"),
        "share_by_column_and_moving": share_by("moving"),
        "top_patterns": top,
        "phi_correlation": {a: {b: round(float(phi[i, j]), 3) for j, b in enumerate(COLS)} for i, a in enumerate(COLS)},
        "p_missing_given_missing": {a: {b: round(float(cond[i, j]), 3) for j, b in enumerate(COLS)} for i, a in enumerate(COLS)},
        "static_vessel_days": static_vd,
        "static_vessel_days_partly_missing": static_mixed,
    },
    "silence_test": {
        "silence_min": cfg["silence_min"],
        "all_messages": sog_summary(hist["all"]),
        "last_before_silence": sog_summary(hist["before"]),
        "first_after_silence": sog_summary(hist["after"]),
        "nav_status": [{"nav_status": r["nav_status"], "share_all": float(r["share_all"]),
                        "share_before_silence": float(r["share_before"])} for r in nav_cmp.head(8).iter_rows(named=True)],
    },
    "duplicates": {
        "kept_rows_with_copies": cp.height,
        "copies_identical_in_all_dynamic_fields": same_all,
        "copies_with_different_positions": mp.height,
        "of_which_within_rounding_tolerance": mp.filter(pl.col("max_dist_m") <= tol).height,
        "of_which_over_100_m": mp.filter(pl.col("max_dist_m") > 100).height,
        "rounding_tolerance_m": tol,
        "copies_with_different_sog": cp.filter(pl.col("n_sog") > 1).height,
        "copies_with_different_cog": cp.filter(pl.col("n_cog") > 1).height,
    },
    "redundant_columns": {
        "is_fishing_equals_nav_status_rule": redund["is_fishing_equals_nav"] / redund["rows"],
        "moving_rows_with_cog_and_heading": redund["moving_both"],
        "cog_equals_heading": redund["cog_eq_heading"] / max(redund["moving_both"], 1),
        "cog_heading_within_5_deg": redund["cog_heading_5deg"] / max(redund["moving_both"], 1),
    },
}
(FIG / "summary_quality.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

# ---- figures --------------------------------------------------------------------------------------------------------
LBL = {"cog": "rota (cog)", "heading": "pruva", "rot": "dönüş hızı", "nav_status": "seyir durumu", "name": "ad",
       "callsign": "çağrı işareti", "imo": "IMO", "ship_type": "gemi tipi", "length": "boy", "width": "genişlik"}
fig, ax = plt.subplots(figsize=(8.2, 6.4))
im = ax.imshow(cond * 100, cmap=ps.SEQ, vmin=0, vmax=100)
ax.set_xticks(range(len(COLS)), [LBL[c] for c in COLS], rotation=45, ha="right")
ax.set_yticks(range(len(COLS)), [f"{LBL[c]} ({miss_share[c]*100:.1f}% boş)" for c in COLS])
for i in range(len(COLS)):
    for j in range(len(COLS)):
        ax.text(j, i, f"{cond[i, j]*100:.0f}", ha="center", va="center", fontsize=7.5,
                color="white" if cond[i, j] > 0.6 else ps.INK)
ax.grid(False)
ax.set_xlabel("... bu sütunun da boş olma yüzdesi")
ax.set_ylabel("Bu sütun boşken ...")
ax.set_title("Eksik değerler birlikte mi görülüyor?")
fig.colorbar(im, ax=ax, shrink=0.7, label="%")
ps.save(fig, FIG, "q1_eksiklik_birlikte", f"Ham veri, {len(days)} günlük sistematik örneklem, {N:,} satır.".replace(",", "."))

fig, ax = plt.subplots(figsize=(9, 4.2))
labels = [" + ".join(LBL.get(c, c) for c in t["missing"]) if t["missing"] != ["(none)"] else "hiçbiri boş değil"
          for t in top[:8]]
ax.barh(range(len(labels))[::-1], [t["share"] * 100 for t in top[:8]], color=ps.BLUE)
ax.set_yticks(range(len(labels))[::-1], labels, fontsize=8.5)
for i, t in enumerate(top[:8]):
    ax.text(t["share"] * 100 + 0.5, len(labels) - 1 - i, f"%{t['share']*100:.1f}", va="center", fontsize=8)
ax.set_xlabel("Satırların yüzdesi")
ax.set_title("En sık eksiklik birleşimleri")
ps.save(fig, FIG, "q2_eksiklik_desenleri")

fig, ax = plt.subplots(figsize=(8.5, 4.2))
centers = SOG_EDGES[:-2] + 0.25
for key, col, lab in (("all", ps.INK2, "tüm mesajlar"), ("before", ps.ORANGE, f"sessizlikten (≥{cfg['silence_min']} dk) önceki son mesaj"),
                      ("after", ps.BLUE, "sessizlikten sonraki ilk mesaj")):
    h = hist[key] / hist[key].sum() * 100
    ax.plot(centers, h[:-1], color=col, lw=1.8, label=lab)
ax.set_xlabel("Bildirilen hız, SOG (knot)")
ax.set_ylabel("Mesajların yüzdesi (0,5 kn kutu)")
ax.set_xlim(0, 20)
ax.legend()
ax.set_title("Kapanmadan önceki son mesajın hızı farklı mı?")
ps.save(fig, FIG, "q3_sessizlik_oncesi_hiz")

fig, ax = plt.subplots(figsize=(8.5, 4.2))
x = np.sort(mp["max_dist_m"].to_numpy())
ax.plot(x, np.arange(1, len(x) + 1) / len(x) * 100, color=ps.BLUE, lw=1.8)
ax.set_xscale("log")
for v, lab in ((tol, f"{tol:g} m: yuvarlama sınırı"), (100, "100 m: çelişki eşiği")):
    ax.axvline(v, color=ps.ORANGE, lw=1, ls="--")
    ax.text(v * 1.1, 8, lab, color=ps.ORANGE, fontsize=8)
ax.set_xlabel("Aynı saniyedeki kopyalar arasındaki en büyük mesafe (m, log)")
ax.set_ylabel("Birikimli yüzde")
ax.set_title("Farklı konum veren kopyalar ne kadar farklı?")
ps.save(fig, FIG, "q4_kopya_mesafesi", f"{mp.height:,} satır (kopyaları farklı konum veren seyreltilmiş satırlar).".replace(",", "."))
print(json.dumps({k: summary[k] for k in ("duplicates", "redundant_columns")}, indent=1))
print(json.dumps(summary["silence_test"], indent=1)[:1500])
print(json.dumps(top[:6], ensure_ascii=False))
print({c: round(v, 4) for c, v in miss_share.items()})
print(static_mixed, static_vd)
