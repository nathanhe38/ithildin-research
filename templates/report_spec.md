# Report Standard: Initiation Report

The bar: a 10 to 16 page initiation report of the quality of the samples in
`references/` (student equity research at UChicago), with fewer errors. Use those samples
for structure, depth, and tone only. Do not copy their wording, charts, branding, or names.

Format: US Letter, PDF rendered from HTML/CSS (WeasyPrint). Serif body font, 10 to 10.5 pt,
justified. One accent color from `settings.yaml > brand.color`. Running header with the
brand name, footer with page number and the line "Independent research. Not investment advice."

---

## Page 1: cover page (fixed layout)

**Top band:** brand name and wordmark (text only, no images of other firms' logos).

**Title row:** company name (large) on the left. Sector and report date ("Initiation,
November 2026") on the right.

**Left column (about 60% width):** `Investment Overview`, 2 to 4 paragraphs.
- Sentence 1: rating, mispricing today (probability-weighted value today vs price, the rating
  basis), 12-month price target and expected total return (display), horizon.
- Then the variant view: what the market is pricing in, what we believe instead, and why.
- Then one line per thesis (Thesis 1, 2, 3 headlines).
- End with the key catalyst and its expected timing.

**Right sidebar (shaded box, about 40% width), in this order:**

| Field | Notes |
|---|---|
| `EXCHANGE: TICKER` | e.g. `NYSE: SHW`, `TSX: ATS`. Check spelling. |
| Rating | Buy / Hold / Sell, plus conviction |
| Price (at close, MM/DD/YY) | with currency |
| 12-month price target | with currency (display) |
| Mispricing today | value today / price - 1, after FX cost; the rating basis |
| Expected total return (12m) | price return to target plus dividend yield, % (display) |
| 52-week range | |
| Shares outstanding (diluted, mn) | latest cover-page count plus dilutive awards (treasury method) |
| Market cap | price x **diluted** shares |
| Enterprise value | diluted market cap + debt + preferred + minorities - cash, latest balance sheet |
| Revenue (LTM) | |
| EPS (LTM, diluted) | GAAP or IFRS; label adjusted figures if used |
| Consensus price target | with source and date, or "n/a" |
| Sector / industry | must match the company, not a template default |
| Style | Growth/quality, Value, Thematic (name the theme) |
| Suggested account and listing | e.g. "RRSP, NYSE (USD)" or "TFSA or RRSP, TSX (CAD)"; per RESEARCH_DESK_RULES.md placement rules |
| Portfolio fit | Enters model portfolio? Replaces which name? Correlation with core ETFs |
| Price performance chart | 2-year daily close, small, with benchmark overlay |

Every sidebar field is filled by code from `sources.json`, never typed by hand. The
fact-checker re-derives each one.

**Sidebar format.** Each value fits on one line (at most 20 characters, e.g. "USD 4.95 bn",
"TFSA, Nasdaq (USD)"). Anything longer (how a number was derived, dates, caveats, analyst
counts) goes in a lettered footnote under the sidebar table (a, b, c...), not in the cell.

**Share count.** Use diluted shares (cover-page count plus dilutive awards, treasury method)
consistently for market cap, enterprise value, and every per-share value in the report, the
comps row for the company, and the model. Historical multiples use year-end diluted shares.
State the share count once with its source.

---

## Sections (in order)

### 1. Company Overview (1.5 to 2.5 pages)
- **History:** only what matters for the thesis (prior cycles, management track record,
  transformational deals).
- **Business model:** what they sell, to whom, how they get paid, why customers stay.
- **Revenue and cost structure:** segment revenue and margin table (last 3 to 5 fiscal
  years), key revenue drivers (price x volume, units, ARPU, AUM x fee rate, loans x yield),
  fixed vs variable cost base, customer concentration.
- **Management and capital allocation:** CEO/CFO tenure, incentive plan metrics from the
  proxy, buybacks, M&A record, insider ownership and recent insider transactions.
- **Recent developments:** last 12 months of deals, guidance changes, restructurings.
- Chart: segment revenue mix over time.

### 2. Industry Overview (1.5 to 2 pages)
- Market size and growth, with sources. Distinguish TAM claims by management from
  third-party estimates.
- 2 to 4 trends that bear on the thesis. Skip trends that don't.
- **Competitive landscape:** a peer table (market cap, growth, margins, valuation) and an
  honest read of the company's position. Name competitors' recent moves.
- Geographic footprint and regulation only if relevant.

### 3. Investment Theses (4 to 6 pages, the core of the report)
2 or 3 theses. Each one:
- **Headline:** a falsifiable claim about a mispricing. Good: "Market underestimates the
  margin uplift from the Henkel integration, which we expect to add 150 bp to segment
  margin by FY27." Bad: "Strong margin outlook."
- **What the market believes:** cite consensus estimates, valuation multiples, sell-side
  framing, or price action that shows the current view.
- **Why it is wrong:** the evidence. Filings, transcript excerpts, unit economics,
  historical analogs, alternative data, peer comparisons. At least one chart or table.
- **What it is worth:** link the thesis to a specific model assumption and its dollar or
  per-share impact on the target.
- **Signposts:** 2 to 3 observable KPIs, with the level that confirms or breaks the
  thesis and when it will be reported. These go into the ledger for `/monitor`.

### 4. Catalyst Pathway (half page)
Use the section heading only; do not repeat it as a table caption.
A dated table of events inside 6 to 18 months (earnings dates, product launches, deal
closes, regulatory decisions, index changes, investor days) and what each one should
show if we are right.

### 5. Risks and Mitigants (1 page)
3 to 5 risks, ordered by how much they would hurt the thesis. Each one: what happens, rough
probability, per-share impact, and our rebuttal or the signpost that would make us change
the rating. The first risk must be the strongest argument from the red-team review.

### 6. Valuation (2 to 3 pages)
Follow `templates/model_spec.md`. Show in the report:
- Revenue build summary and key assumptions table (base case), with consensus side by side.
- DCF summary: unlevered FCF, WACC build, terminal value by both Gordon growth and exit
  multiple, implied price from each.
- Sensitivity tables: WACC vs terminal growth, WACC vs exit multiple.
- Trading comps: 5 to 8 peers, EV/Sales, EV/EBITDA, P/E (NTM), growth and margin columns.
- Bull / base / bear: value, probability, defining assumptions; probability-weighted target.
  **Do not stack every adverse (or favorable) assumption in one scenario** unless the report
  shows why they would occur together (a historical episode where they did, or a causal
  link). Show a short build-up table: the bear (and bull) value with each assumption applied
  one at a time to the base case, then combined.
- **Beta:** show both estimates. If they differ by more than 50%, the WACC section states
  which one is used and why it is more credible (or why a blend is justified). No silent averaging.
- **Rating basis:** show the probability-weighted value today, the mispricing today (value
  today / price - 1, after FX cost for US names bought with CAD), and the 12-month target
  and expected total return, labeled as display only. The rating follows mispricing today.
- **Rating sensitivity table (required):** the rating and mispricing today (after FX) across
  a grid of bear values today (at least 5 levels, e.g. 0.5x to 1.5x the modeled bear) and
  bull/base/bear probability sets (at least 5, e.g. 30/50/20 to 10/50/40). The grid lives in
  the model (Scenarios tab) with live formulas. If the rating flips anywhere in the grid,
  the Investment Overview must say so in one sentence (which way, and at what bear value or
  probability), and conviction must be Low.
- A football-field chart of the valuation ranges with the current price marked.
- Financials (banks, insurers, BDCs, REITs, asset managers): replace the DCF with the right
  method (DDM, P/B vs ROE, NAV, P/FFO, fee-related earnings) as the samples did.
- Miners (producing gold and precious-metal companies): NAV from the technical reports, P/NAV vs
  peers and a gold price sensitivity with the gold price at which the rating changes, per the
  Miners section of `templates/model_spec.md`. No standard DCF.

### 7. Conclusion (1 paragraph)
Restate the rating, target, the core reason, and the single signpost to watch first.
Close by returning to the idea in the opening sentence of the Investment Overview.

### 8. Appendix
Summary income statement, balance sheet, and cash flow (historical and projected).

### 9. Sources
Numbered list. Filings by form type and date, datasets by provider and table, articles by
outlet, title, date, and URL. In-text citations use bracketed numbers [3].

- **Prefer primary sources:** the company's filings and releases, regulators and government
  statistics, exchanges, the counterparty's own filings. Use a secondary source only when no
  primary one exists, and say so.
- **Never cite Wikipedia.** Find the primary source it relies on, or drop the claim.
- **Label interested parties in the text.** A source with a stake in the conclusion (unions,
  trade associations, activists, short sellers, competitors' promotional statements, paid
  research) is named as such where it is used, e.g. "according to the pilots' union
  organizing committee, an interested party".
- **Consensus claims need dated evidence.** Any statement about when consensus or targets
  changed, how many analysts, or what the sell side assumes must cite a dated snapshot or
  dated publication. If there is none, remove the claim.

### 9b. Desk files
A separate, unnumbered list after Sources: the model, red-team and fact-check reviews, and
desk caches or calculations (e.g. estimate snapshots, correlation files). These are never
given bracketed numbers or cited as sources; refer to them by name, e.g. "(desk file:
red_team.md)". The underlying data provider is cited instead.

### 10. Disclaimer (fixed text)
"This report was produced by an automated research process for the author's personal
use. It is not investment advice, an offer, or a solicitation. Figures may contain errors.
The author may hold positions in the securities discussed."

---

## Charts

Every chart: a title that states the takeaway ("Gross margin has expanded 600 bp since
FY21"), labeled axes with units, a source line underneath, the accent color plus greys,
no 3D, no default matplotlib styling. Target 6 to 10 charts per report.

## Lessons from the samples

What they did well (do this):
- A clear contrarian frame in the first paragraph ("the market is valuing X as Y when it is Z").
- Using history as evidence (a company's behavior in the last cycle).
- Short management quotes from earnings calls, compared across quarters, to show
  shifting guidance.
- Risks answered point by point instead of listed.
- The right valuation method for the business (DDM for a BDC, NII build for a bank).
- A catalyst timeline.

Errors that appear in the samples (never do this):
- Sidebar fields copied from another company (wrong sector, wrong revenue).
- Exchange name typos ("NASAQ").
- A rating that contradicts the stated upside (e.g. "Hold" with the target far below
  price and no explanation).
- Price targets "realized over the next 5 years" in a 12-month framework.
- Unsourced market sizes and growth rates.
- Sentences cut off mid-thought, duplicated paragraphs, numbered lists with miscounted items.
- Valuation tables pasted as unreadable screenshots. Render tables as real HTML tables
  at a readable size, with the full model in `model.xlsx`.

## QA checklist (all must pass before a report is final)

- [ ] Rating matches the threshold rules in RESEARCH_DESK_RULES.md applied to mispricing today (value
      today / price - 1, after FX); expected total return is computed from the stated
      target, price, and dividend and labeled display only.
- [ ] Every sidebar field matches `sources.json` and refers to this company.
- [ ] Price target in the overview, sidebar, valuation section, conclusion, and ledger
      row are identical.
- [ ] Every number in the text has a citation or traces to the model.
- [ ] Every quote has a date and source and was found verbatim.
- [ ] Each thesis has signposts with thresholds and dates.
- [ ] Catalyst dates fall within 18 months and are confirmed or labeled "expected".
- [ ] Red-team and fact-checker reviews are saved in `review.md` and resolved.
- [ ] No em dashes, no placeholder text, no "TBD", no broken charts. Spell-checked.
- [ ] No heading repeats another heading or a table caption (e.g. "Catalyst Pathway" twice).
- [ ] Every sidebar value fits on one line; derivations are in footnotes.
- [ ] Diluted shares used for market cap, EV and all per-share values.
- [ ] Rating sensitivity table present; if the rating flips in the grid, the overview says so
      and conviction is Low.
- [ ] No scenario stacks every adverse or favorable assumption without stated justification.
- [ ] No Wikipedia citations; interested-party sources labeled in the text; consensus timing
      or composition claims carry dated evidence.
- [ ] Desk files listed separately, never as numbered sources.
- [ ] The PDF was opened and every page viewed as an image before delivery.
