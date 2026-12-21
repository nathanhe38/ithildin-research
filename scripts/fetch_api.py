"""Free API tier (FMP or Alpha Vantage, per settings.data.free_api_provider).

Free tiers have small daily limits: every response is cached for the day and a call
counter in data/cache/api/<date>/_calls.json refuses to exceed the daily budget.
Every function returns None (not an exception) when no key is configured, so callers
can fall back to other sources.
"""
from __future__ import annotations

import json

import requests

from . import cache
from .config import env, settings

DAILY_BUDGET = {"fmp": 240, "alphavantage": 24}  # a little under the free limits (250 / 25)


def provider() -> str:
    return settings()["data"]["free_api_provider"]


def _key() -> str | None:
    return env("FMP_API_KEY") if provider() == "fmp" else env("ALPHAVANTAGE_API_KEY")


def available() -> bool:
    return _key() is not None


def _count() -> int:
    p = cache.path_for("api", "_calls", "json")
    n = json.loads(p.read_text())["n"] if p.exists() else 0
    if n >= DAILY_BUDGET[provider()]:
        raise RuntimeError(f"{provider()} daily budget reached ({n} calls)")
    p.write_text(json.dumps({"n": n + 1}))
    return n + 1


def _get(url: str, params: dict) -> dict | list:
    _count()
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    d = r.json()
    if isinstance(d, dict) and any(k in d for k in ("Error Message", "Note", "Information")):
        raise RuntimeError(f"{provider()} error: {d}")
    return d


def fmp(path: str, max_age_days: int = 0, **params):
    """FMP 'stable' endpoint, e.g. fmp('quote', symbol='MLI')."""
    key = env("FMP_API_KEY")
    if not key:
        return None
    ck = f"fmp_{path}_" + "_".join(f"{k}-{v}" for k, v in sorted(params.items()))
    return cache.cached_json("api", ck, max_age_days,
                             lambda: _get(f"https://financialmodelingprep.com/stable/{path}",
                                          {**params, "apikey": key}))


def alphavantage(function: str, max_age_days: int = 0, **params):
    key = env("ALPHAVANTAGE_API_KEY")
    if not key:
        return None
    ck = f"av_{function}_" + "_".join(f"{k}-{v}" for k, v in sorted(params.items()))
    return cache.cached_json("api", ck, max_age_days,
                             lambda: _get("https://www.alphavantage.co/query",
                                          {"function": function, **params, "apikey": key}))


def _fmp_symbol(ticker: str) -> str:
    return ticker  # FMP uses the .TO suffix for TSX like Yahoo


def quote(ticker: str) -> dict | None:
    """{'price', 'date', 'source'} from the API, or None."""
    if not available():
        return None
    if provider() == "fmp":
        d = fmp("quote", symbol=_fmp_symbol(ticker))
        if d:
            return {"price": float(d[0]["price"]), "source": "fmp quote",
                    "previousClose": d[0].get("previousClose")}
    else:
        d = alphavantage("GLOBAL_QUOTE", symbol=ticker.replace(".TO", ".TRT"))
        q = (d or {}).get("Global Quote") or {}
        if q:
            return {"price": float(q["05. price"]), "date": q["07. latest trading day"],
                    "source": "alphavantage GLOBAL_QUOTE", "previousClose": float(q["08. previous close"])}
    return None


def historical_close(ticker: str, date: str) -> float | None:
    """Close on a given date from the API (second source for price validation)."""
    if not available() or provider() != "fmp":
        return None
    d = fmp("historical-price-eod/light", symbol=_fmp_symbol(ticker), **{"from": date, "to": date})
    if d:
        return float(d[0]["price"] if "price" in d[0] else d[0]["close"])
    return None


def estimates(ticker: str) -> list | None:
    if provider() == "fmp":
        return fmp("analyst-estimates", 7, symbol=_fmp_symbol(ticker), period="annual", limit=5)
    return None


def price_target_consensus(ticker: str) -> dict | None:
    if provider() == "fmp":
        d = fmp("price-target-consensus", 7, symbol=_fmp_symbol(ticker))
        return d[0] if d else None
    return None


def transcript(ticker: str, year: int, quarter: int) -> list | None:
    """Earnings call transcript (only if the plan includes it; free FMP usually does not)."""
    if provider() == "fmp":
        try:
            return fmp("earning-call-transcript", 365, symbol=ticker, year=year, quarter=quarter)
        except Exception:
            return None
    return None
