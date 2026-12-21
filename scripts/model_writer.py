"""Excel model writer (templates/model_spec.md). openpyxl, live formulas throughout.

Design
- Inputs!: every assumption by scenario (Bull | Base | Bear), a Live column
  = CHOOSE(selector, Bull, Base, Bear), and a Source / rationale column.
- Revenue Build!, Projections!, DCF! show the *selected* scenario (driven by the selector).
- Engine! recomputes all three scenarios in parallel with the same formula generator,
  so Scenarios! (probability-weighted target) stays live whatever the selector says.
- Colors: inputs blue, formulas black, links to other tabs green.

Call write_model(spec, path) with a spec dict (see SPEC_DOC below / tests for an example).
Returns a dict of named output cells (also saved as model_map.json) for the report.
"""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.datavalidation import DataValidation

BLUE, BLACK, GREEN = "0000FF", "000000", "008000"
HDR_FILL = PatternFill("solid", fgColor="1F4E79")
SUB_FILL = PatternFill("solid", fgColor="DCE6F1")
THIN = Border(bottom=Side(style="thin", color="999999"))
F_MN = '#,##0.0;(#,##0.0);"-"'
F_PCT = '0.0%;(0.0%);"-"'
F_X = '0.0"x"'
F_PS = '#,##0.00;(#,##0.00)'
SCEN = ["Bull", "Base", "Bear"]
SCOL = {"Bull": "C", "Base": "D", "Bear": "E", "Live": "F"}
NY = 5  # projection years
PCOLS = [L(4 + i) for i in range(NY)]  # D..H projection columns; C = base (last actual) year

SPEC_DOC = """
spec = {
  ticker, company, exchange, currency ('USD'|'CAD'), units ('USD mn'), date 'YYYY-MM-DD',
  price, price_date, fy_hist: ['FY21A',..], ltm_label, fy_proj: ['FY26E',..x5], base_year: 'FY25A',
  stub: fraction of FY1 remaining at the valuation date (0-1),
  historicals: {section: [[label, [vals per fy_hist], ltm_val, fmt('mn'|'pct'|'ps'|'x')], ...]},
  hist_note: 'restatements ...',
  segments: [{name, d1_label, d2_label, scale, base_d1, base_d2, d1_src, d2_src,
              d1_growth: {Bull:[5], Base:[5], Bear:[5]}, d2_growth: {...}, hist_rev: [vals per fy_hist]}],
  ops: {key: {label, unit, by_year: bool, values: {Bull, Base, Bear}, src}}   # see OPS_KEYS
  base_bs: {cash, nwc, ppe, debt, equity, leases, preferred, nci, dps, shares_diluted}
  wacc: {rf, rf_src, erp, erp_src, beta_regression, beta_reg_src, beta_unlevered, beta_u_src,
         target_de, pretax_kd, kd_src, tax, target_debt_weight}
  bridge: {basic_shares, rsus, options, option_strike, treat_leases_as_debt (bool), investments}
  probs: {Bull, Base, Bear}, method_weight_gordon: 0.5
  consensus: {revenue: [FY1, FY2], eps: [FY1, FY2], src, target_low, target_high, target_mean, target_src}
  comps: [{ticker, name, why, mcap, ev, ntm_rev, ntm_ebitda, ntm_eps, price, ntm_growth, src}]
  range52: [low, high], fx_cost: 0.03 (round trip, 0 if none), div_yield, rating_flags: {variant: bool, catalyst: bool},
  gap_explained: bool
}
"""

OPS_KEYS = [  # key, label, unit, by_year
    ("gross_margin", "Gross margin", "% rev", True),
    ("ebitda_margin", "EBITDA margin (after SBC)", "% rev", True),
    ("da_pct", "D&A", "% rev", True),
    ("capex_pct", "Capex", "% rev", True),
    ("nwc_pct", "Net working capital", "% rev", True),
    ("sbc_pct", "Stock-based compensation (memo, in EBITDA)", "% rev", True),
    ("tax_rate", "Tax rate", "%", False),
    ("int_rate", "Interest rate on opening debt", "%", False),
    ("cash_yield", "Yield on opening cash", "%", False),
    ("nci_share", "Net income to minorities", "% NI", False),
    ("share_change", "Diluted share count change", "% / yr", True),
    ("dps_growth", "Dividend per share growth", "% / yr", True),
    ("buybacks", "Share buybacks", "mn", True),
    ("debt_repay", "Debt repayment (negative = new debt)", "mn", True),
    ("tg", "Terminal growth (Gordon)", "%", False),
    ("exit_mult", "Exit EV/EBITDA", "x", False),
]


class _W:
    """Small helpers around a worksheet."""

    def __init__(self, ws):
        self.ws = ws

    def put(self, ref, v, color=BLACK, fmt=None, bold=False, fill=None, italic=False):
        c = self.ws[ref]
        c.value = v
        c.font = Font(color=color, bold=bold, italic=italic, name="Calibri", size=10)
        if fmt:
            c.number_format = fmt
        if fill:
            c.fill = fill
        return c

    def header(self, row, labels, start_col=1):
        for i, lab in enumerate(labels):
            c = self.ws.cell(row, start_col + i, lab)
            c.font = Font(color="FFFFFF", bold=True, size=10)
            c.fill = HDR_FILL
            c.alignment = Alignment(horizontal="center", wrap_text=True)

    def title(self, text, sub=None):
        self.put("A1", text, bold=True).font = Font(size=14, bold=True, color="1F4E79")
        if sub:
            self.put("A2", sub, italic=True)

    def section(self, row, text, width=9):
        for c in range(1, width + 1):
            self.ws.cell(row, c).fill = SUB_FILL
        self.put(f"A{row}", text, bold=True)


def _fmt(kind):
    return {"mn": F_MN, "pct": F_PCT, "ps": F_PS, "x": F_X}.get(kind, F_MN)


# ---------------------------------------------------------------- Inputs

def _inputs(wb, spec):
    ws = wb.create_sheet("Inputs")
    w = _W(ws)
    w.title(f"{spec['company']}: model inputs",
            f"All amounts in {spec['units']} unless noted. Blue = input. Live = CHOOSE(selector).")
    w.put("A3", "Scenario selector (1 Bull, 2 Base, 3 Bear)", bold=True)
    w.put("C3", 2, BLUE)
    dv = DataValidation(type="list", formula1='"1,2,3"', allow_blank=False)
    ws.add_data_validation(dv)
    dv.add("C3")
    w.put("D3", '=CHOOSE($C$3,"Bull","Base","Bear")', bold=True)
    row = 5
    w.header(row, ["Assumption", "Unit", "Bull", "Base", "Bear", "Live", "Source / rationale"])
    reg = {}
    row += 1

    def add(key, label, unit, vals, src, fmt):
        nonlocal row
        w.put(f"A{row}", label)
        w.put(f"B{row}", unit)
        for s in SCEN:
            w.put(f"{SCOL[s]}{row}", vals[s], BLUE, fmt)
        w.put(f"F{row}", f"=CHOOSE($C$3,C{row},D{row},E{row})", BLACK, fmt)
        w.put(f"G{row}", src)
        reg[key] = row
        row += 1

    # segment drivers
    for si, seg in enumerate(spec["segments"]):
        w.section(row, f"Segment: {seg['name']}", 7)
        row += 1
        same = {s: seg["base_d1"] for s in SCEN}
        add(f"seg{si}_base_d1", f"{seg['d1_label']}, {spec['base_year']}", "", same, seg["d1_src"], "#,##0.00")
        same = {s: seg["base_d2"] for s in SCEN}
        add(f"seg{si}_base_d2", f"{seg['d2_label']}, {spec['base_year']}", "", same, seg["d2_src"], "#,##0.00")
        for y in range(NY):
            add(f"seg{si}_d1g_{y}", f"{seg['d1_label']} growth, {spec['fy_proj'][y]}", "%",
                {s: seg["d1_growth"][s][y] for s in SCEN}, seg.get("d1g_src", ""), F_PCT)
        for y in range(NY):
            add(f"seg{si}_d2g_{y}", f"{seg['d2_label']} growth, {spec['fy_proj'][y]}", "%",
                {s: seg["d2_growth"][s][y] for s in SCEN}, seg.get("d2g_src", ""), F_PCT)
    w.section(row, "Operating and financing assumptions", 7)
    row += 1
    for key, label, unit, by_year in OPS_KEYS:
        o = spec["ops"][key]
        fmt = F_MN if unit == "mn" else (F_X if unit == "x" else F_PCT)
        if by_year:
            for y in range(NY):
                add(f"{key}_{y}", f"{label}, {spec['fy_proj'][y]}", unit,
                    {s: o["values"][s][y] for s in SCEN}, o.get("src", ""), fmt)
        else:
            add(key, label, unit, {s: o["values"][s] for s in SCEN}, o.get("src", ""), fmt)
    w.section(row, "Scenario probabilities and valuation method", 7)
    row += 1
    add("prob", "Scenario probability", "%", {s: spec["probs"][s] for s in SCEN},
        spec.get("probs_src", "Analyst judgment; see report Valuation section"), F_PCT)
    add("w_gordon", "Weight on Gordon-growth value (rest on exit multiple)", "%",
        {s: spec.get("method_weight_gordon", 0.5) for s in SCEN}, "Equal weight by default", F_PCT)

    # common (not scenario) inputs
    w.section(row, "Common inputs (same in every scenario)", 7)
    row += 1
    common = {}

    def addc(key, label, unit, val, src, fmt):
        nonlocal row
        w.put(f"A{row}", label)
        w.put(f"B{row}", unit)
        w.put(f"D{row}", val, BLUE, fmt)
        w.put(f"G{row}", src)
        common[key] = f"Inputs!$D${row}"
        row += 1
    W = spec["wacc"]
    addc("price", f"Share price ({spec['currency']}, at close {spec['price_date']})", spec["currency"],
         spec["price"], spec.get("price_src", "yfinance"), F_PS)
    addc("stub", f"Fraction of {spec['fy_proj'][0]} remaining at valuation date", "yr", spec["stub"],
         "Days to fiscal year end / 365", "0.00")
    addc("rf", "Risk-free rate", "%", W["rf"], W["rf_src"], F_PCT)
    addc("erp", "Equity risk premium", "%", W["erp"], W["erp_src"], F_PCT)
    addc("beta_reg", "Beta: 5-year weekly regression", "", W["beta_regression"], W["beta_reg_src"], "0.00")
    addc("beta_u", "Beta: Damodaran industry unlevered", "", W["beta_unlevered"], W["beta_u_src"], "0.00")
    addc("de", "Target debt / equity (for relevering)", "x", W["target_de"], W.get("de_src", "Market values"), "0.00")
    addc("kd", "Pre-tax cost of debt", "%", W["pretax_kd"], W["kd_src"], F_PCT)
    addc("wacc_tax", "Marginal tax rate (WACC)", "%", W["tax"], W.get("tax_src", "Statutory"), F_PCT)
    addc("wd", "Target debt weight D/(D+E)", "%", W["target_debt_weight"], W.get("wd_src", "Market values"), F_PCT)
    B = spec["base_bs"]
    for k, lab in [("cash", "Cash and equivalents"), ("nwc", "Net working capital"), ("ppe", "PP&E, net"),
                   ("debt", "Total debt"), ("equity", "Total equity (incl. minorities)"),
                   ("leases", "Lease liabilities"), ("preferred", "Preferred equity"),
                   ("nci", "Minority interests"), ("investments", "Non-operating investments")]:
        addc(f"bs_{k}", f"{lab}, {spec['base_year']} / latest", spec["units"], B.get(k, 0),
             B.get(f"{k}_src", spec.get("bs_src", "")), F_MN)
    addc("dps0", f"Dividend per share, {spec['base_year']}", spec["currency"], B.get("dps", 0),
         B.get("dps_src", ""), F_PS)
    addc("shares0", f"Diluted shares, {spec['base_year']}", "mn", B["shares_diluted"], B.get("shares_src", ""), F_MN)
    Br = spec["bridge"]
    # valuation bridge uses the latest balance sheet (may differ from the base-year opening BS)
    addc("bridge_debt", f"Total debt for EV bridge ({Br.get('as_of', 'latest')})", spec["units"],
         Br.get("debt", B["debt"]), Br.get("bs_src", spec.get("bs_src", "")), F_MN)
    addc("bridge_cash", f"Cash and marketable securities for EV bridge ({Br.get('as_of', 'latest')})", spec["units"],
         Br.get("cash", B["cash"]), Br.get("bs_src", spec.get("bs_src", "")), F_MN)
    addc("basic", "Basic shares outstanding (latest cover page)", "mn", Br["basic_shares"], Br.get("src", ""), F_MN)
    addc("rsus", "Unvested RSUs / PSUs", "mn", Br.get("rsus", 0), Br.get("src", ""), F_MN)
    addc("options", "Options outstanding", "mn", Br.get("options", 0), Br.get("src", ""), F_MN)
    addc("strike", "Weighted average option strike", spec["currency"], Br.get("option_strike", 0), Br.get("src", ""), F_PS)
    addc("lease_toggle", "Treat leases as debt (1 yes, 0 no)", "", 1 if Br.get("treat_leases_as_debt") else 0,
         "EBITDA here is after lease cost when 0", "0")
    addc("fx_cost", "Round-trip CAD/USD conversion cost", "%", spec.get("fx_cost", 0),
         "settings.yaml accounts.fx_cost_per_conversion x2 (0 for TSX names)", F_PCT)
    addc("div_yield", "Forward dividend yield", "%", spec.get("div_yield", 0), spec.get("div_src", ""), F_PCT)
    addc("variant", "Variant view stated (1/0)", "", int(spec["rating_flags"]["variant"]), "Report thesis section", "0")
    addc("catalyst", "Dated catalyst within 18 months (1/0)", "", int(spec["rating_flags"]["catalyst"]),
         "Report catalyst table", "0")
    addc("tv_ack", "Terminal value share above 75% addressed in the report (1/0)", "",
         int(spec.get("tv_acknowledged", 0)), "Report valuation section", "0")
    addc("gap_explained", "Consensus gap >10% explained in a thesis (1/0)", "", int(spec.get("gap_explained", 0)),
         "Report thesis section", "0")
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["B"].width = 10
    for c in "CDEF":
        ws.column_dimensions[c].width = 11
    ws.column_dimensions["G"].width = 70
    ws.freeze_panes = "C6"
    return reg, common


def _inp(reg, key, col):
    return f"Inputs!${col}${reg[key]}"


# ---------------------------------------------------------------- shared block generator

def _block(ws, r0, spec, reg, common, col, wacc_ref, ke_ref, label):
    """Write revenue build + projections + balance sheet + DCF for one scenario column
    ('C','D','E' or 'F' on Inputs) starting at row r0. Returns dict of row numbers."""
    w = _W(ws)
    R = {}
    green = GREEN
    w.section(r0, f"{label}: revenue build", 9)
    w.header(r0 + 1, ["Line", "Unit", spec["base_year"]] + spec["fy_proj"])
    r = r0 + 2
    seg_rev_rows = []
    for si, seg in enumerate(spec["segments"]):
        w.put(f"A{r}", f"{seg['name']}: {seg['d1_label']}")
        w.put(f"C{r}", f"={_inp(reg, f'seg{si}_base_d1', col)}", green, "#,##0.00")
        for y, c in enumerate(PCOLS):
            prev = L(3 + y)
            w.put(f"{c}{r}", f"={prev}{r}*(1+{_inp(reg, f'seg{si}_d1g_{y}', col)})", fmt="#,##0.00")
        r1 = r
        r += 1
        w.put(f"A{r}", f"{seg['name']}: {seg['d2_label']}")
        w.put(f"C{r}", f"={_inp(reg, f'seg{si}_base_d2', col)}", green, "#,##0.00")
        for y, c in enumerate(PCOLS):
            prev = L(3 + y)
            w.put(f"{c}{r}", f"={prev}{r}*(1+{_inp(reg, f'seg{si}_d2g_{y}', col)})", fmt="#,##0.00")
        r2 = r
        R[f"seg{si}_d1"], R[f"seg{si}_d2"] = r1, r2
        r += 1
        w.put(f"A{r}", f"{seg['name']}: revenue", bold=True)
        w.put(f"B{r}", spec["units"])
        for c in ["C"] + PCOLS:
            w.put(f"{c}{r}", f"={c}{r1}*{c}{r2}*{seg['scale']}", fmt=F_MN, bold=True)
        seg_rev_rows.append(r)
        r += 1
    R["revenue"] = r
    w.put(f"A{r}", "Total revenue", bold=True)
    w.put(f"B{r}", spec["units"])
    for c in ["C"] + PCOLS:
        w.put(f"{c}{r}", "=" + "+".join(f"{c}{x}" for x in seg_rev_rows), fmt=F_MN, bold=True)
    r += 1
    R["rev_growth"] = r
    w.put(f"A{r}", "Revenue growth")
    for y, c in enumerate(PCOLS):
        w.put(f"{c}{r}", f"={c}{R['revenue']}/{L(3 + y)}{R['revenue']}-1", fmt=F_PCT)
    r += 2

    # ---------- income statement
    w.section(r, f"{label}: income statement", 9)
    r += 1

    def line(key, text, formula_fn, fmt=F_MN, bold=False, base=None):
        nonlocal r
        R[key] = r
        w.put(f"A{r}", text, bold=bold)
        unit = ("%" if fmt == F_PCT else "x" if fmt == F_X else spec["currency"] if fmt == F_PS
                else "mn shares" if key == "shares" else spec["units"])
        w.put(f"B{r}", unit)
        if base is not None:
            w.put(f"C{r}", base, green if str(base).startswith("=Inputs") else BLACK, fmt)
        for y, c in enumerate(PCOLS):
            w.put(f"{c}{r}", "=" + formula_fn(y, c, L(3 + y)), fmt=fmt, bold=bold)
        r += 1

    I = lambda k, y=None: _inp(reg, f"{k}_{y}" if y is not None else k, col)
    line("rev_is", "Revenue", lambda y, c, p: f"{c}{R['revenue']}", bold=True, base=f"=C{R['revenue']}")
    line("gm", "Gross margin", lambda y, c, p: I("gross_margin", y), F_PCT)
    line("gp", "Gross profit", lambda y, c, p: f"{c}{R['rev_is']}*{c}{R['gm']}")
    line("cogs", "Cost of sales", lambda y, c, p: f"{c}{R['rev_is']}-{c}{R['gp']}")
    line("em", "EBITDA margin (after SBC)", lambda y, c, p: I("ebitda_margin", y), F_PCT)
    line("ebitda", "EBITDA", lambda y, c, p: f"{c}{R['rev_is']}*{c}{R['em']}", bold=True)
    line("opex", "Operating expenses excl. D&A (incl. SBC)", lambda y, c, p: f"{c}{R['gp']}-{c}{R['ebitda']}")
    line("da", "Depreciation and amortization", lambda y, c, p: f"{c}{R['rev_is']}*{I('da_pct', y)}")
    line("ebit", "EBIT", lambda y, c, p: f"{c}{R['ebitda']}-{c}{R['da']}", bold=True)
    line("ebit_m", "EBIT margin", lambda y, c, p: f"{c}{R['ebit']}/{c}{R['rev_is']}", F_PCT)
    # opening balances come from the balance sheet rows written below (row numbers fixed later)
    bs_start = r + 14  # rows below are fixed-count; see balance sheet section
    debt_row, cash_row = bs_start + 6, bs_start + 1
    line("int_exp", "Interest expense", lambda y, c, p: f"{p}{debt_row}*{I('int_rate')}")
    line("int_inc", "Interest income", lambda y, c, p: f"{p}{cash_row}*{I('cash_yield')}")
    line("pretax", "Pre-tax income", lambda y, c, p: f"{c}{R['ebit']}-{c}{R['int_exp']}+{c}{R['int_inc']}")
    line("taxes", "Income tax", lambda y, c, p: f"{c}{R['pretax']}*{I('tax_rate')}")
    line("ni", "Net income", lambda y, c, p: f"{c}{R['pretax']}-{c}{R['taxes']}", bold=True)
    line("ni_common", "Net income to common", lambda y, c, p: f"{c}{R['ni']}*(1-{I('nci_share')})")
    line("shares", "Diluted shares (mn)", lambda y, c, p: f"{p}{r}*(1+{I('share_change', y)})",
         base=f"={common['shares0']}")
    line("eps", f"Diluted EPS ({spec['currency']})", lambda y, c, p: f"{c}{R['ni_common']}/{c}{R['shares']}",
         F_PS, bold=True)
    line("dps", f"Dividend per share ({spec['currency']})", lambda y, c, p: f"{p}{r}*(1+{I('dps_growth', y)})",
         F_PS, base=f"={common['dps0']}")
    line("divs", "Dividends paid", lambda y, c, p: f"{c}{R['dps']}*{c}{R['shares']}")
    line("sbc", "Stock-based compensation (memo)", lambda y, c, p: f"{c}{R['rev_is']}*{I('sbc_pct', y)}")
    line("capex", "Capital expenditures", lambda y, c, p: f"{c}{R['rev_is']}*{I('capex_pct', y)}")
    line("nwc", "Net working capital", lambda y, c, p: f"{c}{R['rev_is']}*{I('nwc_pct', y)}",
         base=f"={common['bs_nwc']}")
    line("dnwc", "Change in net working capital", lambda y, c, p: f"{c}{R['nwc']}-{p}{R['nwc']}")
    assert r == bs_start, (r, bs_start)  # keep the fixed offsets honest
    r += 1

    # ---------- condensed balance sheet (cash is the result of the cash flow, not a plug)
    w.section(r - 1, f"{label}: condensed balance sheet and cash flow", 9)
    R["cash"] = r
    w.put(f"A{r}", "Cash")
    w.put(f"C{r}", f"={common['bs_cash']}", green, F_MN)
    for y, c in enumerate(PCOLS):
        p = L(3 + y)
        w.put(f"{c}{r}", f"={p}{r}+{c}{r + 9}-{c}{R['capex']}-{c}{R['divs']}-{I('buybacks', y)}-{I('debt_repay', y)}",
              fmt=F_MN)
    r += 1
    R["bs_nwc"] = r
    w.put(f"A{r}", "Net working capital")
    for c in ["C"] + PCOLS:
        w.put(f"{c}{r}", f"={c}{R['nwc']}", fmt=F_MN)
    r += 1
    R["ppe"] = r
    w.put(f"A{r}", "PP&E, net")
    w.put(f"C{r}", f"={common['bs_ppe']}", green, F_MN)
    for y, c in enumerate(PCOLS):
        w.put(f"{c}{r}", f"={L(3 + y)}{r}+{c}{R['capex']}-{c}{R['da']}", fmt=F_MN)
    r += 1
    R["other"] = r
    w.put(f"A{r}", "Other net assets (opening balancing item, held flat)")
    w.put(f"C{r}", f"={common['bs_debt']}+{common['bs_equity']}-{common['bs_cash']}-{common['bs_nwc']}-{common['bs_ppe']}",
          fmt=F_MN)
    for y, c in enumerate(PCOLS):
        w.put(f"{c}{r}", f"={L(3 + y)}{r}", fmt=F_MN)
    r += 1
    R["assets"] = r
    w.put(f"A{r}", "Total net assets", bold=True)
    for c in ["C"] + PCOLS:
        w.put(f"{c}{r}", f"=SUM({c}{R['cash']}:{c}{R['other']})", fmt=F_MN, bold=True)
    r += 1
    R["debt"] = r
    assert r == debt_row
    w.put(f"A{r}", "Debt")
    w.put(f"C{r}", f"={common['bs_debt']}", green, F_MN)
    for y, c in enumerate(PCOLS):
        w.put(f"{c}{r}", f"={L(3 + y)}{r}-{I('debt_repay', y)}", fmt=F_MN)
    r += 1
    R["equity"] = r
    w.put(f"A{r}", "Equity (incl. minorities)")
    w.put(f"C{r}", f"={common['bs_equity']}", green, F_MN)
    for y, c in enumerate(PCOLS):
        w.put(f"{c}{r}", f"={L(3 + y)}{r}+{c}{R['ni']}-{c}{R['divs']}-{I('buybacks', y)}+{c}{R['sbc']}", fmt=F_MN)
    r += 1
    R["capital"] = r
    w.put(f"A{r}", "Total capital (debt + equity)", bold=True)
    for c in ["C"] + PCOLS:
        w.put(f"{c}{r}", f"={c}{R['debt']}+{c}{R['equity']}", fmt=F_MN, bold=True)
    r += 1
    R["bs_check"] = r
    w.put(f"A{r}", "Check: assets minus capital (should be 0)")
    for c in ["C"] + PCOLS:
        w.put(f"{c}{r}", f"=ROUND({c}{R['assets']}-{c}{R['capital']},3)", fmt=F_MN)
    r += 1
    R["cfo"] = r
    assert R["cfo"] == R["cash"] + 9
    w.put(f"A{r}", "Cash from operations (NI + D&A + SBC - change in NWC)")
    for c in PCOLS:
        w.put(f"{c}{r}", f"={c}{R['ni']}+{c}{R['da']}+{c}{R['sbc']}-{c}{R['dnwc']}", fmt=F_MN)
    r += 1
    R["fcf_eq"] = r
    w.put(f"A{r}", "Free cash flow (CFO - capex)")
    for c in PCOLS:
        w.put(f"{c}{r}", f"={c}{R['cfo']}-{c}{R['capex']}", fmt=F_MN)
    r += 2

    # ---------- DCF
    w.section(r, f"{label}: DCF (unlevered, mid-year, SBC treated as a cost)", 9)
    r += 1

    def dline(key, text, fn, fmt=F_MN, bold=False):
        nonlocal r
        R[key] = r
        w.put(f"A{r}", text, bold=bold)
        for y, c in enumerate(PCOLS):
            w.put(f"{c}{r}", "=" + fn(y, c), fmt=fmt, bold=bold)
        r += 1
    dline("d_ebit", "EBIT", lambda y, c: f"{c}{R['ebit']}")
    dline("nopat", "NOPAT = EBIT x (1 - tax)", lambda y, c: f"{c}{R['ebit']}*(1-{I('tax_rate')})")
    dline("ufcf", "Unlevered FCF = NOPAT + D&A - capex - change in NWC",
          lambda y, c: f"{c}{R['nopat']}+{c}{R['da']}-{c}{R['capex']}-{c}{R['dnwc']}", bold=True)
    dline("frac", "Fraction of year counted", lambda y, c: common["stub"] if y == 0 else "1", "0.00")
    dline("period", "Discount period (mid-year)",
          lambda y, c: f"{c}{R['frac']}/2" if y == 0 else f"{L(3 + y)}{R['period']}+{L(3 + y)}{R['frac']}/2+{c}{R['frac']}/2",
          "0.00")
    dline("fcf_c", "FCF counted", lambda y, c: f"{c}{R['ufcf']}*{c}{R['frac']}")
    dline("df", "Discount factor", lambda y, c: f"1/(1+{wacc_ref})^{c}{R['period']}", "0.000")
    dline("pv", "PV of FCF", lambda y, c: f"{c}{R['fcf_c']}*{c}{R['df']}")
    H = PCOLS[-1]
    tn = f"({common['stub']}+{NY - 1})"

    def kv(key, text, formula, fmt=F_MN, bold=False):
        nonlocal r
        R[key] = r
        w.put(f"A{r}", text, bold=bold)
        w.put(f"D{r}", "=" + formula, fmt=fmt, bold=bold)
        r += 1
    kv("sum_pv", "Sum of PV of FCF", f"SUM(D{R['pv']}:{H}{R['pv']})")
    kv("tg", "Terminal growth", I("tg"), F_PCT)
    kv("tv_g", "Terminal value, Gordon growth", f"{H}{R['ufcf']}*(1+D{r - 1})/({wacc_ref}-D{r - 1})")
    kv("pv_tv_g", "PV of terminal value (Gordon)", f"D{R['tv_g']}/(1+{wacc_ref})^{tn}")
    kv("ev_g", "Enterprise value (Gordon)", f"D{R['sum_pv']}+D{R['pv_tv_g']}", bold=True)
    kv("mult", "Exit EV/EBITDA", I("exit_mult"), F_X)
    kv("tv_x", "Terminal value, exit multiple", f"{H}{R['ebitda']}*D{R['mult']}")
    kv("pv_tv_x", "PV of terminal value (exit)", f"D{R['tv_x']}/(1+{wacc_ref})^{tn}")
    kv("ev_x", "Enterprise value (exit multiple)", f"D{R['sum_pv']}+D{R['pv_tv_x']}", bold=True)
    kv("tv_share_g", "Terminal value share of EV (Gordon)", f"D{R['pv_tv_g']}/D{R['ev_g']}", F_PCT)
    kv("tv_share_x", "Terminal value share of EV (exit)", f"D{R['pv_tv_x']}/D{R['ev_x']}", F_PCT)
    kv("impl_mult", "Implied exit multiple from Gordon value", f"D{R['tv_g']}/{H}{R['ebitda']}", F_X)
    kv("impl_g", "Implied perpetual growth from exit value",
       f"(D{R['tv_x']}*{wacc_ref}-{H}{R['ufcf']})/(D{R['tv_x']}+{H}{R['ufcf']})", F_PCT)
    kv("claims", "Less: debt + leases (if debt) + preferred + minorities - cash - investments",
       f"{common['bridge_debt']}+{common['bs_leases']}*{common['lease_toggle']}+{common['bs_preferred']}"
       f"+{common['bs_nci']}-{common['bridge_cash']}-{common['bs_investments']}")
    kv("dil_shares", "Diluted shares, treasury method (mn)",
       f"{common['basic']}+{common['rsus']}+{common['options']}*MAX(0,1-{common['strike']}/{common['price']})")
    kv("vps_g", "Equity value per share today (Gordon)", f"(D{R['ev_g']}-D{R['claims']})/D{R['dil_shares']}", F_PS)
    kv("vps_x", "Equity value per share today (exit)", f"(D{R['ev_x']}-D{R['claims']})/D{R['dil_shares']}", F_PS)
    kv("t12_g", "12-month value (Gordon) = today x (1 + Ke) - next-year DPS",
       f"D{R['vps_g']}*(1+{ke_ref})-D{R['dps']}", F_PS)
    kv("t12_x", "12-month value (exit) = today x (1 + Ke) - next-year DPS",
       f"D{R['vps_x']}*(1+{ke_ref})-D{R['dps']}", F_PS)
    kv("today", "Scenario value per share TODAY (weighted by method); drives the rating",
       f"D{R['vps_g']}*{I('w_gordon')}+D{R['vps_x']}*(1-{I('w_gordon')})", F_PS, bold=True)
    kv("value", "Scenario value per share, 12-month (weighted by method; display only)",
       f"D{R['t12_g']}*{I('w_gordon')}+D{R['t12_x']}*(1-{I('w_gordon')})", F_PS, bold=True)
    kv("ntm_ebitda", "NTM EBITDA (for comps)",
       f"{common['stub']}*D{R['ebitda']}+(1-{common['stub']})*E{R['ebitda']}")
    kv("ntm_rev", "NTM revenue", f"{common['stub']}*D{R['revenue']}+(1-{common['stub']})*E{R['revenue']}")
    kv("ntm_eps", "NTM EPS", f"{common['stub']}*D{R['eps']}+(1-{common['stub']})*E{R['eps']}", F_PS)
    R["end"] = r
    return R


# ---------------------------------------------------------------- sheets

def _historicals(wb, spec):
    ws = wb.create_sheet("Historicals")
    w = _W(ws)
    w.title(f"{spec['company']}: historical financials ({spec['units']})", spec.get("hist_note", ""))
    w.header(4, ["Line", "Unit"] + spec["fy_hist"] + [spec["ltm_label"], "Source"])
    r = 5
    rows = {}
    for section, lines in spec["historicals"].items():
        w.section(r, section, len(spec["fy_hist"]) + 4)
        r += 1
        for label, vals, ltm, kind in lines:
            w.put(f"A{r}", label)
            w.put(f"B{r}", {"pct": "%", "ps": spec["currency"], "x": "x", "num": "count"}.get(kind, spec["units"]))
            for i, v in enumerate(vals):
                w.put(f"{L(3 + i)}{r}", v, BLUE, _fmt(kind))
            w.put(f"{L(3 + len(vals))}{r}", ltm, BLUE, _fmt(kind))
            w.put(f"{L(4 + len(vals))}{r}", spec.get("hist_src", "SEC XBRL companyfacts"))
            rows[label] = r
            r += 1
    ws.column_dimensions["A"].width = 40
    ws.freeze_panes = "C5"
    return rows


def write_model(spec: dict, path: str | Path) -> dict:
    path = Path(path)
    wb = Workbook()
    cover = wb.active
    cover.title = "Cover"
    reg, common = _inputs(wb, spec)
    _historicals(wb, spec)

    # WACC block lives on the DCF sheet (common to all scenarios)
    rb = wb.create_sheet("Revenue Build")
    pj = wb.create_sheet("Projections")
    dcf = wb.create_sheet("DCF")
    sens = wb.create_sheet("Sensitivity")
    comps = wb.create_sheet("Comps")
    scen = wb.create_sheet("Scenarios")
    ff = wb.create_sheet("Football Field")
    eng = wb.create_sheet("Engine")

    d = _W(dcf)
    d.title(f"{spec['company']}: DCF, selected scenario", "WACC build (common to all scenarios) then the DCF.")
    d.header(4, ["WACC build", "", "Value", "Source"])
    wr = {}
    rows = [
        ("rf", "Risk-free rate", f"={common['rf']}", F_PCT),
        ("erp", "Equity risk premium", f"={common['erp']}", F_PCT),
        ("b_reg", "Beta, 5-year weekly regression", f"={common['beta_reg']}", "0.00"),
        ("b_rel", "Beta, industry unlevered relevered at target D/E",
         f"={common['beta_u']}*(1+(1-{common['wacc_tax']})*{common['de']})", "0.00"),
        ("beta", "Beta used", None, "0.00"),
        ("ke", "Cost of equity = rf + beta x ERP", None, F_PCT),
        ("kd", "Pre-tax cost of debt", f"={common['kd']}", F_PCT),
        ("kd_at", "After-tax cost of debt", None, F_PCT),
        ("wd", "Debt weight", f"={common['wd']}", F_PCT),
        ("wacc", "WACC", None, F_PCT),
    ]
    r = 5
    for k, lab, f, fmt in rows:
        wr[k] = r
        d.put(f"A{r}", lab, bold=k in ("ke", "wacc"))
        if f:
            d.put(f"C{r}", f, GREEN, fmt)
        r += 1
    ch, why = beta_choice(spec["wacc"])
    pick = {"regression": f"=C{wr['b_reg']}", "relevered": f"=C{wr['b_rel']}",
            "blend": f"=AVERAGE(C{wr['b_reg']},C{wr['b_rel']})"}[ch]
    d.put(f"C{wr['beta']}", pick, fmt="0.00")
    d.put(f"A{wr['beta']}", f"Beta used ({ch})", bold=False)
    d.put(f"D{wr['beta']}", why)
    d.put(f"C{wr['ke']}", f"=C{wr['rf']}+C{wr['beta']}*C{wr['erp']}", fmt=F_PCT, bold=True)
    d.put(f"C{wr['kd_at']}", f"=C{wr['kd']}*(1-{common['wacc_tax']})", fmt=F_PCT)
    d.put(f"C{wr['wacc']}", f"=C{wr['wd']}*C{wr['kd_at']}+(1-C{wr['wd']})*C{wr['ke']}", fmt=F_PCT, bold=True)
    WACC = f"DCF!$C${wr['wacc']}"
    KE = f"DCF!$C${wr['ke']}"

    # Selected scenario: write the block once on the Projections sheet, then mirror the
    # revenue build and DCF parts onto their own tabs via links (green).
    _W(pj).title(f"{spec['company']}: projections, selected scenario",
                 "Driven by Inputs!C3. Revenue build and DCF rows are mirrored on their own tabs.")
    S = _block(pj, 4, spec, reg, common, "F", WACC, KE, "Selected scenario")
    _mirror(rb, pj, 4, S["rev_growth"], spec, "Revenue build, selected scenario")
    _consensus(rb, S, spec)
    _mirror(dcf, pj, S["d_ebit"] - 1, S["end"] - 1, spec, None, start=r + 1)

    # Engine: all three scenarios in parallel
    _W(eng).title("Scenario engine", "Same formulas as Projections, one block per scenario, so the "
                  "probability-weighted target is live regardless of the selector.")
    E = {}
    r0 = 4
    for s in SCEN:
        E[s] = _block(eng, r0, spec, reg, common, SCOL[s], WACC, KE, s)
        r0 = E[s]["end"] + 2

    out = {"wacc": WACC, "ke": KE}
    out.update(_sensitivity(sens, spec, E["Base"], common, WACC, KE))
    out.update(_comps(comps, spec, E["Base"], common))
    out.update(_scenarios(scen, spec, E, reg, common))
    out.update(_football(ff, spec, out, common))
    out.update(_cover(cover, spec, E, S, out, common, reg))
    for s in SCEN:
        for k in ("value", "today", "vps_g", "vps_x", "ev_g", "ev_x", "tv_share_g", "tv_share_x", "impl_mult",
                  "impl_g", "claims", "dil_shares", "sum_pv", "pv_tv_g", "pv_tv_x", "ntm_ebitda", "ntm_rev",
                  "ntm_eps", "t12_g", "t12_x"):
            out[f"{s.lower()}.{k}"] = f"Engine!D{E[s][k]}"
        for si in range(len(spec["segments"])):
            for dk in ("d1", "d2"):
                for y, c in enumerate(PCOLS):
                    out[f"{s.lower()}.seg{si}_{dk}.{y}"] = f"Engine!{c}{E[s][f'seg{si}_{dk}']}"
        for k in ("revenue", "rev_growth", "gm", "ebitda", "em", "ebit", "ebit_m", "ni", "eps", "dps", "ufcf",
                  "capex", "da", "fcf_eq", "cash", "debt", "shares", "bs_check", "sbc"):
            for y, c in enumerate(PCOLS):
                out[f"{s.lower()}.{k}.{y}"] = f"Engine!{c}{E[s][k]}"
            out[f"{s.lower()}.{k}.base"] = f"Engine!C{E[s][k]}"
    for k, row in wr.items():
        out[f"wacc.{k}"] = f"DCF!C{row}"
    for ws in (rb, pj, dcf, eng):
        ws.column_dimensions["A"].width = 58
        ws.column_dimensions["B"].width = 9
        for c in ["C"] + PCOLS:
            ws.column_dimensions[c].width = 12
        ws.freeze_panes = "C4"
    wb.calculation.fullCalcOnLoad = True
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    (path.parent / "model_map.json").write_text(json.dumps(out, indent=1))
    return out


def _mirror(ws, src, r_from, r_to, spec, title, start=4):
    w = _W(ws)
    if title:
        w.title(f"{spec['company']}: {title}", "Linked from Projections (green). Edit drivers on Inputs.")
    off = start - r_from
    for r in range(r_from, r_to + 1):
        for ci in range(1, 9):
            v = src.cell(r, ci).value
            if v is None:
                continue
            col = L(ci)
            sc = src.cell(r, ci)
            if ci <= 2 or (isinstance(v, str) and not v.startswith("=")):
                c = w.put(f"{col}{r + off}", v, bold=sc.font.bold)
                if sc.fill and sc.fill.fgColor and sc.fill.fgColor.rgb not in (None, "00000000"):
                    c.fill = PatternFill("solid", fgColor=sc.fill.fgColor.rgb)
                    if sc.fill.fgColor.rgb.endswith("1F4E79"):
                        c.font = Font(color="FFFFFF", bold=True, size=10)
            else:
                w.put(f"{col}{r + off}", f"=Projections!{col}{r}", GREEN, sc.number_format, bold=sc.font.bold)


def _consensus(ws, S, spec):
    w = _W(ws)
    C = spec["consensus"]
    r = S["rev_growth"] - 4 + 4 + 3
    w.section(r, "Consensus alongside (base year +1 and +2)", 9)
    w.header(r + 1, ["Line", "Unit", "", spec["fy_proj"][0], spec["fy_proj"][1], "Source"])
    w.put(f"A{r + 2}", "Consensus revenue")
    w.put(f"B{r + 2}", spec["units"])
    w.put(f"A{r + 3}", "Model revenue (selected)")
    w.put(f"A{r + 4}", "Gap vs consensus")
    w.put(f"A{r + 5}", f"Consensus EPS ({spec['currency']})")
    w.put(f"A{r + 6}", "Model EPS (selected)")
    w.put(f"A{r + 7}", "Gap vs consensus")
    for i, c in enumerate(["D", "E"]):
        w.put(f"{c}{r + 2}", C["revenue"][i] if C["revenue"][i] is not None else "n/a", BLUE, F_MN)
        w.put(f"{c}{r + 3}", f"=Projections!{c}{S['revenue']}", GREEN, F_MN)
        w.put(f"{c}{r + 4}", f'=IF(ISNUMBER({c}{r + 2}),{c}{r + 3}/{c}{r + 2}-1,"n/a")', fmt=F_PCT)
        w.put(f"{c}{r + 5}", C["eps"][i] if C["eps"][i] is not None else "n/a", BLUE, F_PS)
        w.put(f"{c}{r + 6}", f"=Projections!{c}{S['eps']}", GREEN, F_PS)
        w.put(f"{c}{r + 7}", f'=IF(AND(ISNUMBER({c}{r + 5}),{c}{r + 5}<>0),{c}{r + 6}/{c}{r + 5}-1,"n/a")', fmt=F_PCT)
    w.put(f"F{r + 2}", C["src"])


def _sensitivity(ws, spec, B, common, WACC, KE):
    w = _W(ws)
    w.title(f"{spec['company']}: sensitivity, base case, 12-month value per share ({spec['currency']})",
            "Each cell re-runs the base-case DCF from Engine at the shown WACC (cost of equity for the "
            "12-month roll-forward held at base).")
    H = PCOLS[-1]
    fcf = f"Engine!$D${B['fcf_c']}:${H}${B['fcf_c']}"
    per = f"Engine!$D${B['period']}:${H}${B['period']}"
    tn = f"({common['stub']}+{NY - 1})"
    claims, sh, dps = f"Engine!$D${B['claims']}", f"Engine!$D${B['dil_shares']}", f"Engine!$D${B['dps']}"
    out = {}

    def table(r0, title, col_label, col_vals_formula, tv_formula, key):
        w.section(r0, title, 8)
        w.put(f"A{r0 + 1}", f"WACC (rows) vs {col_label} (columns)")
        for j in range(5):
            w.put(f"{L(3 + j)}{r0 + 1}", col_vals_formula(j), fmt=F_X if "multiple" in col_label else F_PCT, bold=True)
        cells = []
        for i in range(5):
            rr = r0 + 2 + i
            w.put(f"B{rr}", f"={WACC}+{(i - 2) * 0.005}", fmt=F_PCT, bold=True)
            for j in range(5):
                cl = f"{L(3 + j)}${r0 + 1}"
                wv = f"$B{rr}"
                ev = f"SUMPRODUCT({fcf},(1+{wv})^(-{per}))+({tv_formula(cl, wv)})/(1+{wv})^{tn}"
                w.put(f"{L(3 + j)}{rr}", f"=(({ev})-{claims})/{sh}*(1+{KE})-{dps}", fmt=F_PS)
                cells.append(f"Sensitivity!{L(3 + j)}{rr}")
        out[f"sens.{key}.range"] = f"Sensitivity!C{r0 + 2}:G{r0 + 6}"
        out[f"sens.{key}.center"] = f"Sensitivity!E{r0 + 4}"
        return r0 + 8

    r = table(4, "WACC vs terminal growth (Gordon)", "terminal growth",
              lambda j: f"=Engine!$D${B['tg']}+{(j - 2) * 0.005}",
              lambda cl, wv: f"Engine!${H}${B['ufcf']}*(1+{cl})/({wv}-{cl})", "gordon")
    table(r, "WACC vs exit EV/EBITDA multiple", "exit multiple",
          lambda j: f"=Engine!$D${B['mult']}+{j - 2}",
          lambda cl, wv: f"Engine!${H}${B['ebitda']}*{cl}", "exit")
    ws.column_dimensions["A"].width = 40
    return out


def _comps(ws, spec, B, common):
    w = _W(ws)
    w.title(f"{spec['company']}: trading comparables", "Peer inputs in blue (source per row); ratios are formulas.")
    hdr = ["Ticker", "Company", "Why included", f"Mkt cap (mn)", "EV (mn)", "NTM revenue", "NTM EBITDA",
           "NTM EPS", "Price", "NTM rev growth", "EBITDA margin", "EV/Sales", "EV/EBITDA", "P/E NTM", "Source"]
    w.header(4, hdr)
    r = 5
    for p in spec["comps"]:
        for ci, k in enumerate(["ticker", "name", "why"]):
            w.put(f"{L(1 + ci)}{r}", p[k])
        for ci, k in enumerate(["mcap", "ev", "ntm_rev", "ntm_ebitda", "ntm_eps", "price", "ntm_growth"]):
            w.put(f"{L(4 + ci)}{r}", p[k], BLUE, F_PCT if k == "ntm_growth" else (F_PS if k in ("ntm_eps", "price") else F_MN))
        w.put(f"K{r}", f"=G{r}/F{r}", fmt=F_PCT)
        w.put(f"L{r}", f"=E{r}/F{r}", fmt=F_X)
        w.put(f"M{r}", f"=E{r}/G{r}", fmt=F_X)
        w.put(f"N{r}", f"=IF(H{r}>0,I{r}/H{r},\"n/m\")", fmt=F_X)
        w.put(f"O{r}", p.get("src", ""))
        r += 1
    last = r - 1
    stats = {}
    for lab, fn in [("Median", "MEDIAN"), ("Mean", "AVERAGE"), ("25th percentile", "PERCENTILE"),
                    ("75th percentile", "PERCENTILE")]:
        w.put(f"B{r}", lab, bold=True)
        for c in "JKLMN":
            if fn == "PERCENTILE":
                q = 0.25 if lab.startswith("25") else 0.75
                f = f"=PERCENTILE({c}5:{c}{last},{q})"
            else:
                f = f"={fn}({c}5:{c}{last})"
            w.put(f"{c}{r}", f, fmt=F_PCT if c in "JK" else F_X, bold=True)
        stats[lab] = r
        r += 1
    r += 1
    w.section(r, f"Implied value per share from peer EV/EBITDA (base-case NTM EBITDA)", 8)
    r += 1
    out = {}
    for lab in ("25th percentile", "Median", "75th percentile"):
        w.put(f"A{r}", f"At {lab.lower()} EV/EBITDA")
        w.put(f"D{r}", f"=(M{stats[lab]}*Engine!D{B['ntm_ebitda']}-Engine!D{B['claims']})/Engine!D{B['dil_shares']}",
              fmt=F_PS)
        out[f"comps.vps.{lab.split()[0].lower()}"] = f"Comps!D{r}"
        r += 1
    out["comps.median_ev_ebitda"] = f"Comps!M{stats['Median']}"
    out["comps.median_pe"] = f"Comps!N{stats['Median']}"
    out["comps.median_ev_sales"] = f"Comps!L{stats['Median']}"
    out["comps.rows"] = [5, last]
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 40
    return out


BETA_DIVERGENCE = 0.50  # RESEARCH_DESK_RULES.md beta rule: estimates more than 50% apart need an explicit choice


def beta_choice(W: dict) -> tuple[str, str]:
    """Which beta the model uses. W = spec['wacc']. If the regression and relevered industry betas
    differ by more than 50% (larger / smaller - 1), spec must set beta_choice ('regression',
    'relevered' or 'blend') and beta_choice_why; no silent averaging. Within 50%, the default is
    a stated blend."""
    b_reg = W["beta_regression"]
    b_rel = W["beta_unlevered"] * (1 + (1 - W["tax"]) * W["target_de"])
    gap = max(b_reg, b_rel) / min(b_reg, b_rel) - 1
    ch, why = W.get("beta_choice"), W.get("beta_choice_why")
    if gap > BETA_DIVERGENCE and not (ch and why):
        raise ValueError(f"betas {b_reg:.2f} (regression) and {b_rel:.2f} (relevered) differ by {gap:.0%}: set "
                         "wacc.beta_choice and wacc.beta_choice_why (beta rule, RESEARCH_DESK_RULES.md)")
    if ch:
        if ch not in ("regression", "relevered", "blend") or not why:
            raise ValueError("wacc.beta_choice must be regression|relevered|blend with beta_choice_why")
        return ch, f"{why} (estimates {gap:.0%} apart)"
    return "blend", f"Average of the two; estimates {gap:.0%} apart, within the 50% rule"


def _scenarios(ws, spec, E, reg, common):
    w = _W(ws)
    w.title(f"{spec['company']}: scenarios and price target ({spec['currency']})")
    w.header(4, ["Scenario", "Value per share (12m)", "Probability", "Weighted", "Defining assumptions", "Value today",
                 "Weighted today"])
    out = {}
    for i, s in enumerate(SCEN):
        r = 5 + i
        w.put(f"A{r}", s, bold=True)
        w.put(f"B{r}", f"=Engine!D{E[s]['value']}", GREEN, F_PS)
        w.put(f"C{r}", f"=Inputs!{SCOL[s]}{reg['prob']}", GREEN, F_PCT)
        w.put(f"D{r}", f"=B{r}*C{r}", fmt=F_PS)
        w.put(f"E{r}", spec.get("scenario_text", {}).get(s, ""))
        w.put(f"F{r}", f"=Engine!D{E[s]['today']}", GREEN, F_PS)
        w.put(f"G{r}", f"=F{r}*C{r}", fmt=F_PS)
        out[f"scen.{s.lower()}.today"] = f"Scenarios!F{r}"
        out[f"scen.{s.lower()}.value"] = f"Scenarios!B{r}"
        out[f"scen.{s.lower()}.prob"] = f"Scenarios!C{r}"
    w.put("A9", "Probability-weighted 12-month price target", bold=True)
    w.put("D9", "=SUM(D5:D7)", fmt=F_PS, bold=True)
    w.put("A10", "Probabilities sum to")
    w.put("C10", "=SUM(C5:C7)", fmt=F_PCT)
    w.put("A11", "Current price")
    w.put("D11", f"={common['price']}", GREEN, F_PS)
    w.put("A12", "Price return to target")
    w.put("D12", "=D9/D11-1", fmt=F_PCT)
    w.put("A13", "Plus forward dividend yield")
    w.put("D13", f"={common['div_yield']}", GREEN, F_PCT)
    w.put("A14", "Less round-trip FX cost (US names bought with CAD)")
    w.put("D14", f"={common['fx_cost']}", GREEN, F_PCT)
    w.put("A15", "Expected 12-month total return (display only)", bold=True)
    w.put("D15", "=D12+D13-D14", fmt=F_PCT, bold=True)
    from .config import settings
    rt = settings()["ratings"]
    buy, sell = rt["buy_min_return"], rt["sell_max_return"]
    w.put("A17", "Probability-weighted value per share today", bold=True)
    w.put("D17", "=SUM(G5:G7)", fmt=F_PS, bold=True)
    w.put("A18", "Mispricing today = value today / price - 1 - FX cost (RATING BASIS)", bold=True)
    w.put("D18", "=D17/D11-1-D14", fmt=F_PCT, bold=True)
    w.put("A16", "Rating implied by thresholds on mispricing today (settings.yaml)", bold=True)
    w.put("D16", f'=IF(AND(D18>={buy},{common["variant"]}=1,{common["catalyst"]}=1),"Buy",'
                 f'IF(AND(D18<={sell},{common["variant"]}=1,{common["catalyst"]}=1),"Sell","Hold"))', bold=True)
    # rating sensitivity grid (report_spec.md: required), on mispricing today
    mults = spec.get("sens_bear_mults", [0.5, 0.75, 1.0, 1.25, 1.5])
    probsets = spec.get("sens_probsets", [(0.30, 0.50, 0.20), (0.25, 0.50, 0.25), (0.20, 0.50, 0.30),
                                          (0.15, 0.50, 0.35), (0.10, 0.50, 0.40), (0.20, 0.60, 0.20)])
    r0 = 21
    w.put(f"A{r0}", "Rating sensitivity: mispricing today after FX (rows: bear value today; columns: bull/base/bear "
                    "probabilities)", bold=True)
    w.put(f"A{r0 + 1}", f"Bear value today ({spec['currency']})", bold=True)
    w.put(f"B{r0 + 1}", "x modeled bear", bold=True)
    for j, (pb, pm, pr) in enumerate(probsets):
        col = L(3 + j)
        w.put(f"{col}{r0 + 1}", f"{pb:.0%}/{pm:.0%}/{pr:.0%}", bold=True)
    r1 = r0 + 3 + len(mults)
    w.put(f"A{r1}", "Rating sensitivity: implied rating (same grid)", bold=True)
    grid_ret, grid_rat = [], []
    for i, mlt in enumerate(mults):
        ra, rb = r0 + 2 + i, r1 + 1 + i
        w.put(f"A{ra}", f"=F7*{mlt}", fmt=F_PS)
        w.put(f"B{ra}", mlt, BLUE, "0.00x")
        w.put(f"A{rb}", f"=A{ra}", fmt=F_PS)
        rr, rt_ = [], []
        for j, (pb, pm, pr) in enumerate(probsets):
            col = L(3 + j)
            er = f"({pb}*$F$5+{pm}*$F$6+{pr}*$A{ra})/$D$11-1-$D$14"
            w.put(f"{col}{ra}", "=" + er, fmt=F_PCT)
            w.put(f"{col}{rb}", f'=IF(AND({col}{ra}>={buy},{common["variant"]}=1,{common["catalyst"]}=1),"Buy",'
                                f'IF(AND({col}{ra}<={sell},{common["variant"]}=1,{common["catalyst"]}=1),"Sell","Hold"))')
            rr.append(f"Scenarios!{col}{ra}")
            rt_.append(f"Scenarios!{col}{rb}")
        grid_ret.append(rr)
        grid_rat.append(rt_)
    out["ratsens"] = {"bear_mults": mults, "probsets": [list(p) for p in probsets], "ret": grid_ret,
                      "rating": grid_rat, "bear_value_cells": [f"Scenarios!A{r0 + 2 + i}" for i in range(len(mults))]}
    ws.column_dimensions["A"].width = 50
    ws.column_dimensions["E"].width = 80
    out.update({"target": "Scenarios!D9", "prob_sum": "Scenarios!C10", "price": "Scenarios!D11",
                "price_return": "Scenarios!D12", "exp_return": "Scenarios!D15", "rating_model": "Scenarios!D16",
                "value_today": "Scenarios!D17", "mispricing": "Scenarios!D18"})
    return out


def _football(ws, spec, out, common):
    w = _W(ws)
    w.title(f"{spec['company']}: valuation football field ({spec['currency']} per share)")
    w.header(4, ["Method", "Low", "Spread", "High"])
    C = spec["consensus"]
    g, x = out["sens.gordon.range"].split("!")[1], out["sens.exit.range"].split("!")[1]
    rows = [
        ("52-week trading range", spec["range52"][0], spec["range52"][1], True),
        *([("Comps: EV/EBITDA 25th to 75th pct", f"={out['comps.vps.25th']}", f"={out['comps.vps.75th']}", False)]
          if spec.get("ff_include_comps", True) else []),
        ("DCF, Gordon (WACC x g grid)", f"=MIN(Sensitivity!{g})", f"=MAX(Sensitivity!{g})", False),
        ("DCF, exit multiple (WACC x multiple grid)", f"=MIN(Sensitivity!{x})", f"=MAX(Sensitivity!{x})", False),
        ("Scenarios: bear to bull", f"={out['scen.bear.value']}", f"={out['scen.bull.value']}", False),
        ("Consensus price targets: low to high", C.get("target_low") or 0, C.get("target_high") or 0, True),
    ]
    for i, (lab, lo, hi, inp) in enumerate(rows):
        r = 5 + i
        w.put(f"A{r}", lab)
        w.put(f"B{r}", lo, BLUE if inp else GREEN, F_PS)
        w.put(f"D{r}", hi, BLUE if inp else GREEN, F_PS)
        w.put(f"C{r}", f"=D{r}-B{r}", fmt=F_PS)
    w.put("A12", "Current price", bold=True)
    w.put("B12", f"={common['price']}", GREEN, F_PS)
    w.put("A13", "Price target", bold=True)
    w.put("B13", f"={out['target']}", GREEN, F_PS)
    ch = BarChart()
    ch.type, ch.grouping, ch.overlap = "bar", "stacked", 100
    ch.title = "Valuation range by method"
    data = Reference(ws, min_col=2, max_col=3, min_row=4, max_row=4 + len(rows))
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=5, max_row=4 + len(rows)))
    ch.series[0].graphicalProperties.noFill = True
    ch.series[0].graphicalProperties.line.noFill = True
    ch.series[1].graphicalProperties.solidFill = "1F4E79"
    ch.legend = None
    ch.height, ch.width = 8, 18
    ws.add_chart(ch, "F4")
    ws.column_dimensions["A"].width = 44
    return {"ff.rows": [5, 4 + len(rows)]}


def _cover(ws, spec, E, S, out, common, reg):
    w = _W(ws)
    w.put("A1", f"{spec['company']} ({spec['exchange']}: {spec['ticker'].replace('.TO', '')})").font = \
        Font(size=16, bold=True, color="1F4E79")
    w.put("A2", f"Model date {spec['date']}. Units: {spec['units']}. Inputs blue, formulas black, links green.",
          italic=True)
    items = [("Price", f"={common['price']}", F_PS), ("Price date", spec["price_date"], None),
             ("12-month price target", f"={out['target']}", F_PS),
             ("Mispricing today (rating basis)", f"={out['mispricing']}", F_PCT),
             ("Expected total return (display)", f"={out['exp_return']}", F_PCT),
             ("Rating (model thresholds)", f"={out['rating_model']}", None),
             ("Rating (report)", spec.get("rating", ""), None), ("Conviction", spec.get("conviction", ""), None),
             ("Bull / Base / Bear value", f'=TEXT({out["scen.bull.value"]},"0.00")&" / "&TEXT({out["scen.base.value"]},"0.00")&" / "&TEXT({out["scen.bear.value"]},"0.00")', None),
             ("Selected scenario", "=Inputs!D3", None)]
    for i, (k, v, f) in enumerate(items):
        w.put(f"A{4 + i}", k, bold=True)
        w.put(f"C{4 + i}", v, GREEN if str(v).startswith("=") else BLUE, f)
    r = 4 + len(items) + 1
    w.section(r, "Tabs", 6)
    r += 1
    for name in ["Inputs", "Historicals", "Revenue Build", "Projections", "DCF", "Sensitivity", "Comps",
                 "Scenarios", "Football Field", "Engine"]:
        c = w.put(f"A{r}", name, "0563C1")
        c.hyperlink = f"#'{name}'!A1"
        r += 1
    r += 1
    w.section(r, "Checks (all must be TRUE)", 6)
    r += 1
    H = PCOLS[-1]
    bs_all = ",".join(f"ABS(SUM(Engine!C{E[s]['bs_check']}:{H}{E[s]['bs_check']}))<0.01" for s in SCEN)
    bs_all += f",ABS(SUM(Projections!C{S['bs_check']}:{H}{S['bs_check']}))<0.01"
    checks = [
        ("Balance sheet balances, every projected year, every scenario", f"=AND({bs_all})", None),
        ("Scenario probabilities sum to 100%", f"=ABS({out['prob_sum']}-1)<0.0001", None),
        ("Terminal growth < WACC (all scenarios)",
         "=AND(" + ",".join(f"Engine!D{E[s]['tg']}<{out['wacc']}" for s in SCEN) + ")", None),
        ("TV share of EV <= 75%, or flagged and addressed in report (base, Gordon); value shown",
         f"=OR(Engine!D{E['Base']['tv_share_g']}<=0.75,{common['tv_ack']}=1)", f"=Engine!D{E['Base']['tv_share_g']}"),
        ("TV share of EV <= 75%, or flagged and addressed in report (base, exit); value shown",
         f"=OR(Engine!D{E['Base']['tv_share_x']}<=0.75,{common['tv_ack']}=1)", f"=Engine!D{E['Base']['tv_share_x']}"),
        ("Implied exit multiple from Gordon within 0.5x to 2x of peer median",
         f"=AND(Engine!D{E['Base']['impl_mult']}>=0.5*{out['comps.median_ev_ebitda']},"
         f"Engine!D{E['Base']['impl_mult']}<=2*{out['comps.median_ev_ebitda']})",
         f"=Engine!D{E['Base']['impl_mult']}"),
        ("Implied growth from exit multiple within 2 points of the Gordon growth assumption (and below 5%)",
         f"=AND(ABS(Engine!D{E['Base']['impl_g']}-Engine!D{E['Base']['tg']})<=0.02,Engine!D{E['Base']['impl_g']}<=0.05)",
         f"=Engine!D{E['Base']['impl_g']}"),
        (("Base revenue FY1 within 10% of consensus, or gap explained in a thesis",
          f"=OR(ABS(Engine!D{E['Base']['revenue']}/{spec['consensus']['revenue'][0]}-1)<=0.1,{common['gap_explained']}=1)",
          f"=Engine!D{E['Base']['revenue']}/{spec['consensus']['revenue'][0]}-1")
         if spec["consensus"]["revenue"][0] else
         ("Consensus unavailable: report must say so and explain the base case (flag set)",
          f"={common['gap_explained']}=1", None)),
        ("Selected-scenario tabs match the engine",
         f"=ABS(Projections!D{S['value']}-CHOOSE(Inputs!$C$3,Engine!D{E['Bull']['value']},"
         f"Engine!D{E['Base']['value']},Engine!D{E['Bear']['value']}))<0.0001", None),
        ("Cash stays positive (base case)", f"=MIN(Engine!D{E['Base']['cash']}:{H}{E['Base']['cash']})>0", None),
    ]
    out["checks"] = []
    for lab, f, shown in checks:
        w.put(f"A{r}", lab)
        w.put(f"E{r}", f, bold=True)
        if shown:
            w.put(f"F{r}", shown, fmt=F_X if "multiple" in lab else F_PCT)
        out["checks"].append({"label": lab, "cell": f"Cover!E{r}", "shown": f"Cover!F{r}" if shown else None})
        r += 1
    ws.column_dimensions["A"].width = 64
    ws.column_dimensions["C"].width = 22
    return {}
