---
name: screen
description: Build the US and Canadian mid-cap universe, run the growth/quality, value, and thematic screens, and write short idea briefs for the top candidates. Use for weekly idea generation or when asked "find me new ideas".
---

# /screen

Output: `data/universe/YYYY-MM-DD.csv`, `ideas/YYYY-MM-DD/` (one brief per idea plus
`shortlist.md`).

## 1. Universe
- All common stocks on NYSE, Nasdaq, and TSX with market cap inside the settings range
  (USD; convert CAD at the day's rate), price above the floor, and 3-month average daily
  dollar volume above the liquidity floor.
- Apply exclusions from settings.yaml. Drop names rated in the ledger within the last
  90 days (they are handled by /monitor).
- Pull fundamentals once per week and cache them. Compustat if allowed, else XBRL and the API.

## 2. Screens (score each name 0 to 100 within its sector, then combine)

**Growth / quality**
- 3-year revenue CAGR and NTM revenue growth estimate
- Gross and operating margin trend (expanding scores higher)
- ROIC vs estimated WACC; FCF conversion (FCF / net income)
- Net debt / EBITDA below the settings cap
- Upward EPS estimate revisions over 3 months (I/B/E/S or API)

**Value**
- EV/EBIT, FCF yield, P/E vs own 5-year history and vs sector median
- Value-trap filter: Piotroski F-score at least 6, no revenue decline 2 years running,
  interest coverage above 3x
- Insider buying in the last 6 months adds points

**Thematic**
- For each theme in `config/themes.yaml`, find companies whose latest 10-K/annual report
  business and MD&A sections match the theme keywords, then estimate the share of revenue
  exposed to the theme. Count only names where exposure is at least the theme's minimum.
- Penalize names whose valuation already sits in the top decile of their theme.

**Setup for a 6 to 18 month horizon (applies to all styles)**
- A known catalyst inside 18 months (from filings, guidance, event calendars)
- Under-coverage: fewer analysts than the size-peer median adds points
- Price relative to 200-day average and short interest, for context only (not a score driver)

Composite score = max of the three style scores, plus the setup score. Record which
style triggered.

## 3. Shortlist and briefs
- Take the top 15 by composite score, with at most 3 per sector and at least 3 Canadian
  names if 3 qualify.
- For each, write a one-page brief (`ideas/YYYY-MM-DD/TICKER.md`): what the company does,
  why it screened, the possible variant view in one sentence, the likely catalyst, the
  biggest red flag, and a "Research next?" verdict with a 1 to 5 priority. Also write
  `ideas/YYYY-MM-DD/shortlist_priorities.csv` (rank, ticker as in the ledger e.g. `OTEX.TO`, name, sector, style,
  composite, mcap_usd_bn, priority, why, red_flag, researched). The weekly job reads it: only priority 4 or higher
  gets a report.
- Spend a few web searches per brief, not a full report. Be skeptical: many screen hits
  are cheap for good reasons. Say so when that is the case.
- `shortlist.md`: the ranked list as a table, plus the top `settings.schedule.reports_per_deep_cycle`
  names recommended for full /research, with reasons.
