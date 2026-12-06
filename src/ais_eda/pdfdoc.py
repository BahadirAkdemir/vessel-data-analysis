"""Shared building blocks for the Turkish PDF reports (reportlab): fonts, styles, tables, boxes, figures, numbers.

DejaVu fonts ship with matplotlib, so every Turkish letter renders on macOS and Windows without extra installs.
"""
import subprocess
from pathlib import Path

import matplotlib
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Table, TableStyle

from ais_eda.paths import REPO_ROOT

_ttf = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
pdfmetrics.registerFont(TTFont("DV", str(_ttf / "DejaVuSans.ttf")))
pdfmetrics.registerFont(TTFont("DVB", str(_ttf / "DejaVuSans-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVI", str(_ttf / "DejaVuSans-Oblique.ttf")))
pdfmetrics.registerFont(TTFont("DVM", str(_ttf / "DejaVuSansMono.ttf")))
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


def image(folder, name, width_cm=17):
    img = Image(str(Path(folder) / f"{name}.png"))
    r = img.imageHeight / img.imageWidth
    img.drawWidth, img.drawHeight = width_cm * cm, width_cm * cm * r
    return img


def n(x, d=0):
    """Turkish number format: 12.345,6"""
    s = f"{x:,.{d}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(a, b, d=1):
    return n(100 * a / b, d) if b else "-"


def git_state():
    """Short commit hash and whether code/config differ from it (generated files in reports/ do not count)."""
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--", ".", ":(exclude)reports"],
                                             cwd=REPO_ROOT, text=True).strip())
    except Exception:
        commit, dirty = "?", True
    return commit, dirty


def render(story, out, title, footer_label):
    """Write the list of flowables `story` to the PDF file `out` with a page footer."""
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                            topMargin=1.8 * cm, bottomMargin=1.8 * cm, title=title, subject=title,
                            author="AIS yörünge imputasyonu proje ekibi", creator="vessel-data-analysis")

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("DV", 7.5)
        canvas.setFillColor(INK2)
        canvas.drawString(2 * cm, 1.1 * cm, footer_label)
        canvas.drawRightString(A4[0] - 2 * cm, 1.1 * cm, f"sayfa {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    print("written", out)
