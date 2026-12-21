"""Model writer: builds a synthetic company, recalculates, and checks the math by hand."""
import json

import pytest

from scripts import model_writer, recalc


def make_spec():
    yrs = ["FY26E", "FY27E", "FY28E", "FY29E", "FY30E"]
    flat = lambda v: {s: [v] * 5 for s in ("Bull", "Base", "Bear")}
    one = lambda v: {s: v for s in ("Bull", "Base", "Bear")}
    ops = {k: {"values": flat(v), "src": "test"} for k, v in {
        "gross_margin": 0.40, "ebitda_margin": 0.20, "da_pct": 0.05, "capex_pct": 0.05, "nwc_pct": 0.10,
        "sbc_pct": 0.01, "share_change": 0.0, "dps_growth": 0.0, "buybacks": 0.0, "debt_repay": 0.0}.items()}
    ops.update({k: {"values": one(v), "src": "test"} for k, v in {
        "tax_rate": 0.25, "int_rate": 0.05, "cash_yield": 0.0, "nci_share": 0.0, "tg": 0.02, "exit_mult": 10.0}.items()})
    ops["ebitda_margin"]["values"]["Bull"] = [0.25] * 5
    ops["ebitda_margin"]["values"]["Bear"] = [0.15] * 5
    return {
        "ticker": "TEST", "company": "Test Co", "exchange": "NYSE", "currency": "USD", "units": "USD mn",
        "date": "2026-11-15", "price": 20.0, "price_date": "11/13/26", "base_year": "FY25A",
        "fy_hist": ["FY23A", "FY24A", "FY25A"], "ltm_label": "LTM", "fy_proj": yrs, "stub": 1.0,
        "historicals": {"Income statement": [["Revenue", [900, 950, 1000], 1010, "mn"]]},
        "segments": [{"name": "Core", "d1_label": "Units (mn)", "d2_label": "Price (USD)", "scale": 1,
                      "base_d1": 100, "base_d2": 10, "d1_src": "t", "d2_src": "t",
                      "d1_growth": flat(0.05), "d2_growth": flat(0.0)}],
        "ops": ops,
        "base_bs": {"cash": 100, "nwc": 100, "ppe": 300, "debt": 200, "equity": 500, "leases": 0,
                    "preferred": 0, "nci": 0, "investments": 0, "dps": 0.0, "shares_diluted": 100},
        "wacc": {"rf": 0.04, "rf_src": "t", "erp": 0.05, "erp_src": "t", "beta_regression": 1.0,
                 "beta_reg_src": "t", "beta_unlevered": 1.0, "beta_u_src": "t", "target_de": 0.0,
                 "pretax_kd": 0.05, "kd_src": "t", "tax": 0.25, "target_debt_weight": 0.0},
        "bridge": {"basic_shares": 100, "rsus": 0, "options": 0, "option_strike": 0, "treat_leases_as_debt": False},
        "probs": {"Bull": 0.25, "Base": 0.5, "Bear": 0.25},
        "consensus": {"revenue": [1050, 1100], "eps": [1.0, 1.1], "src": "t", "target_low": 18, "target_high": 30},
        "comps": [{"ticker": f"P{i}", "name": f"Peer {i}", "why": "t", "mcap": 1000, "ev": 1100 + 100 * i,
                   "ntm_rev": 1000, "ntm_ebitda": 100 + 10 * i, "ntm_eps": 1, "price": 15, "ntm_growth": 0.05,
                   "src": "t"} for i in range(5)],
        "range52": [15, 25], "fx_cost": 0.0, "div_yield": 0.0,
        "rating_flags": {"variant": True, "catalyst": True}, "gap_explained": False,
    }


def test_model_math(tmp_path):
    spec = make_spec()
    p = tmp_path / "model.xlsx"
    model_writer.write_model(spec, p)
    res = recalc.check(p)
    assert res["n_errors"] == 0, res["errors"]
    out = recalc.outputs(p)
    # revenue: 1000 * 1.05^t
    assert out["base.revenue.0"] == pytest.approx(1050)
    assert out["base.revenue.4"] == pytest.approx(1000 * 1.05 ** 5)
    # UFCF year 1 = EBIT*(1-t) + D&A - capex - dNWC = (210-52.5)*0.75 + 0 - (105-100)
    assert out["base.ufcf.0"] == pytest.approx((1050 * 0.15) * 0.75 - 5)
    # WACC = ke = 4% + 1.0*5% = 9% with zero debt weight
    assert out["wacc.wacc"] == pytest.approx(0.09)
    # hand DCF (Gordon), mid-year, stub = 1
    w, g = 0.09, 0.02
    fcfs = [(1000 * 1.05 ** (t + 1) * 0.15) * 0.75 - (1000 * 1.05 ** (t + 1) * 0.10 - 1000 * 1.05 ** t * 0.10)
            for t in range(5)]
    pv = sum(f / (1 + w) ** (t + 0.5) for t, f in enumerate(fcfs))
    tv = fcfs[-1] * (1 + g) / (w - g) / (1 + w) ** 5
    ev = pv + tv
    vps = (ev - (200 - 100)) / 100
    assert out["base.vps_g"] == pytest.approx(vps, rel=1e-9)
    assert out["base.t12_g"] == pytest.approx(vps * 1.09)
    # probability-weighted target
    assert out["target"] == pytest.approx(0.25 * out["scen.bull.value"] + 0.5 * out["scen.base.value"]
                                          + 0.25 * out["scen.bear.value"])
    assert out["scen.bull.value"] > out["scen.base.value"] > out["scen.bear.value"]
    # balance sheet balances in every year
    for y in range(5):
        assert abs(out[f"base.bs_check.{y}"]) < 1e-6
    labels = {c["label"]: c["ok"] for c in res["checks"]}
    assert labels["Balance sheet balances, every projected year, every scenario"]
    assert labels["Scenario probabilities sum to 100%"]
    assert labels["Selected-scenario tabs match the engine"]
    # sensitivity centre equals base Gordon 12-month value
    v = recalc.recalc(p)
    mp = json.loads((tmp_path / "model_map.json").read_text())
    assert v[mp["sens.gordon.center"]] == pytest.approx(out["base.t12_g"], rel=1e-9)
