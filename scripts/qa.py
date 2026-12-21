"""Mechanical QA for a finished report folder (report_spec.md checklist, the automatable parts).

python -m scripts.qa reports/TICKER/DATE
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import recalc, report_render
from .config import settings
from .sources import SourceLog


def run(folder: Path) -> list[tuple[str, bool, str]]:
    folder = Path(folder)
    res = []
    html = (folder / "report.html").read_text()
    text = re.sub(r"(?s)<style.*?</style>", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    import html as _h
    text = _h.unescape(re.sub(r"\s+", " ", text))
    out = recalc.outputs(folder / "model.xlsx")
    chk = recalc.check(folder / "model.xlsx")
    src = SourceLog(folder / "sources.json")
    tgt = out["target"]
    tstr = f"{tgt:,.2f}"
    n = text.count(tstr)
    res.append(("Target string appears in overview, sidebar, valuation and conclusion", n >= 4, f"'{tstr}' x{n}"))
    r = settings()["ratings"]
    mis = out["mispricing"]
    exp_rating = "Buy" if mis >= r["buy_min_return"] else ("Sell" if mis <= r["sell_max_return"] else "Hold")
    rating = src.facts.get("rating", {}).get("value")
    ok = rating == exp_rating or (rating == "Hold")
    res.append(("Rating consistent with threshold on mispricing today (Hold allowed if variant/catalyst missing)", ok,
                f"rating {rating}, mispricing today {mis:.1%} (expected return {out['exp_return']:.1%}, display), "
                f"threshold implies {exp_rating}; model says {out['rating_model']}"))
    res.append(("Model rating cell agrees with report rating", out["rating_model"] == rating, out["rating_model"]))
    res.append(("Scenario probabilities sum to 100%", abs(out["prob_sum"] - 1) < 1e-9, f"{out['prob_sum']:.4f}"))
    res.append(("Model recalculates with no errors", chk["n_errors"] == 0, str(chk["errors"][:3])))
    res.append(("All model Cover checks TRUE", chk["all_checks_true"],
                "; ".join(c["label"][:40] for c in chk["checks"] if not c["ok"])))
    missing = [k for k, _ in report_render.SIDEBAR if k not in src.facts]
    res.append(("Every sidebar field has a sourced fact", not missing, str(missing)))
    lint = report_render.lint(folder / "report.html")
    res.append(("No em dashes, placeholders, hype words", not lint, str(lint)))
    cites = {int(x) for x in re.findall(r"\[(\d+)\]", text.split("Desk files")[0])}
    ids = {s["id"] for s in src.sources}
    res.append(("Every bracketed citation exists in sources.json", cites <= ids, str(sorted(cites - ids))))
    quotes = re.findall(r"“([^”]{20,})”", text)
    words = [len(q.split()) for q in quotes]
    res.append(("Quotes under 25 words", all(w < 25 for w in words), str(words)))
    acad = src.academic_violations()
    res.append(("No academic-licence data in valuation (research_only)", not acad, str(acad)))
    # repeated headings (h1-h4 and table captions, case-insensitive)
    heads = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h)).strip().lower()
             for h in re.findall(r"(?is)<(?:h[1-4]|caption)[^>]*>(.*?)</(?:h[1-4]|caption)>", html)]
    dupes = sorted({h for h in heads if h and heads.count(h) > 1})
    res.append(("No repeated headings or captions", not dupes, str(dupes)))
    # sidebar one line each
    long_vals = [k for k, f in src.facts.items() if k.startswith("sidebar.")
                 and len(str(f.get("display") or f.get("note") or f["value"])) > report_render.SIDEBAR_MAX_CHARS]
    res.append(("Sidebar values one line (<= 20 chars)", not long_vals, str(long_vals)))
    # sources: no Wikipedia, no desk files among numbered sources
    wiki = [s_["id"] for s_ in src.sources if "wikipedia.org" in s_["url_or_table"].lower()]
    res.append(("No Wikipedia sources", not wiki, str(wiki)))
    deskish = [s_["id"] for s_ in src.sources if s_["family"] in ("model", "desk")
               or any(x in s_["url_or_table"] for x in ("data/cache/", ".xlsx", "red_team", "review.md"))]
    res.append(("Desk files not among numbered sources", not deskish, str(deskish)))
    # rating sensitivity: present; if it flips, conviction Low and the overview says so
    mp = json.loads((folder / "model_map.json").read_text())
    if "ratsens" in mp:
        from .research_kit import rating_sensitivity
        rs = rating_sensitivity(recalc.recalc(folder / "model.xlsx"), mp)
        conv = src.facts.get("rating", {}).get("note", "")
        overview = text.split("Company Overview")[0]
        said = bool(re.search(r"sensitivity|flip", overview, re.I))
        ok = (not rs["flips"]) or ("Low conviction" in conv and said)
        res.append(("Rating sensitivity: flips handled (Low conviction, stated in overview)", ok,
                    f"ratings in grid {rs['ratings_seen']}; conviction '{conv}'; overview mentions: {said}"))
        res.append(("Rating sensitivity table in report", "Rating sensitivity" in text, ""))
    else:
        res.append(("Rating sensitivity grid in model", False, "model_map has no ratsens"))
    res.append(("No absolute local paths in report", "/Users/" not in html and "/home/" not in html, ""))
    pdf = folder / "report.pdf"
    if pdf.exists():
        n_pages = report_render.page_count(pdf)
        res.append(("PDF length 10 to 16 pages", 10 <= n_pages <= 16, f"{n_pages} pages"))
    return res


if __name__ == "__main__":
    rows = run(Path(sys.argv[1]))
    for name, ok, detail in rows:
        print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""))
    sys.exit(0 if all(ok for _, ok, _ in rows) else 1)
