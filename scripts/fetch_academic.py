"""Academic sources: WRDS (Compustat, CRSP, I/B/E/S), Dewey Data, Harvard Dataverse.

WRDS and Dewey are gated by settings.data.academic_sources (RESEARCH_DESK_RULES.md):
  off           -> refuse
  research_only -> allowed for background/screening; results are tagged family 'wrds'/'dewey'
                   and SourceLog.academic_violations() flags any that reach a valuation.
  full          -> allowed everywhere.
WRDS needs the user's login + Duo; unattended runs often cannot connect. connect() never
blocks for input: it fails fast and the caller notes it in Desk notes.
"""
from __future__ import annotations

import os

import pandas as pd
import requests

from . import cache
from .config import academic_mode, env


class AcademicDisabled(RuntimeError):
    pass


def _gate(purpose: str) -> None:
    mode = academic_mode()
    if mode == "off":
        raise AcademicDisabled("academic_sources is off in settings.yaml")
    if mode == "research_only" and purpose in ("valuation", "rating", "target"):
        raise AcademicDisabled("academic_sources is research_only: not allowed for " + purpose)


# ---------------- WRDS ----------------

_conn = None


def connect(interactive: bool = False):
    """Return a wrds.Connection or raise. Requires WRDS_USERNAME and a ~/.pgpass entry
    (created once, interactively, with wrds.Connection().create_pgpass_file())."""
    global _conn
    _gate("research")
    if _conn is not None:
        return _conn
    user = env("WRDS_USERNAME")
    if not user:
        raise RuntimeError("WRDS_USERNAME not set in .env")
    if not interactive and not os.path.exists(os.path.expanduser("~/.pgpass")):
        raise RuntimeError("no ~/.pgpass for WRDS; an unattended run cannot log in (Duo)")
    import wrds
    _conn = wrds.Connection(wrds_username=user, verbose=False)
    return _conn


def wrds_sql(sql: str, key: str, max_age_days: int = 7, purpose: str = "research") -> pd.DataFrame:
    _gate(purpose)
    return cache.cached_frame("wrds", key, max_age_days, lambda: connect().raw_sql(sql))


def ibes_consensus(ticker: str) -> pd.DataFrame:
    """Latest I/B/E/S summary statistics (EPS, FY1/FY2). Screening/background only."""
    sql = f"""select ticker, statpers, fpi, meanest, medest, numest, fpedats
              from ibes.statsum_epsus where oftic = '{ticker.upper().replace("'", "")}'
              and fpi in ('1','2') and statpers > current_date - interval '120 days'
              order by statpers desc"""
    return wrds_sql(sql, f"ibes_{ticker}")


# ---------------- Dewey ----------------

def dewey_available() -> bool:
    return env("DEWEY_API_KEY") is not None and academic_mode() != "off"


def dewey_download(product_url: str, key: str, purpose: str = "research") -> list[str]:
    """List file links for a Dewey product (API key auth). Returns URLs; caller downloads
    only what it needs. Dewey's API shape varies by product; see their docs."""
    _gate(purpose)
    k = env("DEWEY_API_KEY")
    if not k:
        raise RuntimeError("DEWEY_API_KEY not set")
    d = cache.cached_json("dewey", key, 7, lambda: requests.get(
        product_url, headers={"X-API-KEY": k, "accept": "application/json"}, timeout=60).json())
    return [f.get("link") for f in d.get("download_links", d.get("files", []))]


# ---------------- Harvard Dataverse (public) ----------------

def dataverse_search(query: str, n: int = 10) -> list[dict]:
    d = cache.cached_json("dataverse", f"search_{query}_{n}", 30, lambda: requests.get(
        "https://dataverse.harvard.edu/api/search",
        params={"q": query, "type": "dataset", "per_page": n}, timeout=30).json())
    return [{"title": i.get("name"), "url": i.get("url"), "published": i.get("published_at"),
             "doi": i.get("global_id")} for i in d.get("data", {}).get("items", [])]
