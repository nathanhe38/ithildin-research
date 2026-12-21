"""Market data via yfinance (unofficial; validate before a number goes in a report).

TSX tickers use the .TO suffix. Prices are cached per day (cache_days.prices = 0 means
today's file only). Every price returned carries its date and currency.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import math
import threading
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd
import yfinance as yf

from . import cache
from .config import settings


def _days(kind: str) -> int:
    return settings()["data"]["cache_days"][kind]


def history(ticker: str, period: str = "2y", auto_adjust: bool = False) -> pd.DataFrame:
    """Daily OHLCV plus Dividends. auto_adjust=False keeps raw closes (what the sidebar shows);
    use total_return() for performance."""
    def fetch():
        df = yf.Ticker(ticker).history(period=period, auto_adjust=auto_adjust, actions=True)
        if df.empty:
            raise RuntimeError(f"yfinance returned no history for {ticker}")
        df.index = df.index.tz_localize(None).normalize()
        return df
    return cache.cached_frame("yfinance", f"hist_{ticker}_{period}_{int(auto_adjust)}",
                              _days("prices"), fetch)


def history_many(tickers: list[str], period: str = "3mo") -> pd.DataFrame:
    """Batch download (Close and Volume) for the universe build. Chunked, cached per chunk."""
    out = []
    for i in range(0, len(tickers), 200):
        chunk = tickers[i:i + 200]
        digest = hashlib.sha1(",".join(chunk).encode()).hexdigest()[:10]  # stable across processes
        key = f"batch_{period}_{digest}"

        def fetch(chunk=chunk):
            df = yf.download(chunk, period=period, auto_adjust=False, progress=False,
                             group_by="column", threads=True)
            df = df[["Close", "Volume"]]
            df.columns = [f"{a}|{b}" for a, b in df.columns]
            df.index = df.index.tz_localize(None) if df.index.tz else df.index
            return df
        out.append(cache.cached_frame("yfinance", key, _days("prices"), fetch))
    return pd.concat(out, axis=1) if out else pd.DataFrame()


_pace_lock = threading.Lock()
_pace_last = [0.0]


class YahooBlocked(RuntimeError):
    pass


_consecutive_fail = [0]
BREAKER = 4  # after this many consecutive failed calls, stop calling Yahoo profile endpoints this run


def yahoo_blocked() -> bool:
    return _consecutive_fail[0] >= BREAKER


def _paced(fn, min_interval: float = 0.6, tries: int = 4):
    """Call a Yahoo endpoint politely: global pacing plus exponential backoff on 401/429
    (Yahoo answers rate limits with 'Invalid Crumb' 401s as well as 429s). A circuit
    breaker stops all further calls after BREAKER consecutive failures, so a blocked run
    degrades to 'data unavailable' instead of hanging for hours."""
    if yahoo_blocked():
        raise YahooBlocked("Yahoo profile endpoint blocked this run (circuit breaker open)")
    for attempt in range(tries):
        with _pace_lock:
            wait = min_interval - (time.monotonic() - _pace_last[0])
            if wait > 0:
                time.sleep(wait)
            _pace_last[0] = time.monotonic()
        try:
            out = fn()
            if out:
                _consecutive_fail[0] = 0
                return out
            raise RuntimeError("empty response")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            transient = any(x in msg for x in ("401", "429", "Crumb", "Too Many", "empty"))
            if attempt == tries - 1 or not transient:
                _consecutive_fail[0] += 1
                raise
            time.sleep(min(20, 2 ** (attempt + 1)))


def info(ticker: str) -> dict:
    """yfinance .info (fundamentals snapshot). Note: dividendYield is in PERCENT units."""
    def fetch():
        def get():
            d = yf.Ticker(ticker).info
            # Yahoo sometimes answers a throttled request with a stub dict instead of an error
            if not d or not (d.get("quoteType") or d.get("longName") or d.get("shortName")):
                raise RuntimeError("empty response (stub info)")
            return d
        d = _paced(get)
        return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in d.items()}
    return cache.cached_json("yfinance", f"info_{ticker}", _days("fundamentals"), fetch)


def financials(ticker: str) -> dict[str, pd.DataFrame]:
    """Annual and quarterly statements from yfinance (used mainly for TSX names)."""
    t = yf.Ticker(ticker)
    out = {}
    for name, getter in [("income_a", lambda: t.income_stmt), ("income_q", lambda: t.quarterly_income_stmt),
                         ("balance_a", lambda: t.balance_sheet), ("balance_q", lambda: t.quarterly_balance_sheet),
                         ("cash_a", lambda: t.cashflow), ("cash_q", lambda: t.quarterly_cashflow)]:
        df = cache.cached_frame("yfinance", f"fin_{ticker}_{name}", _days("fundamentals"), getter)
        df.columns = pd.to_datetime(df.columns)  # CSV round-trip turns dates into strings
        out[name] = df[sorted(df.columns, reverse=True)]
    return out


@dataclass
class Quote:
    ticker: str
    price: float
    date: dt.date
    currency: str
    source: str = "yfinance"

    def stamp(self) -> str:
        """'USD 54.89 at close, 11/13/26' (RESEARCH_DESK_RULES.md rule 4)."""
        return f"{self.currency} {self.price:,.2f} at close, {self.date:%m/%d/%y}"


def last_close(ticker: str) -> Quote:
    h = history(ticker, "1mo")
    h = h[h["Close"].notna()]
    row = h.iloc[-1]
    try:
        cur = info(ticker).get("currency")
    except Exception:
        cur = None
    cur = cur or ("CAD" if ticker.endswith(".TO") else "USD")
    return Quote(ticker, float(row["Close"]), h.index[-1].date(), cur)


def range_52w(ticker: str) -> tuple[float, float, dt.date]:
    h = history(ticker, "2y")
    end = h.index[-1]
    w = h[h.index > end - pd.Timedelta(days=365)]
    return float(w["Low"].min()), float(w["High"].max()), end.date()


def forward_dividend_yield(ticker: str, price: float | None = None) -> tuple[float, str]:
    """Indicated annual dividend / price, as a fraction. Falls back to trailing 12m paid."""
    try:
        inf = info(ticker)
    except Exception:
        inf = {}
    price = price or last_close(ticker).price
    rate = inf.get("dividendRate")
    if rate:
        return float(rate) / price, "indicated dividendRate (yfinance info)"
    h = history(ticker, "2y")
    last = h.index[-1]
    paid = h.loc[h.index > last - pd.Timedelta(days=365), "Dividends"].sum()
    return float(paid) / price, "trailing 12m dividends paid (yfinance history)"


def total_return(ticker: str, start: dt.date, end: dt.date | None = None) -> float:
    """Total return (price + dividends) from start to end, using adjusted closes."""
    h = history(ticker, "max" if (dt.date.today() - start).days > 700 else "2y", auto_adjust=True)
    h = h[h.index >= pd.Timestamp(start)]
    if end:
        h = h[h.index <= pd.Timestamp(end)]
    return float(h["Close"].iloc[-1] / h["Close"].iloc[0] - 1)


def daily_returns(ticker: str, period: str = "1y") -> pd.Series:
    h = history(ticker, period, auto_adjust=True)
    return h["Close"].pct_change().dropna()


def correlation_60d(ticker: str, others: list[str]) -> dict[str, float]:
    """60-trading-day correlation of daily returns. CAD ETFs vs a US stock: returns are
    computed in local currency on overlapping dates, which is what a holder experiences
    only approximately; the report says so."""
    r = daily_returns(ticker, "6mo").rename(ticker)
    out = {}
    for o in others:
        ro = daily_returns(o, "6mo").rename(o)
        j = pd.concat([r, ro], axis=1, join="inner").dropna().tail(60)
        out[o] = float(j[ticker].corr(j[o])) if len(j) >= 40 else float("nan")
    return out


def volatility_60d(ticker: str) -> float:
    return float(daily_returns(ticker, "6mo").tail(60).std())


def weekly_beta(ticker: str, index: str, years: int = 5) -> tuple[float, int]:
    """5-year weekly regression beta vs an index (model_spec WACC)."""
    a = history(ticker, f"{years}y", auto_adjust=True)["Close"].resample("W-FRI").last()
    b = history(index, f"{years}y", auto_adjust=True)["Close"].resample("W-FRI").last()
    j = pd.concat([a.pct_change(), b.pct_change()], axis=1, join="inner").dropna()
    cov = np.cov(j.iloc[:, 0], j.iloc[:, 1])
    return float(cov[0, 1] / cov[1, 1]), len(j)


def usdcad(date: dt.date | None = None) -> tuple[float, dt.date, str]:
    """USD/CAD (CAD per USD). Bank of Canada first; yfinance as fallback."""
    from .fetch_macro import boc_series
    try:
        s = boc_series("FXUSDCAD")
        if date:
            s = s[s.index <= pd.Timestamp(date)]
        return float(s.iloc[-1]), s.index[-1].date(), "boc"
    except Exception:
        q = last_close("CAD=X")
        return q.price, q.date, "yfinance"
