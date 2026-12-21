"""Glue for /research: sidebar facts from the model + sources, ledger row, summary.

Every sidebar value is computed here from the spec (whose inputs are logged in sources.json)
and the recalculated model, then registered as a fact with a source id. report_render
reads only these facts.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import fetch_market, ledger, ratings, recalc
from .sources import SourceLog


def _money(v, cur):
    if v is None:
        return "n/a"
    return f"{cur} {v / 1000:,.2f} bn" if abs(v) >= 1000 else f"{cur} {v:,.0f} mn"


def sidebar_facts(src: SourceLog, spec: dict, out: dict, *, rating: str, conviction: str, style: str,
                  account: str, account_note: str, portfolio_fit: str, fit_note: str, fit_source,
                  sector: str, sector_note: str, model_path: Path) -> dict:
    """Fill every sidebar fact. Values are one line (report_spec.md); derivations go to footnotes.
    Market cap, EV and shares use DILUTED shares (treasury method), as in the model."""
    m = spec["_meta"]
    cur = spec["currency"]
    msid = src.add_desk("model.xlsx", str(model_path), ["sidebar.target", "sidebar.implied_return",
                                                       "sidebar.shares_diluted", "sidebar.ev"])
    psid = m["price_sid"]
    price = spec["price"]
    src.fact("sidebar.price", price, psid, cur, spec["price_date"], display=f"{cur} {price:,.2f}")
    tgt = out["target"]
    src.fact("sidebar.target", tgt, msid, cur, display=f"{cur} {tgt:,.2f}")
    er = out["exp_return"]
    fxn = f", less {spec['fx_cost']:.1%} round-trip FX" if spec.get("fx_cost") else ""
    src.fact("sidebar.implied_return", er, msid, "%", display=f"{er:+.1%}",
             footnote=f"Display only: {out['price_return']:+.1%} price return plus {spec['div_yield']:.1%} dividend yield{fxn}.")
    mis = out["mispricing"]
    src.fact("sidebar.mispricing", mis, msid, "%", display=f"{mis:+.1%}",
             footnote=f"Rating basis: value today {cur} {out['value_today']:,.2f} / price - 1{fxn}.")
    lo, hi = spec["range52"]
    src.fact("sidebar.range52", [lo, hi], psid, cur, display=f"{cur} {lo:,.2f}-{hi:,.2f}")
    br, b = spec["bridge"], spec["base_bs"]
    dil = out["base.dil_shares"]
    src.fact("sidebar.shares_diluted", dil, msid, "mn", display=f"{dil:,.2f}",
             footnote=f"{br['basic_shares']:,.2f} mn basic (latest cover page) plus {dil - br['basic_shares']:,.2f} mn "
                      "dilutive awards (treasury method).")
    mcap = price * dil
    src.fact("sidebar.market_cap", mcap, msid, f"{cur} mn", display=_money(mcap, cur),
             footnote="Price x diluted shares." + (f" USD {mcap / m['fx'] / 1000:,.2f} bn." if cur == "CAD" else ""))
    debt, cash = br.get("debt", b["debt"]), br.get("cash", b["cash"])
    ev = mcap + debt + b["preferred"] + b["nci"] + (b["leases"] if br.get("treat_leases_as_debt") else 0) \
        - cash - b.get("investments", 0)
    src.fact("sidebar.ev", ev, msid, f"{cur} mn", display=_money(ev, cur),
             footnote=f"Diluted market cap plus debt less cash and marketable securities at {br.get('as_of', 'latest')}.")
    ltm = m["ltm"]
    src.fact("sidebar.revenue_ltm", ltm.get("revenue"), m["latest_sid"], cur, str(ltm.get("end", ""))[:10],
             display=_money(ltm["revenue"] / 1e6 if ltm.get("revenue") else None, cur))
    eps = ltm.get("eps_diluted")
    src.fact("sidebar.eps_ltm", eps, m["latest_sid"], cur, display=f"{cur} {eps:,.2f}" if eps is not None else "n/a")
    c = spec["consensus"]
    if c.get("target_mean"):
        src.fact("sidebar.consensus_target", c["target_mean"], m["est_sid"], cur,
                 display=f"{cur} {c['target_mean']:,.2f}",
                 footnote=f"Mean of {c.get('target_n') or '?'} analyst targets, yfinance snapshot "
                          f"{c.get('target_asof', spec['date'])}.")
    else:
        src.fact("sidebar.consensus_target", None, m["est_sid"], cur, display="n/a")
    src.fact("sidebar.sector", sector, m["annual_sid"], display=sector, footnote=sector_note)
    src.fact("sidebar.style", style, msid, display=style)
    src.fact("sidebar.account", account, msid, display=account, footnote=account_note)
    src.fact("sidebar.portfolio_fit", portfolio_fit, fit_source, display=portfolio_fit, footnote=fit_note)
    src.fact("rating", rating, msid, note=f"{rating} ({conviction} conviction)")
    return src.facts


def rating_sensitivity(values, model_map: dict) -> dict:
    """Read the live rating grid from a recalculated model. Returns grid plus whether the rating
    flips relative to the central cell (modeled bear, base probabilities)."""
    g = model_map["ratsens"]
    ret = [[values[c] for c in row] for row in g["ret"]]
    rat = [[values[c] for c in row] for row in g["rating"]]
    bears = [values[c] for c in g["bear_value_cells"]]
    ratings = {r for row in rat for r in row}
    return {"bear_values": bears, "bear_mults": g["bear_mults"], "probsets": g["probsets"],
            "ret": ret, "rating": rat, "ratings_seen": sorted(ratings), "flips": len(ratings) > 1}


def scenario_buildup(spec: dict, groups: dict[str, list[str]], scratch: Path,
                     sides=("Bear", "Bull")) -> dict:
    """Value each scenario assumption alone on top of the base case (report_spec.md: no stacked
    scenarios without justification). groups maps a label to spec keys:
    'ops.<key>' or 'seg<i>.d1_growth' / 'seg<i>.d2_growth'. Returns {side: [(label, value)]}."""
    import copy
    import json as _json
    from . import model_writer, recalc
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)

    def setv(sp, key, side):
        if key.startswith("ops."):
            vals = sp["ops"][key[4:]]["values"]
        else:
            seg, fld = key.split(".")
            vals = sp["segments"][int(seg[3:])][fld]
        vals["Base"] = copy.deepcopy(vals[side])

    res = {}
    for side in sides:
        rows = []
        for label, keys in groups.items():
            sp = copy.deepcopy(spec)
            for k in keys:
                setv(sp, k, side)
            path = scratch / f"buildup_{side}_{abs(hash(label)) % 10**6}.xlsx"
            model_writer.write_model(sp, path)
            rows.append((label, recalc.outputs(path, ["scen.base.value"])["scen.base.value"]))
        res[side] = rows
    (scratch / "buildup.json").write_text(_json.dumps(res, indent=1))
    return res


def ledger_row(spec: dict, out: dict, *, rating: str, conviction: str, style: str, portfolio_action: str,
               account: str, listing: str, signposts: list, catalysts: list, report_path: str, reason: str) -> dict:
    bench = "XIC.TO" if spec["currency"] == "CAD" else "IJH"
    return {"date": spec["date"], "ticker": spec["ticker"], "exchange": spec["exchange"],
            "currency": spec["currency"], "action": "Initiate", "rating": rating, "conviction": conviction,
            "style": style, "price_at_rating": spec["price"], "price_target": round(out["target"], 2),
            "bull_value": round(out["scen.bull.value"], 2), "base_value": round(out["scen.base.value"], 2),
            "bear_value": round(out["scen.bear.value"], 2), "bull_prob": out["scen.bull.prob"],
            "base_prob": out["scen.base.prob"], "bear_prob": out["scen.bear.prob"],
            "expected_return": round(out["exp_return"], 4), "portfolio_action": portfolio_action,
            "suggested_account": account, "listing_to_buy": listing, "signposts": signposts,
            "catalysts": catalysts, "benchmark": bench, "report_path": report_path,
            "reason": f"Mispricing today {out['mispricing']:+.1%} (rating basis). {reason}"}


def reverse_dcf(spec: dict, price: float, scratch: Path, years_from: int = 2, lo: float = 0.05,
                hi: float = 0.6, iters: int = 9) -> dict:
    """Steady-state EBITDA margin (base case, projection years >= years_from) at which the
    blended Gordon/exit value per share today equals the price. Also returns the value of one
    margin point on the 12-month base value. Uses desk reruns of the model."""
    import copy
    import json as _json
    from . import model_writer, recalc
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)

    def run(mrg):
        sp = copy.deepcopy(spec)
        em = sp["ops"]["ebitda_margin"]["values"]["Base"]
        sp["ops"]["ebitda_margin"]["values"]["Base"] = em[:years_from] + [mrg] * (len(em) - years_from)
        p = scratch / "rdcf.xlsx"
        model_writer.write_model(sp, p)
        o = recalc.outputs(p, ["base.vps_g", "base.vps_x", "scen.base.value"])
        return 0.5 * (o["base.vps_g"] + o["base.vps_x"]), o["scen.base.value"]
    a, b = lo, hi
    for _ in range(iters):
        mid = (a + b) / 2
        if run(mid)[0] > price:
            b = mid
        else:
            a = mid
    implied = (a + b) / 2
    base_m = spec["ops"]["ebitda_margin"]["values"]["Base"][-1]
    per_pt = run(base_m + 0.005)[1] - run(base_m - 0.005)[1]
    res = {"implied_margin": implied, "value_per_margin_point_12m": per_pt}
    (scratch / "rdcf.json").write_text(_json.dumps(res))
    return res
