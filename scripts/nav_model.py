"""Net asset value (NAV) model writer for producing miners (templates/model_spec.md, "Miners").

Builds model.xlsx with live formulas from a spec dict:
- Plans: mine-by-mine annual plans from the technical reports (ore milled, grade, recovery,
  unit costs, sustaining and growth capital), in the reporting currency (CAD).
- Engine: one block per scenario (Bull/Base/Bear): production, revenue at the scenario gold
  deck, royalties, site costs, capital, corporate costs, cash taxes, after-tax cash flow,
  discount factors, PV. Mine NAVs, corporate adjustments, balance sheet -> NAV per share.
- Scenarios: NAV per share x P/NAV multiple = value today (rating basis: mispricing today),
  12-month value = value today x (1 + Ke) - next-year dividend (display), rating grid.
- GoldSens: NAV per share across flat gold prices; RateSens: NAV across discount rates.
- Comps: screening NAV (same simple method for every name) and P/NAV vs peers.
- Checks: plan totals tie to the technical reports, model AISC vs guidance, probabilities.

Cash tax is modeled as an effective rate on (EBITDA - capital), a proxy for income plus
mining taxes with tax depreciation roughly equal to capital spent; the rate is an input,
calibrated in the report to the company's reported tax expense.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter as L

SCEN = ["Bull", "Base", "Bear"]
BLUE, GREEN, BLACK = Font(color="0000FF"), Font(color="008000"), Font(color="000000")
HDR = PatternFill("solid", fgColor="1F4E79")
F_PS, F_MN, F_PCT, F_X, F_OZ = '#,##0.00', '#,##0.0', '0.0%', '0.00"x"', '#,##0'
OZ_PER_T_G = 31.1034768


class _W:
    def __init__(self, ws):
        self.ws = ws

    def put(self, ref, v, font=None, fmt=None, bold=False):
        c = self.ws[ref]
        c.value = v
        if font is not None or bold:
            f = font or BLACK
            c.font = Font(color=f.color, bold=bold)
        if fmt:
            c.number_format = fmt
        return c

    def header(self, row, labels, col=1):
        for i, lab in enumerate(labels):
            c = self.ws.cell(row=row, column=col + i, value=lab)
            c.font = Font(color="FFFFFF", bold=True)
            c.fill = HDR


def _years(spec):
    return spec["years"]  # projection years, e.g. [2027, ..., 2033]


def write_nav_model(spec: dict, path: Path) -> dict:
    """Write the NAV model; returns a model map {name: 'Sheet!Cell'} (also saved as model_map.json)."""
    path = Path(path)
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    inp, plans, eng, scen, gs, rs, comps, chk = (wb.create_sheet(n) for n in
                                                  ["Inputs", "Plans", "Engine", "Scenarios", "GoldSens", "RateSens",
                                                   "Comps", "Checks"])
    out: dict = {}
    yrs = _years(spec)
    ny = len(yrs)
    YC = [L(4 + i) for i in range(ny)]  # year columns D.. on Plans/Engine/Inputs

    # ---------------- Inputs ----------------
    w = _W(inp)
    w.put("A1", f"{spec['company']}: inputs ({spec['currency']} mn unless noted). Blue = input, black = formula.", bold=True)
    w.put("A2", "Selected scenario (1 Bull, 2 Base, 3 Bear)")
    w.put("C2", 2, BLUE)
    w.header(4, ["Scenario input", "Unit", "Source"] + [str(y) for y in yrs])
    reg = {}
    r = 5
    for s in SCEN:  # gold deck by scenario and year
        w.put(f"A{r}", f"Gold price, {s}")
        w.put(f"B{r}", "US$/oz")
        w.put(f"C{r}", spec["gold_src"])
        for i, y in enumerate(yrs):
            w.put(f"{YC[i]}{r}", spec["gold"][s][i], BLUE, '#,##0')
        reg[f"gold.{s}"] = r
        r += 1
    r += 1
    w.header(r, ["Scenario input", "Unit", "Source", "Bull", "Base", "Bear", "Live"])
    r += 1
    for key, lab, unit, fmt in [("pnav", "P/NAV multiple applied to NAV per share", "x", F_X),
                                ("prod_f", "Production factor vs technical-report plan", "x", F_X),
                                ("cost_f", "Site cost factor vs technical-report plan", "x", F_X),
                                ("res_usd", "In-situ value of resources outside reserves", "US$/oz", '#,##0'),
                                ("ext_years", "Mine-life extension beyond the reserve plan (resource conversion)", "years", '0'),
                                ("prob", "Scenario probability", "%", F_PCT)]:
        w.put(f"A{r}", lab)
        w.put(f"B{r}", unit)
        w.put(f"C{r}", spec["scen_src"].get(key, ""))
        for j, s in enumerate(SCEN):
            w.put(f"{L(4 + j)}{r}", spec["scen"][key][s], BLUE, fmt)
        w.put(f"G{r}", f"=CHOOSE($C$2,D{r},E{r},F{r})", fmt=fmt)
        reg[key] = r
        r += 1
    r += 1
    w.header(r, ["Single input", "Unit", "Source", "Value"])
    r += 1
    single = {}
    for key, lab, unit, fmt in spec["single_labels"]:
        w.put(f"A{r}", lab)
        w.put(f"B{r}", unit)
        w.put(f"C{r}", spec["single_src"].get(key, ""))
        w.put(f"D{r}", spec["single"][key], BLUE, fmt)
        single[key] = f"Inputs!$D${r}"
        r += 1
    S_ = single
    for k, v in single.items():
        out[f"in.{k}"] = v.replace("$", "")
    inp.column_dimensions["A"].width = 52
    inp.column_dimensions["C"].width = 60

    # ---------------- Plans (technical reports) ----------------
    w = _W(plans)
    w.put("A1", f"{spec['company']}: mine plans from the technical reports (site level, {spec['currency']})", bold=True)
    w.header(3, ["Mine / line", "Unit", "Source"] + [str(y) for y in yrs] + ["Total"])
    PR = {}
    r = 4
    for m in spec["mines"]:
        w.put(f"A{r}", m["name"], bold=True)
        w.put(f"C{r}", m["src"])
        r += 1
        for key, lab, unit, fmt in [("kt", "Ore milled", "kt", F_OZ), ("grade", "Grade milled", "g/t", '0.00'),
                                    ("rec", "Recovery", "%", F_PCT), ("koz_tr", "Gold production (technical report)", "koz", F_OZ),
                                    ("cost_t", "Total site cost per tonne milled", "$/t", '#,##0'),
                                    ("sus", "Sustaining capital", "$ mn", F_MN), ("gro", "Growth capital", "$ mn", F_MN)]:
            w.put(f"A{r}", f"  {lab}")
            w.put(f"B{r}", unit)
            for i in range(ny):
                w.put(f"{YC[i]}{r}", m[key][i], BLUE, fmt)
            if key in ("kt", "koz_tr", "sus", "gro"):
                w.put(f"{L(4 + ny)}{r}", f"=SUM({YC[0]}{r}:{YC[-1]}{r})", fmt=fmt)
            PR[f"{m['id']}.{key}"] = r
            r += 1
        w.put(f"A{r}", "  Gold production (model: kt x g/t x recovery / 31.1035)")
        w.put(f"B{r}", "koz")
        for i in range(ny):
            c = YC[i]
            w.put(f"{c}{r}", f"={c}{PR[m['id'] + '.kt']}*{c}{PR[m['id'] + '.grade']}*{c}{PR[m['id'] + '.rec']}/{OZ_PER_T_G}", fmt=F_OZ)
        w.put(f"{L(4 + ny)}{r}", f"=SUM({YC[0]}{r}:{YC[-1]}{r})", fmt=F_OZ)
        PR[f"{m['id']}.koz"] = r
        w.put(f"A{r + 1}", "  Royalty (NSR)")
        w.put(f"B{r + 1}", "%")
        w.put(f"C{r + 1}", m["royalty_src"])
        w.put(f"D{r + 1}", m["royalty"], BLUE, F_PCT)
        PR[f"{m['id']}.roy"] = r + 1
        r += 3
    plans.column_dimensions["A"].width = 52
    plans.column_dimensions["C"].width = 50

    # timing row (years from valuation date to mid-year)
    w.put(f"A{r}", "Years from valuation date to mid-year")
    vd = dt.date.fromisoformat(spec["valuation_date"])
    for i, y in enumerate(yrs):
        w.put(f"{YC[i]}{r}", round((dt.date(y, 7, 1) - vd).days / 365.25, 4), BLUE, '0.000')
    PR["t"] = r

    # ---------------- Engine (one block per scenario) ----------------
    w = _W(eng)
    w.put("A1", f"{spec['company']}: NAV engine, all scenarios ({spec['currency']} mn)", bold=True)
    w.header(3, ["Line", "Unit", "Total / PV"] + [str(y) for y in yrs])
    E = {}
    r = 4
    fx = S_["usdcad"]
    for j, s in enumerate(SCEN):
        sc = L(4 + j)  # scenario column on Inputs (D/E/F)
        e = {}
        w.put(f"A{r}", f"{s} case", bold=True)
        r += 1

        def row(key, lab, unit, f_of_c, fmt=F_MN, total=True):
            nonlocal r
            w.put(f"A{r}", lab)
            w.put(f"B{r}", unit)
            for i, c in enumerate(YC):
                w.put(f"{c}{r}", "=" + f_of_c(c, i), fmt=fmt)
            if total:
                w.put(f"C{r}", f"=SUM({YC[0]}{r}:{YC[-1]}{r})", fmt=fmt)
            e[key] = r
            r += 1

        row("gold", "Gold price", "US$/oz", lambda c, i: f"Inputs!{c}{reg['gold.' + s]}", '#,##0', total=False)
        rev_terms, cost_terms, cap_terms, oz_terms, roy_terms, sus_terms = [], [], [], [], [], []
        for m in spec["mines"]:
            mid = m["id"]
            row(f"{mid}.koz", f"{m['name']}: production", "koz",
                lambda c, i, mid=mid: f"Plans!{c}{PR[mid + '.koz']}*Inputs!{sc}{reg['prod_f']}", F_OZ)
            row(f"{mid}.rev", f"{m['name']}: revenue", spec["currency"],
                lambda c, i, mid=mid: f"{c}{e[mid + '.koz']}*{c}{e['gold']}*{fx}/1000")
            row(f"{mid}.roy", f"{m['name']}: royalty", spec["currency"],
                lambda c, i, mid=mid: f"{c}{e[mid + '.rev']}*Plans!$D${PR[mid + '.roy']}")
            row(f"{mid}.opex", f"{m['name']}: site costs (kt x $/t)", spec["currency"],
                lambda c, i, mid=mid: f"Plans!{c}{PR[mid + '.kt']}*Plans!{c}{PR[mid + '.cost_t']}/1000*Inputs!{sc}{reg['cost_f']}")
            row(f"{mid}.sus", f"{m['name']}: sustaining capital", spec["currency"],
                lambda c, i, mid=mid: f"Plans!{c}{PR[mid + '.sus']}")
            row(f"{mid}.gro", f"{m['name']}: growth capital", spec["currency"],
                lambda c, i, mid=mid: f"Plans!{c}{PR[mid + '.gro']}")
            rev_terms.append(f"{{c}}{e[mid + '.rev']}")
            roy_terms.append(f"{{c}}{e[mid + '.roy']}")
            cost_terms.append(f"{{c}}{e[mid + '.opex']}")
            cap_terms.append(f"{{c}}{e[mid + '.sus']}+{{c}}{e[mid + '.gro']}")
            sus_terms.append(f"{{c}}{e[mid + '.sus']}")
            oz_terms.append(f"{{c}}{e[mid + '.koz']}")
        J = lambda terms: "+".join(terms)  # noqa: E731
        row("koz", "Total production", "koz", lambda c, i: J(oz_terms).format(c=c), F_OZ)
        row("rev", "Total revenue", spec["currency"], lambda c, i: J(rev_terms).format(c=c))
        row("othsus", "Other sustaining costs (capitalized exploration, studies; calibrated to AISC guidance)",
            spec["currency"], lambda c, i: f"{c}{e['koz']}*{S_['oth_sus_per_oz']}/1000")
        row("corp", "Corporate G&A incl. share-based compensation", spec["currency"],
            lambda c, i: f"{S_['corp_ga']}")
        row("expl", "Exploration and evaluation (expensed)", spec["currency"],
            lambda c, i: f"IF({i + 1}<={S_['expl_years']},{S_['expl']},0)")
        row("ebitda", "EBITDA (revenue - royalties - site costs - other sustaining - corporate - exploration)",
            spec["currency"], lambda c, i: f"{c}{e['rev']}-({J(roy_terms).format(c=c)})-({J(cost_terms).format(c=c)})"
                                           f"-{c}{e['othsus']}-{c}{e['corp']}-{c}{e['expl']}")
        row("capex", "Capital (sustaining + growth)", spec["currency"], lambda c, i: J(cap_terms).format(c=c))
        row("tax", "Cash income and mining taxes (effective rate x (EBITDA - capital), floor 0)", spec["currency"],
            lambda c, i: f"{S_['tax']}*MAX(0,{c}{e['ebitda']}-{c}{e['capex']})")
        row("closure", "Closure spending (decommissioning, final year)", spec["currency"],
            lambda c, i: f"IF({i + 1}={ny},{S_['closure']},0)")
        row("fcf", "After-tax free cash flow", spec["currency"],
            lambda c, i: f"{c}{e['ebitda']}-{c}{e['capex']}-{c}{e['tax']}-{c}{e['closure']}")
        row("df", "Discount factor at NAV rate (mid-year)", "x",
            lambda c, i: f"1/(1+{S_['nav_rate']})^Plans!{c}{PR['t']}", '0.000', total=False)
        row("pv", "PV of after-tax free cash flow", spec["currency"], lambda c, i: f"{c}{e['fcf']}*{c}{e['df']}")
        row("aisc", "AISC proxy (site costs + royalties + sustaining + other sustaining + corporate) per oz",
            "US$/oz", lambda c, i: f"(({J(cost_terms).format(c=c)})+({J(roy_terms).format(c=c)})+({J(sus_terms).format(c=c)})"
                                   f"+{c}{e['othsus']}+{c}{e['corp']})/{c}{e['koz']}*1000/{fx}", '#,##0', total=False)
        # NAV build (column C)
        def kv(key, lab, f, fmt=F_MN, bold=False):
            nonlocal r
            w.put(f"A{r}", lab, bold=bold)
            w.put(f"C{r}", "=" + f, fmt=fmt, bold=bold)
            e[key] = r
            r += 1
        kv("nav_mines", "PV of mine and corporate cash flows", f"C{e['pv']}")
        last3 = ",".join(f"{c}{e['fcf']}" for c in YC[-3:])
        kv("ext_fcf", "Life extension: annual after-tax FCF (average of last 3 plan years x (1 - haircut))",
           f"AVERAGE({last3})*(1-{S_['ext_haircut']})")
        kv("ext", "Plus: PV of mine-life extension (years per scenario, after the plan)",
           f"C{e['ext_fcf']}*(1+{S_['nav_rate']})^(-Plans!{YC[-1]}{PR['t']})*(1-(1+{S_['nav_rate']})^(-Inputs!{sc}{reg['ext_years']}))"
           f"/{S_['nav_rate']}")
        kv("stub", "Plus: cash flow to valuation year start (stub, estimate)", S_["stub_cf"])
        kv("res", "Plus: resources outside reserves (in-situ US$/oz x oz x FX)",
           f"Inputs!{sc}{reg['res_usd']}*{S_['res_koz']}*{fx}/1000")
        kv("cash", "Plus: cash and marketable securities", f"{S_['cash']}+{S_['securities']}")
        kv("debt", "Less: debt and leases", f"{S_['debt']}+{S_['leases']}")
        kv("closure_bs", "Less: decommissioning provision not in the plans", S_["closure_bs"])
        kv("nav", "Net asset value (NAV)", f"C{e['nav_mines']}+C{e['ext']}+C{e['stub']}+C{e['res']}+C{e['cash']}-C{e['debt']}-C{e['closure_bs']}",
           bold=True)
        kv("dil", "Diluted shares (mn): basic + share units + options (treasury method)",
           f"{S_['basic']}+{S_['units']}+{S_['options']}*MAX(0,1-{S_['opt_strike']}/{S_['price']})", '#,##0.00')
        kv("navps", "NAV per share", f"C{e['nav']}/C{e['dil']}", F_PS, bold=True)
        kv("pnav", "P/NAV multiple", f"Inputs!{sc}{reg['pnav']}", F_X)
        kv("today", "Value per share today = NAV per share x P/NAV", f"C{e['navps']}*C{e['pnav']}", F_PS, bold=True)
        kv("t12", "12-month value = today x (1 + cost of equity) - next-year dividend (display)",
           f"C{e['today']}*(1+{S_['ke']})-{S_['dps']}", F_PS)
        E[s] = e
        r += 1
    eng.column_dimensions["A"].width = 70

    # ---------------- Scenarios ----------------
    w = _W(scen)
    w.put("A1", f"{spec['company']}: scenarios, value today (rating basis) and 12-month target ({spec['currency']})", bold=True)
    w.header(4, ["Scenario", "NAV/share", "P/NAV", "Value today", "Probability", "Weighted today", "12-month value",
                 "Weighted 12m", "Defining assumptions"])
    for i, s in enumerate(SCEN):
        rr = 5 + i
        e = E[s]
        w.put(f"A{rr}", s, bold=True)
        w.put(f"B{rr}", f"=Engine!C{e['navps']}", GREEN, F_PS)
        w.put(f"C{rr}", f"=Engine!C{e['pnav']}", GREEN, F_X)
        w.put(f"D{rr}", f"=Engine!C{e['today']}", GREEN, F_PS)
        w.put(f"E{rr}", f"=Inputs!{L(4 + i)}{reg['prob']}", GREEN, F_PCT)
        w.put(f"F{rr}", f"=D{rr}*E{rr}", fmt=F_PS)
        w.put(f"G{rr}", f"=Engine!C{e['t12']}", GREEN, F_PS)
        w.put(f"H{rr}", f"=G{rr}*E{rr}", fmt=F_PS)
        w.put(f"I{rr}", spec["scenario_text"][s])
        out[f"scen.{s.lower()}.navps"] = f"Scenarios!B{rr}"
        out[f"scen.{s.lower()}.pnav"] = f"Scenarios!C{rr}"
        out[f"scen.{s.lower()}.today"] = f"Scenarios!D{rr}"
        out[f"scen.{s.lower()}.prob"] = f"Scenarios!E{rr}"
        out[f"scen.{s.lower()}.value"] = f"Scenarios!G{rr}"
        for k in ("nav", "navps", "nav_mines", "ext", "ext_fcf", "res", "cash", "debt", "closure_bs", "stub", "dil", "today", "t12"):
            out[f"{s.lower()}.{k}"] = f"Engine!C{e[k]}"
        for k in ("koz", "rev", "ebitda", "capex", "tax", "fcf", "pv", "aisc", "othsus", "gold"):
            for yi, c in enumerate(YC):
                out[f"{s.lower()}.{k}.{yi}"] = f"Engine!{c}{e[k]}"
        for m in spec["mines"]:
            for k in ("koz", "rev", "opex", "sus", "gro", "roy"):
                for yi, c in enumerate(YC):
                    out[f"{s.lower()}.{m['id']}.{k}.{yi}"] = f"Engine!{c}{e[m['id'] + '.' + k]}"
    w.put("A9", "Probability-weighted value per share today", bold=True)
    w.put("D9", "=SUM(F5:F7)", fmt=F_PS, bold=True)
    w.put("A10", "Probabilities sum to")
    w.put("E10", "=SUM(E5:E7)", fmt=F_PCT)
    w.put("A11", "Current price")
    w.put("D11", f"={S_['price']}", GREEN, F_PS)
    w.put("A12", "Less round-trip FX cost (US names bought with CAD)")
    w.put("D12", f"={S_['fx_cost']}", GREEN, F_PCT)
    w.put("A13", "Mispricing today = value today / price - 1 - FX cost (RATING BASIS)", bold=True)
    w.put("D13", "=D9/D11-1-D12", fmt=F_PCT, bold=True)
    w.put("A14", "Variant view stated (1/0); dated catalyst inside 18 months (1/0)")
    w.put("D14", int(spec["rating_flags"]["variant"]), BLUE)
    w.put("E14", int(spec["rating_flags"]["catalyst"]), BLUE)
    from .config import settings
    rt = settings()["ratings"]
    buy, sell = rt["buy_min_return"], rt["sell_max_return"]
    w.put("A15", "Rating implied by thresholds on mispricing today (settings.yaml)", bold=True)
    w.put("D15", f'=IF(AND(D13>={buy},D14=1,E14=1),"Buy",IF(AND(D13<={sell},D14=1,E14=1),"Sell","Hold"))', bold=True)
    w.put("A16", "Probability-weighted 12-month price target (display)", bold=True)
    w.put("D16", "=SUM(H5:H7)", fmt=F_PS, bold=True)
    w.put("A17", "Expected 12-month total return = target / price - 1 + dividend yield - FX (display)")
    w.put("D17", f"=D16/D11-1+{S_['dps']}/D11-D12", fmt=F_PCT)
    out.update({"value_today": "Scenarios!D9", "prob_sum": "Scenarios!E10", "price": "Scenarios!D11",
                "mispricing": "Scenarios!D13", "rating_model": "Scenarios!D15", "target": "Scenarios!D16",
                "exp_return": "Scenarios!D17"})
    # rating grid on mispricing today: bear value today x multiplier vs probability sets
    mults = spec.get("sens_bear_mults", [0.5, 0.75, 1.0, 1.25, 1.5])
    probsets = spec.get("sens_probsets", [(0.30, 0.50, 0.20), (0.25, 0.50, 0.25), (0.20, 0.50, 0.30),
                                          (0.15, 0.50, 0.35), (0.10, 0.50, 0.40), (0.20, 0.60, 0.20)])
    r0 = 20
    w.put(f"A{r0}", "Rating sensitivity: mispricing today (rows: bear value today; columns: bull/base/bear probabilities)",
          bold=True)
    for j, (pb, pm, pr) in enumerate(probsets):
        w.put(f"{L(3 + j)}{r0 + 1}", f"{pb:.0%}/{pm:.0%}/{pr:.0%}", bold=True)
    r1 = r0 + 3 + len(mults)
    w.put(f"A{r1}", "Rating sensitivity: implied rating (same grid)", bold=True)
    grid_ret, grid_rat = [], []
    for i, mlt in enumerate(mults):
        ra, rb = r0 + 2 + i, r1 + 1 + i
        w.put(f"A{ra}", f"=D7*{mlt}", fmt=F_PS)
        w.put(f"B{ra}", mlt, BLUE, "0.00x")
        w.put(f"A{rb}", f"=A{ra}", fmt=F_PS)
        rr_, rt_ = [], []
        for j, (pb, pm, pr) in enumerate(probsets):
            col = L(3 + j)
            w.put(f"{col}{ra}", f"=({pb}*$D$5+{pm}*$D$6+{pr}*$A{ra})/$D$11-1-$D$12", fmt=F_PCT)
            w.put(f"{col}{rb}", f'=IF(AND({col}{ra}>={buy},$D$14=1,$E$14=1),"Buy",'
                                f'IF(AND({col}{ra}<={sell},$D$14=1,$E$14=1),"Sell","Hold"))')
            rr_.append(f"Scenarios!{col}{ra}")
            rt_.append(f"Scenarios!{col}{rb}")
        grid_ret.append(rr_)
        grid_rat.append(rt_)
    out["ratsens"] = {"bear_mults": mults, "probsets": [list(p) for p in probsets], "ret": grid_ret, "rating": grid_rat,
                      "bear_value_cells": [f"Scenarios!A{r0 + 2 + i}" for i in range(len(mults))]}
    scen.column_dimensions["A"].width = 66
    scen.column_dimensions["I"].width = 90

    # ---------------- GoldSens: base-case plan at flat gold prices ----------------
    w = _W(gs)
    eb = E["Base"]
    golds = spec.get("gold_grid", [2500, 3000, 3500, 4000, 4500, 5000, 5500])
    w.put("A1", "NAV per share at flat gold prices (base-case plan, NAV rate, base P/NAV not applied)", bold=True)
    w.header(3, ["Gold (US$/oz)"] + [str(y) for y in yrs] + ["PV incl. extension", "NAV", "NAV/share", "P/NAV at price"])
    oz_net = "+".join(f"Engine!{{c}}{eb[m['id'] + '.koz']}*(1-Plans!$D${PR[m['id'] + '.roy']})" for m in spec["mines"])
    fixed = "+".join(f"Engine!{{c}}{eb[m['id'] + '.opex']}" for m in spec["mines"])
    for k, gp in enumerate(golds):
        rr = 4 + k
        w.put(f"A{rr}", gp, BLUE, '#,##0')
        for i, c in enumerate(YC):
            col = L(2 + i)
            rev_net = f"({oz_net.format(c=c)})*$A{rr}*{fx}/1000"
            ebitda = (f"{rev_net}-({fixed.format(c=c)})-Engine!{c}{eb['othsus']}-Engine!{c}{eb['corp']}"
                      f"-Engine!{c}{eb['expl']}")
            w.put(f"{col}{rr}", f"=({ebitda}-Engine!{c}{eb['capex']})-{S_['tax']}*MAX(0,{ebitda}-Engine!{c}{eb['capex']})"
                                f"-Engine!{c}{eb['closure']}", fmt=F_MN)
        pc, nc, sc_, pn = L(2 + ny), L(3 + ny), L(4 + ny), L(5 + ny)
        ext_g = (f"AVERAGE({L(2 + ny - 3)}{rr}:{L(1 + ny)}{rr})*(1-{S_['ext_haircut']})*(1+{S_['nav_rate']})^(-Plans!{YC[-1]}{PR['t']})"
                 f"*(1-(1+{S_['nav_rate']})^(-Inputs!E{reg['ext_years']}))/{S_['nav_rate']}")
        w.put(f"{pc}{rr}", "=" + "+".join(f"{L(2 + i)}{rr}*Engine!{YC[i]}{eb['df']}" for i in range(ny)) + "+" + ext_g, fmt=F_MN)
        w.put(f"{nc}{rr}", f"={pc}{rr}+Engine!C{eb['stub']}+Engine!C{eb['res']}+Engine!C{eb['cash']}-Engine!C{eb['debt']}"
                           f"-Engine!C{eb['closure_bs']}", fmt=F_MN)
        w.put(f"{sc_}{rr}", f"={nc}{rr}/Engine!C{eb['dil']}", fmt=F_PS)
        w.put(f"{pn}{rr}", f"={S_['price']}/{sc_}{rr}", fmt=F_X)
        out[f"goldsens.{gp}.navps"] = f"GoldSens!{sc_}{rr}"
        out[f"goldsens.{gp}.pnav"] = f"GoldSens!{pn}{rr}"
    out["goldsens.prices"] = golds

    # ---------------- RateSens: base NAV per share at other discount rates ----------------
    w = _W(rs)
    rates = spec.get("rate_grid", [0.0, 0.05, 0.08, 0.10])
    w.put("A1", "Base-case NAV per share at other discount rates (same cash flows)", bold=True)
    w.header(3, ["Discount rate", "PV of cash flows incl. extension", "NAV", "NAV/share", "P/NAV at price"])
    for k, rate in enumerate(rates):
        rr = 4 + k
        w.put(f"A{rr}", rate, BLUE, F_PCT)
        ext_r = (f"Engine!C{eb['ext_fcf']}*(1+$A{rr})^(-Plans!{YC[-1]}{PR['t']})*IF($A{rr}=0,Inputs!E{reg['ext_years']},"
                 f"(1-(1+$A{rr})^(-Inputs!E{reg['ext_years']}))/MAX($A{rr},0.000001))")
        w.put(f"B{rr}", "=" + "+".join(f"Engine!{c}{eb['fcf']}/(1+$A{rr})^Plans!{c}{PR['t']}" for c in YC) + "+" + ext_r, fmt=F_MN)
        w.put(f"C{rr}", f"=B{rr}+Engine!C{eb['stub']}+Engine!C{eb['res']}+Engine!C{eb['cash']}-Engine!C{eb['debt']}"
                        f"-Engine!C{eb['closure_bs']}", fmt=F_MN)
        w.put(f"D{rr}", f"=C{rr}/Engine!C{eb['dil']}", fmt=F_PS)
        w.put(f"E{rr}", f"={S_['price']}/D{rr}", fmt=F_X)
        out[f"ratesens.{rate}.navps"] = f"RateSens!D{rr}"

    # ---------------- Comps: screening NAV, same method for all ----------------
    w = _W(comps)
    w.put("A1", "Screening P/NAV (US$ mn): NAV = annual production x (gold - AISC) x (1 - tax) over reserve life "
                "at the NAV rate, + net cash. Same simple method for every name.", bold=True)
    w.put("A2", "Gold price (US$/oz)")
    w.put("B2", spec["comps_gold"], BLUE, '#,##0')
    w.put("C2", "Tax")
    w.put("D2", spec["comps_tax"], BLUE, F_PCT)
    w.put("E2", "USD/CAD")
    w.put("F2", f"={fx}", GREEN, '0.0000')
    w.header(4, ["Ticker", "Market cap (CAD mn)", "Production (koz/yr)", "AISC (US$/oz)", "Reserves (Moz)",
                 "Net cash (US$ mn)", "Reserve life (yrs)", "Screening NAV", "Market cap (US$ mn)", "P/NAV", "Source"])
    first = 5
    for k, p in enumerate(spec["peers"]):
        rr = first + k
        w.put(f"A{rr}", p["ticker"], bold=p.get("self", False))
        for col, key in zip("BCDEF", ["mcap_cad", "prod_koz", "aisc", "res_moz", "net_cash_usd"]):
            w.put(f"{col}{rr}", p[key], BLUE, F_MN if key != "prod_koz" else F_OZ)
        w.put(f"G{rr}", f"=E{rr}*1000/C{rr}", fmt='0.0')
        w.put(f"H{rr}", f"=C{rr}*($B$2-D{rr})*(1-$D$2)/1000*(1-(1+{S_['nav_rate']})^(-G{rr}))/{S_['nav_rate']}"
                        f"*(1+{S_['nav_rate']})^0.5+F{rr}", fmt=F_MN)
        w.put(f"I{rr}", f"=B{rr}/$F$2", fmt=F_MN)
        w.put(f"J{rr}", f"=I{rr}/H{rr}", fmt=F_X)
        w.put(f"K{rr}", p["src"])
        out[f"comps.{p['ticker']}.pnav"] = f"Comps!J{rr}"
        out[f"comps.{p['ticker']}.nav"] = f"Comps!H{rr}"
        out[f"comps.{p['ticker']}.life"] = f"Comps!G{rr}"
    last = first + len(spec["peers"]) - 1
    peer_rows = [first + k for k, p in enumerate(spec["peers"]) if not p.get("self")]
    rng = ",".join(f"J{x}" for x in peer_rows)
    w.put(f"A{last + 1}", "Peer median P/NAV", bold=True)
    w.put(f"J{last + 1}", f"=MEDIAN({rng})", fmt=F_X, bold=True)
    w.put(f"A{last + 2}", "Peer min / max P/NAV")
    w.put(f"J{last + 2}", f"=MIN({rng})", fmt=F_X)
    w.put(f"K{last + 2}", f"=MAX({rng})", fmt=F_X)
    out.update({"comps.median_pnav": f"Comps!J{last + 1}", "comps.min_pnav": f"Comps!J{last + 2}",
                "comps.max_pnav": f"Comps!K{last + 2}"})
    comps.column_dimensions["K"].width = 70

    # ---------------- Checks ----------------
    w = _W(chk)
    w.header(1, ["Check", "Value", "Pass"])
    checks = []
    r = 2
    for m in spec["mines"]:
        tot = f"Plans!{L(4 + ny)}{PR[m['id'] + '.koz']}"
        trt = m["koz_total_tr"]
        w.put(f"A{r}", f"{m['name']}: model production {yrs[0]}-{yrs[-1]} within 2% of the technical report plan for those years")
        w.put(f"B{r}", f"={tot}/{trt}-1", fmt=F_PCT)
        w.put(f"C{r}", f"=ABS(B{r})<=0.02")
        checks.append({"label": chk[f"A{r}"].value, "cell": f"Checks!C{r}", "shown": f"Checks!B{r}" if chk[f"B{r}"].value is not None else None})
        r += 1
    for i in spec.get("aisc_check_years", [0, 1]):
        c = YC[i]
        lo, hi = spec["aisc_guidance"][i]
        w.put(f"A{r}", f"Base AISC proxy {yrs[i]} inside guidance US${lo:,}-{hi:,} (plus or minus 5%)")
        w.put(f"B{r}", f"=Engine!{c}{E['Base']['aisc']}", fmt='#,##0')
        w.put(f"C{r}", f"=AND(B{r}>={lo}*0.95,B{r}<={hi}*1.05)")
        checks.append({"label": chk[f"A{r}"].value, "cell": f"Checks!C{r}", "shown": f"Checks!B{r}" if chk[f"B{r}"].value is not None else None})
        r += 1
    w.put(f"A{r}", "Scenario probabilities sum to 100%")
    w.put(f"B{r}", "=Scenarios!E10", fmt=F_PCT)
    w.put(f"C{r}", "=ABS(B{0}-1)<0.0001".format(r))
    checks.append({"label": chk[f"A{r}"].value, "cell": f"Checks!C{r}", "shown": f"Checks!B{r}" if chk[f"B{r}"].value is not None else None})
    r += 1
    w.put(f"A{r}", "Bull value today > base > bear")
    w.put(f"C{r}", "=AND(Scenarios!D5>Scenarios!D6,Scenarios!D6>Scenarios!D7)")
    checks.append({"label": chk[f"A{r}"].value, "cell": f"Checks!C{r}", "shown": f"Checks!B{r}" if chk[f"B{r}"].value is not None else None})
    out["checks"] = checks
    chk.column_dimensions["A"].width = 90

    # ---------------- Cover ----------------
    w = _W(cover)
    w.put("A1", f"{spec['company']} ({spec['exchange']}: {spec['ticker'].replace('.TO', '')}): NAV model", bold=True)
    w.put("A2", f"Model date {spec['date']}. {spec['currency']} mn unless noted. Inputs blue, formulas black, links green.")
    items = [("Price", f"={S_['price']}", F_PS), ("Price date", spec["price_date"], None),
             ("Mispricing today (rating basis)", f"={out['mispricing']}", F_PCT),
             ("Value per share today (probability-weighted)", f"={out['value_today']}", F_PS),
             ("12-month price target (display)", f"={out['target']}", F_PS),
             ("Expected total return (display)", f"={out['exp_return']}", F_PCT),
             ("Rating (model thresholds)", f"={out['rating_model']}", None),
             ("Rating (report)", spec.get("rating", ""), None), ("Conviction", spec.get("conviction", ""), None),
             ("Base NAV per share", f"={out['scen.base.navps']}", F_PS)]
    for i, (k, v, f) in enumerate(items):
        w.put(f"A{4 + i}", k, bold=True)
        w.put(f"C{4 + i}", v, GREEN if str(v).startswith("=") else BLUE, f)
    rr = 5 + len(items)
    w.put(f"A{rr}", "Tabs: Inputs, Plans (technical reports), Engine (all scenarios), Scenarios (rating), GoldSens, "
                    "RateSens, Comps (screening P/NAV), Checks")
    cover.column_dimensions["A"].width = 50

    wb.save(path)
    (path.parent / "model_map.json").write_text(json.dumps(out, indent=1))
    return out
