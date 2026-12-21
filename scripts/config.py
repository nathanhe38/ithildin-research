"""Settings, secrets, and project paths. Every other module imports from here."""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
DATA = ROOT / "data"
CACHE = DATA / "cache"
REPORTS = ROOT / "reports"
BRIEFS = ROOT / "briefs"
ALERTS = ROOT / "alerts"
IDEAS = ROOT / "ideas"
LEDGER = DATA / "picks_ledger.csv"
TEMPLATES = ROOT / "templates"

load_dotenv(ROOT / ".env")


_NUM = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)[eE][+-]?\d+$")


def _coerce(x):
    """PyYAML (YAML 1.1) reads '2.0e9' as a string; turn such strings into floats."""
    if isinstance(x, dict):
        return {k: _coerce(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_coerce(v) for v in x]
    if isinstance(x, str) and _NUM.match(x):
        return float(x)
    return x


@lru_cache(maxsize=1)
def settings() -> dict:
    with open(CONFIG / "settings.yaml") as f:
        return _coerce(yaml.safe_load(f))


@lru_cache(maxsize=1)
def themes() -> dict:
    with open(CONFIG / "themes.yaml") as f:
        return yaml.safe_load(f)["themes"]


def env(name: str) -> str | None:
    """Return a secret from .env (or the environment); None if empty."""
    v = os.environ.get(name, "").strip()
    return v or None


def brand() -> dict:
    return settings()["brand"]


def sec_user_agent() -> str:
    return settings()["owner"]["sec_user_agent"]


def academic_mode() -> str:
    """off | research_only | full (RESEARCH_DESK_RULES.md, Data sources)."""
    return settings()["data"]["academic_sources"]
