"""Render briefs/YYYY-MM-DD.md to a phone-friendly HTML page and check its length.

Usage: python -m scripts.brief_render briefs/2026-11-17.md [--deep]
Word limit: settings.schedule.brief_words (quiet 900, news 1,200 for the weekly brief).
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import markdown

from .config import brand, settings

CSS = """
:root{--accent:%(accent)s;--ink:#1A1A1A;--ink2:#595959;--rule:#E3E3E3;--bg:#FFFFFF;--shade:#EEF2F7}
@media (prefers-color-scheme: dark){:root{--ink:#ECECEC;--ink2:#A6A6A6;--rule:#333;--bg:#141414;--shade:#1F2630;--accent:#7FA7C9}}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Georgia,serif}
main{max-width:640px;margin:0 auto;padding:16px}
header{border-bottom:3px solid var(--accent);margin-bottom:12px;padding-bottom:6px;font-family:-apple-system,Helvetica,Arial,sans-serif}
header .b{font-weight:700;color:var(--accent);font-size:18px} header .d{color:var(--ink2);font-size:13px}
h1{font-size:21px;line-height:1.25;margin:8px 0 12px}
h2{font:700 15px -apple-system,Helvetica,Arial,sans-serif;color:var(--accent);margin:20px 0 6px;text-transform:uppercase;letter-spacing:.4px}
table{border-collapse:collapse;width:100%%;font:13px -apple-system,Helvetica,Arial,sans-serif;display:block;overflow-x:auto}
th,td{padding:4px 6px;border-bottom:1px solid var(--rule);text-align:right;white-space:nowrap}
th:first-child,td:first-child{text-align:left} th{color:var(--ink2);font-weight:600}
a{color:var(--accent)} code{font-size:13px}
footer{margin-top:24px;font-size:12px;color:var(--ink2);border-top:1px solid var(--rule);padding-top:8px}
"""

FOOT = "Independent research for personal use. Not investment advice. The desk never trades."


def word_count(md: str) -> int:
    text = re.sub(r"\|[-:| ]+\|", " ", md)  # table separator rows
    text = re.sub(r"[#*_`>|\[\]()]", " ", text)
    return len(re.findall(r"[A-Za-z0-9$%.,'+-]+", text))


def lint(md: str, news: bool) -> list[str]:
    issues = []
    n = word_count(md)
    lim = settings()["schedule"].get("brief_words", {"quiet": 900, "news": 1200})
    limit = int(lim["news"] if news else lim["quiet"])
    if n > limit:
        issues.append(f"{n} words; limit is {limit}")
    if "—" in md:
        issues.append("em dash present")
    if re.search(r"\bTBD\b|TODO", md):
        issues.append("placeholder text")
    return issues


def render(md_path: Path, news: bool = False) -> tuple[Path, list[str]]:
    md_path = Path(md_path)
    md = md_path.read_text()
    body = markdown.markdown(md, extensions=["tables", "sane_lists"])
    date = md_path.stem
    html = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Morning brief {date}</title><style>{CSS % {'accent': brand()['color']}}</style></head>"
            f"<body><main><header><div class='b'>{brand()['name']}</div><div class='d'>Morning brief, {date}</div>"
            f"</header>{body}<footer>{FOOT}</footer></main></body></html>")
    out = md_path.with_suffix(".html")
    out.write_text(html)
    return out, lint(md, news)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--news", action="store_true")
    a = ap.parse_args()
    out, issues = render(Path(a.path), a.news)
    print(out)
    for i in issues:
        print("ISSUE:", i)
