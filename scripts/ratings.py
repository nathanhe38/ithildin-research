"""Rating rules, price targets, account placement, and model-portfolio construction.

All thresholds come from settings.yaml. These functions are the single implementation
of the rules in RESEARCH_DESK_RULES.md; reports, the ledger, and the fact-checker all call them.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .config import settings

CONVICTION_MULT = {"High": 1.5, "Medium": 1.0, "Low": 0.5}


# ---------------- targets and returns ----------------

def probability_weighted_target(cases: dict[str, tuple[float, float]]) -> float:
    """cases = {'bull': (value, prob), 'base': (...), 'bear': (...)}; probs must sum to 1."""
    total = sum(p for _, p in cases.values())
    if abs(total - 1) > 1e-6:
        raise ValueError(f"scenario probabilities sum to {total:.4f}, not 1")
    return sum(v * p for v, p in cases.values())


def fx_drag(country: str, listing_currency: str) -> float:
    """Round-trip FX cost for US picks bought with CAD (RESEARCH_DESK_RULES.md placement rules)."""
    a = settings()["accounts"]
    if listing_currency == "USD" and not a.get("holds_usd_cash", False):
        return 2 * a["fx_cost_per_conversion"]
    return 0.0


def expected_return(target: float, price: float, fwd_div_yield: float, fx_cost: float = 0.0) -> float:
    """12-month expected total return = target/price - 1 + forward dividend yield - FX cost."""
    return target / price - 1 + fwd_div_yield - fx_cost


def mispricing_today(value_today: float, price: float, fx_cost: float = 0.0) -> float:
    """Rating basis (RESEARCH_DESK_RULES.md): probability-weighted value today / price - 1, less FX cost."""
    return value_today / price - 1 - fx_cost


@dataclass
class RatingResult:
    rating: str
    mispricing: float              # rating basis, net of FX
    gross_mispricing: float
    fx_cost: float
    expected_return: float | None  # 12-month expected total return, display only
    reasons: list[str] = field(default_factory=list)


def rate(value_today: float, price: float, *, listing_currency: str, country: str,
         has_variant_view: bool, catalyst_dates: list[dt.date], as_of: dt.date | None = None,
         target: float | None = None, fwd_div_yield: float = 0.0) -> RatingResult:
    """Rate on mispricing today. target / fwd_div_yield only feed the display-only expected return."""
    r = settings()["ratings"]
    as_of = as_of or dt.date.today()
    fx = fx_drag(country, listing_currency)
    gross = mispricing_today(value_today, price)
    net = gross - fx
    er = expected_return(target, price, fwd_div_yield, fx) if target is not None else None
    horizon = as_of + dt.timedelta(days=int(r["require_catalyst_within_months"] * 30.44))
    has_cat = any(as_of <= d <= horizon for d in catalyst_dates)
    reasons = []
    if fx:
        reasons.append(f"Mispricing net of {fx:.1%} round-trip CAD/USD conversion cost.")
    ok = (has_variant_view or not r["require_variant_view"]) and has_cat
    if net >= r["buy_min_return"]:
        if ok:
            return RatingResult("Buy", net, gross, fx, er, reasons)
        reasons.append("Mispricing clears Buy threshold but variant view or dated catalyst is missing: Hold.")
    elif net <= r["sell_max_return"]:
        if ok:
            return RatingResult("Sell", net, gross, fx, er, reasons)
        reasons.append("Mispricing clears Sell threshold but variant view or dated catalyst is missing: Hold.")
    return RatingResult("Hold", net, gross, fx, er, reasons)


# ---------------- account placement ----------------

def placement(*, country: str, exchange: str, listing_currency: str, div_yield: float,
              growth_name: bool, is_reit: bool = False, interlisted_us: bool = False,
              has_cdr: bool = False) -> dict:
    """Suggested account and listing per RESEARCH_DESK_RULES.md. Returns {'account', 'listing', 'why', 'notes'}.

    Uses contribution room from settings when known. TFSA room of 0 means a TFSA buy must be
    funded by selling something inside the TFSA (stated in notes)."""
    a = settings()["accounts"]
    tfsa_room = a["tfsa"].get("contribution_room_cad")
    rrsp_room = a["rrsp"].get("contribution_room_cad")
    notes = []
    if country == "Canada":
        listing = f"TSX: {exchange}" if exchange else "TSX (CAD)"
        listing = "TSX (CAD)"
        if interlisted_us and a.get("holds_usd_cash"):
            listing = "TSX (CAD) or US line (USD cash on hand)"
        if div_yield > 0.01 and not growth_name:
            acct, why = "Non-registered", ("Canadian dividend payer: eligible for the dividend tax "
                                           "credit in a taxable account; no withholding in any account.")
        else:
            acct, why = "TFSA", "Canadian growth name: gains in a TFSA are never taxed."
    else:
        listing = f"{exchange} (USD)"
        if is_reit:
            acct, why = "RRSP", ("US REIT: distributions do not get the full treaty exemption; "
                                 "RRSP still best for US-source income.")
        elif div_yield > 0.01:
            acct, why = "RRSP", ("US dividend payer (yield above 1%): the Canada-US treaty exempts "
                                 "US dividends paid into an RRSP; a TFSA would lose 15% withholding.")
        else:
            acct, why = "TFSA", ("US name with little or no dividend: withholding only hits dividends, "
                                 "so the TFSA's tax-free gains matter most.")
        if has_cdr:
            notes.append("A CDR trades on Cboe Canada in CAD (currency-hedged; same withholding as the US share).")
        if not a.get("holds_usd_cash"):
            notes.append(f"Bought with CAD: {2 * a['fx_cost_per_conversion']:.1%} round-trip FX cost "
                         "is deducted from mispricing today before the rating threshold.")
    if acct == "TFSA" and tfsa_room == 0:
        notes.append("TFSA contribution room is CAD 0: funding means selling a holding inside the TFSA.")
    if acct == "RRSP" and rrsp_room is None:
        notes.append("RRSP room unknown: confirm on CRA My Account before contributing.")
    notes.append("General information on account mechanics, not tax advice.")
    return {"account": acct, "listing": listing, "why": why, "notes": notes}


# ---------------- model portfolio ----------------

def build_model_portfolio(candidates: list[dict], current: list[str]) -> tuple[list[dict], list[str]]:
    """candidates: dicts with ticker, rating, conviction, mispricing (today, net of FX; falls back to
    expected_return for old rows), sector.
    current: tickers in the model portfolio now.
    Returns (portfolio rows with weights, log of decisions)."""
    p = settings()["portfolio"]
    mp = lambda c: c["mispricing"] if c.get("mispricing") is not None else c["expected_return"]  # noqa: E731
    log = []
    buys = [c for c in candidates if c["rating"] == "Buy"]
    by_t = {c["ticker"]: c for c in buys}
    members = [by_t[t] for t in current if t in by_t]
    removed: set[str] = set()  # replaced in this pass; never re-added as a new candidate
    for t in current:
        if t not in by_t:
            log.append(f"Remove {t}: no longer rated Buy.")
    for c in sorted(buys, key=lambda c: -mp(c)):
        if c in members or c["ticker"] in removed:
            continue
        same_sector = [m for m in members if m["sector"] == c["sector"]]
        if len(members) < p["max_positions"] and len(same_sector) < p["max_per_sector"]:
            members.append(c)
            log.append(f"Add {c['ticker']}: open slot.")
            continue
        pool = same_sector if len(same_sector) >= p["max_per_sector"] else members
        weakest = min(pool, key=mp)
        if mp(c) >= mp(weakest) + p["replacement_hurdle"]:
            members.remove(weakest)
            removed.add(weakest["ticker"])
            members.append(c)
            log.append(f"Add {c['ticker']}, replacing {weakest['ticker']} "
                       f"(mispricing today {mp(c):.1%} vs {mp(weakest):.1%}).")
        else:
            log.append(f"Bench {c['ticker']}: does not beat {weakest['ticker']} by "
                       f"{p['replacement_hurdle']:.0%}.")
    raw = {m["ticker"]: CONVICTION_MULT[m["conviction"]] for m in members}
    weights = _cap_weights(raw, p["max_position_weight"])
    return [{**m, "weight": weights[m["ticker"]]} for m in members], log


def _cap_weights(raw: dict[str, float], cap: float) -> dict[str, float]:
    """Normalize to 1 with a per-name cap, redistributing excess. If the cap binds on every
    name (e.g. 3 names with a 15% cap), the remainder is cash and weights sum below 1."""
    if not raw:
        return {}
    w = {k: v / sum(raw.values()) for k, v in raw.items()}
    for _ in range(50):
        over = {k for k, v in w.items() if v > cap + 1e-12}
        if not over:
            break
        excess = sum(w[k] - cap for k in over)
        for k in over:
            w[k] = cap
        free = {k: w[k] for k in w if w[k] < cap - 1e-12}
        if not free:
            break
        tot = sum(free.values())
        for k in free:
            w[k] += excess * free[k] / tot
    return w
