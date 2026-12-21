"""sources.json: the citation log for one report or brief (RESEARCH_DESK_RULES.md rule 2).

Every number that appears in output is registered as a *fact* tied to a source id, so
the sidebar can be filled by code and the fact-checker can re-derive it.

File shape:
{"sources": [{"id", "family", "title", "date", "url_or_table", "used_for": [...]}],
 "facts":   {"sidebar.price": {"value", "unit", "source_id", "as_of", "note"}}}
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FAMILIES = {"edgar", "sedar_ir", "yfinance", "api", "wrds", "dewey", "dataverse",
            "fred", "boc", "damodaran", "web"}
BANNED_DOMAINS = ("wikipedia.org",)  # report_spec.md: never cite Wikipedia
ACADEMIC = {"wrds", "dewey"}


class SourceLog:
    def __init__(self, path: Path):
        self.path = Path(path)
        if self.path.exists():
            d = json.loads(self.path.read_text())
        else:
            d = {"sources": [], "facts": {}}
        self.desk: list[dict] = d.get("desk", [])
        self.sources: list[dict] = [x for x in d["sources"] if x.get("family") != "model"]
        self.facts: dict[str, dict] = d["facts"]

    def add(self, family: str, title: str, date: str, url_or_table: str,
            used_for: list[str] | None = None) -> int:
        if family not in FAMILIES:
            raise ValueError(f"unknown source family {family!r} (desk files use add_desk)")
        if any(b in url_or_table.lower() for b in BANNED_DOMAINS):
            raise ValueError(f"banned source domain in {url_or_table!r}; cite the primary source")
        for s in self.sources:  # dedupe on (family, url, date)
            if s["family"] == family and s["url_or_table"] == url_or_table and s["date"] == date:
                s["used_for"] = sorted(set(s["used_for"]) | set(used_for or []))
                return s["id"]
        sid = max((s["id"] for s in self.sources), default=0) + 1
        self.sources.append({"id": sid, "family": family, "title": title, "date": date,
                             "url_or_table": url_or_table, "used_for": list(used_for or [])})
        return sid

    def add_desk(self, name: str, path: str, used_for: list[str] | None = None) -> str:
        """Desk file (model, reviews, caches, desk calculations): listed separately, never numbered."""
        did = f"desk:{name}"
        try:  # project-relative paths only (no home-folder names in published reports)
            from .config import ROOT
            path = str(Path(path).resolve().relative_to(ROOT)) if Path(path).is_absolute() else path
        except ValueError:
            pass
        for d in self.desk:
            if d["id"] == did:
                d["used_for"] = sorted(set(d["used_for"]) | set(used_for or []))
                return did
        self.desk.append({"id": did, "name": name, "path": path, "used_for": list(used_for or [])})
        return did

    def _entry(self, source_id):
        pool = self.desk if isinstance(source_id, str) else self.sources
        return next((s for s in pool if s["id"] == source_id), None)

    def fact(self, key: str, value: Any, source_id, unit: str = "",
             as_of: str = "", note: str = "", display: str | None = None,
             footnote: str | None = None) -> Any:
        """display: one-line sidebar text (<= 20 chars); footnote: derivation or caveat."""
        src = self._entry(source_id)
        if src is None:
            raise ValueError(f"fact {key} cites unknown source {source_id}")
        self.facts[key] = {"value": value, "unit": unit, "source_id": source_id,
                           "as_of": as_of, "note": note, "display": display, "footnote": footnote}
        if key not in src["used_for"]:
            src["used_for"].append(key)
        return value

    def get(self, key: str) -> Any:
        return self.facts[key]["value"]

    def family_of(self, key: str) -> str:
        sid = self.facts[key]["source_id"]
        if isinstance(sid, str):
            return "desk"
        return next(s["family"] for s in self.sources if s["id"] == sid)

    def academic_violations(self, prefixes=("sidebar.", "valuation.", "model.", "rating")) -> list[str]:
        """Keys used in valuation/rating that come from WRDS or Dewey (for research_only mode)."""
        return [k for k in self.facts
                if k.startswith(prefixes) and self.family_of(k) in ACADEMIC]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"sources": self.sources, "desk": self.desk, "facts": self.facts},
                                        indent=1, default=str))
