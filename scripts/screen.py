"""Quant screens over the universe (screen skill, step 2) and the shortlist (step 3 data).

Scores are 0-100 percentiles within sector (whole universe if a sector has < 5 names).
Composite = max(growth, value, thematic) + setup (0-20). The idea briefs themselves are
written by the /screen skill (web searches, judgment); this module writes the numbers.

Outputs:
  data/universe/YYYY-MM-DD_scores.csv   every scored name with its metrics
  ideas/YYYY-MM-DD/shortlist.csv        top 15 under the sector/Canada constraints
  ideas/YYYY-MM-DD/TICKER.facts.json    metrics for each shortlisted name, with sources
"""
from __future__ import annotations

import datetime as dt
import json
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import yfinance as yf

from . import cache, fetch_edgar, fetch_market
from .config import DATA, IDEAS, settings, themes

STD = ["revenue", "gross_profit", "cogs", "operating_income", "net_income", "eps_diluted",
       "shares_diluted", "da", "capex", "cfo", "interest_expense", "cash", "st_investments", "debt_current",
       "debt_noncurrent", "total_assets", "current_assets", "current_liabilities", "equity"]

YF_MAP = {  # yfinance statement row -> standard name
    "revenue": "Total Revenue", "gross_profit": "Gross Profit", "cogs": "Cost Of Revenue",
    "operating_income": "Operating Income", "net_income": "Net Income", "eps_diluted": "Diluted EPS",
    "shares_diluted": "Diluted Average Shares", "da": "Reconciled Depreciation",
    "interest_expense": "Interest Expense", "cfo": "Operating Cash Flow", "capex": "Capital Expenditure",
    "cash": "Cash And Cash Equivalents", "debt_current": "Current Debt", "debt_noncurrent": "Long Term Debt",
    "total_assets": "Total Assets", "current_assets": "Current Assets",
    "current_liabilities": "Current Liabilities", "equity": "Stockholders Equity",
}


# ---------------- fundamentals ----------------

def fundamentals(yf_ticker: str, cik: float | None) -> tuple[pd.DataFrame, str]:
    """Annual standard lines, oldest first. EDGAR for US filers, yfinance otherwise."""
    if cik and not pd.isna(cik) and not yf_ticker.endswith(".TO"):
        try:
            f = fetch_edgar.companyfacts(int(cik))
            df = fetch_edgar.standard_annuals(f, 6)
            if not df.empty and df["revenue"].notna().sum() >= 3:
                return df.reindex(columns=STD), "edgar"
        except Exception:
            pass
    fin = fetch_market.financials(yf_ticker)
    inc, bal, cf = fin["income_a"], fin["balance_a"], fin["cash_a"]
    cols = {}
    for k, row in YF_MAP.items():
        for tab in (inc, bal, cf):
            if row in tab.index:
                cols[k] = tab.loc[row]
                break
    df = pd.DataFrame(cols)
    df.index = pd.to_datetime(df.index)
    if "capex" in df:
        df["capex"] = df["capex"].abs()
    if "interest_expense" in df:
        df["interest_expense"] = df["interest_expense"].abs()
    return df.sort_index().reindex(columns=STD), "yfinance"


def _g(df, col, i=-1):
    try:
        v = df[col].iloc[i]
        return None if pd.isna(v) else float(v)
    except (IndexError, KeyError):
        return None


def metrics(row: pd.Series) -> dict:
    df, src = fundamentals(row.yf_ticker, row.get("cik"))
    df = df.dropna(subset=["revenue"])
    m = {"yf_ticker": row.yf_ticker, "fund_source": src, "fy_last": None}
    if len(df) < 2:
        return m
    m["fy_last"] = df.index[-1].date().isoformat()
    rev = df["revenue"]
    gp = df["gross_profit"].fillna(rev - df["cogs"])
    op = df["operating_income"]
    ni = df["net_income"]
    debt = df["debt_current"].fillna(0) + df["debt_noncurrent"].fillna(0)
    cash = df["cash"].fillna(0) + df["st_investments"].fillna(0)
    cap_local = row.market_cap_usd * (row.usdcad if row.currency == "CAD" else 1)
    n = min(3, len(df) - 1)
    m["rev_cagr_3y"] = (rev.iloc[-1] / rev.iloc[-1 - n]) ** (1 / n) - 1 if rev.iloc[-1 - n] > 0 else None
    gm, om = gp / rev, op / rev
    m["gross_margin"] = _g(pd.DataFrame({"x": gm}), "x")
    m["op_margin"] = _g(pd.DataFrame({"x": om}), "x")
    m["gm_trend"] = float(gm.iloc[-1] - gm.iloc[-1 - n]) if gm.notna().iloc[[-1, -1 - n]].all() else None
    m["om_trend"] = float(om.iloc[-1] - om.iloc[-1 - n]) if om.notna().iloc[[-1, -1 - n]].all() else None
    ic = (_g(df, "equity") or 0) + float(debt.iloc[-1]) - float(cash.iloc[-1])
    m["roic"] = (_g(df, "operating_income") or 0) * 0.75 / ic if ic > 0 else None
    fcf = (_g(df, "cfo") or np.nan) - (_g(df, "capex") or 0)
    m["fcf"] = fcf
    m["fcf_conversion"] = fcf / ni.iloc[-1] if ni.iloc[-1] and ni.iloc[-1] > 0 else None
    ebitda = (_g(df, "operating_income") or 0) + (_g(df, "da") or 0)
    m["net_debt_ebitda"] = (float(debt.iloc[-1]) - float(cash.iloc[-1])) / ebitda if ebitda > 0 else None
    ev = cap_local + float(debt.iloc[-1]) - float(cash.iloc[-1])
    m["ev_local"] = ev
    m["ev_ebit"] = ev / op.iloc[-1] if op.iloc[-1] and op.iloc[-1] > 0 else None
    m["fcf_yield"] = fcf / cap_local if cap_local and not np.isnan(fcf) else None
    m["pe"] = cap_local / ni.iloc[-1] if ni.iloc[-1] and ni.iloc[-1] > 0 else None
    ie = _g(df, "interest_expense")
    m["interest_coverage"] = (op.iloc[-1] / ie) if ie and ie > 0 else (99.0 if op.iloc[-1] > 0 else None)
    m["rev_decline_2y"] = bool(len(rev) >= 3 and rev.iloc[-1] < rev.iloc[-2] < rev.iloc[-3])
    m["piotroski"] = piotroski(df)
    flags = []
    if m.get("fcf_yield") is not None and m["fcf_yield"] > 0.25:
        flags.append("fcf_yield>25%")
    if m.get("pe") is not None and m["pe"] < 4:
        flags.append("pe<4")
    if m.get("rev_cagr_3y") is not None and m["rev_cagr_3y"] > 1:
        flags.append("rev_cagr>100%")
    m["data_flags"] = ";".join(flags)
    # P/E vs own history: EPS at each FY end vs that year's average price
    eps = df["eps_diluted"].dropna()
    m["pe_hist_median"] = None
    try:
        h = fetch_market.history(row.yf_ticker, "5y")["Close"]
        pes = [h[(h.index > d - pd.Timedelta(days=365)) & (h.index <= d)].mean() / e
               for d, e in eps.items() if e > 0 and (h.index <= d).any()]
        if len(pes) >= 3:
            m["pe_hist_median"] = float(np.median(pes))
    except Exception:
        pass
    return m


def piotroski(df: pd.DataFrame) -> int | None:
    if len(df) < 2:
        return None
    c, p = df.iloc[-1], df.iloc[-2]
    try:
        roa = c.net_income / c.total_assets
        roa_p = p.net_income / p.total_assets
        lev = (c.debt_noncurrent or 0) / c.total_assets
        lev_p = (p.debt_noncurrent or 0) / p.total_assets
        cr = c.current_assets / c.current_liabilities
        cr_p = p.current_assets / p.current_liabilities
        gm = (c.gross_profit or c.revenue - c.cogs) / c.revenue
        gm_p = (p.gross_profit or p.revenue - p.cogs) / p.revenue
        at = c.revenue / c.total_assets
        at_p = p.revenue / p.total_assets
    except (TypeError, ZeroDivisionError):
        return None
    tests = [roa > 0, (c.cfo or 0) > 0, roa > roa_p, (c.cfo or 0) > c.net_income, lev <= lev_p,
             cr > cr_p, (c.shares_diluted or 0) <= (p.shares_diluted or np.inf) * 1.005, gm > gm_p, at > at_p]
    return int(sum(bool(t) for t in tests if not pd.isna(t)))


def estimates(yf_ticker: str) -> dict:
    """NTM-ish growth (+1y revenue estimate growth) and 90-day EPS revision for next FY."""
    def fetch():
        t = yf.Ticker(yf_ticker)
        out = {}
        try:
            re_ = t.revenue_estimate
            out["rev_growth_next_fy"] = float(re_.loc["+1y", "growth"])
            out["rev_growth_this_fy"] = float(re_.loc["0y", "growth"])
        except Exception:
            pass
        try:
            et = t.eps_trend
            out["eps_rev_90d"] = float(et.loc["+1y", "current"] / et.loc["+1y", "90daysAgo"] - 1)
        except Exception:
            pass
        try:
            ip = t.insider_purchases
            row = ip[ip.iloc[:, 0].astype(str).str.startswith("Net Shares")]
            out["insider_net_shares_6m"] = float(row["Shares"].iloc[0])
        except Exception:
            pass
        try:
            ed = t.calendar.get("Earnings Date")
            out["next_earnings"] = ed[0].isoformat() if ed else None
        except Exception:
            pass
        out = {k: (None if isinstance(v, float) and np.isnan(v) else v) for k, v in out.items()}
        if not out:
            raise RuntimeError("empty response (no estimates)")
        return out
    try:
        return cache.cached_json("yfinance", f"est_{yf_ticker}", 7, lambda: fetch_market._paced(fetch))
    except Exception:
        return {}  # not cached; the next run retries


# ---------------- thematic ----------------

def theme_matches(summary: str) -> list[str]:
    s = (summary or "").lower()
    return [name for name, th in themes().items() if any(k.lower() in s for k in th["keywords"])]


def theme_exposure_proxy(cik, theme: str) -> float | None:
    """Share of sentences in the latest 10-K that mention a theme keyword, x5, capped at 1.
    A crude proxy for revenue exposure: the brief must verify against segment disclosures."""
    if not cik or pd.isna(cik):
        return None
    try:
        f = fetch_edgar.filings(int(cik), ["10-K", "40-F"], 1)
        txt = fetch_edgar.document_text(f.url.iloc[0])
    except Exception:
        return None
    sents = re.split(r"(?<=[.!?])\s+", txt)
    kws = [k.lower() for k in themes()[theme]["keywords"]]
    hits = sum(any(k in s.lower() for k in kws) for s in sents)
    return min(1.0, 5 * hits / max(len(sents), 1))


# ---------------- scoring ----------------

def _pct(s: pd.Series, sector: pd.Series, higher_better=True) -> pd.Series:
    out = pd.Series(np.nan, index=s.index)
    for sec, idx in sector.groupby(sector).groups.items():
        grp = s.loc[idx]
        base = grp if grp.notna().sum() >= 5 else s
        r = base.rank(pct=True, ascending=higher_better)
        out.loc[idx] = r.reindex(idx)
    return out * 100


def score(universe: pd.DataFrame, max_workers: int = 6, deep_n: int = 120) -> pd.DataFrame:
    u = universe[universe.excluded.fillna("").eq("")].copy()
    with ThreadPoolExecutor(max_workers) as ex:
        mets = list(ex.map(lambda r: _safe_metrics(r), [r for _, r in u.iterrows()]))
    df = u.merge(pd.DataFrame(mets), on="yf_ticker", how="left")
    # stale fundamentals (latest fiscal year > 18 months old) are not scored: a stale year
    # makes a stock look cheap or fast-growing for no real reason
    fy = pd.to_datetime(df.fy_last, errors="coerce")
    df["stale"] = fy.isna() | (fy < pd.Timestamp.today() - pd.Timedelta(days=548))
    df = df[~df.stale].copy()
    sec = df.sector.fillna("Unknown")

    # value-trap filter
    trap_ok = (df.piotroski.fillna(0) >= 6) & ~df.rev_decline_2y.fillna(False).astype(bool) \
        & (df.interest_coverage.fillna(0) > 3)
    lev_ok = df.net_debt_ebitda.isna() | (df.net_debt_ebitda <= settings()["mandate"]["max_net_debt_to_ebitda"])
    df["lev_ok"], df["trap_ok"] = lev_ok, trap_ok

    # first pass without estimates to choose who gets the slower per-name calls
    g0 = pd.concat([_pct(df.rev_cagr_3y, sec), _pct(df.om_trend, sec), _pct(df.roic, sec),
                    _pct(df.fcf_conversion, sec)], axis=1).mean(axis=1)
    pe_rel = df.pe / df.groupby(sec).pe.transform("median")
    pe_own = df.pe / df.pe_hist_median
    v0 = pd.concat([_pct(df.ev_ebit, sec, False), _pct(df.fcf_yield, sec), _pct(pe_rel, sec, False),
                    _pct(pe_own, sec, False)], axis=1).mean(axis=1)
    theme_sectors = {"Industrials", "Technology", "Utilities", "Basic Materials", "Energy"}
    pick = df.index[(g0.rank(ascending=False) <= deep_n) | (v0.rank(ascending=False) <= deep_n)
                    | df.country_listing.eq("CA")
                    | (df.sector.isin(theme_sectors) & (g0.rank(ascending=False) <= 2 * deep_n))]
    with ThreadPoolExecutor(max_workers) as ex:
        est = list(ex.map(estimates, df.loc[pick, "yf_ticker"]))
    est = pd.DataFrame(est, index=pick)
    for c in ["rev_growth_next_fy", "eps_rev_90d", "insider_net_shares_6m", "next_earnings"]:
        df[c] = est[c] if c in est else np.nan

    df["score_growth"] = pd.concat([
        _pct(df.rev_cagr_3y, sec), _pct(df.rev_growth_next_fy, sec), _pct(df.gm_trend, sec),
        _pct(df.om_trend, sec), _pct(df.roic, sec), _pct(df.fcf_conversion, sec),
        _pct(df.eps_rev_90d, sec)], axis=1).mean(axis=1).where(lev_ok, 0)
    insider = np.where(df.insider_net_shares_6m.fillna(0) > 0, 10, 0)
    df["score_value"] = (v0 + insider).clip(upper=100).where(trap_ok & lev_ok, 0)

    # thematic: summary keyword match, then 10-K exposure proxy for matches
    th_scores, th_names, th_exp = [], [], []
    for idx, r in df.iterrows():
        if idx not in pick:  # theme work only for names already in contention (keeps Yahoo calls low)
            th_scores.append(0.0), th_names.append(""), th_exp.append(None)
            continue
        try:
            summary = fetch_market.info(r.yf_ticker).get("longBusinessSummary", "")
        except Exception:
            summary = ""
        if not summary and r.get("cik") and not pd.isna(r.get("cik")):
            summary = str(r.get("industry") or "")
        hits = theme_matches(summary)
        best, bname, bexp = 0.0, "", None
        for h in hits:
            exp = theme_exposure_proxy(r.get("cik"), h)
            if exp is None or exp >= themes()[h]["min_exposure"]:
                sc = 60 + 40 * (exp if exp is not None else 0.5)
                if sc > best:
                    best, bname, bexp = sc, h, exp
        th_scores.append(best), th_names.append(bname), th_exp.append(bexp)
    df["score_thematic"], df["theme"], df["theme_exposure_proxy"] = th_scores, th_names, th_exp
    for th in set(df.theme) - {""}:  # penalize top-decile valuation within a theme
        m = df.theme.eq(th)
        rich = df.loc[m, "ev_ebit"].rank(pct=True) > 0.9
        df.loc[rich[rich].index, "score_thematic"] -= 20
    df.loc[~lev_ok, "score_thematic"] = 0

    # setup (0-20): under-coverage + a dated earnings print inside 90 days
    size_bucket = pd.qcut(df.market_cap_usd, 4, labels=False, duplicates="drop")
    cov_med = df.groupby(size_bucket).analysts.transform("median")
    under = (df.analysts.fillna(0) < cov_med).astype(int) * 12
    soon = pd.to_datetime(df.next_earnings, errors="coerce")
    near = ((soon - pd.Timestamp.today()).dt.days.between(0, 90)).astype(int) * 8
    df["score_setup"] = under + near

    styles = df[["score_growth", "score_value", "score_thematic"]]
    df["style"] = styles.idxmax(axis=1).str.replace("score_", "")
    df["composite"] = styles.max(axis=1) + df.score_setup
    return df.sort_values("composite", ascending=False)


def _safe_metrics(r):
    try:
        return metrics(r)
    except Exception as e:
        return {"yf_ticker": r.yf_ticker, "metrics_error": str(e)[:100]}


def shortlist(scored: pd.DataFrame, n: int = 15, per_sector: int = 3, min_ca: int = 3) -> pd.DataFrame:
    picks, count = [], {}
    ca = scored[scored.country_listing.eq("CA") & (scored.composite > 0)].head(min_ca)
    for _, r in pd.concat([ca, scored]).drop_duplicates("yf_ticker").iterrows():
        if len(picks) >= n:
            break
        s = r.sector or "Unknown"
        if count.get(s, 0) >= per_sector:
            continue
        picks.append(r)
        count[s] = count.get(s, 0) + 1
    return pd.DataFrame(picks).sort_values("composite", ascending=False)


def run(date: dt.date | None = None, universe_csv=None) -> pd.DataFrame:
    date = date or dt.date.today()
    u = pd.read_csv(universe_csv or DATA / "universe" / f"{date.isoformat()}.csv")
    scored = score(u)
    n_stale = int((~u.yf_ticker.isin(scored.yf_ticker) & u.excluded.fillna("").eq("")).sum())
    print(f"not scored (stale or missing fundamentals): {n_stale}")
    scored.to_csv(DATA / "universe" / f"{date.isoformat()}_scores.csv", index=False)
    sl = shortlist(scored)
    out = IDEAS / date.isoformat()
    out.mkdir(parents=True, exist_ok=True)
    sl.to_csv(out / "shortlist.csv", index=False)
    for _, r in sl.iterrows():
        facts = {k: (None if (isinstance(v, float) and np.isnan(v)) else v) for k, v in r.items()}
        facts["_sources"] = {"fundamentals": r.get("fund_source"), "prices": "yfinance batch download",
                             "shares": "SEC XBRL frames dei:EntityCommonStockSharesOutstanding (US)",
                             "estimates": "yfinance revenue_estimate / eps_trend"}
        (out / f"{r.yf_ticker}.facts.json").write_text(json.dumps(facts, indent=1, default=str))
    return sl


if __name__ == "__main__":
    sl = run()
    print(sl[["yf_ticker", "long_name", "sector", "style", "composite", "market_cap_usd"]].to_string())
