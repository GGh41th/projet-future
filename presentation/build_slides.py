"""Build presentation/slides.pptx: a four-presenter deck with native tables, charts and app screenshots.

Numbers in tables and charts are read from results/ through scripts/make_figures.py.
Speaker notes come from presentation/notes/part*.md: every `### <n>. <slide title>` heading
must match the slide with that number and title, otherwise the build fails.

    uv run python presentation/build_slides.py            # writes presentation/slides.pptx
    uv run python presentation/build_slides.py --outline  # prints slide numbers and titles
"""

from __future__ import annotations

import io
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Emu, Inches, Pt

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_figures as mf  # noqa: E402

ASSETS = HERE / "assets"
NOTES = HERE / "notes"
OUT = HERE / "slides.pptx"

PRESENTERS = [
    ("Ali Dridi", "Context, corpus and ingestion", "part1_ali_dridi.md"),
    ("Aymen Chahed", "Indexing and retrieval", "part2_aymen_chahed.md"),
    ("Ghaith Gtari", "Generation, application and evaluation", "part3_ghaith_gtari.md"),
    ("Rayenne Abid", "Results, bonus and limitations", "part4_rayenne_abid.md"),
]

FONT = "Arial"
MONO = "Consolas"
NAVY = RGBColor(0x1B, 0x2A, 0x41)
ACCENT = RGBColor(0x1F, 0x6F, 0xB2)
LIGHT = RGBColor(0x8F, 0xB4, 0xDC)
TEXT = RGBColor(0x2B, 0x2F, 0x36)
MUTED = RGBColor(0x6B, 0x72, 0x80)
RULE = RGBColor(0xC9, 0xCF, 0xD8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
SERIES = [NAVY, ACCENT, LIGHT, RGBColor(0xA7, 0xAE, 0xB8)]

W, H = 13.333, 7.5
LEFT, RIGHT = 0.6, 12.73
BODY_TOP, BODY_BOTTOM = 1.55, 6.75
BODY_W = RIGHT - LEFT

# Screenshot crops in pixels of the 2000x1125 captures: the chat column without the sidebar and the input bar.
MAIN = (560, 0, 1820, 975)
ANSWER = (560, 150, 1820, 975)


@dataclass
class SlideInfo:
    slide: object
    number: int
    title: str
    part: int | None  # 0..3, None for title/backup


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.slides: list[SlideInfo] = []
        self.part: int | None = None

    def new(self, title: str, part: int | None = "current") -> object:  # type: ignore[assignment]
        s = self.prs.slides.add_slide(self.blank)
        self.slides.append(SlideInfo(s, len(self.slides) + 1, title, self.part if part == "current" else part))
        return s


# --------------------------------------------------------------------------- text helpers

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)")


def _runs(p, text: str, size: float, color: RGBColor, bold: bool = False, font: str = FONT) -> None:
    for part in INLINE.split(text):
        if not part:
            continue
        r = p.add_run()
        f = r.font
        f.size, f.color.rgb, f.name, f.bold = Pt(size), color, font, bold
        if part.startswith("**"):
            r.text, f.bold, f.color.rgb = part[2:-2], True, NAVY if color == TEXT else color
        elif part.startswith("`"):
            r.text, f.name = part[1:-1], MONO
            f.size = Pt(size * 0.92)
        elif part.startswith("_") and len(part) > 2:
            r.text, f.italic = part[1:-1], True
        else:
            r.text = part


def _bullet(p, kind: str, level: int, size: float) -> None:
    pPr = p._p.get_or_add_pPr()
    if kind == "none":
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        pPr.append(OxmlElement("a:buNone"))
        return
    mar = Emu(Inches(0.3 + 0.3 * level))
    pPr.set("marL", str(mar))
    pPr.set("indent", str(-Emu(Inches(0.28))))
    clr = OxmlElement("a:buClr")
    srgb = OxmlElement("a:srgbClr")
    srgb.set("val", str(ACCENT))
    clr.append(srgb)
    pPr.append(clr)
    if kind == "num":
        pPr.append(_el("a:buFont", typeface=FONT))
        pPr.append(_el("a:buAutoNum", type="arabicPeriod"))
    else:
        pPr.append(_el("a:buFont", typeface=FONT))
        pPr.append(_el("a:buChar", char="•" if level == 0 else "–"))


def _el(tag: str, **attrs: str):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(k, v)
    return e


# Body sizes in the slide code are written for a dense layout; scaling them in one place keeps proportions.
TEXT_SCALE = 1.18


def text(slide, x, y, w, h, lines, size=17, color=TEXT, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         spacing=8, line_spacing=1.08, font=FONT):  # fmt: skip
    """Add a text box. Line markup: '- ' bullet, '  - ' sub-bullet, '1. ' numbered, '# ' heading, '' small gap.

    Sizes between 12 and 23 pt are body text and get TEXT_SCALE; titles, figures and footers keep their size.
    """
    if 11 < size < 24:
        size = round(size * TEXT_SCALE, 1)
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap, tf.auto_size, tf.vertical_anchor = True, MSO_AUTO_SIZE.NONE, anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    if isinstance(lines, str):
        lines = [lines]
    first = True
    after_heading = False
    for line in lines:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        p.alignment, p.line_spacing = align, line_spacing
        sz, col, bold, kind, level = size, color, False, "none", 0
        if line.startswith("# "):
            line, sz, col, bold = line[2:], size + 1, NAVY, True
            p.space_before = Pt(0 if first else spacing * 2.2)
        elif line.startswith("  - "):
            line, kind, level, sz = line[4:], "bullet", 1, size - 2
            p.space_before = Pt(spacing * 0.5)
        elif line.startswith("- "):
            line, kind = line[2:], "bullet"
            p.space_before = Pt(0 if first or after_heading else spacing)
        elif re.match(r"\d+\. ", line):
            line, kind = line.split(" ", 1)[1], "num"
            p.space_before = Pt(0 if first or after_heading else spacing)
        elif line == "":
            p.space_before = Pt(spacing)
        else:
            p.space_before = Pt(0 if first or after_heading else spacing)
        _bullet(p, kind, level, sz)
        _runs(p, line, sz, col, bold, font)
        if line == "":
            p.font.size = Pt(spacing)
        after_heading = bold and kind == "none" and lines and line != ""
        first = False
    return tb


def rule(slide, x1, y1, x2, y2, color=RULE, width=0.75, dash=False, arrow=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    # The default connector style references the theme's shadow effect, which renders as a doubled line.
    c._element.remove(c._element.find(qn("p:style")))
    c.line.color.rgb, c.line.width = color, Pt(width)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    if arrow:
        c.line._get_or_add_ln().append(_el("a:tailEnd", type="triangle", w="med", len="med"))
    return c


def kpi(slide, x, y, w, value, label, size=40, color=ACCENT):
    text(slide, x, y, w, 0.75, value, size=size, color=color, anchor=MSO_ANCHOR.BOTTOM)
    text(slide, x, y + 0.8, w, 0.7, label, size=13, color=MUTED, line_spacing=1.0)


def picture(slide, name, x, y, w, crop=None, border=True):
    img = Image.open(ASSETS / name)
    if crop:
        img = img.crop(crop)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    pic = slide.shapes.add_picture(buf, Inches(x), Inches(y), width=Inches(w))
    if border:
        pic.line.color.rgb, pic.line.width = RULE, Pt(0.75)
    return pic, pic.height / 914400


def marker(slide, pic, fx, fy, n):
    """Numbered callout at fraction (fx, fy) of a picture."""
    d = 0.36
    x = pic.left / 914400 + fx * pic.width / 914400 - d / 2
    y = pic.top / 914400 + fy * pic.height / 914400 - d / 2
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    s.fill.solid()
    s.fill.fore_color.rgb = ACCENT
    s.line.color.rgb = WHITE
    s.line.width = Pt(1.5)
    s.shadow.inherit = False
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    _runs(p, str(n), 13, WHITE, bold=True)


def node(slide, x, y, w, h, label, strong=True):
    s = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.adjustments[0] = 0.12
    s.fill.solid()
    s.fill.fore_color.rgb = WHITE
    s.line.color.rgb = NAVY if strong else RULE
    s.line.width = Pt(1.5 if strong else 1.0)
    s.shadow.inherit = False
    tf = s.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    for i, ln in enumerate(label.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER
        _runs(p, ln, 16 if i == 0 else 13, NAVY if i == 0 else MUTED, bold=i == 0)
    return s


# --------------------------------------------------------------------------- tables

NO_STYLE = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"


def _borders(cell, top=None, bottom=None) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    for tag in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        for e in tcPr.findall(qn(tag)):
            tcPr.remove(e)
    for i, (tag, spec) in enumerate((("a:lnL", None), ("a:lnR", None), ("a:lnT", top), ("a:lnB", bottom))):
        ln = OxmlElement(tag)
        if spec is None:
            ln.set("w", "0")
            ln.append(OxmlElement("a:noFill"))
        else:
            color, width = spec
            ln.set("w", str(Pt(width)))
            fill = OxmlElement("a:solidFill")
            fill.append(_el("a:srgbClr", val=str(color)))
            ln.append(fill)
        tcPr.insert(i, ln)


def table(slide, header, rows, x, y, widths, size=13, align=None, bold_rows=(), row_h=0.36):
    """Booktabs-style table: navy rules above and below the header and at the end, light rules between rows."""
    n, m = len(rows) + 1, len(header)
    shape = slide.shapes.add_table(n, m, Inches(x), Inches(y), Inches(sum(widths)), Inches(row_h * n))
    tbl = shape.table
    tblPr = tbl._tbl.tblPr
    tblPr.set("firstRow", "0")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is None:
        sid = OxmlElement("a:tableStyleId")
        tblPr.append(sid)
    sid.text = NO_STYLE
    for j, w in enumerate(widths):
        tbl.columns[j].width = Inches(w)
    align = align or ["l"] + ["r"] * (m - 1)
    for i, row in enumerate([header, *rows]):
        tbl.rows[i].height = Inches(row_h)
        for j, val in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.background()
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}[align[j]]
            head = i == 0
            _runs(p, str(val), size - (0.5 if head else 0), NAVY if head else TEXT, bold=head or (i - 1) in bold_rows)
            top = (NAVY, 1.5) if i == 0 else None
            bottom = (NAVY, 1.0) if i == 0 else (NAVY, 1.5) if i == n - 1 else (RULE, 0.5)
            _borders(cell, top, bottom)
    return shape


# --------------------------------------------------------------------------- charts


def bar_chart(slide, categories, series, x, y, w, h, colors=SERIES, fmt="0.00", ymax=1.0, legend=True, size=14):
    cd = CategoryChartData()
    cd.categories = categories
    for name, vals in series:
        cd.add_series(name, [round(float(v), 3) for v in vals])
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), cd)
    ch = gf.chart
    ch.font.name, ch.font.size, ch.font.color.rgb = FONT, Pt(size), TEXT
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False
        ch.legend.font.size = Pt(size)
    va = ch.value_axis
    va.minimum_scale, va.maximum_scale = 0, ymax
    va.has_major_gridlines = False
    va.visible = False
    ca = ch.category_axis
    ca.tick_labels.font.size = Pt(size)
    ca.format.line.color.rgb = RULE
    ca.has_major_gridlines = False
    plot = ch.plots[0]
    plot.gap_width, plot.overlap = 60, -8
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = fmt, False
    dl.font.size, dl.font.color.rgb = Pt(size - 1), TEXT
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    for s, c in zip(plot.series, colors):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = c
        s.invert_if_negative = False
    return ch


# --------------------------------------------------------------------------- slide templates


def content(deck: Deck, title: str, part: int | None = "current"):  # type: ignore[assignment]
    s = deck.new(title, part)
    text(s, LEFT, 0.42, BODY_W, 0.75, title, size=28, color=NAVY, anchor=MSO_ANCHOR.BOTTOM).text_frame.paragraphs[
        0
    ].runs[0].font.bold = True
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(LEFT), Inches(1.24), Inches(0.9), Inches(0.05))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    bar.shadow.inherit = False
    return s


def divider(deck: Deck, part: int, items: list[str]):
    deck.part = part
    name, title, _ = PRESENTERS[part]
    s = deck.new(f"Part {part + 1}: {title}")
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = NAVY
    text(s, 0.9, 1.3, 3.0, 1.4, f"0{part + 1}", size=80, color=LIGHT, anchor=MSO_ANCHOR.BOTTOM)
    text(s, 0.9, 2.85, 7.0, 1.6, title, size=38, color=WHITE, anchor=MSO_ANCHOR.TOP).text_frame.paragraphs[0].runs[
        0
    ].font.bold = True
    text(s, 0.9, 4.55, 7.0, 0.5, name, size=20, color=LIGHT)
    rule(s, 8.4, 1.6, 8.4, 6.0, color=RGBColor(0x3A, 0x4D, 0x6B), width=1.0)
    text(s, 8.8, 1.6, 4.0, 4.4, [f"- {i}" for i in items], size=16, color=RGBColor(0xD6, 0xDE, 0xEA), spacing=10)
    return s


def footers(deck: Deck) -> None:
    total = sum(1 for i in deck.slides if i.title != "Backup" and not i.title.startswith("Backup"))
    for info in deck.slides:
        if info.number == 1 or info.title.startswith("Part "):
            continue
        s = info.slide
        rule(s, LEFT, 6.98, RIGHT, 6.98)
        if info.part is None:
            left, who = "Backup", ""
        else:
            left, who = f"Part {info.part + 1} · {PRESENTERS[info.part][1]}", PRESENTERS[info.part][0]
        text(s, LEFT, 7.05, 8.0, 0.3, f"RAG chatbot for 3GPP 5G specifications  ·  {left}", size=10, color=MUTED)
        num = f"{info.number}" if info.number <= total else f"B{info.number - total}"
        text(s, 8.7, 7.05, RIGHT - 8.7, 0.3, f"{who}    {num}", size=10, color=MUTED, align=PP_ALIGN.RIGHT)


# --------------------------------------------------------------------------- data


def data() -> dict:
    r = mf.retrieval_summary()
    core = r[(r.collection == "core") & (r.lang == "en")]
    fr = r[(r.collection == "core") & (r.lang == "fr")]
    return {"ret": core, "ret_all": r, "fr": fr, "gen": mf.generation_main_rows(), "gold": mf.gold_ctx_rows(),
            "t23502": mf.ts23502_rows(), "multi": mf.multirelease_rows(), "boot": mf.bootstrap_rows()}  # fmt: skip


def row(df, **match):
    """The single row of `df` whose columns equal `match`."""
    sel = df
    for k, v in match.items():
        sel = sel[sel[k] == v]
    if len(sel) != 1:
        raise SystemExit(f"expected one row for {match}, found {len(sel)}")
    return sel.iloc[0]


def f2(x) -> str:
    return f"{float(x):.2f}"


def f3(x) -> str:
    return f"{float(x):.3f}"


# --------------------------------------------------------------------------- the deck


def build() -> Deck:
    d = data()
    deck = Deck()
    bm25 = row(d["ret"], reranker="-", routing=False)
    rr = row(d["ret"], reranker="llm:claude:sonnet", routing=False)
    route_ok = row(d["ret"], reranker="-", routing=True)["route_ok"]
    ref = row(d["gen"], llm="claude:sonnet", reranker="llm-claude-sonnet", routing=True)
    opus = row(d["gen"], llm="claude:opus", reranker="llm-claude-sonnet", routing=True)
    norr = row(d["gen"], llm="claude:sonnet", reranker="-", routing=True)
    boot = d["boot"].set_index(["Change (B vs A)", "Metric"])
    b_mrr = boot.loc[("LLM reranker (no routing)", "MRR")]
    b_corr = boot.loc[("LLM reranker (Sonnet, routing)", "correctness")]
    b_faith = boot.loc[("Opus vs Sonnet (reference pipeline)", "faithfulness")]

    # ---- title
    s = deck.new("Title", None)
    side = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.28), Inches(H))
    side.fill.solid()
    side.fill.fore_color.rgb = NAVY
    side.line.fill.background()
    side.shadow.inherit = False
    text(s, 0.9, 0.9, 6.2, 0.4, "INSAT · RT5 · Futurs réseaux mobiles", size=14, color=ACCENT)
    text(s, 0.9, 1.45, 6.0, 2.2, "A RAG Chatbot for the 3GPP 5G Specifications", size=38, color=NAVY,
         anchor=MSO_ANCHOR.TOP, line_spacing=0.95).text_frame.paragraphs[0].runs[0].font.bold = True  # fmt: skip
    text(s, 0.9, 3.65, 5.9, 1.0, "Grounded, cited answers from TS 23.501 and TS 24.501 (Release 18)", size=18,
         color=MUTED)  # fmt: skip
    rule(s, 0.9, 4.75, 2.1, 4.75, color=ACCENT, width=3)
    text(s, 0.9, 5.0, 6.0, 0.9, ["Ali Dridi  ·  Aymen Chahed", "Ghaith Gtari  ·  Rayenne Abid"], size=16,
         color=TEXT, spacing=2)  # fmt: skip
    text(s, 0.9, 5.95, 6.0, 0.5, "Supervisor: Dr Mériem Afif  ·  2026–2027", size=13, color=MUTED)
    picture(s, "app_answer.png", 7.2, 1.85, 5.6)

    # ---- agenda
    s = content(deck, "Agenda", 0)
    agenda = [
        ("Context, corpus and ingestion", "Why RAG, which 3GPP documents, parsing and chunking"),
        ("Indexing and retrieval", "BM25, embeddings and hybrid search, routing by specification, reranking"),
        ("Generation, application and evaluation", "Grounded prompt, LLM backends, web app and live demo, test set"),
        ("Results, bonus and limitations", "What the numbers say, TS 23.502, Rel-17 vs Rel-18, French, next steps"),
    ]
    for i, ((title, desc), (name, _, _)) in enumerate(zip(agenda, PRESENTERS)):
        y = 1.75 + i * 1.22
        text(s, LEFT, y, 1.1, 0.8, f"0{i + 1}", size=34, color=ACCENT, anchor=MSO_ANCHOR.MIDDLE)
        text(s, 1.85, y + 0.05, 7.6, 0.4, f"**{title}**", size=20)
        text(s, 1.85, y + 0.48, 7.6, 0.4, desc, size=14, color=MUTED)
        text(s, 9.6, y, RIGHT - 9.6, 0.8, name, size=16, color=NAVY, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
        if i < 3:
            rule(s, LEFT, y + 1.06, RIGHT, y + 1.06)

    # =================================================================== part 1
    divider(deck, 0, ["The problem", "Objectives and deliverables", "Corpus", "Parsing the Word source",
                      "Structural chunking"])  # fmt: skip

    s = content(deck, "The problem")
    kpi(s, LEFT, 1.6, 5.5, "> 1 million words", "TS 23.501 + TS 24.501, Release 18, normative English", size=36)
    text(s, LEFT, 3.3, 6.3, 3.3, [
        "- Typical questions: cause values, timers, NAS messages of a procedure",
        "- Often need **both** specs:",
        "  - **TS 23.501** (Stage 2), the _why_: architecture, NFs, QoS, slicing",
        "  - **TS 24.501** (Stage 3), the _how_: NAS messages, IEs, timers, causes",
    ], size=17)  # fmt: skip
    rule(s, 7.3, 1.7, 7.3, 6.5)
    text(s, 7.7, 1.7, 5.0, 4.8, [
        "# A plain LLM",
        "- Fluent, but may invent a timer value or a section",
        "- In a normative domain, wrong is worse than “I don't know”",
        "# RAG  (Lewis et al., 2020)",
        "- Retrieve passages from the official specs",
        "- Answer **only** from them, and cite them",
    ], size=17)  # fmt: skip

    s = content(deck, "Objectives and deliverables")
    table(s, ["Assignment", "What we built"], [
        ["**Corpus**", "TS 23.501 V18.12.0 + TS 24.501 V18.14.0, versions documented"],
        ["**Ingestion**", "Structural chunks with spec, release, section, title"],
        ["**Indexing, retrieval**", "BM25 + vector store, hybrid search, routing, reranking"],
        ["**Generation**", "English, grounded, cited `[TS 24.501 §A.1]`, explicit refusal"],
        ["**Interface**", "Web app; every citation opens its source"],
        ["**Evaluation**", "33 questions, with / without each component, 95% intervals"],
        ["**Bonus**", "TS 23.502 · Rel-17 vs Rel-18 · French · Sonnet vs Opus, local models ready"],
    ], LEFT, 1.75, [3.0, 9.1], size=17, align=["l", "l"], row_h=0.62)  # fmt: skip

    s = content(deck, "Corpus: five 3GPP documents")
    table(s, ["Specification", "Version", "Archive", "Role", "Chunks"], [
        ["TS 23.501  System architecture (Stage 2)", "18.12.0", "23501-ic0", "required", "1,832"],
        ["TS 24.501  NAS protocol (Stage 3)", "18.14.0", "24501-ie0", "required", "3,000"],
        ["TS 23.502  Procedures (Stage 2)", "18.14.0", "23502-ie0", "bonus: extra spec", "2,153"],
        ["TS 23.501", "17.15.0", "23501-hf0", "bonus: Rel-17", "1,441"],
        ["TS 24.501", "17.18.1", "24501-hi1", "bonus: Rel-17", "2,513"],
    ], LEFT, 1.75, [5.0, 1.4, 1.7, 2.4, 1.4], size=15, align=list("lllll"[:4]) + ["r"], bold_rows=(0, 1),
        row_h=0.44)  # fmt: skip
    text(s, LEFT, 4.75, BODY_W, 2.0, [
        "- Official 3GPP archives, SHA-256 checked, one registry: `corpus.yaml`",
        "- **23.502, not 33.501**: it holds the procedure call flows our cross questions need",
        "- **Rel-17**: last version of each core spec, to compare releases",
    ], size=17)  # fmt: skip

    s = content(deck, "Parsing the Word source, not the PDF")
    text(s, LEFT, 1.7, 5.7, 5.0, [
        "# How",
        "- Read the `.docx` XML directly",
        "- Heading styles 1–9: `5.5.1.2.4⇥Title` → **exact** clause number + title",
        "- Tables: one line per row, in reading order",
        "- Dropped: ToC, Foreword, References, change history",
    ], size=17)  # fmt: skip
    rule(s, 6.65, 1.7, 6.65, 6.5)
    text(s, 7.0, 1.7, 5.7, 5.0, [
        "# Why",
        "- Exact section numbers → **checkable** citations",
        "- Answers often sit in tables (causes, timers, IEs); PDF extraction scrambles them",
        "- Fast: 5 documents in ~5 s on a laptop CPU",
    ], size=17)  # fmt: skip

    s = content(deck, "Structural chunking")
    text(s, LEFT, 1.7, 6.3, 3.3, [
        "- A chunk **never crosses a clause**",
        "- ~**300 words**; paragraphs > 420 words split, 60-word overlap",
        "- Header line: spec, release, section, title, parent path (also metadata)",
        "- 300 words ≈ one clause, < 512 embedding tokens, 8 chunks fit the prompt",
    ], size=17)  # fmt: skip
    for i, (v, lbl) in enumerate([("4,832", "chunks in the core corpus"), ("210", "words on average"),
                                  ("480", "words at most")]):  # fmt: skip
        kpi(s, LEFT + i * 2.15, 5.2, 2.0, v, lbl, size=32)
    rule(s, 7.25, 1.75, 7.25, 6.5, color=ACCENT, width=2.5)
    text(s, 7.5, 1.7, 5.2, 0.4, "Example chunk", size=14, color=MUTED)
    text(s, 7.5, 2.15, 5.2, 4.3, [
        "TS 24.501 (Rel-18) §A.1 Causes related to UE identification",
        "In: A Cause values for 5GS mobility management",
        "",
        "Cause #3 - Illegal UE",
        "...",
        "Cause #9 - UE identity cannot be derived by the network.",
        "This 5GMM cause is sent to the UE when the network cannot derive the UE's identity "
        "from the 5G-GUTI or 5G-S-TMSI ...",
    ], size=13, font=MONO, spacing=3)  # fmt: skip

    # =================================================================== part 2
    divider(deck, 1, ["Architecture", "BM25 lexical index", "Embeddings and hybrid search",
                      "Routing by specification", "Reranking"])  # fmt: skip

    s = content(deck, "Architecture")
    nw, nh, gap = 1.75, 1.3, (BODY_W - 6 * 1.75) / 5
    xs = [LEFT + i * (nw + gap) for i in range(6)]
    y1, y2 = 2.05, 4.3
    text(s, LEFT, 1.55, 6.0, 0.35, "Offline, once per corpus  (Part 1)", size=13, color=MUTED)
    text(s, LEFT, 3.8, 6.0, 0.35, "Online, for each question  (Parts 2 and 3)", size=13, color=MUTED)
    top = [("3GPP .docx\n5 versions", False), ("Parse + chunk\nheadings, tables", True),
           ("Indexes\nBM25 + vectors", True)]  # fmt: skip
    bot = [("Question\nEnglish or French", False), ("Routing\nrules, < 1 ms", True),
           ("Retrieval\nBM25 / dense, RRF", True), ("Reranker\nSonnet, listwise", True),
           ("Generator\nLLM + strict prompt", True), ("Answer\ncited, or refusal", False)]  # fmt: skip
    for i, (lbl, strong) in enumerate(top):
        node(s, xs[i], y1, nw, nh, lbl, strong)
        if i:
            rule(s, xs[i - 1] + nw, y1 + nh / 2, xs[i], y1 + nh / 2, color=NAVY, width=1.25, arrow=True)
    for i, (lbl, strong) in enumerate(bot):
        node(s, xs[i], y2, nw, nh, lbl, strong)
        if i:
            rule(s, xs[i - 1] + nw, y2 + nh / 2, xs[i], y2 + nh / 2, color=NAVY, width=1.25, arrow=True)
    rule(s, xs[2] + nw / 2, y1 + nh, xs[2] + nw / 2, y2, color=ACCENT, width=1.25, dash=True, arrow=True)
    text(s, LEFT, 5.75, BODY_W, 1.0, [
        "- No training or fine-tuning: every component is an algorithm (BM25, RRF, rules) or a pretrained model",
        "- Three collections from one registry: _core_, _core + TS 23.502_, _Rel-17 + Rel-18_",
    ], size=16)  # fmt: skip

    s = content(deck, "Lexical index: BM25")
    text(s, LEFT, 1.7, 5.7, 5.0, [
        "# How",
        "- BM25 with k1 = 1.2, b = 0.75; one index per collection",
        "- English stop words + Snowball stemming",
        "- The tokenizer keeps 1-character tokens: `cause #9`, `N2`, `Rel 17`",
        "- Builds in about 1 s; a query takes under 1 ms",
    ], size=17)  # fmt: skip
    rule(s, 6.65, 1.7, 6.65, 6.5)
    text(s, 7.0, 1.7, 5.7, 5.0, [
        "# Why",
        "- 3GPP questions are full of exact tokens: `T3510`, `REGISTRATION ACCEPT`, `5QI`",
        "- No GPU, no model download, fully explainable",
        "# Weak spot",
        "- Paraphrases: _“What is an S-NSSAI made of?”_ vs the text _“is comprised of”_ → missed",
    ], size=17)  # fmt: skip

    s = content(deck, "Embeddings and hybrid search")
    text(s, LEFT, 1.7, 6.0, 0.4, "**Pretrained embedding models**", size=17)
    table(s, ["Model", "Language", "Use"], [
        ["bge-base-en-v1.5", "English", "default"],
        ["e5-base-v2", "English", "comparison"],
        ["bge-m3", "multilingual", "French questions"],
        ["all-MiniLM-L6-v2", "English", "fast baseline"],
    ], LEFT, 2.2, [2.6, 1.6, 1.9], size=14, align=list("lll"))  # fmt: skip
    text(s, LEFT, 4.25, 6.0, 2.4, [
        "- Query/passage prefixes from each model card",
        "- Vector store: one normalised `float16` matrix per document and model",
        "- **Exact** dot product: under 9k vectors take milliseconds, no FAISS or vector database needed",
    ], size=15)  # fmt: skip
    rule(s, 6.95, 1.7, 6.95, 6.5)
    text(s, 7.3, 1.7, 5.4, 0.4, "**Hybrid = Reciprocal Rank Fusion**", size=17)
    text(s, 7.3, 2.35, 5.4, 0.6, "score(d) = Σ 1 / (60 + rank_r(d))", size=26, color=NAVY)
    text(s, 7.3, 3.0, 5.4, 0.5, "summed over r ∈ {BM25, dense}", size=14, color=MUTED)
    text(s, 7.3, 3.7, 5.4, 1.2, "Fuses ranks, not scores, so the two score scales never need calibrating.", size=16)
    text(s, 7.3, 5.0, 5.4, 1.5, [
        "**Status:** implemented and tested end to end in code. Computing embeddings needs a GPU, so their "
        "evaluation is planned for the GPU session; all results today use BM25.",
    ], size=14, color=MUTED)  # fmt: skip

    s = content(deck, "Routing by specification")
    text(s, LEFT, 1.7, 5.9, 5.0, [
        "# Weighted keyword cues",
        "- **TS 24.501**: 5GMM/5GSM, `cause #n`, `T3xxx`, information element, octet, NAS message names",
        "- **TS 23.501**: architecture, reference points, NF names, QoS flow, 5QI, slice, SSC mode",
        "# Decision",
        "- One spec scores ≥ 3× the others → search only that spec",
        "- Several specs → search each, **interleave** the results",
        "- No signal → search everything",
    ], size=16)  # fmt: skip
    rule(s, 6.85, 1.7, 6.85, 6.5)
    table(s, ["Question", "Route"], [
        ["What does cause #9 mean in 5GMM?", "24.501"],
        ["Which NFs are connected by N4 and N11?", "23.501"],
        ["Registration procedure and NAS messages", "both"],
        ["Which PDU session types are defined?", "all"],
    ], 7.2, 1.8, [4.3, 1.2], size=14, align=["l", "l"], row_h=0.48)  # fmt: skip
    text(s, 7.2, 4.5, 5.5, 2.0, [
        "**Why rules?** Transparent, no training data needed, and the decision is shown in the interface.",
    ], size=15)  # fmt: skip

    s = content(deck, "Reranking with an LLM")
    text(s, LEFT, 1.7, 6.0, 5.0, [
        "# How",
        "- Take the top **20** BM25 candidates",
        "- Claude Sonnet reads the question and the 20 passages (header + first 160 words) and returns their "
        "order as a JSON list (listwise, as in RankGPT)",
        "- A malformed reply falls back to the original order",
        "- The top **8** go to the answering model",
        "- Local alternative: cross-encoder `bge-reranker-v2-m3`",
    ], size=16)  # fmt: skip
    rule(s, 6.95, 1.7, 6.95, 6.5)
    text(s, 7.3, 1.7, 5.4, 0.5, "**Example:** _“What does cause #9 mean in 5GMM?”_", size=16)
    table(s, ["Rank", "BM25 alone", "After reranking"], [
        ["1", "§8.1 Overview", "§A.1 Causes related to UE identification"],
        ["2", "§A.1 Causes related to UE …", "§9.11.3.2 5GMM cause"],
    ], 7.3, 2.65, [0.7, 2.0, 2.7], size=13, align=["c", "l", "l"], bold_rows=(), row_h=0.55)  # fmt: skip
    text(s, 7.3, 4.5, 5.4, 2.0, [
        "- **Cost:** one LLM call, about 3–4 s per question",
        "- **Limit:** it can only reorder the 20 candidates it receives",
    ], size=16)  # fmt: skip

    # =================================================================== part 3
    divider(deck, 2, ["The grounded prompt", "LLM backends without an API key", "Web application",
                      "Live demo", "Test set", "Metrics"])  # fmt: skip

    s = content(deck, "A grounded prompt")
    text(s, LEFT, 1.7, 6.2, 0.4, "**Seven rules in the system prompt**", size=17)
    text(s, LEFT, 2.2, 6.2, 3.7, [
        "1. Answer in English, whatever the question's language",
        "2. Use only facts from the excerpts, no prior knowledge",
        "3. Cite every statement: `[TS 24.501 §5.5.1.2.4]`",
        "4. Not in the excerpts → the exact refusal sentence",
        "5. Partial information → answer that part, say what is missing",
        "6. Keep 3GPP terms verbatim",
        "7. Direct answer first, then details",
    ], size=15, spacing=3)  # fmt: skip
    text(s, LEFT, 5.55, 6.2, 1.1, [
        "Each excerpt is labelled: `[Excerpt 1] TS 24.501 V18.14.0 §A.1 …`",
        "After generation, citations are checked against the retrieved sections.",
    ], size=13, color=MUTED, spacing=4)  # fmt: skip
    pic, ph = picture(s, "app_refusal.png", 7.1, 1.75, 5.6, crop=(560, 150, 1820, 700))
    text(s, 7.1, 1.75 + ph + 0.12, 5.6, 0.8,
         "Out-of-corpus question (UE power class 3, TS 38.101-1): the exact refusal sentence, sources still shown.",
         size=13, color=MUTED)  # fmt: skip

    s = content(deck, "LLMs without an API key")
    text(s, LEFT, 1.7, 5.7, 5.0, [
        "# One interface, three backends",
        "- `claude:sonnet`, `claude:opus`: Claude Code in headless mode (`claude -p`), tools disabled, "
        "using a Claude subscription",
        "- `ollama:<model>`: local model on a GPU",
        "- `openai:<model>`: any OpenAI-compatible server (vLLM, LM Studio)",
    ], size=17)  # fmt: skip
    rule(s, 6.65, 1.7, 6.65, 6.5)
    text(s, 7.0, 1.7, 5.7, 5.0, [
        "# Protecting the subscription quota",
        "- Every response cached on disk: re-running an evaluation costs nothing",
        "- One call at a time, at most 150 new calls per command",
        "- Stops at the first usage-limit error, resumes from the cache",
        "",
        "_Lesson learned: a parallel run of about 355 calls used up the 5-hour usage window once._",
    ], size=17)  # fmt: skip

    s = content(deck, "Web application")
    pic, ph = picture(s, "app_answer.png", LEFT, 1.6, 8.3)
    for n, (fx, fy) in enumerate([(0.085, 0.109), (0.575, 0.365), (0.672, 0.599), (0.452, 0.637)], 1):
        marker(s, pic, fx, fy, n)
    text(s, 9.25, 1.6, RIGHT - 9.25, 5.1, [
        "1. **Settings**: corpus, retrieval mode, reranker, routing, number of passages, answer model",
        "2. **Citation chips**: one per statement; a click opens the source",
        "3. **Meta line**: route chosen, timings, tokens, cache hit",
        "4. **Sources**: all 8 excerpts; cited ones are marked and open",
    ], size=15, spacing=10)  # fmt: skip
    text(s, 9.25, 6.35, RIGHT - 9.25, 0.4, "Streamlit, `uv run rag5g app`", size=13, color=MUTED)

    s = content(deck, "Every citation opens its source")
    pic, ph = picture(s, "app_answer_sources.png", LEFT, 1.6, 6.4, crop=(640, 0, 1800, 975))
    text(s, 7.4, 1.7, RIGHT - 7.4, 5.0, [
        "- The excerpt the model actually read, not a link to a 600-page document",
        "- Version and release of the document",
        "- Rank from BM25 and from the reranker (here: BM25 rank 2 → reranker first)",
        "- The clause path: _A Cause values for 5GS mobility management_",
        "- A citation to a section that was **not** retrieved is flagged as invalid",
    ], size=16)  # fmt: skip

    s = content(deck, "Live demo")
    text(s, LEFT, 1.7, 6.2, 4.6, [
        "1. **Cause #9 in 5GMM**: answer, citation chips, open §A.1",
        "2. **Who selects the SSC mode, and how is it signalled?** cross-spec: cites 23.501 and 24.501",
        "3. **Quel est le rôle du NRF ?** French question, English answer",
        "4. **Out of corpus: UE power class 3**: explicit refusal",
        "5. **Corpus Rel-17 + Rel-18**: _“What is Network Slice Replacement?”_ answered on Rel-18, refused on Rel-17",
    ], size=16, spacing=10)  # fmt: skip
    text(s, LEFT, 5.95, 6.2, 0.8, "Fallback if the network or the quota fails: the screenshots in this deck "
         "and in the backup slides.", size=13, color=MUTED)  # fmt: skip
    picture(s, "app_landing.png", 7.1, 1.8, 5.6)
    text(s, 7.1, 1.8 + 5.6 * 1125 / 2000 + 0.12, 5.6, 0.6, "Start screen: one-click example questions.", size=13,
         color=MUTED)  # fmt: skip

    s = content(deck, "Test set")
    for i, (v, lbl) in enumerate([("20", "simple questions, 10 per spec"), ("10", "cross-spec questions"),
                                  ("3", "out-of-corpus questions")]):  # fmt: skip
        kpi(s, LEFT + i * 2.3, 1.55, 2.1, v, lbl, size=44)
    text(s, LEFT, 3.35, 6.3, 3.3, [
        "- **Simple**: cause #9, timer T3510, S-NSSAI, 5QI 1, role of the NRF, …",
        "- **Cross**: registration, PDU session establishment, NSSAI, MICO mode, deregistration, …",
        "- **Out of corpus**: NR numerology (TS 38.211), UE power class 3 (TS 38.101-1), LDPC base graph (TS 38.212)",
    ], size=16)  # fmt: skip
    rule(s, 7.25, 1.7, 7.25, 6.5)
    text(s, 7.6, 1.7, 5.1, 5.0, [
        "# Ground truth",
        "- Gold section(s) and a reference answer per question, **checked in the spec text**",
        "- Written _without_ looking at retrieval results; the router was not tuned afterwards",
        "- Each question also has a French translation",
        "- Cross questions: one gold group per spec",
        "",
        "**Plus** 6 Rel-17 vs Rel-18 questions for the multi-release bonus",
    ], size=16)  # fmt: skip

    s = content(deck, "Metrics")
    text(s, LEFT, 1.7, 5.7, 5.0, [
        "# Retrieval  (30 in-corpus questions)",
        "- **recall@k**: share of gold groups found in the top k (a cross question with one spec found scores 0.5)",
        "- **MRR**: 1 / rank of the first relevant chunk",
        "- **Routing accuracy**: the route kept every needed spec",
    ], size=16)  # fmt: skip
    rule(s, 6.65, 1.7, 6.65, 6.5)
    text(s, 7.0, 1.7, 5.7, 5.0, [
        "# Generation  (33 questions)",
        "- **LLM judge** (Claude Sonnet): faithfulness, correctness, citation accuracy",
        "- **No model involved**: citation validity, gold-citation recall, refusal accuracy",
        "# Decision rule",
        "- Paired bootstrap over questions, 95% interval",
        "- A difference counts only if its interval excludes 0",
    ], size=16)  # fmt: skip

    # =================================================================== part 4
    divider(deck, 3, ["Retrieval results", "Generation results", "Where the errors come from",
                      "Bonus: TS 23.502", "Bonus: Rel-17 vs Rel-18", "Bonus: French and LLM comparison",
                      "Limitations and perspectives", "Conclusion"])  # fmt: skip

    s = content(deck, "Retrieval results")
    cats = ["Recall@1", "Recall@5", "Recall@10", "MRR"]
    keys = ["all_recall@1", "all_recall@5", "all_recall@10", "all_mrr"]
    bar_chart(s, cats, [("BM25", [bm25[k] for k in keys]), ("BM25 + Sonnet reranker", [rr[k] for k in keys])],
              LEFT, 1.55, 7.2, 4.75)  # fmt: skip
    text(s, LEFT, 6.45, 7.2, 0.4, "Core corpus, 30 in-corpus questions, English, no routing", size=12, color=MUTED)
    kpi(s, 8.3, 1.55, 4.4, f"+{b_mrr.delta:.2f} MRR", f"reranker effect, 95% CI [+{b_mrr.lo:.2f}, +{b_mrr.hi:.2f}]")
    kpi(s, 8.3, 3.0, 4.4, f"{route_ok * 30:.0f}/30", "questions routed correctly, but recall changes by ±0.02 only")
    kpi(s, 8.3, 4.45, 4.4, "5/30", "questions have no gold clause in the BM25 top 20: no reranker can recover them")

    s = content(deck, "Generation results")
    cats = ["Correctness", "Faithfulness", "Citation validity", "Refusal accuracy"]
    keys = ["all_correctness", "all_faithfulness", "all_citation_validity", "all_refusal_correct"]
    bar_chart(s, cats, [("Sonnet, reference pipeline", [ref[k] for k in keys]),
                        ("Opus, reference pipeline", [opus[k] for k in keys]),
                        ("Sonnet, no reranker", [norr[k] for k in keys])], LEFT, 1.55, 7.6, 4.75, size=13)  # fmt: skip
    text(s, LEFT, 6.45, 7.6, 0.4, "33 questions; reference = BM25 + Sonnet reranker + routing", size=12, color=MUTED)
    kpi(s, 8.6, 1.55, 4.1, f"{ref.all_faithfulness:.2f}", f"faithfulness; {ref.all_citation_validity:.2f} citation "
        "validity; 3/3 out-of-corpus refused")  # fmt: skip
    kpi(s, 8.6, 3.0, 4.1, f"+{b_corr.delta:.2f}", f"correctness from the reranker, CI [+{b_corr.lo:.2f}, "
        f"+{b_corr.hi:.2f}]")  # fmt: skip
    kpi(s, 8.6, 4.45, 4.1, "Opus ≈ Sonnet", f"same correctness, faithfulness {b_faith.delta:+.2f}, "
        f"{opus.all_latency_s:.1f} s vs {ref.all_latency_s:.1f} s per answer", size=32)  # fmt: skip

    s = content(deck, "Where the errors come from")
    gold = d["gold"]
    order = [("Sonnet, no reranker", "none", "Claude Sonnet 5.5", "yes"),
             ("Sonnet, reference", "LLM (Sonnet)", "Claude Sonnet 5.5", "yes"),
             ("Opus, reference", "LLM (Sonnet)", "Claude Opus 5.5", "yes")]  # fmt: skip
    rows = [gold[(gold.Reranker == r) & (gold.LLM == llm) & (gold.Routing == rt)].iloc[0] for _, r, llm, rt in order]
    bar_chart(s, [f"{o[0]}\n(gold in context {r['Gold in ctx']})" for o, r in zip(order, rows)],
              [("Gold clause in context", [r["Correct. (gold in)"] for r in rows]),
               ("Gold clause missing", [r["Correct. (gold out)"] for r in rows])], LEFT, 1.55, 7.6, 4.75,
              colors=[NAVY, LIGHT], size=13)  # fmt: skip
    text(s, LEFT, 6.45, 7.6, 0.4, "Mean judged correctness on the 30 in-corpus questions", size=12, color=MUTED)
    text(s, 8.6, 1.7, 4.1, 5.0, [
        "- Gold clause in the context → correctness about **0.89**",
        "- Gold clause missing → about **0.2**, but the answer stays faithful and says what is missing",
        "- Cross questions are hardest: one of the two specs is often missing",
        "- **Retrieval is the bottleneck, not the LLM**",
    ], size=16, spacing=10)  # fmt: skip

    s = content(deck, "Bonus 1: adding TS 23.502 (procedures)")
    t = d["t23502"]
    table(s, ["Corpus", "Routing", "Correctness", "Faithfulness", "23.502 in context", "Cites 23.502",
              "Out-of-corpus refused"],
          t[["Corpus", "Routing", "Correct. (cross)", "Faithful. (cross)", "23.502 in ctx", "Cites 23.502",
             "OOC refused"]].values.tolist(), LEFT, 1.7, [2.5, 1.1, 1.55, 1.6, 2.0, 1.6, 1.75], size=14,
          align=["l", "l", "r", "r", "r", "r", "r"], row_h=0.44)  # fmt: skip
    text(s, LEFT, 4.15, BODY_W, 0.4, "Cross-spec (10) and out-of-corpus (3) questions, Sonnet + reranker",
         size=12, color=MUTED)  # fmt: skip
    text(s, LEFT, 4.7, BODY_W, 2.0, [
        "- Recall on the original gold sections is unchanged: the new chunks do not crowd out 23.501 / 24.501",
        "- Without routing, 6/10 cross answers use and cite 23.502 call flows; with routing only 2/10 (weak rule cues)",
        "- Judged correctness only +0.01: the references were written from 23.501 / 24.501, so extra steps earn nothing",
    ], size=16)  # fmt: skip

    s = content(deck, "Bonus 2: Rel-17 vs Rel-18")
    pw = (BODY_W - 0.4) / 2
    for i, (name, cap) in enumerate([("app_rel18.png", "Release 18: answered from §5.15.19"),
                                     ("app_rel17.png", "Release 17: refused, the feature does not exist")]):  # fmt: skip
        x = LEFT + i * (pw + 0.4)
        text(s, x, 1.5, pw, 0.35, f"**{cap}**", size=14)
        picture(s, name, x, 1.9, pw, crop=ANSWER)
    m = d["multi"]
    refused = int((m.head(3)["Rel-17 refused"] == "yes").sum())
    gold6 = int((m["Rel-18 gold retrieved"] == "yes").sum())
    r18 = m["Rel-18 correct."].astype(float).mean()
    text(s, LEFT, 5.95, BODY_W, 0.8, [
        f"- {refused}/3 Rel-18-only features refused on Rel-17  ·  Rel-18 gold clause retrieved {gold6}/6  ·  "
        f"Rel-18 correctness {r18:.2f}  ·  SST 6 (HDLLC) and new NWDAF functions only in Rel-18 answers",
    ], size=15)  # fmt: skip

    s = content(deck, "Bonus 3: French questions and LLM comparison")
    pic, ph = picture(s, "app_french.png", LEFT, 1.6, 6.2, crop=ANSWER)
    text(s, LEFT, 1.6 + ph + 0.1, 6.2, 0.5, "_“Quel est le rôle du NRF ?”_: answered in English, cited", size=13,
         color=MUTED)  # fmt: skip
    fr = d["fr"]
    kpi(s, 7.3, 1.55, 5.4, f"{bm25['all_recall@5']:.2f} → {fr['all_recall@5'].min():.2f}–{fr['all_recall@5'].max():.2f}",
        "BM25 recall@5, English vs French questions: lexical search needs the English terms", size=34)  # fmt: skip
    text(s, 7.3, 3.15, 5.4, 3.6, [
        "- 3GPP acronyms (NRF, AMF, 5GMM) still match, so short French questions often work",
        "- Fix: multilingual `bge-m3` embeddings, planned for the GPU session",
        "# LLM comparison",
        "- Sonnet vs Opus: no correctness gain, lower faithfulness, slower → **Sonnet by default**",
        "- Local models (Ollama / vLLM) ready to evaluate on the GPU machine",
    ], size=15)  # fmt: skip

    s = content(deck, "Limitations and perspectives")
    text(s, LEFT, 1.7, 5.7, 5.0, [
        "# Limitations",
        "- CPU-only laptop: dense and hybrid search, cross-encoder and local LLMs not evaluated yet",
        "- 33 questions: differences under about 0.05 are not resolvable",
        "- One LLM judge (Sonnet), which also judges its own answers",
        "- Coding-table bit layouts approximate; figures (call flows) not parsed",
    ], size=16)  # fmt: skip
    rule(s, 6.65, 1.7, 6.65, 6.5)
    text(s, 7.0, 1.7, 5.7, 5.0, [
        "# Perspectives",
        "- GPU session: hybrid + cross-encoder, `bge-m3` for French, local LLMs (runbook ready)",
        "- Better recall: larger candidate pool, acronym expansion",
        "- Replace rule routing by per-spec budgets or a learned router",
        "- Human rating of a subset to calibrate the judge",
    ], size=16)  # fmt: skip

    s = content(deck, "Conclusion")
    for i, (v, lbl) in enumerate([
        (f"{ref.all_faithfulness:.2f}", "faithfulness: answers are grounded and cited, every out-of-corpus question refused"),
        (f"+{b_mrr.delta:.2f}", "MRR from the reranker, the component that matters most; a bigger LLM does not"),
        ("≈ 0.89", "correctness when the right clause is retrieved: the next gains come from retrieval"),
    ]):  # fmt: skip
        x = LEFT + i * 4.15
        kpi(s, x, 1.7, 3.8, v, lbl, size=48)
    rule(s, LEFT, 4.35, RIGHT, 4.35)
    text(s, LEFT, 4.7, BODY_W, 0.8, "Thank you. Questions?", size=32, color=NAVY, align=PP_ALIGN.CENTER)
    text(s, LEFT, 5.55, BODY_W, 0.5, "Code, report and runbook in the project repository  ·  demo: `uv run rag5g app`",
         size=14, color=MUTED, align=PP_ALIGN.CENTER)  # fmt: skip

    # =================================================================== backup
    deck.part = None
    s = content(deck, "Backup: all retrieval runs", None)
    ra = d["ret_all"]
    ra = ra[ra.lang == "en"]
    table(s, ["Corpus", "Reranker", "Routing", "R@1", "R@3", "R@5", "R@10", "MRR", "R@5 simple", "R@5 cross"],
          [[c.replace("+", " + "), r_, rt, *(f2(v) for v in vals)] for c, r_, rt, *vals in
           ra[["collection", "Reranker", "Routing", "all_recall@1", "all_recall@3", "all_recall@5", "all_recall@10",
               "all_mrr", "simple_recall@5", "cross_recall@5"]].values.tolist()],
          LEFT, 1.7, [1.9, 1.7, 1.1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.4, 1.4], size=13, align=list("lll") + ["r"] * 7,
          row_h=0.42)  # fmt: skip
    text(s, LEFT, 5.8, BODY_W, 0.8, f"French, core corpus: recall@5 {fr['all_recall@5'].min():.2f}–"
         f"{fr['all_recall@5'].max():.2f}, MRR {fr['all_mrr'].min():.2f}–{fr['all_mrr'].max():.2f} (BM25, no reranker)",
         size=14, color=MUTED)  # fmt: skip

    s = content(deck, "Backup: all generation runs", None)
    g = d["gen"]
    table(s, ["LLM", "Reranker", "Routing", "Correct.", "Faithful.", "Cit. acc.", "Cit. valid", "Gold cit.",
              "Refusal acc.", "Latency (s)"],
          [[a, b_, c, *(f3(v) for v in vals[:-1]), f"{vals[-1]:.1f}"] for a, b_, c, *vals in
           g[["LLM", "Reranker", "Routing", *mf.GEN_COLS]].values.tolist()],
          LEFT, 1.7, [2.1, 1.5, 0.95, 1.05, 1.05, 1.05, 1.05, 1.05, 1.15, 1.13], size=13,
          align=list("lll") + ["r"] * 7,
          row_h=0.46)  # fmt: skip

    s = content(deck, "Backup: confidence intervals", None)
    bt = d["boot"]
    table(s, ["Stage", "Change (B vs A)", "Metric", "Δ", "95% interval", "n"],
          [[st, ch, me, f"{de:+.3f}", f"[{lo:+.3f}, {hi:+.3f}]", n] for st, ch, me, de, lo, hi, n in
           bt[["Stage", "Change (B vs A)", "Metric", "delta", "lo", "hi", "n"]].values.tolist()],
          LEFT, 1.7, [1.6, 4.3, 1.7, 1.3, 2.4, 0.8], size=14, align=list("lll") + ["r"] * 3, row_h=0.44)  # fmt: skip
    text(s, LEFT, 5.9, BODY_W, 0.8, "Paired bootstrap over questions, 20,000 resamples. A difference counts only if "
         "its interval excludes 0.", size=14, color=MUTED)  # fmt: skip

    s = content(deck, "Backup: Rel-17 vs Rel-18 questions", None)
    table(s, ["Id", "Question", "Rel-17 refused", "Rel-18 gold retrieved", "Rel-18 correct."],
          m[["Id", "Question", "Rel-17 refused", "Rel-18 gold retrieved", "Rel-18 correct."]].values.tolist(),
          LEFT, 1.7, [0.9, 6.4, 1.6, 2.1, 1.6], size=13, align=["l", "l", "c", "c", "r"], row_h=0.5)  # fmt: skip

    s = content(deck, "Backup: a cross-spec answer", None)
    picture(s, "app_cross.png", LEFT, 1.55, 8.9)
    text(s, 9.8, 1.7, RIGHT - 9.8, 4.8, [
        "_“Who selects the SSC mode of a PDU session, and how is it signalled in the 5GSM messages?”_",
        "",
        "- The SMF selects it: TS 23.501 §5.6.9.3",
        "- Signalled in the PDU SESSION ESTABLISHMENT messages: TS 24.501 §6.4.1.3",
    ], size=14)  # fmt: skip

    footers(deck)
    return deck


# --------------------------------------------------------------------------- speaker notes

HEADING = re.compile(r"^### (\d+)\. (.+?)\s*$")


def load_notes() -> dict[int, tuple[str, str]]:
    notes: dict[int, tuple[str, str]] = {}
    for _, _, fname in PRESENTERS:
        cur: int | None = None
        for line in (NOTES / fname).read_text(encoding="utf-8").splitlines():
            if m := HEADING.match(line):
                cur = int(m.group(1))
                notes[cur] = (m.group(2), "")
            elif line.startswith("## ") or line.startswith("# "):
                cur = None
            elif cur is not None:
                title, body = notes[cur]
                notes[cur] = (title, body + line + "\n")
    return notes


def attach_notes(deck: Deck) -> None:
    notes = load_notes()
    by_num = {i.number: i for i in deck.slides}
    for num, (title, body) in notes.items():
        info = by_num.get(num)
        if info is None or info.title != title:
            raise SystemExit(f"notes heading '### {num}. {title}' does not match slide {num} "
                             f"'{info.title if info else '-'}'")  # fmt: skip
        plain = re.sub(r"\*\*|`", "", body).strip()
        info.slide.notes_slide.notes_text_frame.text = plain
    missing = [f"{i.number}. {i.title}" for i in deck.slides if i.number not in notes and i.part is not None]
    if missing:
        print("slides without speaker notes:", ", ".join(missing))


def main() -> None:
    deck = build()
    if "--outline" in sys.argv:
        for i in deck.slides:
            who = PRESENTERS[i.part][0] if i.part is not None else "-"
            print(f"{i.number:>2}. {i.title}  [{who}]")
        return
    attach_notes(deck)
    deck.prs.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)} ({len(deck.slides)} slides)")


if __name__ == "__main__":
    main()
