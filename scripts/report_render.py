"""HTML and PDF report renderer (templates/report_spec.md).

- Sidebar fields are filled from sources.json facts (keys 'sidebar.*'), never typed by hand.
- PDF: WeasyPrint if its system libraries are present, else headless Google Chrome
  (Chrome supports @page margin boxes for the running header and page numbers).
- pdf_pages_png() renders each page to PNG so every page can be viewed before delivery.
- lint() runs the mechanical parts of the QA checklist.
"""
from __future__ import annotations

import datetime as dt
import re
import shutil
import subprocess
from pathlib import Path

from jinja2 import Template

from .config import TEMPLATES, brand
from .sources import SourceLog

DISCLAIMER = ("This report was produced by an automated research process for the author's personal use. "
              "It is not investment advice, an offer, or a solicitation. Figures may contain errors. "
              "The author may hold positions in the securities discussed.")

# order and labels from report_spec.md (sidebar). Rating/ticker are shown in the header.
SIDEBAR = [
    ("sidebar.price", "Price (at close, {as_of})"),
    ("sidebar.target", "12-month price target"),
    ("sidebar.mispricing", "Mispricing today"),
    ("sidebar.implied_return", "Expected return (12m)"),
    ("sidebar.range52", "52-week range"),
    ("sidebar.shares_diluted", "Shares, diluted (mn)"),
    ("sidebar.market_cap", "Market cap"),
    ("sidebar.ev", "Enterprise value"),
    ("sidebar.revenue_ltm", "Revenue (LTM)"),
    ("sidebar.eps_ltm", "EPS (LTM, diluted)"),
    ("sidebar.consensus_target", "Consensus price target"),
    ("sidebar.sector", "Sector / industry"),
    ("sidebar.style", "Style"),
    ("sidebar.account", "Suggested account and listing"),
    ("sidebar.portfolio_fit", "Portfolio fit"),
]
EXCHANGES = {"NYSE", "Nasdaq", "TSX", "NYSE American"}


SIDEBAR_MAX_CHARS = 20


def sidebar_rows(src: SourceLog) -> tuple[list[tuple[str, str, str]], list[tuple[str, str]]]:
    """(rows, footnotes). Each row is (label, one-line value, footnote letter or '').
    report_spec.md: values fit on one line; derivations go to lettered footnotes."""
    rows, notes = [], []
    for key, label in SIDEBAR:
        f = src.facts.get(key)
        if f is None:
            raise KeyError(f"sidebar fact {key} missing from sources.json")
        disp = f.get("display") or f.get("note") or str(f["value"])
        if len(disp) > SIDEBAR_MAX_CHARS:
            raise ValueError(f"sidebar value for {key} is {len(disp)} chars (> {SIDEBAR_MAX_CHARS}): {disp!r}; "
                             "shorten it and move detail to the fact's footnote")
        mark = ""
        if f.get("footnote"):
            mark = "abcdefghijklmnopqrstuvwxyz"[len(notes)]
            notes.append((mark, f["footnote"]))
        rows.append((label.format(as_of=f.get("as_of", "")), disp, mark))
    return rows, notes


def render_html(ctx: dict, src: SourceLog, out_dir: Path) -> Path:
    """ctx keys: company, ticker, exchange, sector, rating, conviction, overview_html,
    sections [{title, html, pagebreak}], price_chart (relative path), mandate_flag."""
    if ctx["exchange"] not in EXCHANGES:
        raise ValueError(f"exchange {ctx['exchange']!r} not in {EXCHANGES}")
    tpl = Template((TEMPLATES / "report.html.j2").read_text())
    ctx = dict(ctx)
    side_rows, side_notes = sidebar_rows(src)
    report_month = ctx.pop("report_month", None) or dt.date.today().strftime("%B %Y")
    html = tpl.render(
        **ctx, report_month=report_month, ticker_short=ctx["ticker"].replace(".TO", ""), accent=brand()["color"],
        brand_name=brand()["name"], css=(TEMPLATES / "report.css").read_text(),
        sidebar=side_rows, sidebar_notes=side_notes, sources=sorted(src.sources, key=lambda s: s["id"]),
        desk_files=src.desk,
        disclaimer=DISCLAIMER)
    out = Path(out_dir) / "report.html"
    out.write_text(html)
    return out


def _chrome() -> str | None:
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              shutil.which("google-chrome") or "", shutil.which("chromium") or ""):
        if p and Path(p).exists():
            return p
    return None


def render_pdf(html_path: Path, pdf_path: Path | None = None) -> tuple[Path, str]:
    html_path = Path(html_path).resolve()
    pdf_path = Path(pdf_path or html_path.with_suffix(".pdf")).resolve()
    try:
        from weasyprint import HTML  # needs pango/gobject (brew install pango)
        HTML(filename=str(html_path)).write_pdf(str(pdf_path))
        return pdf_path, "weasyprint"
    except (ImportError, OSError):
        pass
    chrome = _chrome()
    if not chrome:
        raise RuntimeError("No PDF engine: install pango for WeasyPrint or Google Chrome")
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--run-all-compositor-stages-before-draw", "--virtual-time-budget=5000",
                    f"--print-to-pdf={pdf_path}", html_path.as_uri()],
                   check=True, capture_output=True, timeout=180)
    return pdf_path, "chrome"


def pdf_pages_png(pdf_path: Path, out_dir: Path | None = None, scale: float = 1.4) -> list[Path]:
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(str(pdf_path))
    out_dir = Path(out_dir or Path(pdf_path).parent / "pages")
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(len(pdf)):
        img = pdf[i].render(scale=scale).to_pil()
        p = out_dir / f"page_{i + 1:02d}.png"
        img.save(p)
        paths.append(p)
    return paths


def page_count(pdf_path: Path) -> int:
    import pypdfium2 as pdfium
    return len(pdfium.PdfDocument(str(pdf_path)))


BANNED = {
    "em dash": "—", "en dash used as dash": " – ", "TBD": "TBD", "placeholder": "lorem",
    "TODO": "TODO", "XX placeholder": "XX", "NASAQ typo": "NASAQ", "hype: massive": "massive",
    "hype: game-changer": "game-changer", "Promontory": "Promontory",
}


def lint(html_path: Path) -> list[str]:
    """Mechanical QA: banned strings, rating vs return consistency is checked elsewhere."""
    raw = Path(html_path).read_text()
    text = re.sub(r"(?s)<style.*?</style>", " ", raw)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    issues = []
    for name, s in BANNED.items():
        n = text.count(s) if s.isupper() or not s.isalpha() else text.lower().count(s.lower())
        if n:
            issues.append(f"{name}: {n} occurrence(s)")
    if re.search(r"\{\{|\}\}|\{%", text):
        issues.append("unrendered template tag")
    return issues
