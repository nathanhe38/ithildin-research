"""Macro and rates: FRED (US), Bank of Canada Valet (Canada), Damodaran datasets.

FRED: uses the API if FRED_API_KEY is set, else the public fredgraph CSV download.
"""
from __future__ import annotations

import io

import pandas as pd
import requests

from . import cache
from .config import env

UA = {"User-Agent": "equity-research-desk/1.0 (personal research)"}

FRED_SERIES = {
    "us10y": "DGS10",          # 10-year Treasury constant maturity, %
    "hy_oas": "BAMLH0A0HYM2",  # ICE BofA US High Yield OAS, %
    "ig_oas": "BAMLC0A0CM",    # ICE BofA US Corporate OAS, %
    "wti": "DCOILWTICO",
    "sp500": "SP500",
}
BOC_SERIES = {
    "goc10y": "BD.CDN.10YR.DQ.YLD",
    "usdcad": "FXUSDCAD",
}


def fred(series_id: str) -> pd.Series:
    def fetch():
        key = env("FRED_API_KEY")
        if key:
            r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                             params={"series_id": series_id, "api_key": key, "file_type": "json"},
                             headers=UA, timeout=30)
            r.raise_for_status()
            df = pd.DataFrame(r.json()["observations"])[["date", "value"]]
        else:
            r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                             params={"id": series_id}, headers=UA, timeout=30)
            r.raise_for_status()
            df = pd.read_csv(io.StringIO(r.text))
            df.columns = ["date", "value"]
        df["value"] = pd.to_numeric(df["value"], errors="coerce")
        return df.dropna().set_index("date")
    df = cache.cached_frame("fred", series_id, 0, fetch)
    s = df["value"]
    s.index = pd.to_datetime(s.index)
    return s


def boc_series(series: str, recent_days: int = 800) -> pd.Series:
    def fetch():
        r = requests.get(f"https://www.bankofcanada.ca/valet/observations/{series}/json",
                         params={"recent": recent_days}, headers=UA, timeout=30)
        r.raise_for_status()
        obs = r.json()["observations"]
        df = pd.DataFrame([{"date": o["d"], "value": float(o[series]["v"])}
                           for o in obs if o.get(series, {}).get("v") not in (None, "")])
        return df.set_index("date")
    df = cache.cached_frame("boc", series, 0, fetch)
    s = df["value"]
    s.index = pd.to_datetime(s.index)
    return s.sort_index()


def risk_free(currency: str) -> tuple[float, str, str]:
    """(rate as fraction, as-of date, source label) matched to reporting currency."""
    if currency == "CAD":
        s = boc_series(BOC_SERIES["goc10y"])
        return float(s.iloc[-1]) / 100, s.index[-1].date().isoformat(), "Bank of Canada BD.CDN.10YR.DQ.YLD"
    s = fred("DGS10")
    return float(s.iloc[-1]) / 100, s.index[-1].date().isoformat(), "FRED DGS10"


# ---------------- Damodaran ----------------

DAMODARAN = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/"


def _damodaran_file(name: str) -> bytes:
    p = cache.cached_bytes("damodaran", name, name.rsplit(".", 1)[-1], 30,
                           lambda: requests.get(DAMODARAN + name, headers=UA, timeout=60).content)
    return p.read_bytes()


def implied_erp() -> tuple[float, str]:
    """Latest implied ERP (FCFE-based, start of year) from histimpl.xls. Returns (erp, label)."""
    raw = pd.read_excel(io.BytesIO(_damodaran_file("histimpl.xls")), header=None)
    # find the header row containing 'Year'
    hdr = raw.index[raw.apply(lambda r: r.astype(str).str.strip().eq("Year").any(), axis=1)][0]
    df = pd.read_excel(io.BytesIO(_damodaran_file("histimpl.xls")), header=hdr)
    df = df[pd.to_numeric(df["Year"], errors="coerce").notna()]
    col = [c for c in df.columns if "Implied" in str(c) and "FCFE" in str(c)]
    col = col[0] if col else [c for c in df.columns if "Implied" in str(c)][0]
    last = df.dropna(subset=[col]).iloc[-1]
    return float(last[col]), f"Damodaran histimpl.xls, {col}, start of {int(last['Year']) + 1}"


def industry_betas(region: str = "US") -> pd.DataFrame:
    """Industry unlevered betas. region: US -> betas.xls, Global -> betaGlobal.xls."""
    name = "betas.xls" if region == "US" else "betaGlobal.xls"
    raw = pd.read_excel(io.BytesIO(_damodaran_file(name)), sheet_name=None, header=None)
    sheet = "Industry Averages" if "Industry Averages" in raw else list(raw)[-1]
    r = raw[sheet]
    hdr = r.index[r.apply(lambda x: x.astype(str).str.contains("Industry Name").any(), axis=1)][0]
    df = pd.read_excel(io.BytesIO(_damodaran_file(name)), sheet_name=sheet, header=hdr)
    df = df.dropna(subset=["Industry Name"]).set_index("Industry Name")
    return df


def relever(beta_u: float, debt_to_equity: float, tax: float) -> float:
    return beta_u * (1 + (1 - tax) * debt_to_equity)
