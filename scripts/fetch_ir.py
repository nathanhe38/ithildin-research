"""Canadian filings from company investor-relations sites (not SEDAR+; its terms forbid
automated collection). Download a document the user or the desk found on the IR site,
cache it, and extract text for quotes and tables.

Documents that exist only on SEDAR+ go into the brief's Desk notes for the user to
download by hand; put the files in data/cache/sedar_manual/ and use load_manual().
"""
from __future__ import annotations

import io
from pathlib import Path
from urllib.parse import urlparse

import requests

from . import cache
from .config import CACHE

UA = {"User-Agent": "Mozilla/5.0 (equity-research-desk; personal research)"}


def _check_url(url: str) -> None:
    host = urlparse(url).netloc.lower()
    if "sedarplus" in host or "sedar.com" in host:
        raise PermissionError("SEDAR+ restricts automated collection. Ask the user to download it.")


def download(url: str, max_age_days: int = 30) -> Path:
    _check_url(url)
    ext = Path(urlparse(url).path).suffix.lstrip(".").lower() or "html"
    return cache.cached_bytes("sedar_ir", url, ext[:5], max_age_days,
                              lambda: requests.get(url, headers=UA, timeout=60).content)


def pdf_text(path: Path, pages: range | None = None) -> str:
    from pypdf import PdfReader
    r = PdfReader(str(path))
    idx = pages or range(len(r.pages))
    return "\n".join((r.pages[i].extract_text() or "") for i in idx if i < len(r.pages))


def text(url: str) -> str:
    p = download(url)
    if p.suffix == ".pdf":
        return pdf_text(p)
    import html, re
    raw = p.read_text(errors="ignore")
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", raw))).strip()


def load_manual(name: str) -> Path:
    p = CACHE / "sedar_manual" / name
    if not p.exists():
        raise FileNotFoundError(f"{p} not found; list it in Desk notes for the user to download")
    return p
