"""Build the US + Canadian mid-cap universe (screen skill, step 1).

US list:  SEC company_tickers_exchange (NYSE, Nasdaq). Shares from the SEC XBRL frames API
          (dei:EntityCommonStockSharesOutstanding, latest of the last 4 quarters).
TSX list: S&P/TSX Composite constituents from Wikipedia (MediaWiki API, CC BY-SA). TSX names
          large enough for the USD 2B floor are nearly all in the Composite; non-index names
          are a known gap (noted in the output).
Prices/volume: yfinance batch download. Details (sector, country, quote type): yfinance
          .info for names that pass the size filter, cached weekly.

Output: data/universe/YYYY-MM-DD.csv
"""
from __future__ import annotations

import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import requests

from . import cache, fetch_edgar, fetch_market, ledger
from .config import DATA, settings

NA_COUNTRIES = {"United States", "Canada"}
# Domiciles common for North American operating companies; not ADRs. Kept, but flagged.
NA_DOMICILE_OK = {"Bermuda", "Puerto Rico", "Cayman Islands"}


def _quarters_back(n: int, today: dt.date | None = None) -> list[str]:
    today = today or dt.date.today()
    q = (today.month - 1) // 3 + 1
    y = today.year
    out = []
    for _ in range(n):
        q -= 1
        if q == 0:
            q, y = 4, y - 1
        out.append(f"CY{y}Q{q}I")
    return out


def us_candidates() -> pd.DataFrame:
    t = fetch_edgar.ticker_table()
    t = t[t.exchange.isin(["NYSE", "Nasdaq"])].copy()
    # drop warrants, units, rights, preferreds: keep plain tickers and single-letter class suffixes
    t = t[t.ticker.str.match(r"^[A-Z]{1,5}(-[A-Z])?$")]
    t = t[~((t.ticker.str.len() == 5) & t.ticker.str[-1].isin(list("WRUP")))]
    shares = []
    for per in _quarters_back(4):
        try:
            f = fetch_edgar.frame("dei", "EntityCommonStockSharesOutstanding", "shares", per)
            f["period"] = per
            shares.append(f[["cik", "val", "end", "period"]])
        except Exception:
            continue
    s = pd.concat(shares).sort_values("end").drop_duplicates("cik", keep="last")
    t = t.merge(s.rename(columns={"val": "shares_sec", "end": "shares_asof"}), on="cik", how="left")
    t["yf_ticker"] = t.ticker
    t["country_listing"] = "US"
    # one row per company: prefer the line with most shares data (multi-class firms)
    return t.drop_duplicates("cik", keep="first")


def tsx_candidates() -> pd.DataFrame:
    def fetch():
        r = requests.get("https://en.wikipedia.org/w/api.php", params={
            "action": "parse", "page": "S&P/TSX Composite Index", "prop": "text",
            "format": "json", "formatversion": 2},
            headers={"User-Agent": "equity-research-desk/1.0 (personal research)"}, timeout=30)
        r.raise_for_status()
        return r.json()["parse"]["text"]
    html = cache.cached_json("wikipedia", "sptsx_composite", 7, fetch)
    from io import StringIO
    tables = pd.read_html(StringIO(html), keep_default_na=False)
    tab = next(tb for tb in tables if any("Symbol" in str(c) or "Ticker" in str(c) for c in tb.columns))
    col = next(c for c in tab.columns if "Symbol" in str(c) or "Ticker" in str(c))
    name_col = next((c for c in tab.columns if "Company" in str(c) or "Name" in str(c)), col)
    df = pd.DataFrame({"ticker": tab[col].astype(str).str.strip(), "name": tab[name_col]})
    df["yf_ticker"] = df.ticker.str.replace(".", "-", regex=False).str.upper() + ".TO"
    df["exchange"] = "TSX"
    df["country_listing"] = "CA"
    return df


def _info_row(tk: str) -> dict:
    """yfinance details (TSX names, and US names SEC cannot classify)."""
    try:
        i = fetch_market.info(tk)
    except Exception as e:  # yfinance hiccup: keep going, flag it
        return {"yf_ticker": tk, "info_error": str(e)[:80]}
    return {"yf_ticker": tk, "long_name": i.get("longName"), "sector": i.get("sector"),
            "industry": i.get("industry"), "country": i.get("country"),
            "quote_type": i.get("quoteType"), "market_cap_yf": i.get("marketCap"),
            "currency": i.get("currency"), "total_revenue": i.get("totalRevenue"),
            "analysts": i.get("numberOfAnalystOpinions"), "short_pct_float": i.get("shortPercentOfFloat"),
            "shares_yf": i.get("sharesOutstanding")}


OPERATING_FORMS = {"10-K", "10-Q", "20-F", "40-F", "10-K/A", "6-K"}


def _sec_row(cik: int) -> dict:
    """Classification from SEC submissions (official; no Yahoo dependency)."""
    from . import sic as sicmap
    try:
        s = fetch_edgar.submissions_cached(int(cik), 7)
    except Exception as e:
        return {"cik": cik, "sec_error": str(e)[:80]}
    forms = set(s.get("filings", {}).get("recent", {}).get("form", []))
    b = s.get("addresses", {}).get("business", {}) or {}
    return {"cik": cik, "long_name": s.get("name"), "sic": s.get("sic"), "industry": s.get("sicDescription"),
            "sector": sicmap.sector(s.get("sic")),
            "country": sicmap.country(b.get("stateOrCountry"), b.get("stateOrCountryDescription")),
            "foreign_private_issuer": bool(forms & {"20-F", "6-K"}) and not ("10-K" in forms or "10-Q" in forms),
            "operating_filer": bool(forms & OPERATING_FORMS), "entity_type": s.get("entityType"),
            "currency": "USD", "quote_type": "EQUITY" if forms & OPERATING_FORMS else "OTHER"}


def _sec_revenue() -> pd.DataFrame:
    """Latest annual revenue per CIK from XBRL frames (for the pre-revenue biotech filter)."""
    y = dt.date.today().year - 1
    out = []
    for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
        for yr in (y, y - 1):
            try:
                f = fetch_edgar.frame("us-gaap", tag, "USD", f"CY{yr}")
                out.append(f[["cik", "val"]].assign(yr=yr))
            except Exception:
                continue
    if not out:
        return pd.DataFrame(columns=["cik", "total_revenue"])
    r = pd.concat(out).sort_values("yr").drop_duplicates("cik", keep="last")
    return r.rename(columns={"val": "total_revenue"})[["cik", "total_revenue"]]


def build(date: dt.date | None = None, max_workers: int = 2) -> pd.DataFrame:
    date = date or dt.date.today()
    m = settings()["mandate"]
    lo, hi = m["market_cap_usd"]["min"], m["market_cap_usd"]["max"]
    fx, fx_date, _ = fetch_market.usdcad()

    us = us_candidates()
    ca = tsx_candidates()
    tickers = list(us.yf_ticker) + list(ca.yf_ticker)
    px = fetch_market.history_many(tickers, "1y")

    def stats(tk):
        c, v = px.get(f"Close|{tk}"), px.get(f"Volume|{tk}")
        if c is None or c.dropna().empty:
            return None
        c, v = c.dropna(), v.reindex(c.index).fillna(0)
        last = c.iloc[-1]
        return {"yf_ticker": tk, "price": float(last), "price_date": c.index[-1].date().isoformat(),
                "adv_local_3m": float((c * v).tail(63).mean()), "px_vs_200d": float(last / c.tail(200).mean() - 1),
                "ret_1y": float(last / c.iloc[0] - 1)}
    st = pd.DataFrame([s for s in map(stats, tickers) if s])
    base = pd.concat([us, ca], ignore_index=True).merge(st, on="yf_ticker", how="inner")

    # US: size from SEC shares x price; classification from SEC submissions
    is_us = base.country_listing.eq("US")
    base["cap_local_est"] = base.shares_sec * base.price
    us_wide = base[is_us & base.cap_local_est.between(lo * 0.8, hi * 1.2)
                   & base.adv_local_3m.gt(m["min_avg_daily_dollar_volume_usd"] * 0.8)]
    sec = pd.DataFrame([_sec_row(c) for c in us_wide.cik])
    us_df = us_wide.merge(sec, on="cik", how="left").merge(_sec_revenue(), on="cik", how="left")
    us_df["shares_used"] = us_df.shares_sec
    # TSX: yfinance info (small list, paced)
    ca_rows = base[~is_us]
    with ThreadPoolExecutor(max_workers) as ex:
        info = pd.DataFrame(list(ex.map(_info_row, ca_rows.yf_ticker)))
    ca_df = ca_rows.merge(info, on="yf_ticker", how="left")
    ca_df["shares_used"] = ca_df.get("shares_yf")
    df = pd.concat([us_df, ca_df], ignore_index=True)

    for c in ("currency", "quote_type", "industry", "sector", "country", "info_error", "sec_error",
              "analysts", "short_pct_float", "total_revenue", "foreign_private_issuer", "market_cap_yf"):
        if c not in df:
            df[c] = None
    df["currency"] = df.currency.fillna(pd.Series(np.where(df.country_listing.eq("CA"), "CAD", "USD"), index=df.index))
    to_usd = np.where(df.currency.eq("CAD"), 1 / fx, 1.0)
    df["market_cap_usd"] = np.where(df.shares_used.notna(), df.shares_used * df.price * to_usd,
                                    pd.to_numeric(df.market_cap_yf, errors="coerce") * to_usd)
    df["adv_usd_3m"] = df.adv_local_3m * to_usd

    reasons = pd.Series("", index=df.index)

    def flag(mask, why):
        nonlocal reasons
        mask = pd.Series(mask, index=df.index).fillna(False).astype(bool)
        reasons = reasons.where(~mask | reasons.ne(""), why)
    flag(df.market_cap_usd.isna() & (df.info_error.notna() | df.sec_error.notna()), "data_unavailable")
    flag(~df.market_cap_usd.between(lo, hi), "size")
    flag(df.price < np.where(df.currency.eq("CAD"), m["min_price"]["CAD"], m["min_price"]["USD"]), "price_floor")
    flag(df.adv_usd_3m < m["min_avg_daily_dollar_volume_usd"], "liquidity")
    flag(df.quote_type.notna() & df.quote_type.ne("EQUITY"), "not_common_equity")
    flag(df.sector.eq("Shell") | df.industry.eq("Shell Companies") | df.sic.astype(str).eq("6770"), "spac")
    biotech = df.industry.fillna("").str.contains("Biotech|Pharmaceutical|Biological", case=False) | \
        df.sic.astype(str).isin(["2834", "2836", "8731"])
    flag(biotech & (pd.to_numeric(df.total_revenue, errors="coerce").fillna(0) < 50e6), "pre_revenue_biotech")
    foreign = ~df.country.isin(NA_COUNTRIES | NA_DOMICILE_OK) & df.country.notna()
    flag(foreign | (df.foreign_private_issuer.eq(True) & ~df.country.isin(NA_COUNTRIES | NA_DOMICILE_OK)),
         "non_north_american")
    try:
        led = ledger.read()
        if not led.empty:
            recent = led[pd.to_datetime(led.date) >= pd.Timestamp(date - dt.timedelta(days=90))]
            flag(df.yf_ticker.isin(recent.ticker) | df.ticker.isin(recent.ticker), "rated_last_90d")
    except FileNotFoundError:
        pass
    df["excluded"] = reasons
    df["usdcad"] = fx
    df["usdcad_date"] = fx_date.isoformat()
    df["domicile_flag"] = df.country.isin(NA_DOMICILE_OK)

    out = DATA / "universe" / f"{date.isoformat()}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    cols = ["yf_ticker", "ticker", "name", "long_name", "exchange", "country_listing", "cik", "sic", "sector",
            "industry", "country", "currency", "price", "price_date", "market_cap_usd", "adv_usd_3m",
            "px_vs_200d", "ret_1y", "analysts", "short_pct_float", "total_revenue", "domicile_flag",
            "usdcad", "usdcad_date", "excluded"]
    for c in cols:
        if c not in df:
            df[c] = None
    df[cols].sort_values("market_cap_usd", ascending=False).to_csv(out, index=False)
    return df[cols]


if __name__ == "__main__":
    u = build()
    print(u.excluded.replace("", "IN").value_counts())
