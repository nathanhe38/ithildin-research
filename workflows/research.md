---
name: research
description: Write a full initiation report, Excel model, and ledger entry for one ticker. Use when asked to research, initiate on, or value a specific stock, e.g. "/research SHW" or "/research ATS.TO".
---

# /research TICKER

Produce a final initiation report for `$ARGUMENTS` that meets `templates/report_spec.md`
and `templates/model_spec.md`. Work in `reports/TICKER/YYYY-MM-DD/`.

## 0. Gate checks (stop early if the stock does not belong)
- Confirm the listing (exchange, ticker, currency) and that it fits the mandate in
  settings.yaml (size, liquidity, exclusions). If not, write a 3-line note in the folder
  explaining why and stop, unless the user invoked this directly, in which case continue and
  flag the mandate breach on the cover.
- If the ticker already has an active rating in the ledger from the last 90 days, run an
  update instead: re-check theses and signposts, and only issue a new rating row if the
  rating or target changes.

## 1. Gather (save everything raw to `data/cache/`, log every item in `sources.json`)
- Latest 10-K/annual report, last 4 quarterly filings, latest proxy (or management
  information circular for Canada), recent 8-Ks/material change reports, investor day decks.
- Last 4 to 8 earnings call transcripts if available. Track how guidance and management
  language changed quarter to quarter.
- XBRL financials (or filing tables) for 5 years plus LTM.
- Prices (2 years daily for the company, peers, and benchmark), shares, dividends.
- Consensus estimates and price targets (I/B/E/S if allowed by settings, else the API).
- Peer set: 5 to 8 companies, chosen by business model, not just by SIC code.
  Peers without a consensus estimate come back with `ntm_growth: None` and `basis: "LTM"`: show their growth as
  n/a, label their multiples trailing, and say which peers are on which basis in the table note.
- Industry data and news from the last 12 months (web search). Prefer primary sources:
  trade associations, government statistics, competitor filings.
- Alternative data from Dewey where it bears on a thesis (allowed per settings).
- Short interest, insider transactions, institutional ownership changes.

`sources.json` entry format:
`{"id": 12, "family": "edgar|sedar_ir|yfinance|api|wrds|dewey|dataverse|fred|web",
  "title": "...", "date": "YYYY-MM-DD", "url_or_table": "...", "used_for": ["sidebar.shares", "thesis2"]}`

- For US names: dividend yield (for account placement), whether a CDR exists, and the
  USD/CAD rate used.
- **Canadian names that do not file on EDGAR:** confirm on EDGAR (submissions API) that there
  are no 40-F/6-K/10-K filings. Get the annual report, MD&A, AIF, circular and technical
  reports from the company's own document host (the IR page itself may sit behind a bot check;
  never bypass it, search for the direct PDF links instead). SEDAR+ and SEDI both block
  automated access: do not script them. List anything only on SEDAR+ (often the AIF, the
  current circular and full NI 43-101 reports) and the SEDI insider lookup under Desk notes
  for the user, and label any insider aggregator as unverified against SEDI.
- **Miners:** use the NAV method in `templates/model_spec.md` (Miners), built with
  `scripts/nav_model.py`.

## 2. Understand before forming a view
Write `notes.md` (working file, not published):
- How the company makes money, in 5 bullet points a smart non-expert would follow.
- The 3 to 5 numbers that drive the stock.
- What the market is pricing in: reverse-engineer the growth and margins implied by the
  current price (reverse DCF), and summarize consensus and sell-side framing.
- Where you might disagree, and what evidence would prove you wrong.

If you cannot find a credible variant view after this step, do not force one. Build the
model, rate it Hold, keep the report shorter, and say plainly that the stock looks fairly
priced.

## 3. Model
Build `model.xlsx` per model_spec.md. Base case reflects your theses; bull and bear are
genuinely different worlds, not +/-10% tweaks. Recalculate and pass all checks.
- **No stacked scenarios.** Do not put every adverse (or favorable) assumption into one
  scenario unless you can show they occur together (a past episode, or a causal link) and
  say so in the report. Run `research_kit.scenario_buildup()` to value each bear and bull
  assumption alone, and show that table in Valuation.
- **Rating sensitivity.** The model's Scenarios tab carries a live grid of rating and
  mispricing today (the rating basis, RESEARCH_DESK_RULES.md) across bear values and probability sets
  (`research_kit.rating_sensitivity()` reads it). If the rating flips anywhere in the grid,
  conviction is Low and the Investment Overview says so in one sentence.
- **Diluted shares** for market cap, EV and every per-share value, in the model, sidebar,
  comps row and text.

## 4. Draft
Write `report.html` following report_spec.md section by section, then render charts to
`charts/` and the PDF to `report.pdf`.
- Sidebar values one line each (`display` <= 20 characters); derivations go in the fact's
  `footnote`, which renders as a lettered note under the sidebar.
- Sources: primary first, never Wikipedia (`SourceLog.add` refuses it), interested parties
  labeled in the text, consensus timing/composition claims only with dated evidence.
- Register the model, reviews and desk caches with `SourceLog.add_desk()`; they render in
  the "Desk files" list and are referred to by name, never by a bracketed number.

## 5. Independent review (required)
- Launch the `red-team` agent with only `report.html`, `model.xlsx`, and `sources.json`
  (not `notes.md`). It returns the strongest case against the rating.
- Launch the `fact-checker` agent with the same files. It returns every mismatch. Tell it
  to also check: Wikipedia citations, unlabeled interested-party sources, undated consensus
  claims, sidebar one-line format, diluted-share consistency, repeated headings, and that
  the rating sensitivity grid matches the overview and conviction.
- Run them in parallel. Save both outputs to `review.md`.
- Fix every factual error. For each red-team point, either change the view (rating,
  target, probabilities) or rebut it in Risks and Mitigants. Record what you did for
  each point in `review.md`.

## 6. Finalize
- Re-render the PDF. View every page as an image and fix layout problems (overflowing
  tables, orphaned headings, cut-off charts).
- Run the QA checklist at the bottom of report_spec.md (`python -m scripts.qa <folder>`
  covers the mechanical items). Record pass/fail in `review.md`.
- Append one row to `data/picks_ledger.csv` (see the scorecard skill for columns),
  including the signposts and catalyst dates.
- Write a 5-line summary for the brief to `summary.md`: rating, target, return,
  conviction, the one-sentence thesis, the first signpost to watch, plus: whether it
  enters the model portfolio and what it replaces, the suggested account and listing,
  and its 60-day correlation with the user's core ETFs.
