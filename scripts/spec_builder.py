"""Draft a model spec (see model_writer.SPEC_DOC) from filings and market data, and log
every input in sources.json. /research then edits the assumptions (segments, scenarios,
probabilities) with its own judgment before the model is final.

Defaults are deliberately neutral: base growth = consensus, margins = 3-year average.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

from . import fetch_api, fetch_edgar, fetch_macro, fetch_market, ratings
from .sources import SourceLog

MN = 1e6


def _clean(x, default=0.0):
    try:
        x = float(x)
        return default if math.isnan(x) else x
    except (TypeError, ValueError):
        return default


def history_frame(ticker: str, src: SourceLog) -> tuple[pd.DataFrame, dict]:
    """Annual standard lines (USD/CAD mn) + LTM dict, with source ids."""
    from .screen import fundamentals
    cik = fetch_edgar.cik_for(ticker)
    df, fam = fundamentals(ticker, cik)
    meta = {"cik": cik, "family": fam}
    if fam == "edgar":
        f = fetch_edgar.companyfacts(cik)
        k = fetch_edgar.filings(cik, ["10-K", "40-F", "20-F"], 1).iloc[0]
        meta["annual_src"] = src.add("edgar", f"{k.form} for fiscal year ended {k.reportDate}", k.filingDate, k.url,
                                     ["historicals"])
        meta["xbrl_src"] = src.add("edgar", "SEC XBRL companyfacts API", dt.date.today().isoformat(),
                                   f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", ["historicals"])
        ltm = {}
        for key in ("revenue", "operating_income", "net_income", "eps_diluted"):
            unit = "USD/shares" if key == "eps_diluted" else "USD"
            v, end = fetch_edgar.ltm(f, fetch_edgar.TAGS[key], unit)
            ltm[key] = v
            ltm["end"] = end
        q = fetch_edgar.filings(cik, ["10-Q", "10-K", "6-K", "40-F"], 1).iloc[0]
        meta["latest_src"] = src.add("edgar", f"{q.form} for period ended {q.reportDate}", q.filingDate, q.url,
                                     ["balance sheet", "LTM"])
        bs = {}
        for key in ("cash", "st_investments", "debt_current", "debt_noncurrent", "lease_liab", "equity",
                    "equity_incl_nci", "nci", "preferred"):
            v, end, _ = fetch_edgar.latest_instant(f, fetch_edgar.TAGS[key])
            ref = ltm.get("end")
            # ignore stale tags (a company that stopped using a tag years ago)
            fresh = end is not None and (ref is None or abs((end - ref).days) <= 100)
            bs[key] = float(v) if (v is not None and fresh) else 0.0
        meta["bs"] = bs
        meta["bs_date"] = str(ltm.get("end").date()) if ltm.get("end") is not None else None
        meta["ltm"] = ltm
        meta["currency"] = fetch_edgar.reporting_currency(f)
    else:
        meta["annual_src"] = src.add("yfinance", f"{ticker} annual statements (yfinance)", dt.date.today().isoformat(),
                                     f"yfinance Ticker('{ticker}').income_stmt/balance_sheet/cashflow", ["historicals"])
        fin = fetch_market.financials(ticker)
        q = fin["income_q"]
        ltm = {}
        for key, row in (("revenue", "Total Revenue"), ("operating_income", "Operating Income"),
                         ("net_income", "Net Income"), ("eps_diluted", "Diluted EPS")):
            ltm[key] = float(q.loc[row].iloc[:4].sum()) if row in q.index and q.loc[row].iloc[:4].notna().all() else None
        bq = fin["balance_q"]
        get = lambda r: _clean(bq.loc[r].iloc[0]) if r in bq.index else 0.0  # noqa: E731
        meta["bs"] = {"cash": get("Cash And Cash Equivalents"), "debt_current": get("Current Debt"),
                      "debt_noncurrent": get("Long Term Debt"), "lease_liab": get("Long Term Capital Lease Obligation"),
                      "equity": get("Stockholders Equity"), "nci": get("Minority Interest"), "preferred": 0.0,
                      "equity_incl_nci": get("Total Equity Gross Minority Interest")}
        meta["bs_date"] = str(bq.columns[0].date()) if len(bq.columns) else None
        meta["latest_src"] = src.add("yfinance", f"{ticker} quarterly statements (yfinance)",
                                     dt.date.today().isoformat(), f"yfinance Ticker('{ticker}').quarterly_*",
                                     ["balance sheet", "LTM"])
        meta["ltm"] = ltm
        meta["currency"] = safe_info(ticker).get("financialCurrency") or "CAD"
    return df, meta


def fy_label(d: pd.Timestamp, actual=True) -> str:
    # fiscal years labeled by the calendar year in which they end (most common convention)
    return f"FY{str(d.year)[2:]}{'A' if actual else 'E'}"


def safe_info(ticker: str) -> dict:
    """yfinance info, or {} when Yahoo is throttling (callers fall back to SEC data)."""
    try:
        return fetch_market.info(ticker)
    except Exception:
        return {}


def peer_row_sec(peer: str, src: SourceLog, fx: float, base_currency: str) -> dict:
    """Peer row from SEC XBRL (LTM) + yfinance price history, used when Yahoo profile and
    estimate endpoints are unavailable. Multiples are LTM, and the row says so."""
    cik = fetch_edgar.cik_for(peer)
    if not cik:
        raise RuntimeError(f"no SEC data for peer {peer} and Yahoo unavailable")
    f = fetch_edgar.companyfacts(cik)
    cur = fetch_edgar.reporting_currency(f)
    q = fetch_market.last_close(peer)
    sh, _ = fetch_edgar.shares_outstanding(f)
    rev, end = fetch_edgar.ltm(f, fetch_edgar.TAGS["revenue"])
    op, _ = fetch_edgar.ltm(f, fetch_edgar.TAGS["operating_income"])
    da, _ = fetch_edgar.ltm(f, fetch_edgar.TAGS["da"])
    eps, _ = fetch_edgar.ltm(f, fetch_edgar.TAGS["eps_diluted"], "USD/shares")
    q4 = fetch_edgar.quarterly(f, fetch_edgar.TAGS["revenue"])
    g = float(q4.tail(4).sum() / q4.iloc[-8:-4].sum() - 1) if len(q4) >= 8 else 0.0
    inst = lambda k: (fetch_edgar.latest_instant(f, fetch_edgar.TAGS[k])[0] or 0.0)  # noqa: E731
    debt = inst("debt_current") + inst("debt_noncurrent")
    cash = inst("cash")
    conv = 1.0 if cur == base_currency else ((1 / fx) if cur == "CAD" else fx)
    mcap = (sh or 0) * q.price
    sid = src.add("edgar", f"{peer} XBRL companyfacts (LTM to {end.date() if end is not None else '?'})",
                  dt.date.today().isoformat(), f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                  ["comps"])
    return {"ticker": peer, "name": fetch_edgar.submissions(cik)["name"].title(), "why": "",
            "mcap": mcap * conv / MN, "ev": (mcap + debt - cash) * conv / MN,
            "ntm_rev": (rev or 0) * conv / MN, "ntm_ebitda": ((op or 0) + (da or 0)) * conv / MN,
            "ntm_eps": eps or 0.0, "price": q.price, "ntm_growth": g,
            "src": f"[{sid}] SEC XBRL LTM (Yahoo estimates unavailable): multiples are LTM, not NTM; "
                   f"growth = LTM vs prior LTM revenue"}


def peer_row(peer: str, src: SourceLog, fx: float, base_currency: str) -> dict:
    i = safe_info(peer)
    if not i:
        return peer_row_sec(peer, src, fx, base_currency)
    est = {}
    try:
        from .screen import estimates
        est = estimates(peer)
    except Exception:
        pass
    g = est.get("rev_growth_next_fy")
    rev = _clean(i.get("totalRevenue"))
    ebitda = _clean(i.get("ebitda"))
    conv = 1.0
    cur = i.get("financialCurrency") or i.get("currency")
    if cur != base_currency:
        conv = (1 / fx) if cur == "CAD" else fx
    sid = src.add("yfinance", f"{peer} market data and estimates (yfinance)", dt.date.today().isoformat(),
                  f"yfinance Ticker('{peer}').info, revenue_estimate", ["comps"])
    gg = g if g is not None else 0.0  # multiples fall back to trailing figures
    return {"ticker": peer, "name": i.get("shortName") or peer, "why": "",
            "mcap": _clean(i.get("marketCap")) * conv / MN, "ev": _clean(i.get("enterpriseValue")) * conv / MN,
            "ntm_rev": rev * (1 + gg) * conv / MN, "ntm_ebitda": ebitda * (1 + gg) * conv / MN,
            "ntm_eps": _clean(i.get("forwardEps")), "price": _clean(i.get("currentPrice") or i.get("regularMarketPrice")),
            "ntm_growth": g,  # None when no consensus: never a fabricated 0.0 (shows blank in the model, n/a in reports)
            "basis": "NTM" if g is not None else "LTM",
            "src": (f"[{sid}] yfinance; NTM revenue/EBITDA = LTM x (1 + next-FY consensus revenue growth)" if g is not None
                    else f"[{sid}] yfinance; no consensus available: multiples on trailing (LTM) figures, growth n/a")}


def draft(ticker: str, src: SourceLog, peers: list[str], exchange: str, as_of: dt.date | None = None) -> dict:
    as_of = as_of or dt.date.today()
    df, meta = history_frame(ticker, src)
    df = df.dropna(subset=["revenue"]).tail(5)
    q = fetch_market.last_close(ticker)
    inf = safe_info(ticker)
    psid = src.add("yfinance", f"{ticker} daily prices (yfinance)", q.date.isoformat(),
                   f"yfinance Ticker('{ticker}').history", ["sidebar.price", "range52"])
    cur = meta["currency"]
    fx, fx_date, fx_src = fetch_market.usdcad()
    fxsid = src.add("boc" if fx_src == "boc" else "yfinance", "USD/CAD exchange rate (FXUSDCAD)",
                    fx_date.isoformat(), "https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json",
                    ["fx"])
    hist_labels = [fy_label(d) for d in df.index]
    last_fy_end = df.index[-1]
    fy_proj = [fy_label(last_fy_end + pd.DateOffset(years=i + 1), False) for i in range(5)]
    fy1_end = (last_fy_end + pd.DateOffset(years=1)).date()
    stub = max(0.0, min(1.0, (fy1_end - as_of).days / 365.0))

    rev = df.revenue / MN
    avg = lambda s: float(np.nanmean(s.tail(3)))  # noqa: E731
    gm = avg((df.gross_profit.fillna(df.revenue - df.cogs)) / df.revenue)
    da_pct = avg(df.da / df.revenue) if df.da.notna().any() else 0.03
    ebitda_m = avg((df.operating_income + df.da.fillna(0)) / df.revenue)
    capex_pct = avg(df.capex / df.revenue) if df.capex.notna().any() else da_pct
    tax_rate = 0.25
    sbc_pct = 0.0
    if meta["family"] == "edgar":
        f = fetch_edgar.companyfacts(meta["cik"])
        sbc = fetch_edgar.annual(f, fetch_edgar.TAGS["sbc"])
        tax = fetch_edgar.annual(f, fetch_edgar.TAGS["tax"])
        pre = fetch_edgar.annual(f, fetch_edgar.TAGS["pretax"])
        if len(sbc):
            sbc_pct = float((sbc / df.revenue.reindex(sbc.index)).dropna().tail(3).mean())
        if len(tax) and len(pre):
            t = (tax / pre).dropna().tail(3)
            tax_rate = float(t.clip(0.1, 0.35).mean()) if len(t) else 0.25
    nwc0 = _clean(df.current_assets.iloc[-1]) - _clean(df.cash.iloc[-1]) - (
        _clean(df.current_liabilities.iloc[-1]) - _clean(df.debt_current.iloc[-1]))
    nwc_pct = nwc0 / df.revenue.iloc[-1]

    est = {}
    try:
        from .screen import estimates
        est = estimates(ticker)
    except Exception:
        pass
    esid = src.add("yfinance", f"{ticker} consensus estimates (yfinance revenue_estimate / eps_trend)",
                   as_of.isoformat(), f"yfinance Ticker('{ticker}').revenue_estimate", ["consensus"])
    import yfinance as yf
    t = yf.Ticker(ticker)
    try:
        re_ = t.revenue_estimate
        ee = t.earnings_estimate
        cons_rev = [float(re_.loc["0y", "avg"]) / MN, float(re_.loc["+1y", "avg"]) / MN]
        cons_eps = [float(ee.loc["0y", "avg"]), float(ee.loc["+1y", "avg"])]
        g1 = cons_rev[0] / rev.iloc[-1] - 1
        g2 = cons_rev[1] / cons_rev[0] - 1
    except Exception:
        # consensus unavailable: never invent it. Model shows n/a; base growth uses 3-yr history.
        cons_rev, cons_eps = [None, None], [None, None]
        hist_g = float((rev.iloc[-1] / rev.iloc[-4]) ** (1 / 3) - 1) if len(rev) >= 4 else 0.03
        g1 = g2 = hist_g
    # base volume growth path: consensus for 2 years, fading to 3% by year 5
    base_g = [g1, g2] + list(np.linspace(g2, 0.03, 4)[1:])
    flat = lambda v: [v] * 5  # noqa: E731
    sc = lambda b, up, dn: {"Bull": [x + up for x in b], "Base": b, "Bear": [x + dn for x in b]}  # noqa: E731

    bs = meta["bs"]
    debt = (bs.get("debt_current", 0) + bs.get("debt_noncurrent", 0)) / MN
    cash = (bs.get("cash", 0) + bs.get("st_investments", 0)) / MN
    eq = (bs.get("equity_incl_nci") or bs.get("equity", 0)) / MN
    shares_basic = _clean(inf.get("sharesOutstanding")) / MN
    cik = meta.get("cik")
    if cik and meta["family"] == "edgar":
        s, _ = fetch_edgar.shares_outstanding(fetch_edgar.companyfacts(cik))
        shares_basic = (s or shares_basic * MN) / MN
    dil0 = _clean(df.shares_diluted.iloc[-1]) / MN or shares_basic
    int_exp = _clean(df.interest_expense.iloc[-1]) / MN
    kd = min(0.12, max(0.03, int_exp / debt)) if debt > 0 else 0.06
    dy, dy_src = fetch_market.forward_dividend_yield(ticker, q.price)
    dps0 = dy * q.price

    rf, rf_date, rf_lab = fetch_macro.risk_free(cur)
    rfsid = src.add("fred" if cur == "USD" else "boc", rf_lab, rf_date,
                    "https://fred.stlouisfed.org/series/DGS10" if cur == "USD"
                    else "https://www.bankofcanada.ca/valet/observations/BD.CDN.10YR.DQ.YLD/json", ["wacc.rf"])
    erp, erp_lab = fetch_macro.implied_erp()
    erpsid = src.add("damodaran", erp_lab, as_of.isoformat(),
                     "https://pages.stern.nyu.edu/~adamodar/pc/datasets/histimpl.xls", ["wacc.erp"])
    bench = "^GSPTSE" if cur == "CAD" else "^GSPC"
    try:
        beta_reg, nobs = fetch_market.weekly_beta(ticker, bench)
    except Exception:
        beta_reg, nobs = 1.0, 0
    bsid = src.add_desk(f"beta_regression ({ticker} vs {bench}, {nobs} weekly returns; desk calc on yfinance prices)",
                        "model.xlsx Inputs (beta, 5-year weekly regression)", ["wacc.beta_regression"])
    mcap = q.price * shares_basic
    de = debt / mcap if mcap else 0.0

    comps, skipped = [], []
    for p in peers:
        try:
            comps.append(peer_row(p, src, fx, cur))
        except Exception as e:  # delisted, acquired, or no data: skip and say so
            skipped.append(f"{p}: {e}")
    if len(comps) < 3:
        raise RuntimeError(f"fewer than 3 usable peers ({skipped})")
    med_mult = float(np.nanmedian([c["ev"] / c["ntm_ebitda"] for c in comps if c["ntm_ebitda"] > 0])) if comps else 10.0
    lo52, hi52, _ = fetch_market.range_52w(ticker)
    pt = fetch_api.price_target_consensus(ticker) or {}
    hist_lines = {
        "Income statement": [
            ["Revenue", list(rev.values), _clean(meta["ltm"].get("revenue")) / MN, "mn"],
            ["Gross profit", list((df.gross_profit.fillna(df.revenue - df.cogs) / MN).values), None, "mn"],
            ["Operating income (EBIT)", list((df.operating_income / MN).values),
             _clean(meta["ltm"].get("operating_income")) / MN, "mn"],
            ["D&A", list((df.da / MN).values), None, "mn"],
            ["Net income", list((df.net_income / MN).values), _clean(meta["ltm"].get("net_income")) / MN, "mn"],
            ["Diluted EPS", list(df.eps_diluted.values), meta["ltm"].get("eps_diluted"), "ps"],
            ["Diluted shares (mn)", list((df.shares_diluted / MN).values), None, "num"],
        ],
        "Balance sheet": [
            ["Cash", list((df.cash / MN).values), cash, "mn"],
            ["Total debt", list(((df.debt_current.fillna(0) + df.debt_noncurrent.fillna(0)) / MN).values), debt, "mn"],
            ["Total assets", list((df.total_assets / MN).values), None, "mn"],
            ["Shareholders' equity", list((df.equity / MN).values), _clean(bs.get("equity")) / MN, "mn"],
        ],
        "Cash flow": [
            ["Cash from operations", list((df.cfo / MN).values), None, "mn"],
            ["Capital expenditures", list((df.capex / MN).values), None, "mn"],
            ["Free cash flow", list(((df.cfo - df.capex) / MN).values), None, "mn"],
        ],
    }
    for sec in hist_lines.values():
        for ln in sec:
            ln[1] = [None if (v is None or (isinstance(v, float) and math.isnan(v))) else float(v) for v in ln[1]]
            if isinstance(ln[2], float) and (math.isnan(ln[2]) or ln[2] == 0):
                ln[2] = None
    base_rev = float(rev.iloc[-1])
    spec = {
        "ticker": ticker, "company": inf.get("longName") or (fetch_edgar.submissions(cik)["name"] if cik else ticker), "exchange": exchange, "currency": cur,
        "units": f"{cur} mn", "date": as_of.isoformat(), "price": round(q.price, 2),
        "price_date": q.date.strftime("%m/%d/%y"), "price_src": f"[{psid}] yfinance close",
        "fy_hist": hist_labels, "ltm_label": f"LTM {meta['bs_date'] or ''}".strip(),
        "fy_proj": fy_proj, "base_year": hist_labels[-1], "stub": round(stub, 3),
        "historicals": hist_lines, "hist_src": f"[{meta['annual_src']}] annual filing; XBRL / statements",
        "hist_note": "Values as last reported (restatements replace originals in XBRL).",
        "segments": [{"name": "Total company", "d1_label": "Volume index", "d2_label": "Revenue per volume unit",
                      "scale": 1, "base_d1": 100.0, "base_d2": base_rev / 100, "d1_src": "Index, base year = 100",
                      "d2_src": f"[{meta['annual_src']}] {hist_labels[-1]} revenue / 100",
                      "d1_growth": sc(base_g, 0.04, -0.06), "d2_growth": {s: flat(0.0) for s in ("Bull", "Base", "Bear")},
                      "d1g_src": (f"[{esid}] consensus revenue growth FY1-FY2, fading to 3%" if cons_rev[0]
                                  else "3-year revenue CAGR (consensus unavailable), fading to 3%")}],
        "ops": {
            "gross_margin": {"values": sc(flat(gm), 0.01, -0.015), "src": "3-year average"},
            "ebitda_margin": {"values": sc(flat(ebitda_m), 0.015, -0.03), "src": "3-year average (EBIT + D&A)"},
            "da_pct": {"values": {s: flat(da_pct) for s in ("Bull", "Base", "Bear")}, "src": "3-year average"},
            "capex_pct": {"values": {s: flat(capex_pct) for s in ("Bull", "Base", "Bear")}, "src": "3-year average"},
            "nwc_pct": {"values": {s: flat(nwc_pct) for s in ("Bull", "Base", "Bear")}, "src": "Latest fiscal year"},
            "sbc_pct": {"values": {s: flat(sbc_pct) for s in ("Bull", "Base", "Bear")}, "src": "3-year average"},
            "tax_rate": {"values": {s: tax_rate for s in ("Bull", "Base", "Bear")}, "src": "3-year effective, 10-35% band"},
            "int_rate": {"values": {s: kd for s in ("Bull", "Base", "Bear")}, "src": "Interest expense / debt"},
            "cash_yield": {"values": {s: 0.03 for s in ("Bull", "Base", "Bear")}, "src": "Assumed"},
            "nci_share": {"values": {s: 0.0 for s in ("Bull", "Base", "Bear")}, "src": "Assumed"},
            "share_change": {"values": {s: flat(0.0) for s in ("Bull", "Base", "Bear")}, "src": "Flat"},
            "dps_growth": {"values": {s: flat(0.0) for s in ("Bull", "Base", "Bear")}, "src": "Flat"},
            "buybacks": {"values": {s: flat(0.0) for s in ("Bull", "Base", "Bear")}, "src": "None assumed"},
            "debt_repay": {"values": {s: flat(0.0) for s in ("Bull", "Base", "Bear")}, "src": "None assumed"},
            "tg": {"values": {"Bull": 0.03, "Base": 0.025, "Bear": 0.02}, "src": "Below long-run nominal GDP"},
            "exit_mult": {"values": {"Bull": med_mult + 1, "Base": med_mult, "Bear": med_mult - 2},
                          "src": "Peer median NTM EV/EBITDA (Comps tab)"},
        },
        "base_bs": {"cash": cash, "nwc": nwc0 / MN, "ppe": _clean(df.ppe.iloc[-1] if "ppe" in df else 0) / MN,
                    "debt": debt, "equity": eq, "leases": _clean(bs.get("lease_liab")) / MN,
                    "preferred": _clean(bs.get("preferred")) / MN, "nci": _clean(bs.get("nci")) / MN,
                    "investments": 0.0, "dps": dps0, "shares_diluted": dil0,
                    "dps_src": dy_src, "shares_src": f"[{meta['annual_src']}]"},
        "bs_src": f"[{meta['latest_src']}] latest filing ({meta['bs_date']})",
        "wacc": {"rf": rf, "rf_src": f"[{rfsid}] {rf_lab}, {rf_date}", "erp": erp, "erp_src": f"[{erpsid}] {erp_lab}",
                 "beta_regression": beta_reg, "beta_reg_src": f"Desk regression on yfinance prices [{psid}]: {nobs} weekly obs vs {bench}",
                 "beta_unlevered": 1.0, "beta_u_src": "SET: Damodaran industry unlevered beta",
                 "target_de": de, "pretax_kd": kd, "kd_src": "Interest expense / total debt, latest FY",
                 "tax": 0.25 if cur == "USD" else 0.265, "target_debt_weight": de / (1 + de)},
        "bridge": {"basic_shares": shares_basic, "rsus": 0.0, "options": 0.0, "option_strike": 0.0,
                   "treat_leases_as_debt": False, "src": "Cover page share count; SET equity awards from 10-K"},
        "probs": {"Bull": 0.25, "Base": 0.5, "Bear": 0.25},
        "consensus": {"revenue": cons_rev, "eps": cons_eps, "src": f"[{esid}] yfinance consensus",
                      "target_low": _clean(inf.get("targetLowPrice")) or None,
                      "target_high": _clean(inf.get("targetHighPrice")) or None,
                      "target_mean": _clean(inf.get("targetMeanPrice")) or None,
                      "target_n": inf.get("numberOfAnalystOpinions"), "target_api": pt},
        "comps": comps, "range52": [lo52, hi52],
        "fx_cost": ratings.fx_drag(inf.get("country", ""), q.currency), "div_yield": dy,
        "div_src": dy_src, "rating_flags": {"variant": False, "catalyst": False}, "gap_explained": False,
        "_meta": {"fx": fx, "fx_date": fx_date.isoformat(), "fx_sid": fxsid, "price_sid": psid, "est_sid": esid,
                  "annual_sid": meta["annual_src"], "latest_sid": meta["latest_src"], "bs_date": meta["bs_date"],
                  "ltm": {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in meta["ltm"].items()},
                  "family": meta["family"], "cik": cik, "peers_skipped": skipped, "country": inf.get("country"),
                  "sector": inf.get("sector"), "industry": inf.get("industry")},
    }
    return spec
