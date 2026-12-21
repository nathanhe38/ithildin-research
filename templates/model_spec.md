# Model Standard: `model.xlsx`

One workbook per report, built with openpyxl using **live Excel formulas**, so the user can
change an input and see the target move. Inputs in blue font, formulas in black, links to
other tabs in green. Units in every header. Fiscal years labeled FY24A, FY25A, FY26E.

## Tabs

1. **Cover:** ticker, date, price, rating, target, scenario summary, links to tabs.
2. **Inputs:** every assumption in one place, by scenario (bull / base / bear columns),
   with a selector cell that drives the whole model. Each input has a "Source / rationale"
   column.
3. **Historicals:** 5 fiscal years plus LTM of income statement, balance sheet, and cash
   flow, from XBRL `companyfacts` (US) or filings (Canada). Note any restatements.
4. **Revenue Build:** by segment, using the company's real drivers (units x price, stores x
   sales per store, AUM x fee rate, loans x yield, subscribers x ARPU). 5-year projection.
   Show consensus revenue and EPS alongside, with the source.
5. **Projections:** income statement through EPS, plus capex, D&A, working capital, SBC.
6. **DCF:** unlevered FCF = EBIT x (1 - tax) + D&A - capex - change in NWC. Mid-year
   convention. Treat stock-based compensation as a real cost (do not add it back).
   - WACC: risk-free from FRED (US 10-year) or Bank of Canada (GoC 10-year) matched to the
     reporting currency; equity risk premium from Damodaran; beta from a 5-year
     weekly regression against the relevant index and the Damodaran industry unlevered
     beta relevered at the target's capital structure (show both). If they are within 50%
     of each other (larger / smaller - 1), use their average and say so. **If they differ by
     more than 50%, no silent averaging:** set `wacc.beta_choice` (regression, relevered, or
     blend) and `wacc.beta_choice_why`, and the report explains which estimate is more
     credible (regression fit and standard error, data history, whether the industry group
     matches the business mix and leverage, a third estimate as a cross-check) or why a
     blend is justified. The model writer refuses to build without the choice; pre-tax cost
     of debt from interest expense / average debt or the yield on its bonds.
   - Terminal value two ways: Gordon growth (default 2.0% to 3.0%, never above long-run
     nominal GDP) and exit EV/EBITDA (anchored on the peer median, with any premium
     justified in the text).
   - Bridge from EV to equity: subtract net debt, leases if treated as debt, preferred,
     minorities; divide by diluted shares (treasury method for options and RSUs).
7. **Sensitivity:** WACC (+/- 100 bp in 50 bp steps) vs terminal growth (+/- 100 bp), and
   WACC vs exit multiple (+/- 2x).
8. **Comps:** 5 to 8 peers with market cap, EV, NTM revenue growth, EBITDA margin, EV/Sales,
   EV/EBITDA, P/E, and the median and mean. State why each peer is included.
9. **Scenarios:** bull / base / bear value per share, probability, and the probability-
   weighted target. Probabilities must sum to 100%. Also each scenario's value per share
   **today**, the probability-weighted value today, and **mispricing today** = value today /
   price - 1 - FX cost: the rating cell uses mispricing today; the 12-month target and expected
   total return are display only.
   Below it, a **rating sensitivity grid** (live formulas): rating and mispricing today after
   FX for at least 5 bear values today (0.5x to 1.5x the modeled bear) by at least 5
   bull/base/bear probability sets.
10. **Football Field:** 52-week range, comps range, DCF (Gordon), DCF (exit), scenario
    range, consensus target range, current price line.

## Checks (a "Checks" block on the Cover tab must show all TRUE)

- Balance sheet balances in every projected year.
- Scenario probabilities sum to 100%.
- Terminal growth < WACC, terminal value share of EV shown (flag if above 75%).
- Implied exit multiple from Gordon growth and implied growth from exit multiple are shown,
  and each is sane versus peers.
- Base-case revenue in year 1 vs consensus: show the gap. If the gap is over 10%, the
  report must explain it in a thesis.

After writing the workbook, recalculate it (LibreOffice headless) and confirm there are no
`#REF!`, `#DIV/0!`, or `#VALUE!` errors before the report uses any of its numbers.

## Miners (producing gold and precious-metal companies): NAV, not DCF

A mine is a depleting asset with a defined plan, so value it on net asset value (NAV), built
mine by mine, not on a perpetuity DCF. Writer: `scripts/nav_model.write_nav_model(spec, path)`
(tabs: Cover, Inputs, Plans, Engine, Scenarios, GoldSens, RateSens, Comps, Checks).

1. **Plans from the technical reports.** For each mine, the latest NI 43-101 technical report
   (or the company's summary of it) year by year: ore milled (kt), grade (g/t), recovery,
   production, site cost per tonne, sustaining and growth capital. Production in the model is
   tonnes x grade x recovery / 31.1035 and must tie to the report within 2% (check). Reserves
   and resources (tonnes, grade, ounces, effective date, reserve gold price) go in the report.
2. **Revenue and costs.** Revenue = ounces x gold deck x FX. Royalties per mine (NSR %). Site
   costs = tonnes x unit cost. Add corporate G&A (including share-based compensation) and
   expensed exploration from guidance. Calibrate any costs the site plans leave out
   (capitalized sustaining exploration, studies) so the model's AISC proxy sits inside the
   company's AISC guidance for the first two years (check), and state the calibration.
3. **Taxes.** Cash income plus mining taxes. A single effective rate on (EBITDA - capital),
   calibrated to reported tax expense, is acceptable; say so and flag that jurisdiction-level
   mining taxes are profit-based.
4. **Discounting.** 5% real for producing mines in stable jurisdictions (state it), mid-year,
   from the valuation date, with flat real gold and real costs. Show NAV at 0%, 5%, 8%, 10%.
5. **Beyond reserves.** Reserve-only NAV understates mines with a record of replacing reserves.
   Add an explicit, scenario-dependent life extension (years at a stated fraction of the last
   plan years' cash flow, funded by continuing exploration spend), tied to resources outside
   reserves, and value any other resources in situ at a low US$/oz. Never value conceptual
   exploration targets.
6. **NAV.** PV of mine and corporate cash flows + life extension + stub cash flow to the
   valuation date + in-situ resources + cash and securities - debt and leases - decommissioning
   provision. Divide by diluted shares (treasury method for options; share units included).
7. **Scenarios.** Gold deck is the main driver: base = spot (flat, real) unless the report
   argues otherwise; bull and bear decks with the life extension and P/NAV multiple moving with
   gold (justify the link, show the build-up). Value today = NAV per share x P/NAV; rating on
   mispricing today; 12-month value = value today x (1 + cost of equity) - dividend (display).
8. **Gold price sensitivity (required).** NAV per share across flat gold prices (at least
   US$1,000 steps over a wide range) and the gold price at which price = NAV. The overview must
   state the gold price at which the rating changes.
9. **P/NAV vs peers (required).** Apply one screening NAV method to the company and every peer
   (guided production x (gold - guided AISC) x (1 - tax) over reserves / production years, plus
   net cash), so multiples are comparable; cite each peer's guidance, reserves and net cash
   from its own releases, and say which peers were dropped for missing data.
10. **Checks:** production ties to the technical reports; AISC proxy inside guidance; scenario
    probabilities sum to 100%; bull > base > bear; no formula errors.
