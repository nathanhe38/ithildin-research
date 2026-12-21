"""SEC EDGAR: tickers, submissions, XBRL companyfacts/frames, and filing documents.

Rules (RESEARCH_DESK_RULES.md): User-Agent with name and email from settings; under 10 requests/s.
Everything is cached in data/cache/edgar/.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from typing import Iterable

import pandas as pd
import requests

from . import cache
from .config import sec_user_agent, settings

_MIN_INTERVAL = 1 / 8  # 8 req/s, safely under SEC's 10
_lock = threading.Lock()
_last = [0.0]


def _get(url: str, binary: bool = False):
    with _lock:
        wait = _MIN_INTERVAL - (time.monotonic() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.monotonic()
    for attempt in range(4):
        r = requests.get(url, headers={"User-Agent": sec_user_agent(),
                                       "Accept-Encoding": "gzip, deflate"}, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        r.raise_for_status()
        return r.content if binary else r.json()
    r.raise_for_status()


def _days(kind: str) -> int:
    return settings()["data"]["cache_days"][kind]


# ---------- identifiers ----------

def ticker_table() -> pd.DataFrame:
    """cik, name, ticker, exchange for every SEC registrant with a listed ticker."""
    d = cache.cached_json("edgar", "company_tickers_exchange", 7,
                          lambda: _get("https://www.sec.gov/files/company_tickers_exchange.json"))
    df = pd.DataFrame(d["data"], columns=d["fields"])
    df["ticker"] = df["ticker"].str.upper()
    return df


def _norm(name: str) -> set[str]:
    import re
    stop = {"inc", "corp", "corporation", "ltd", "limited", "co", "company", "the", "plc",
            "holdings", "group", "sa", "nv", "lp", "trust"}
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in stop}


def cik_for(ticker: str, company_name: str | None = None) -> int | None:
    """CIK for a ticker. For TSX tickers (.TO) the same symbol can belong to an unrelated US
    company, so the SEC name must share a word with company_name (yfinance longName),
    which is looked up automatically if not given."""
    tsx = ticker.upper().endswith(".TO")
    t = ticker.upper().replace(".TO", "").replace(".", "-")
    df = ticker_table()
    hit = df[df.ticker == t]
    if hit.empty:
        hit = df[df.ticker == t.replace("-", ".")]
    if hit.empty:
        return None
    if tsx:
        if company_name is None:
            from .fetch_market import info
            company_name = info(ticker).get("longName", "")
        if not (_norm(company_name) & _norm(hit.name.iloc[0])):
            return None
    return int(hit.cik.iloc[0])


# ---------- core endpoints ----------

def submissions(cik: int) -> dict:
    return cache.cached_json("edgar", f"submissions_{cik:010d}", 1,
                             lambda: _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))


def submissions_cached(cik: int, max_age_days: int) -> dict:
    return cache.cached_json("edgar", f"submissions_{cik:010d}", max_age_days,
                             lambda: _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))


def companyfacts(cik: int) -> dict:
    return cache.cached_json("edgar", f"companyfacts_{cik:010d}", _days("fundamentals"),
                             lambda: _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))


def frame(taxonomy: str, tag: str, unit: str, period: str) -> pd.DataFrame:
    """Cross-sectional XBRL frame, e.g. ('dei','EntityCommonStockSharesOutstanding','shares','CY2026Q2I')."""
    d = cache.cached_json("edgar", f"frame_{taxonomy}_{tag}_{unit}_{period}", _days("fundamentals"),
                          lambda: _get(f"https://data.sec.gov/api/xbrl/frames/{taxonomy}/{tag}/{unit}/{period}.json"))
    return pd.DataFrame(d.get("data", []))


def filings(cik: int, forms: Iterable[str] | None = None, limit: int = 20) -> pd.DataFrame:
    """Recent filings: form, filingDate, reportDate, accessionNumber, primaryDocument, url."""
    s = submissions(cik)
    df = pd.DataFrame(s["filings"]["recent"])
    if forms:
        df = df[df.form.isin(list(forms))]
    df = df.head(limit).copy()
    acc = df.accessionNumber.str.replace("-", "")
    df["url"] = ("https://www.sec.gov/Archives/edgar/data/" + str(cik) + "/" + acc + "/"
                 + df.primaryDocument)
    return df.reset_index(drop=True)


def document(url: str) -> bytes:
    """Download (and cache) a filing document."""
    ext = url.rsplit(".", 1)[-1].lower()[:5] or "htm"
    p = cache.cached_bytes("edgar_docs", url.split("/Archives/edgar/data/")[-1], ext,
                           _days("filings"), lambda: _get(url, binary=True))
    return p.read_bytes()


def document_text(url: str) -> str:
    """Filing as plain text (HTML stripped). Good enough for keyword search and quotes."""
    import html
    import re
    raw = document(url).decode("utf-8", errors="ignore")
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<ix:header>.*?</ix:header>", " ", raw)
    txt = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


# ---------- XBRL helpers ----------

def _units(facts: dict, tag: str, taxonomy: str = "us-gaap") -> dict:
    return facts.get("facts", {}).get(taxonomy, {}).get(tag, {}).get("units", {})


def reporting_currency(facts: dict) -> str:
    """USD for most filers; CAD (etc.) for IFRS 40-F filers."""
    for tax in ("us-gaap", "ifrs-full"):
        for tag in ("Revenues", "Revenue", "Assets", "RevenueFromContractWithCustomerExcludingAssessedTax"):
            u = _units(facts, tag, tax)
            if u:
                return next(iter(u))
    return "USD"


def taxonomy_of(facts: dict) -> str:
    return "us-gaap" if "us-gaap" in facts.get("facts", {}) else "ifrs-full"


def fact_rows(facts: dict, tags: list[str], unit: str = "USD", taxonomy: str = "us-gaap",
              forms: tuple | None = None) -> pd.DataFrame:
    """All reported values across `tags` (in priority order), one row per period, tidy.
    `forms` filters filings before de-duplication (e.g. annual forms only).
    US GAAP keys are translated to IFRS tags automatically for IFRS filers; unit 'USD'
    is translated to the filer's reporting currency."""
    if taxonomy == "us-gaap" and "us-gaap" not in facts.get("facts", {}) and "ifrs-full" in facts.get("facts", {}):
        taxonomy = "ifrs-full"
        tags = [IFRS.get(t, t) for t in tags]
        cur = reporting_currency(facts)
        unit = unit.replace("USD", cur)
    frames = []
    for prio, tag in enumerate(tags):
        u = _units(facts, tag, taxonomy)
        if unit in u:
            df = pd.DataFrame(u[unit])
            df["tag"], df["prio"] = tag, prio
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    if forms:
        df = df[df.form.isin(forms)]
        if df.empty:
            return pd.DataFrame()
    for c in ("start", "end", "filed"):
        if c in df:
            df[c] = pd.to_datetime(df[c])
    # Companies switch tags over time (e.g. Revenues -> RevenueFromContract...). Keep every
    # period from any tag, and for a period reported under several tags keep the
    # highest-priority tag, latest filing.
    df = df.sort_values(["prio", "filed"], ascending=[True, False])
    key = ["start", "end"] if "start" in df and df["start"].notna().any() else ["end"]
    if "start" in df:
        df["_s"] = df["start"].fillna(pd.Timestamp(0))
        key = ["_s", "end"]
    df = df.drop_duplicates(key, keep="first").drop(columns=[c for c in ["_s"] if c in df])
    return df.sort_values("filed")


ANNUAL_FORMS = ("10-K", "10-K/A", "20-F", "40-F", "10-KT")


def annual(facts: dict, tags: list[str], unit: str = "USD", years: int = 6,
           taxonomy: str = "us-gaap") -> pd.Series:
    """Fiscal-year values (12-month durations, or instants at FY end), latest filing wins.

    Index = fiscal-period end date. Restated values replace originals (later `filed`).
    """
    df = fact_rows(facts, tags, unit, taxonomy, forms=ANNUAL_FORMS)
    if df.empty:
        return pd.Series(dtype=float)
    if "start" in df and df["start"].notna().any():
        dur = (df["end"] - df["start"]).dt.days
        df = df[(dur > 350) & (dur < 380)]
    else:
        df = df[df.fp == "FY"]
    df = df.sort_values("filed").drop_duplicates("end", keep="last")
    return df.set_index("end")["val"].sort_index().tail(years)


def quarterly(facts: dict, tags: list[str], unit: str = "USD", taxonomy: str = "us-gaap") -> pd.Series:
    """Discrete 3-month values, deriving Q4 = FY - 9M when only annual is filed."""
    df = fact_rows(facts, tags, unit, taxonomy)
    if df.empty or "start" not in df:
        return pd.Series(dtype=float)
    df = df.sort_values("filed").drop_duplicates(["start", "end"], keep="last")
    dur = (df["end"] - df["start"]).dt.days
    q = df[(dur > 80) & (dur < 100)].set_index("end")["val"]
    fy = df[(dur > 350) & (dur < 380)]
    nine = df[(dur > 260) & (dur < 285)]
    for _, row in fy.iterrows():
        if row["end"] in q.index:
            continue
        m = nine[nine.start == row["start"]]
        if not m.empty:
            q.loc[row["end"]] = row["val"] - m.sort_values("end").iloc[-1]["val"]
    return q[~q.index.duplicated(keep="last")].sort_index()


def ltm(facts: dict, tags: list[str], unit: str = "USD") -> tuple[float | None, pd.Timestamp | None]:
    q = quarterly(facts, tags, unit)
    if len(q) < 4:
        return None, None
    last4 = q.tail(4)
    # require 4 consecutive quarters
    if (last4.index[-1] - last4.index[0]).days > 300:
        return None, None
    return float(last4.sum()), last4.index[-1]


def latest_instant(facts: dict, tags: list[str], unit: str = "USD",
                   taxonomy: str = "us-gaap") -> tuple[float | None, pd.Timestamp | None, str | None]:
    df = fact_rows(facts, tags, unit, taxonomy)
    if df.empty:
        return None, None, None
    df = df.sort_values(["end", "filed"])
    row = df.iloc[-1]
    return float(row["val"]), row["end"], row.get("accn")


def filing_index(cik: int, accn: str) -> list[dict]:
    """Documents in a filing (name, type guess, url), e.g. to find an 8-K's Exhibit 99.1."""
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"
    d = cache.cached_json("edgar", f"index_{accn}", 365, lambda: _get(base + "index.json"))
    return [{"name": i["name"], "url": base + i["name"], "size": i.get("size")}
            for i in d["directory"]["item"]]


def exhibit_99(cik: int, accn: str) -> str | None:
    """URL of the press-release exhibit (ex99*) in an 8-K, if any."""
    docs = [d for d in filing_index(cik, accn) if re.search(r"ex-?99|exhibit-?99", d["name"], re.I)
            and d["name"].lower().endswith((".htm", ".html"))]
    return docs[0]["url"] if docs else None


def filing_url_for_accn(cik: int, accn: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"


# Standard tag fallbacks used across the desk
TAGS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"],
    "cogs": ["CostOfGoodsAndServicesSold", "CostOfRevenue", "CostOfGoodsSold"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "net_income": ["NetIncomeLoss", "ProfitLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "shares_diluted": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
           "DepreciationAmortizationAndAccretionNet"],
    # total productive-asset purchases first: some industries (airlines, rail, shipping) book
    # most capex outside the PP&E tag (e.g. PaymentsForFlightEquipment)
    "capex": ["PaymentsToAcquireProductiveAssets", "PaymentsToAcquirePropertyPlantAndEquipment"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "tax": ["IncomeTaxExpenseBenefit"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "st_investments": ["ShortTermInvestments", "MarketableSecuritiesCurrent",
                       "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt_current": ["LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings"],
    "debt_noncurrent": ["LongTermDebtNoncurrent", "LongTermDebt"],
    "lease_liab": ["OperatingLeaseLiability"],
    "total_assets": ["Assets"],
    "total_liabilities": ["Liabilities"],
    "equity": ["StockholdersEquity"],
    "equity_incl_nci": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "nci": ["MinorityInterest"],
    "preferred": ["PreferredStockValue"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "receivables": ["AccountsReceivableNetCurrent"],
    "inventory": ["InventoryNet"],
    "payables": ["AccountsPayableCurrent"],
    "ppe": ["PropertyPlantAndEquipmentNet"],
    "dividends_paid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
}


# US GAAP tag -> IFRS (ifrs-full) tag, for 40-F filers
IFRS = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": "Revenue", "Revenues": "Revenue",
    "CostOfGoodsAndServicesSold": "CostOfSales", "CostOfRevenue": "CostOfSales",
    "GrossProfit": "GrossProfit", "OperatingIncomeLoss": "ProfitLossFromOperatingActivities",
    "NetIncomeLoss": "ProfitLossAttributableToOwnersOfParent", "ProfitLoss": "ProfitLoss",
    "EarningsPerShareDiluted": "DilutedEarningsLossPerShare",
    "WeightedAverageNumberOfDilutedSharesOutstanding": "AdjustedWeightedAverageShares",
    "DepreciationDepletionAndAmortization": "DepreciationAndAmortisationExpense",
    "PaymentsToAcquirePropertyPlantAndEquipment": "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "NetCashProvidedByUsedInOperatingActivities": "CashFlowsFromUsedInOperatingActivities",
    "ShareBasedCompensation": "AdjustmentsForSharebasedPayments",
    "InterestExpense": "InterestExpense", "IncomeTaxExpenseBenefit": "IncomeTaxExpenseContinuingOperations",
    "CashAndCashEquivalentsAtCarryingValue": "CashAndCashEquivalents",
    "LongTermDebtCurrent": "CurrentBorrowings", "LongTermDebtNoncurrent": "NoncurrentBorrowings",
    "OperatingLeaseLiability": "LeaseLiabilities", "Assets": "Assets", "Liabilities": "Liabilities",
    "StockholdersEquity": "EquityAttributableToOwnersOfParent", "MinorityInterest": "NoncontrollingInterests",
    "AssetsCurrent": "CurrentAssets", "LiabilitiesCurrent": "CurrentLiabilities",
    "AccountsReceivableNetCurrent": "TradeAndOtherCurrentReceivables", "InventoryNet": "Inventories",
    "AccountsPayableCurrent": "TradeAndOtherCurrentPayables", "PropertyPlantAndEquipmentNet": "PropertyPlantAndEquipment",
    "PaymentsOfDividends": "DividendsPaidClassifiedAsFinancingActivities",
    "PaymentsForRepurchaseOfCommonStock": "PaymentsToAcquireOrRedeemEntitysShares",
}


def shares_outstanding(facts: dict) -> tuple[float | None, pd.Timestamp | None]:
    v, end, _ = latest_instant(facts, ["EntityCommonStockSharesOutstanding"], "shares", "dei")
    return v, end


def standard_annuals(facts: dict, years: int = 6) -> pd.DataFrame:
    """One DataFrame of the standard lines by fiscal year end (columns = TAGS keys)."""
    cols = {}
    for k, tags in TAGS.items():
        unit = "USD/shares" if k == "eps_diluted" else ("shares" if k == "shares_diluted" else "USD")
        cols[k] = annual(facts, tags, unit, years + 2)
    df = pd.DataFrame(cols).sort_index()
    return df.tail(years)
