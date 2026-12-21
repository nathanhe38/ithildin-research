"""Rating thresholds, FX drag, placement, model portfolio, ledger append-only."""
import datetime as dt
import shutil

import pytest

from scripts import ledger, ratings
from scripts.config import LEDGER

D = dt.date(2026, 11, 15)
CAT = [dt.date(2027, 2, 20)]


def test_buy_needs_variant_and_catalyst():
    r = ratings.rate(120, 100, listing_currency="CAD", country="Canada", has_variant_view=True,
                     catalyst_dates=CAT, as_of=D)
    assert r.rating == "Buy" and r.mispricing == pytest.approx(0.20)
    r = ratings.rate(120, 100, listing_currency="CAD", country="Canada", has_variant_view=False,
                     catalyst_dates=CAT, as_of=D)
    assert r.rating == "Hold"
    r = ratings.rate(120, 100, listing_currency="CAD", country="Canada", has_variant_view=True,
                     catalyst_dates=[dt.date(2028, 12, 1)], as_of=D)  # beyond 18 months
    assert r.rating == "Hold"


def test_fx_drag_flips_marginal_us_buy_to_hold():
    # 16% gross mispricing, minus 2 x 1.5% FX = 13% net -> Hold
    r = ratings.rate(116, 100, listing_currency="USD", country="United States", has_variant_view=True,
                     catalyst_dates=CAT, as_of=D)
    assert r.fx_cost == pytest.approx(0.03)
    assert r.mispricing == pytest.approx(0.13) and r.rating == "Hold"


def test_sell_on_mispricing():
    r = ratings.rate(87, 100, listing_currency="CAD", country="Canada", has_variant_view=True,
                     catalyst_dates=CAT, as_of=D)
    assert r.mispricing == pytest.approx(-0.13) and r.rating == "Sell"


def test_carry_alone_is_not_a_buy():
    # fairly valued today (value = price); a 12-month target rolled at a 12% cost of equity plus a
    # 4.5% yield shows +16.5% expected return, but mispricing is 0 -> Hold (the OTEX case)
    r = ratings.rate(100, 100, listing_currency="CAD", country="Canada", has_variant_view=True,
                     catalyst_dates=CAT, as_of=D, target=112, fwd_div_yield=0.045)
    assert r.expected_return == pytest.approx(0.165) and r.mispricing == pytest.approx(0) and r.rating == "Hold"


def test_target_probabilities():
    assert ratings.probability_weighted_target({"bull": (150, .25), "base": (110, .5), "bear": (70, .25)}) == 110
    with pytest.raises(ValueError):
        ratings.probability_weighted_target({"bull": (150, .3), "base": (110, .5), "bear": (70, .3)})


def test_placement():
    p = ratings.placement(country="United States", exchange="NYSE", listing_currency="USD", div_yield=0.02,
                          growth_name=False)
    assert p["account"] == "RRSP"
    p = ratings.placement(country="United States", exchange="Nasdaq", listing_currency="USD", div_yield=0.0,
                          growth_name=True)
    assert p["account"] == "TFSA" and any("room is CAD 0" in n for n in p["notes"])
    p = ratings.placement(country="Canada", exchange="TSX", listing_currency="CAD", div_yield=0.04,
                          growth_name=False)
    assert p["account"] == "Non-registered"


def test_model_portfolio_hurdle_and_caps():
    cands = [{"ticker": f"T{i}", "rating": "Buy", "conviction": "Medium", "mispricing": 0.20 + i * 0.01,
              "sector": f"S{i % 4}"} for i in range(10)]
    port, log = ratings.build_model_portfolio(cands, [])
    assert len(port) == 10
    assert all(w["weight"] <= 0.15 + 1e-9 for w in port)
    # new name beats weakest (0.20) by only 4 pts -> bench; by 6 pts -> replaces
    cur = [p["ticker"] for p in port]
    new = cands + [{"ticker": "N1", "rating": "Buy", "conviction": "High", "mispricing": 0.24, "sector": "S9"}]
    port2, log2 = ratings.build_model_portfolio(new, cur)
    assert "N1" not in [p["ticker"] for p in port2] and any("Bench N1" in l for l in log2)
    new[-1]["mispricing"] = 0.26
    port3, log3 = ratings.build_model_portfolio(new, cur)
    assert "N1" in [p["ticker"] for p in port3] and "T0" not in [p["ticker"] for p in port3]


def test_ledger_append_only(tmp_path):
    p = tmp_path / "ledger.csv"
    p.write_text(open(LEDGER).readline())  # header only; never depends on real rows
    row = {c: "" for c in ledger.COLUMNS if c != "row_id"}
    row.update({"date": "2026-11-15", "ticker": "TEST", "action": "Initiate", "rating": "Buy",
                "bull_prob": .25, "base_prob": .5, "bear_prob": .25, "signposts": [], "catalysts": []})
    assert ledger.append(row, p) == 1
    before = p.read_text()
    assert ledger.append({**row, "action": "Reaffirm"}, p) == 2
    assert p.read_text().startswith(before)
    with pytest.raises(ValueError):
        ledger.append({**row, "bull_prob": .5}, p)


def test_beta_rule_no_silent_averaging():
    from scripts.model_writer import beta_choice
    W = {"beta_regression": 1.08, "beta_unlevered": 1.248, "tax": 0.25, "target_de": 0.97}  # relevered 2.16
    with pytest.raises(ValueError):
        beta_choice(W)
    assert beta_choice({**W, "beta_choice": "regression", "beta_choice_why": "fits the business"})[0] == "regression"
    assert beta_choice({**W, "beta_regression": 1.9})[0] == "blend"  # within 50%


def test_replaced_name_not_reconsidered():
    tech = [{"ticker": f"T{i}", "rating": "Buy", "conviction": "Medium", "mispricing": 0.20 + 0.02 * i, "sector": "Tech"}
            for i in range(3)]
    new = {"ticker": "N", "rating": "Buy", "conviction": "High", "mispricing": 0.30, "sector": "Tech"}
    port, log = ratings.build_model_portfolio(tech + [new], [t["ticker"] for t in tech])
    assert [p["ticker"] for p in port].count("T0") == 0 and len(log) == 1 and "replacing T0" in log[0]
