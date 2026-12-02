"""EDA step 5 - build the EDA-01 report (Turkish) as a PDF: reports/eda_01_ekip_raporu.pdf.

The text is in report_team.py, the shared tables in report_common.py. Every number is read from the summary
JSON / Parquet files written by steps 1-3, so the report cannot drift away from the data. Re-run the whole
chain and the PDF updates itself. build_pdf() can be reused to render other documents from the same numbers.
"""
import json
import subprocess
from datetime import date
from pathlib import Path

import matplotlib
import polars as pl
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Table, TableStyle

from ais_eda.paths import REPO_ROOT, REPORTS_DIR, figure_dir, load_config, work_dir

cfg = load_config("eda_01")
FIG = figure_dir(cfg["run_id"])
W1, W2, W3 = work_dir("eda_01"), work_dir("eda_02"), work_dir("eda_03")

# ---------- fonts (DejaVu has all Turkish letters) --------------------------------------------
ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
pdfmetrics.registerFont(TTFont("DV", str(ttf / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVB", str(ttf / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVI", str(ttf / "DejaVuSans-Oblique.ttf")))
pdfmetrics.registerFont(TTFont("DVM", str(ttf / "DejaVuSansMono.ttf")))
pdfmetrics.registerFontFamily("DV", normal="DV", bold="DVB", italic="DVI", boldItalic="DVB")

BLUE, INK, INK2 = colors.HexColor("#2a78d6"), colors.HexColor("#0b0b0b"), colors.HexColor("#52514e")
TINT, NOTE_BG, WARN_BG = colors.HexColor("#eef4fc"), colors.HexColor("#f4f3ef"), colors.HexColor("#fdf1e9")

S = {
    "title": ParagraphStyle("title", fontName="DVB", fontSize=20, leading=25, textColor=INK, spaceAfter=6),
    "sub": ParagraphStyle("sub", fontName="DV", fontSize=11, leading=15, textColor=INK2, spaceAfter=14),
    "h1": ParagraphStyle("h1", fontName="DVB", fontSize=15, leading=19, textColor=BLUE, spaceBefore=10, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName="DVB", fontSize=11.5, leading=15, textColor=INK, spaceBefore=8, spaceAfter=4),
    "p": ParagraphStyle("p", fontName="DV", fontSize=9.5, leading=13.5, textColor=INK, spaceAfter=5, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="DV", fontSize=8, leading=10.5, textColor=INK2),
    "cell": ParagraphStyle("cell", fontName="DV", fontSize=7.8, leading=9.8, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="DVB", fontSize=7.8, leading=9.8, textColor=INK),
    "code": ParagraphStyle("code", fontName="DVM", fontSize=8, leading=10.5, textColor=INK, backColor=NOTE_BG,
                           borderPadding=4, spaceBefore=3, spaceAfter=7, leftIndent=4),
}


def P(t, s="p"):
    return Paragraph(t, S[s])


def box(text, bg=NOTE_BG, title=None):
    content = [P(f"<b>{title}</b>")] if title else []
    content.append(P(text))
    t = Table([[content]], colWidths=[17 * cm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("BOX", (0, 0), (-1, -1), 0, bg),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def table(rows, widths, header=True):
    data = [[P(str(c), "cellb" if (header and i == 0) else "cell") for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * cm for w in widths], repeatRows=1 if header else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d9d8d3")),
          ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if header:
        st.append(("BACKGROUND", (0, 0), (-1, 0), TINT))
    t.setStyle(TableStyle(st))
    return t


def fig(name, width_cm=17):
    p = FIG / f"{name}.png"
    img = Image(str(p))
    r = img.imageHeight / img.imageWidth
    img.drawWidth, img.drawHeight = width_cm * cm, width_cm * cm * r
    return img


def n(x, d=0):
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(a, b, d=1):
    return n(100 * a / b, d) if b else "-"


# ---------- load numbers ---------------------------------------------------------------------
inv = json.loads((FIG / "summary_inventory.json").read_text(encoding="utf-8"))
prof = json.loads((FIG / "summary_profile.json").read_text(encoding="utf-8"))
dist = json.loads((FIG / "summary_distributions.json").read_text(encoding="utf-8"))
summ = {r["column_name"]: r for r in prof["summarize"]}
cats = prof["categorical_counts"]
TOTAL = inv["total_rows"]
pv = pl.read_parquet(W2 / "per_vessel.parquet")
pdays = pl.read_parquet(W2 / "per_day.parquet")
tot = dist["totals"]
gc = dist["gap_counts"]


def catn(col, value):
    for r in cats[col]:
        if r["value"] == value:
            return r["n"]
    return 0


def null_pct(col):
    v = summ[col]["null_percentage"]
    return n(float(v), 2) if v is not None else "-"


# ---------- extra numbers used in the text --------------------------------------------------
extra_file = W2 / "extra_checks.json"
if extra_file.exists():
    extra = json.loads(extra_file.read_text(encoding="utf-8"))
else:
    import duckdb
    from ais_eda.paths import AIS_DIR
    glob = (AIS_DIR / "*" / "*.parquet").as_posix()
    heading_bad = duckdb.sql(f"SELECT count(*) FROM read_parquet('{glob}') WHERE heading >= 360").fetchall()[0][0]
    extra = {"heading_ge_360": int(heading_bad)}
    extra_file.write_text(json.dumps(extra), encoding="utf-8")

def _speed_and_calendar():
    import numpy as np
    h = np.load(W3 / "hist.npz")
    e = h["SOG_EDGES"]
    c = (e[:-1] + e[1:]) / 2
    yf, yn = h["sog_fish"] / h["sog_fish"].sum(), h["sog_nofish"] / h["sog_nofish"].sum()
    cd = pdays.filter(pl.col("day") >= pl.date(2024, 3, 1)).with_columns(
        wd=pl.col("day").dt.weekday(), m=pl.col("day").dt.month())
    return {
        "sog_fish_lt05": float(100 * yf[c < 0.5].sum()),
        "sog_fish_peak": float(100 * yf[(c >= 2.5) & (c < 3.0)].sum()),
        "sog_nofish_peak": float(100 * yn[(c >= 2.5) & (c < 3.0)].sum()),
        "sog_fish_ge6": float(100 * yf[c >= 6].sum()),
        "sog_nofish_ge6": float(100 * yn[c >= 6].sum()),
        "sample_fish_share": float(100 * h["sog_fish"].sum() / (h["sog_fish"].sum() + h["sog_nofish"].sum())),
        "wd_mon_thu": float(cd.filter(pl.col("wd") <= 4)["vessels"].mean()),
        "wd_fri_sat": float(cd.filter(pl.col("wd").is_in([5, 6]))["vessels"].mean()),
        "m_dec_feb": float(cd.filter(pl.col("m").is_in([12, 1, 2]))["vessels"].mean()),
        "m_apr_sep": float(cd.filter(pl.col("m").is_between(4, 9))["vessels"].mean()),
    }


def _direction_rot_country():
    import numpy as np
    h = np.load(W3 / "hist.npz")
    e = h["DIFF_EDGES"]
    c = (e[:-1] + e[1:]) / 2
    within = {k: float(100 * h[k][np.abs(c) < 10].sum() / h[k].sum()) for k in ("cog_hdg_fish", "cog_hdg_nofish")}
    t = dist["totals"]
    # Countries: first 3 digits of a 9-digit MMSI = MID; names from the official ITU table
    mid_table = json.loads((REPO_ROOT / "src" / "ais_eda" / "reference" / "itu_mid.json").read_text(encoding="utf-8"))["mid"]
    v = pv.with_columns(
        mid=pl.when(pl.col("mmsi").is_between(100_000_000, 999_999_999))
              .then((pl.col("mmsi") // 1_000_000).cast(pl.Utf8)).otherwise(None))
    v = v.with_columns(country=pl.col("mid").replace_strict(mid_table, default="(geçersiz kod)"))
    total_rows = v["rows"].sum()
    g = (v.group_by("country").agg(pl.len().alias("vessels"), pl.col("rows").sum(),
                                   pl.col("mid").drop_nulls().unique().sort().str.join(", ").alias("mids"))
          .sort("vessels", descending=True))
    top = g.filter(pl.col("country") != "(geçersiz kod)").head(10)
    rest = g.filter(~pl.col("country").is_in(top["country"].to_list() + ["(geçersiz kod)"]))
    rows_ = [{"country": r["country"], "mids": r["mids"], "vessels": r["vessels"],
              "row_share": 100 * r["rows"] / total_rows} for r in top.to_dicts()]
    if rest.height:
        rows_.append({"country": f"diğer {rest.height} ülke", "mids": "", "vessels": int(rest["vessels"].sum()),
                      "row_share": 100 * rest["rows"].sum() / total_rows})
    inv_ = g.filter(pl.col("country") == "(geçersiz kod)")
    if inv_.height:
        rows_.append({"country": "(geçerli ülke kodu yok)", "mids": "", "vessels": int(inv_["vessels"][0]),
                      "row_share": 100 * inv_["rows"][0] / total_rows})
    dk = g.filter(pl.col("country") == "Denmark")
    return {
        "diff10_fish": within["cog_hdg_fish"], "diff10_nofish": within["cog_hdg_nofish"],
        # share of fishing-declared messages per map cell (cells with >= 1000 messages)
        **dict(zip(["cell_fish_share_p10", "cell_fish_share_p50", "cell_fish_share_p90"],
                   (float(v) for v in np.nanpercentile(
                       np.where(h["grid_all"] >= 1000, h["grid_fish"] / np.maximum(h["grid_all"], 1), np.nan),
                       [10, 50, 90]) * 100))),
        "rot_zero_share": t["rot_zero_dedup"] / t["rot_nonnull_dedup"],
        "rot_null_share": 1 - t["rot_nonnull_dedup"] / t["rows_dedup"],
        "countries": rows_,
        "dk_vessels": int(dk["vessels"][0]), "dk_row_share": float(100 * dk["rows"][0] / total_rows),
        "invalid_mid_vessels": int(inv_["vessels"][0]) if inv_.height else 0,
    }


def _dup_by_year():
    d = pl.read_parquet(W2 / "duplicates_per_file.parquet").with_columns(
        year=pl.col("file").str.extract(r"(\d{4})").cast(pl.Int32))
    y = d.group_by("year").agg(dup=1 - pl.col("unique_mmsi_ts").sum() / pl.col("rows").sum()).sort("year")
    early = y.filter(pl.col("year") <= 2022)["dup"].max()
    parts = [f"2006–2022 her yıl en çok %{n(100 * early, 1)}"]
    parts += [f"{r['year']}: %{n(100 * r['dup'], 1)}" for r in y.filter(pl.col("year") >= 2023).to_dicts()]
    return ", ".join(parts)


pvs = pv.sort("rows", descending=True)
cum = pvs["rows"].cum_sum() / pvs["rows"].sum() * 100
cont = pdays.filter(pl.col("day") >= pl.date(2024, 3, 1))
lens = pv.filter(pl.col("length").is_not_null() & (pl.col("length") > 0))["length"]
invdf = pl.read_parquet(W1 / "inventory.parquet")
extra.update({
    "top10_share": float(cum[int(pvs.height * 0.10) - 1]),
    "top20_share": float(cum[int(pvs.height * 0.20) - 1]),
    "vessels_1day": int((pv["days"] == 1).sum()),
    "n_bad_mmsi": int(((pv["mmsi"] < 100_000_000) | (pv["mmsi"] > 999_999_999)).sum()),
    "vessels_day_median": float(cont["vessels"].median()),
    "vessels_day_min": int(cont["vessels"].min()),
    "vessels_day_max": int(cont["vessels"].max()),
    "length_median": float(lens.median()),
    "length_lt12_share": float((lens < 12).mean() * 100),
    **_speed_and_calendar(),
    **_direction_rot_country(),
    "dup_by_year_text": _dup_by_year(),
    "early_2024_files": invdf.filter((pl.col("year") == 2024) & (pl.col("naming") == "monthly"))
                             .select("file", "rows").to_dicts(),
})

try:
    commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    # generated outputs in reports/ do not count: only code/config changes make a result "uncommitted"
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--", ".", ":(exclude)reports"],
                                         cwd=REPO_ROOT, text=True).strip())
except Exception:
    commit, dirty = "?", True

def build_pdf(build_story, out, title, footer_label):
    """Render a document whose text comes from build_story(namespace) to the PDF file `out`."""
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=title)

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("DV", 7.5)
        canvas.setFillColor(INK2)
        canvas.drawString(2 * cm, 1.1 * cm, footer_label)
        canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"sayfa {doc_.page}")
        canvas.restoreState()

    doc.build(build_story(globals()), onFirstPage=footer, onLaterPages=footer)
    print("written", out)


if __name__ == "__main__":
    import report_team

    build_pdf(report_team.build_story, REPORTS_DIR / "eda_01_ekip_raporu.pdf",
              "Danimarka AIS Balıkçı Gemisi Verisi - Veri Tanıma Raporu (EDA-01)", "EDA-01 · Veri tanıma raporu")
