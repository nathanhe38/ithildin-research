"""The picks ledger: data/picks_ledger.csv, append-only (RESEARCH_DESK_RULES.md rule 5).

append() is the only writer. It verifies that every existing row is byte-identical to
what was there before (no back-filling), validates the new row, and appends.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pandas as pd

from .config import LEDGER

COLUMNS = ["row_id", "date", "ticker", "exchange", "currency", "action", "rating", "conviction",
           "style", "price_at_rating", "price_target", "bull_value", "base_value", "bear_value",
           "bull_prob", "base_prob", "bear_prob", "expected_return", "portfolio_action",
           "suggested_account", "listing_to_buy", "signposts", "catalysts", "benchmark",
           "report_path", "reason"]
ACTIONS = {"Initiate", "Reaffirm", "Change", "Close"}
RATINGS = {"Buy", "Hold", "Sell", "Closed"}


def read(path: Path = LEDGER) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str).fillna("")


def latest_by_ticker(path: Path = LEDGER) -> pd.DataFrame:
    df = read(path)
    if df.empty:
        return df
    df["_n"] = df.row_id.astype(int)
    return df.sort_values("_n").groupby("ticker").tail(1).drop(columns="_n")


def active(path: Path = LEDGER) -> pd.DataFrame:
    df = latest_by_ticker(path)
    return df[(df.rating != "Closed") & (df.action != "Close")] if not df.empty else df


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def append(row: dict, path: Path = LEDGER) -> int:
    path = Path(path)
    before = path.read_bytes()
    header = before.decode().splitlines()[0].split(",")
    if header != COLUMNS:
        raise RuntimeError("ledger header does not match COLUMNS; refusing to write")
    missing = [c for c in COLUMNS if c not in row and c != "row_id"]
    if missing:
        raise ValueError(f"ledger row missing {missing}")
    if row["action"] not in ACTIONS or row["rating"] not in RATINGS:
        raise ValueError("bad action or rating")
    if row["rating"] in ("Buy", "Hold", "Sell"):
        probs = [float(row[k]) for k in ("bull_prob", "base_prob", "bear_prob")]
        if abs(sum(probs) - 1) > 1e-6:
            raise ValueError("scenario probabilities must sum to 1")
    df = read(path)
    rid = (df.row_id.astype(int).max() + 1) if not df.empty else 1
    out = {**row, "row_id": rid}
    for k in ("signposts", "catalysts"):
        if not isinstance(out[k], str):
            out[k] = json.dumps(out[k])
    with open(path, "a", newline="") as f:
        if not before.endswith(b"\n"):
            f.write("\n")
        csv.DictWriter(f, fieldnames=COLUMNS).writerow({c: out[c] for c in COLUMNS})
    after = path.read_bytes()
    if not after.startswith(before.rstrip(b"\n")):
        raise RuntimeError("ledger prefix changed during append")
    return int(rid)
