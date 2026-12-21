"""Cross-source validation (RESEARCH_DESK_RULES.md: yfinance must be checked before a number is used).

Each check returns a dict: {ok, primary, secondary, diff, note}. ok is None when no
second source was available; the caller must then label the number single-source.
"""
from __future__ import annotations

from . import fetch_api, fetch_edgar, fetch_market


def _info(ticker):
    try:
        return fetch_market.info(ticker)
    except Exception:
        return {}


def _cmp(a, b, tol):
    if a is None or b is None:
        return None, None
    d = abs(a - b) / max(abs(b), 1e-9)
    return d <= tol, d


def price(ticker: str, tol: float = 0.005) -> dict:
    q = fetch_market.last_close(ticker)
    sec = fetch_api.historical_close(ticker, q.date.isoformat()) if fetch_api.available() else None
    ok, d = _cmp(q.price, sec, tol)
    return {"check": "price", "ok": ok, "primary": q.price, "date": q.date.isoformat(),
            "currency": q.currency, "secondary": sec, "diff": d,
            "note": "yfinance vs " + (fetch_api.provider() if sec is not None else "none (no API key)")}


def shares(ticker: str, tol: float = 0.03) -> dict:
    """yfinance sharesOutstanding vs the dei cover-page count in the latest SEC filing."""
    y = _info(ticker).get("sharesOutstanding")
    cik = fetch_edgar.cik_for(ticker)
    s, end = (None, None)
    if cik:
        s, end = fetch_edgar.shares_outstanding(fetch_edgar.companyfacts(cik))
    ok, d = _cmp(y, s, tol)
    return {"check": "shares", "ok": ok, "primary": y, "secondary": s,
            "secondary_as_of": str(end.date()) if end is not None else None, "diff": d,
            "note": "yfinance vs SEC dei:EntityCommonStockSharesOutstanding" if s else "no SEC filer"}


def revenue_ltm(ticker: str, tol: float = 0.02) -> dict:
    y = _info(ticker).get("totalRevenue")
    cik = fetch_edgar.cik_for(ticker)
    s = end = None
    if cik:
        s, end = fetch_edgar.ltm(fetch_edgar.companyfacts(cik), fetch_edgar.TAGS["revenue"])
    ok, d = _cmp(y, s, tol)
    return {"check": "revenue_ltm", "ok": ok, "primary": y, "secondary": s,
            "secondary_as_of": str(end.date()) if end is not None else None, "diff": d,
            "note": "yfinance totalRevenue vs SEC XBRL sum of last 4 quarters" if s else "no SEC XBRL"}


def all_checks(ticker: str) -> list[dict]:
    return [price(ticker), shares(ticker), revenue_ltm(ticker)]
