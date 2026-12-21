"""End-to-end smoke test of the tooling on one US and one TSX name.

python -m scripts.selftest [US_TICKER US_EXCH TSX_TICKER]
Writes data/selftest/<date>/results.md plus charts, a draft model per name, a sample
report PDF, a sample brief, and a notify dry-run. Numbers in results.md are meant to be
checked by hand against the cited filings.
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import traceback
from pathlib import Path

import pandas as pd

from . import (brief_render, charts, fetch_academic, fetch_api, fetch_edgar, fetch_macro, fetch_market,
               model_writer, recalc, report_render, spec_builder, validate)
from .config import DATA, ROOT
from .sources import SourceLog

PEERS = {"MLI": ["ATKR", "WOR", "CSWI", "ZWS", "WMS"], "ATS.TO": ["ROK", "CGNX", "NDSN", "IEX", "KRN.TO"]}


def run(names=(("MLI", "NYSE"), ("ATS.TO", "TSX"))):
    day = dt.date.today().isoformat()
    out = DATA / "selftest" / day
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"# Tooling self-test, {day}", ""]
    status = []

    def step(name, fn):
        try:
            res = fn()
            status.append((name, "PASS", ""))
            return res
        except Exception as e:  # keep going; report everything
            status.append((name, "FAIL", f"{type(e).__name__}: {e}"))
            traceback.print_exc()
            return None

    # ---- macro (shared)
    lines.append("## Macro and rates")
    rf_us = step("FRED US 10y", lambda: fetch_macro.risk_free("USD"))
    rf_ca = step("Bank of Canada GoC 10y", lambda: fetch_macro.risk_free("CAD"))
    erp = step("Damodaran implied ERP", fetch_macro.implied_erp)
    fx = step("USD/CAD (BoC)", fetch_market.usdcad)
    betas = step("Damodaran industry betas", fetch_macro.industry_betas)
    lines += [f"- US 10-year: {rf_us[0]:.2%} ({rf_us[1]}, {rf_us[2]})" if rf_us else "- US 10-year: FAIL",
              f"- GoC 10-year: {rf_ca[0]:.2%} ({rf_ca[1]}, {rf_ca[2]})" if rf_ca else "- GoC 10-year: FAIL",
              f"- Implied ERP: {erp[0]:.2%} ({erp[1]})" if erp else "- ERP: FAIL",
              f"- USD/CAD: {fx[0]:.4f} ({fx[1]}, {fx[2]})" if fx else "- USD/CAD: FAIL",
              f"- Damodaran US industries loaded: {len(betas)}" if betas is not None else "- betas: FAIL", ""]
    lines.append(f"- Free API ({fetch_api.provider()}): {'key present' if fetch_api.available() else 'no key in .env, skipped'}")
    try:
        fetch_academic.connect()
        lines.append("- WRDS: connected")
    except Exception as e:
        lines.append(f"- WRDS: not connected ({e})")
    dv = step("Harvard Dataverse search", lambda: fetch_academic.dataverse_search("industry concentration", 2))
    lines.append(f"- Dataverse search: {len(dv)} results" if dv is not None else "- Dataverse: FAIL")
    lines.append("")

    for tk, exch in names:
        lines.append(f"## {tk} ({exch})")
        q = step(f"{tk} last close", lambda: fetch_market.last_close(tk))
        r52 = step(f"{tk} 52-week range", lambda: fetch_market.range_52w(tk))
        dy = step(f"{tk} dividend yield", lambda: fetch_market.forward_dividend_yield(tk))
        corr = step(f"{tk} 60-day correlation", lambda: fetch_market.correlation_60d(
            tk, ["XQQ.TO", "VFV.TO", "JEPQ.TO", "JEPI.TO"]))
        checks = step(f"{tk} cross-source validation", lambda: validate.all_checks(tk))
        if q:
            lines.append(f"- Price: {q.stamp()}")
        if r52:
            lines.append(f"- 52-week range: {r52[0]:.2f} to {r52[1]:.2f}")
        if dy:
            lines.append(f"- Forward dividend yield: {dy[0]:.2%} ({dy[1]})")
        if corr:
            lines.append("- 60-day correlation with core ETFs: " + ", ".join(f"{k} {v:.2f}" for k, v in corr.items()))
        for c in checks or []:
            ok = {True: "agree", False: "DISAGREE", None: "single source"}[c["ok"]]
            lines.append(f"- Check {c['check']}: {ok} (primary {c['primary']}, secondary {c['secondary']}; {c['note']})")
        cik = fetch_edgar.cik_for(tk)
        if cik:
            f = fetch_edgar.companyfacts(cik)
            fl = fetch_edgar.filings(cik, ["10-K", "10-Q", "40-F", "6-K", "DEF 14A"], 6)
            lines.append(f"- SEC CIK {cik}, reporting currency {fetch_edgar.reporting_currency(f)}, "
                         f"taxonomy {fetch_edgar.taxonomy_of(f)}")
            lines.append("- Latest filings: " + "; ".join(f"{r.form} {r.filingDate}" for r in fl.itertuples()))
            ann = fetch_edgar.standard_annuals(f, 5)[["revenue", "operating_income", "net_income", "eps_diluted"]]
            ann.index = [d.date().isoformat() for d in ann.index]
            lines.append("")
            lines.append("Annual figures from SEC XBRL (reporting currency, millions except EPS):")
            lines.append("")
            show = ann.copy()
            for c in ["revenue", "operating_income", "net_income"]:
                show[c] = (show[c] / 1e6).round(1)
            lines.append(show.to_markdown())
            lines.append("")
        # draft spec, model, recalc
        src = SourceLog(out / tk / "sources.json")
        spec = step(f"{tk} draft spec", lambda: spec_builder.draft(tk, src, PEERS[tk], exch))
        if spec:
            (out / tk).mkdir(parents=True, exist_ok=True)
            json.dump(spec, open(out / tk / "spec.json", "w"), indent=1, default=str)
            mp = step(f"{tk} model write", lambda: model_writer.write_model(spec, out / tk / "model.xlsx"))
            chk = step(f"{tk} model recalc", lambda: recalc.check(out / tk / "model.xlsx")) if mp else None
            if chk:
                o = recalc.outputs(out / tk / "model.xlsx")
                lines.append(f"- Draft model ({chk['engine']}): {chk['n_errors']} formula errors; checks: " +
                             ", ".join(f"{c['label'][:40]}={'T' if c['ok'] else 'F'}" for c in chk["checks"]))
                lines.append(f"- Draft (neutral, unreviewed) values: WACC {o['wacc.wacc']:.2%}, bear/base/bull "
                             f"{o['scen.bear.value']:.2f} / {o['scen.base.value']:.2f} / {o['scen.bull.value']:.2f}, "
                             f"weighted {o['target']:.2f} {spec['currency']}; model rating {o['rating_model']}. "
                             "These are a plumbing test, not a view.")
            src.save()
        # chart
        bench = "XIC.TO" if tk.endswith(".TO") else "IJH"
        def chart():
            s = fetch_market.history(tk, "2y", auto_adjust=True)["Close"]
            b = fetch_market.history(bench, "2y", auto_adjust=True)["Close"]
            return charts.price_vs_benchmark(s, b, tk.replace(".TO", ""), bench.replace(".TO", ""),
                                             f"{tk.replace('.TO', '')} vs {bench.replace('.TO', '')}, 2 years",
                                             "yfinance adjusted closes", out / tk / "price_vs_bench")
        p = step(f"{tk} price chart", chart)
        if p:
            lines.append(f"- Chart: {p.relative_to(ROOT)}")
        lines.append("")

    # sample report render (layout only)
    def sample_report():
        tk = names[0][0]
        src = SourceLog(out / tk / "sources.json")
        sid = src.add("model", "Layout test values", day, "selftest", [])
        for k, _ in report_render.SIDEBAR:
            if k not in src.facts:
                src.fact(k, "sample", sid, note="sample value (layout test)", as_of="11/13/26")
        d = out / tk
        html = report_render.render_html({
            "company": "Sample Company Inc.", "ticker": tk, "exchange": "NYSE", "sector": "Industrials",
            "rating": "Hold", "conviction": "Low", "price_chart": "price_vs_bench.svg",
            "overview_html": "<p>Layout test only. This page checks the cover grid, sidebar, header, "
                             "footer and page numbering.</p>",
            "mandate_flag": "Layout test: not a research view.",
            "sections": [{"title": "Company Overview", "html": "<p>Body text test.</p>" * 30},
                         {"title": "Valuation", "html": "<table class='data'><caption>Table test</caption>"
                          "<tr><th>Item</th><th>FY25A</th></tr><tr><td>Revenue</td><td>1,000.0</td></tr></table>"}],
        }, src, d)
        pdf, engine = report_render.render_pdf(html)
        pngs = report_render.pdf_pages_png(pdf)
        return pdf, engine, len(pngs), report_render.lint(html)
    rep = step("report HTML/PDF render", sample_report)
    if rep:
        lines.append(f"## Report renderer\n- {rep[0].relative_to(ROOT)} via {rep[1]}, {rep[2]} pages; lint: {rep[3] or 'clean'}\n")

    def sample_brief():
        p = out / "brief_sample.md"
        p.write_text("# Quiet week: no action needed\n\n## Do you need to act?\nNo.\n\n"
                     "## Your portfolio\n| Ticker | Rating | Price |\n|---|---|---|\n| (none yet) | | |\n")
        return brief_render.render(p)
    br = step("brief render", sample_brief)
    if br:
        lines.append(f"## Brief renderer\n- {br[0].relative_to(ROOT)}; issues: {br[1] or 'none'}\n")
    import subprocess
    nt = step("notify dry run", lambda: subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "notify.py"), str(br[0]), "--dry-run"],
        capture_output=True, text=True, check=True).stdout.strip())
    lines.append(f"## Notify\n- {nt}\n")

    lines.insert(2, "| Step | Result | Detail |\n|---|---|---|\n" +
                 "\n".join(f"| {a} | {b} | {c[:120]} |" for a, b, c in status) + "\n")
    (out / "results.md").write_text("\n".join(lines))
    print("\n".join(lines))
    return status


if __name__ == "__main__":
    st = run()
    sys.exit(0 if all(s[1] == "PASS" for s in st) else 1)
