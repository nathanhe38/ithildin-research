"""Dated on-disk cache for every external pull.

Layout: data/cache/<source>/<YYYY-MM-DD>/<key>.<ext>
A hit is any file for the key no older than max_age_days (0 = today only).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

from .config import CACHE


def _safe(key: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", key).strip("_")
    if len(s) > 120:
        s = s[:80] + "_" + hashlib.sha1(key.encode()).hexdigest()[:12]
    return s


def today() -> dt.date:
    return dt.date.today()


def find(source: str, key: str, ext: str, max_age_days: int) -> Path | None:
    base = CACHE / source
    if not base.exists():
        return None
    name = f"{_safe(key)}.{ext}"
    cutoff = today() - dt.timedelta(days=max_age_days)
    for day_dir in sorted(base.iterdir(), reverse=True):
        try:
            d = dt.date.fromisoformat(day_dir.name)
        except ValueError:
            continue
        if d < cutoff:
            break
        p = day_dir / name
        if p.exists():
            return p
    return None


def path_for(source: str, key: str, ext: str) -> Path:
    p = CACHE / source / today().isoformat() / f"{_safe(key)}.{ext}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def cached_json(source: str, key: str, max_age_days: int, fetch: Callable[[], Any]) -> Any:
    hit = find(source, key, "json", max_age_days)
    if hit:
        return json.loads(hit.read_text())
    data = fetch()
    path_for(source, key, "json").write_text(json.dumps(data))
    return data


def cached_bytes(source: str, key: str, ext: str, max_age_days: int,
                 fetch: Callable[[], bytes]) -> Path:
    hit = find(source, key, ext, max_age_days)
    if hit:
        return hit
    data = fetch()
    p = path_for(source, key, ext)
    p.write_bytes(data)
    return p


def cached_frame(source: str, key: str, max_age_days: int, fetch):
    """Cache a pandas DataFrame as CSV (index preserved)."""
    import pandas as pd
    hit = find(source, key, "csv", max_age_days)
    if hit:
        import warnings
        with warnings.catch_warnings():  # statement tables have text row labels, not dates
            warnings.simplefilter("ignore", UserWarning)
            return pd.read_csv(hit, index_col=0, parse_dates=True)
    df = fetch()
    df.to_csv(path_for(source, key, "csv"))
    return df
