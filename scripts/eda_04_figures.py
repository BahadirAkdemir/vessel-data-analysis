"""EDA step 4 - figures for the EDA-01 report, readable without AIS background.

Reads only the small summary tables written by steps 1-3 (never the raw data), so it runs in seconds.
Each figure answers one plain-language question, written as its title.

Output: reports/figures/eda_01/*.png
"""
import numpy as np
import polars as pl
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, LogNorm

from ais_eda.paths import figure_dir, load_config, work_dir

cfg = load_config("eda_01")
FIG = figure_dir(cfg["run_id"])
W1, W2, W3 = work_dir("eda_01"), work_dir("eda_02"), work_dir("eda_03")

# Reference palette (dataviz skill, light mode)
BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
SEQ = LinearSegmentedColormap.from_list("seq_blue", ["#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"])

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "bold",
    "axes.edgecolor": INK2, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 150,
})


def save(fig, name, note=None):
    if note:
        fig.text(0.01, 0.005, note, fontsize=8, color=INK2, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.03 if note else 0, 1, 1))
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight")
    plt.close(fig)
    print("saved", name)


def fmt_int(x):
    return f"{x:,.0f}".replace(",", ".")


# ---------- 1. Coverage by year: which years are usable? ------------------------------------
inv = pl.read_parquet(W1 / "inventory.parquet")
by_year = inv.group_by("year").agg(pl.col("vessels_kept").sum().alias("vd"), pl.len().alias("files")).sort("year")
years = list(range(2006, 2027))
vd = dict(zip(by_year["year"], by_year["vd"]))
files = dict(zip(by_year["year"], by_year["files"]))
fig, ax = plt.subplots(figsize=(9, 3.8))
colors = [BLUE if files.get(y, 0) > 12 else "#9ec5f4" for y in years]
ax.bar([str(y) for y in years], [vd.get(y, 0) for y in years], color=colors, width=0.7)
ax.set_yscale("log")
ax.set_ylabel("gemi-gün sayısı (log ölçek)")
ax.set_title("Hangi yıllarda veri var? Asıl veri 2024-03'ten sonra")
ax.set_ylim(50, 400000)
for y in (2013, 2014, 2015):
    ax.text(str(y), 70, "yok", ha="center", color=INK2, fontsize=8)
ax.text("2009", 4000, "Ayda yalnız 1 gün", color=INK2, ha="center")
ax.text("2025", 120000, "Her gün", color=INK2, ha="center")
plt.setp(ax.get_xticklabels(), rotation=45)
save(fig, "01_kapsam_yillara_gore",
     "Gemi-gün = bir geminin bir gündeki kaydı. 2016'da tek dosya var. Kaynak: dosya üst verisi + _manifest.tsv")

# ---------- 2. Daily vessels over the continuous period: seasonality --------------------------
pd_ = pl.read_parquet(W2 / "per_day.parquet").filter(pl.col("day") >= pl.date(2024, 3, 1))
pd_ = pd_.with_columns(v7=pl.col("vessels").rolling_mean(7, center=True))
fig, ax = plt.subplots(figsize=(9, 3.6))
ax.plot(pd_["day"], pd_["vessels"], color="#9ec5f4", linewidth=0.8, label="günlük")
ax.plot(pd_["day"], pd_["v7"], color=BLUE, linewidth=2, label="7 günlük ortalama")
ax.set_ylabel("o gün kayıtlı gemi sayısı")
ax.set_title("Her gün kaç balıkçı gemisi var? Mevsime ve haftanın gününe göre değişiyor")
ax.legend(loc="upper left")
ax.set_ylim(0)
save(fig, "02_gunluk_gemi_sayisi", "Dönem: 2024-03-01 → 2026-07-19 (871 gün, kesintisiz). Kaynak: tüm veri, DuckDB")

# ---------- 3. Categorical columns ------------------------------------------------------------
def bar_counts(col, title, name, top=8, note=None, labels=None):
    df = pl.read_parquet(W2 / f"counts_{col}.parquet").with_columns(
        value=pl.col("value").cast(pl.Utf8).fill_null("(boş)"))
    if df.height > top:
        rest = df[top:]["n"].sum()
        df = pl.concat([df[:top], pl.DataFrame({"value": ["diğer"], "n": [rest]},
                                                schema_overrides={"n": df["n"].dtype})])
    df = df.reverse()
    total = df["n"].sum()
    fig, ax = plt.subplots(figsize=(8, 0.45 * df.height + 1.2))
    vals = [labels.get(v, v) if labels else v for v in df["value"]]
    ax.barh(vals, df["n"] / 1e6, color=BLUE, height=0.65)
    for i, n in enumerate(df["n"]):
        ax.text(n / 1e6, i, "  %" + f"{100 * n / total:.1f}".replace(".", ","), va="center", color=INK2, fontsize=9)
    ax.set_xlabel("milyon satır (mesaj)")
    ax.set_title(title)
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, df["n"].max() / 1e6 * 1.18)
    save(fig, name, note)


bar_counts("nav_status", "Gemiler ne yaptıklarını beyan ediyor? (nav_status)", "03_nav_status",
           note="Mürettebat elle girer; güncellenmeyebilir. Tüm 1,33 milyar satır.")
bar_counts("mobile_type", "Cihaz sınıfı: Class A mı, Class B mi? (mobile_type)", "04_mobile_type",
           note="Class A: büyük gemiler, sık mesaj. Class B: küçük tekneler, seyrek mesaj.")
bar_counts("ship_type", "Gemi tipi beyanı (ship_type)", "05_ship_type",
           note="Veri yalnızca balıkçı gemilerinden seçildi; 'Fishing' dışındaki tipler beyan hatası olabilir.")

# ---------- 4. Map: where are the messages / where is fishing declared? -----------------------
h = np.load(W3 / "hist.npz")
ext = [h["LON_EDGES"][0], h["LON_EDGES"][-1], h["LAT_EDGES"][0], h["LAT_EDGES"][-1]]
# Two disjoint sets (declared fishing vs not), drawn on ONE shared colour scale so colours are comparable.
grids = {"nofish": h["grid_all"] - h["grid_fish"], "fish": h["grid_fish"]}
norm = LogNorm(vmin=1, vmax=max(g.max() for g in grids.values()))
fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True)
for ax, key, t in [(axes[0], "nofish", "Avcılık beyanı OLMAYAN mesajlar"),
                   (axes[1], "fish", "Avcılık beyanı OLAN mesajlar")]:
    g = np.where(grids[key] > 0, grids[key], np.nan)
    im = ax.imshow(g, origin="lower", extent=ext, cmap=SEQ, norm=norm,
                   aspect=1 / np.cos(np.radians(56.5)), interpolation="nearest")
    ax.set_title(t)
    ax.set_xlabel("boylam (°D)")
    ax.grid(False)
axes[0].set_ylabel("enlem (°K)")
cb = fig.colorbar(im, ax=axes, shrink=0.8, pad=0.01)
cb.set_label("hücredeki mesaj sayısı (log)")
fig.suptitle("Gemiler nerede? Kıyı şeridi, veriden kendiliğinden ortaya çıkıyor", fontweight="bold")
fig.text(0.01, 0.01, "Hücre ≈ 3 km × 5,5 km. İki harita aynı renk ölçeğinde. Örneklem: her 7. gün (125 gün). "
         "Yinelenenler ayıklandı. Boş = mesaj yok.",
         fontsize=8, color=INK2)
fig.savefig(FIG / "06_harita_yogunluk.png", bbox_inches="tight")
plt.close(fig)
print("saved 06_harita_yogunluk")

# ---------- 5. Speed: fishing vs not -----------------------------------------------------------
# SOG is reported in 0.1 kn steps. The stored 0.25 kn bins hold 2 or 3 such steps alternately, which
# draws fake zig-zags; merging pairs gives 0.5 kn bins that hold exactly 5 steps each.
e = h["SOG_EDGES"][::2]
c = (e[:-1] + e[1:]) / 2
fig, ax = plt.subplots(figsize=(9, 3.8))
for key, col, lab in [("sog_nofish", BLUE, "avcılık beyanı YOK"), ("sog_fish", ORANGE, "avcılık beyanı VAR")]:
    hh = h[key][: 2 * (len(h[key]) // 2)].reshape(-1, 2).sum(axis=1)
    y = hh / hh.sum() * 100
    ax.plot(c, y, color=col, linewidth=2, label=lab)
ax.axvspan(0.5, 5, color=AQUA, alpha=0.08)
ax.text(2.75, ax.get_ylim()[1] * 0.92, "tipik trol\nhızı 0,5–5 kn", ha="center", color=INK2, fontsize=8)
ax.set_xlim(0, 16)
ax.set_xlabel("yere göre hız, SOG (knot)   1 knot = 1,852 km/sa")
ax.set_ylabel("mesajların yüzdesi (%)")
ax.set_title("Hız dağılımı: avcılık beyanı olan ve olmayan mesajlar birbirine çok benziyor")
ax.legend()
save(fig, "07_hiz_dagilimi",
     "0,5 knot'lık aralıklar. Her eğri kendi içinde %100'e normalize. Yinelenen kayıtlar dahil. Örneklem: her 7. gün.")

# ---------- 6. Time between messages ---------------------------------------------------------
# Shown as a CUMULATIVE curve: timestamps are whole seconds, so a plain log-binned histogram shows
# fake saw-teeth (some log bins contain no whole second). The cumulative curve has no such artefact.
e = h["DT_EDGES"]
fig, ax = plt.subplots(figsize=(9, 3.8))
for key, col, lab in [("dt_A", BLUE, "Class A"), ("dt_B", ORANGE, "Class B")]:
    cum = np.cumsum(h[key]) / h[key].sum() * 100
    ax.plot(e[1:], cum, color=col, linewidth=2, label=lab)
ax.set_xscale("log")
ax.set_ylim(0, 101)
for x, t in [(10, "10 s"), (60, "1 dk"), (600, "10 dk\n(BAGİS)"), (3600, "1 sa"), (6 * 3600, "6 sa")]:
    ax.axvline(x, color=GRID, linewidth=1, zorder=0)
    ax.text(x, 3, t, ha="center", va="bottom", fontsize=8, color=INK2,
            bbox=dict(facecolor=SURFACE, edgecolor="none", pad=1))
ax.set_xlabel("aynı geminin iki ardışık mesajı arasındaki süre (saniye, log ölçek)")
ax.set_ylabel("bu süreden KISA aralıkların yüzdesi (%)")
ax.set_title("Mesajlar ne sıklıkla geliyor? Class A'da %90'ı 20 saniyeden kısa")
ax.legend(loc="center right")
save(fig, "08_mesaj_araligi",
     "Birikimli dağılım: eğrinin her noktası 'aralıkların yüzde kaçı bu süreden kısa?' sorusunu cevaplar. "
     "Δt = 0 olan yinelenenler hariç. Örneklem: her 7. gün.")

# ---------- 7. Gap classes --------------------------------------------------------------------
import json
dist = json.loads((FIG / "summary_distributions.json").read_text(encoding="utf-8"))
gc = dist["gap_counts"]
names = [k for k in gc if k != "<10 dk"]
allg = [gc[k]["all"] for k in names]
fishg = [gc[k]["fishing_before"] for k in names]
fig, ax = plt.subplots(figsize=(9, 3.8))
x = np.arange(len(names))
ax.bar(x - 0.18, allg, 0.36, color=BLUE, label="tüm kesintiler")
ax.bar(x + 0.18, fishg, 0.36, color=ORANGE, label="kesinti öncesi avcılık beyanı var")
for i, (a, f) in enumerate(zip(allg, fishg)):
    ax.text(i - 0.18, a, fmt_int(a), ha="center", va="bottom", fontsize=8, color=INK2)
ax.set_xticks(x, [n.replace(" ", "\n", 1) for n in names])
ax.set_ylabel("kesinti sayısı")
ax.set_title("Doğal kesintiler (≥10 dk sessizlik) hangi süre sınıfında?")
ax.legend()
save(fig, "09_kesinti_siniflari",
     "Sınıflar yontem.docx'ten; 30–40 ve 110–120 dk orada tanımsız. Yalnız gün içi kesintiler. Örneklem: her 7. gün.")

# ---------- 8. Balance across vessels ---------------------------------------------------------
pv = pl.read_parquet(W2 / "per_vessel.parquet").sort("rows", descending=True)
share = np.cumsum(pv["rows"].to_numpy()) / pv["rows"].sum() * 100
xs = np.arange(1, pv.height + 1) / pv.height * 100
fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
ax = axes[0]
ax.plot(xs, share, color=BLUE, linewidth=2)
ax.plot([0, 100], [0, 100], color=GRID, linewidth=1, linestyle="--")
for p in (10, 20):
    k = int(pv.height * p / 100)
    ax.plot(p, share[k - 1], "o", color=BLUE, markersize=5)
    ax.annotate(f"en çok mesajlı %{p} gemi\n→ verinin %{share[k - 1]:.0f}'i", (p, share[k - 1]),
                xytext=(p + 12, share[k - 1] - 22), fontsize=8, color=INK2,
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.6))
ax.set_xlabel("gemiler (%) — en çok mesajlıdan en aza")
ax.set_ylabel("toplam mesajların birikimli yüzdesi")
ax.set_title("Veri gemiler arasında dengeli mi?")
ax = axes[1]
d = pv["days"].to_numpy()
bins = [1, 2, 6, 31, 101, 301, 1000]
cnt = np.histogram(d, bins)[0]
lab = ["1 gün", "2–5", "6–30", "31–100", "101–300", "300+"]
ax.bar(lab, cnt, color=BLUE, width=0.65)
for i, n in enumerate(cnt):
    ax.text(i, n, fmt_int(n), ha="center", va="bottom", fontsize=8, color=INK2)
ax.set_xlabel("geminin veride göründüğü gün sayısı")
ax.set_ylabel("gemi sayısı")
ax.set_title("Bir gemi kaç gün görünüyor?")
ax.grid(axis="x", visible=False)
save(fig, "10_gemi_dengesi", f"Toplam {fmt_int(pv.height)} farklı MMSI. Kaynak: tüm veri.")

# ---------- 9. Vessel length ------------------------------------------------------------------
ln = pv.filter(pl.col("length").is_not_null() & (pl.col("length") > 0))["length"].to_numpy()
fig, ax = plt.subplots(figsize=(9, 3.6))
ax.hist(np.clip(ln, 0, 100), bins=np.arange(0, 102, 2), color=BLUE, rwidth=0.9)
ax.axvline(12, color=ORANGE, linewidth=1.5)
ax.text(12.5, ax.get_ylim()[1] * 0.9, "12 m: BAGİS sınırı", color=INK2, fontsize=8)
ax.set_xlabel("gemi boyu (m) — 100 m üstü 100'e kırpıldı")
ax.set_ylabel("gemi sayısı")
ax.set_title("Gemiler ne büyüklükte?")
ax.grid(axis="x", visible=False)
save(fig, "11_gemi_boyu",
     f"Boy bilgisi olan {fmt_int(len(ln))} / {fmt_int(pv.height)} gemi (her geminin medyan boyu).")

# ---------- 10. Hour of day: messages and gaps ------------------------------------------------
hr = h["hour_rows"] / h["hour_rows"].sum() * 100
hg = h["hour_gaps"] / h["hour_gaps"].sum() * 100
fig, ax = plt.subplots(figsize=(9, 3.6))
ax.plot(range(24), hr, color=BLUE, linewidth=2, marker="o", markersize=4, label="mesajlar")
ax.plot(range(24), hg, color=ORANGE, linewidth=2, marker="o", markersize=4, label="≥10 dk kesintinin bittiği saat (sinyal geri geldi)")
ax.set_xticks(range(0, 24, 2))
ax.set_xlabel("saat (UTC; Danimarka yerel saati = UTC+1 / yazın +2)")
ax.set_ylabel("günlük toplamın yüzdesi (%)")
ax.set_title("Mesajlar gün içinde neredeyse eşit dağılıyor")
ax.legend()
save(fig, "12_saat_dagilimi", "00–03 UTC'deki kesinti düşüşü yapay: yalnız gün içi kesintiler sayıldı; gece yarısından önce başlayanlar görünmüyor. Örneklem: her 7. gün.")

# ---------- 11. Implied speed (data quality) --------------------------------------------------
e = h["SPD_EDGES"]
c = np.sqrt(e[:-1] * e[1:])
fig, ax = plt.subplots(figsize=(9, 3.6))
ax.plot(c, h["implied_speed"], color=BLUE, linewidth=2)
ax.set_xscale("log"); ax.set_yscale("log")
ax.axvline(50, color=ORANGE, linewidth=1.5)
ax.text(60, 2e5, "50 knot:\nbalıkçı gemisi\nbu hıza çıkamaz", fontsize=8, color=INK2)
ax.set_xlabel("iki ardışık konumdan hesaplanan hız (knot, log) — geodezik mesafe / süre")
ax.set_ylabel("nokta çifti sayısı (log)")
ax.set_title("Konumlar fiziksel olarak mümkün mü? Sağ kuyruk = GPS sıçramaları")
save(fig, "13_hesaplanan_hiz", "Mesafe WGS-84 elipsoidi üzerinde (pyproj/Karney). Örneklem: her 7. gün.")

# ---------- 12. Gap rate map -----------------------------------------------------------------
rate = np.where(h["grid_all"] >= 500, h["grid_gap_start"] / np.maximum(h["grid_all"], 1) * 10000, np.nan)
fig, ax = plt.subplots(figsize=(7, 5))
im = ax.imshow(rate, origin="lower", extent=ext, cmap=SEQ, aspect=1 / np.cos(np.radians(56.5)),
               vmax=np.nanpercentile(rate, 99), interpolation="nearest")
ax.grid(False)
ax.set_xlabel("boylam (°D)"); ax.set_ylabel("enlem (°K)")
cb = fig.colorbar(im, ax=ax, shrink=0.8)
cb.set_label("10.000 mesaj başına kesinti başlangıcı")
ax.set_title("Kesintiler nerede daha sık?")
save(fig, "14_harita_kesinti_orani",
     "≥10 dk kesinti başlangıcı / mesaj sayısı. Yalnız ≥500 mesajlı hücreler. Renk ölçeği %99'da kırpıldı.")

# ---------- 13. Direction: course (COG) and heading as compass roses ---------------------------
e = h["COG_EDGES"]
theta = np.radians((e[:-1] + e[1:]) / 2)
fig, axes = plt.subplots(1, 2, figsize=(10, 5.4), subplot_kw={"projection": "polar"})
for ax, key, t in [(axes[0], "cog", "Rota (COG): gemi nereye gidiyor?"),
                   (axes[1], "heading", "Pruva (heading): burun nereye bakıyor?")]:
    y = h[key] / h[key].sum() * 100
    ax.bar(theta, y, width=np.radians(5), color=BLUE, edgecolor=SURFACE, linewidth=0.5)
    ax.set_theta_zero_location("N")
    ax.set_theta_direction(-1)          # clockwise, like a compass
    ax.set_xticks(np.radians([0, 90, 180, 270]), ["K", "D", "G", "B"])
    ax.set_title(t, pad=14)
    ax.tick_params(axis="y", labelsize=7)
fig.suptitle("Gemiler hangi yönlere gidiyor? (pusula gösterimi, % mesaj)", fontweight="bold", y=1.0)
fig.subplots_adjust(top=0.80)
fig.text(0.01, 0.01, "Çubuk uzunluğu = o 5°'lik yöne giden mesajların yüzdesi. K=kuzey, D=doğu, G=güney, B=batı. "
         "Yinelenenler ayıklandı. Örneklem: her 7. gün.\nRotadaki kuzey (0°) çubuğu büyük ölçüde DURAN gemilerden: "
         "hızı 0,5 kn altındaki mesajların ~%10'u rotayı tam 0 yazıyor (2025-06-15 kontrolü).", fontsize=8, color=INK2)
fig.savefig(FIG / "15_yon_pusula.png", bbox_inches="tight")
plt.close(fig)
print("saved 15_yon_pusula")

# ---------- 14. COG minus heading ------------------------------------------------------------
e = h["DIFF_EDGES"]
c = (e[:-1] + e[1:]) / 2
fig, ax = plt.subplots(figsize=(9, 3.6))
for key, col, lab in [("cog_hdg_nofish", BLUE, "avcılık beyanı YOK"), ("cog_hdg_fish", ORANGE, "avcılık beyanı VAR")]:
    ax.plot(c, h[key] / h[key].sum() * 100, color=col, linewidth=2, label=lab)
ax.set_xlim(-180, 180)
ax.set_xticks(range(-180, 181, 45))
ax.set_xlabel("rota − pruva (derece). 0 = gemi burnunun baktığı yöne gidiyor")
ax.set_ylabel("mesajların yüzdesi (%)")
ax.set_title("Gemi baktığı yöne mi gidiyor? Çoğunlukla evet (fark ±10° içinde)")
ax.legend()
save(fig, "16_rota_pruva_farki", "Yalnız hareket eden (SOG ≥ 1 kn), rota ve pruvası dolu mesajlar. Yinelenenler ayıklandı.")

# ---------- 15. Rate of turn ---------------------------------------------------------------
dist = json.loads((FIG / "summary_distributions.json").read_text(encoding="utf-8"))
t = dist["totals"]
e = h["ROT_EDGES"]
c = (e[:-1] + e[1:]) / 2
fig, axes = plt.subplots(1, 2, figsize=(11, 3.6), gridspec_kw={"width_ratios": [1, 2.2]})
ax = axes[0]
vals = [t["rows_dedup"] - t["rot_nonnull_dedup"], t["rot_zero_dedup"], t["rot_nonnull_dedup"] - t["rot_zero_dedup"]]
labs = ["boş", "tam 0", "0 dışı"]
ax.bar(labs, [v / t["rows_dedup"] * 100 for v in vals], color=[GRID, "#9ec5f4", BLUE], width=0.6)
for i, v in enumerate(vals):
    ax.text(i, v / t["rows_dedup"] * 100, "%" + f"{100 * v / t['rows_dedup']:.1f}".replace(".", ","),
            ha="center", va="bottom", fontsize=8, color=INK2)
ax.set_ylabel("mesajların yüzdesi (%)")
ax.set_title("ROT ne kadar dolu?")
ax.grid(axis="x", visible=False)
ax = axes[1]
ax.bar(c, h["rot_nonzero"], width=9, color=BLUE)
ax.set_yscale("log")
ax.set_xlabel("dönüş hızı (derece/dakika); − sola, + sağa")
ax.set_ylabel("mesaj sayısı (log)")
ax.set_title("0 olmayan ROT değerleri")
fig.suptitle("Dönüş hızı (ROT) bilgisi neredeyse hiç işe yaramıyor", fontweight="bold")
save(fig, "17_donus_hizi", "±708,7 = standarttaki ölçek sonu ('708°/dk veya daha hızlı'). Yinelenenler ayıklandı. Örneklem: her 7. gün.")

# ---------- 16. Width and length --------------------------------------------------------------
vd = pl.read_parquet(W3 / "vessel_dims.parquet").drop_nulls()
vd = vd.filter((pl.col("length") > 0) & (pl.col("width") > 0))
fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
ax = axes[0]
ax.hist(np.clip(vd["width"].to_numpy(), 0, 20), bins=np.arange(0, 21, 1), color=BLUE, rwidth=0.9)
ax.set_xlabel("genişlik (m) — 20 m üstü 20'ye kırpıldı")
ax.set_ylabel("gemi sayısı")
ax.set_title("Gemiler ne kadar geniş?")
ax.grid(axis="x", visible=False)
ax = axes[1]
ax.scatter(vd["length"], vd["width"], s=8, color=BLUE, alpha=0.5, edgecolors="none")
ax.set_xlim(0, 100); ax.set_ylim(0, 25)
ax.set_xlabel("boy (m)")
ax.set_ylabel("genişlik (m)")
ax.set_title("Boy büyüdükçe genişlik de büyüyor mu?")
save(fig, "18_genislik", f"Örneklemde boyu ve genişliği olan {fmt_int(vd.height)} gemi (her geminin medyanı). "
     "Grafik dışında kalan uç değerler AIS beyan hatası olabilir.")
