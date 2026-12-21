---
name: monitor
description: Daily check on every active pick: prices, news, filings, earnings, and thesis signposts. Use for the daily automated run or when asked "how are my picks doing" or "check TICKER after earnings".
---

# /monitor

For every ticker with an active rating in `data/picks_ledger.csv` (latest row per ticker
is not "Closed"):

1. **Price check.** Pull the latest close. Flag a move of more than 2.5 standard deviations
   of its 60-day daily returns, or a price crossing the target, or a 20% drawdown from the
   rating price.
2. **Events.** Check for new filings (EDGAR, company IR), earnings releases, guidance
   changes, M&A, management changes, and major news since the last run.
3. **Signposts.** When an event reports a signpost KPI from the ledger, compare it to the
   threshold and mark it Confirmed, Broken, or Mixed, with the source.
4. **Catalysts.** Mark catalysts that occurred and whether they played out as expected.
   Add newly announced dates.
5. **Write** `reports/TICKER/monitor_log.md` (append a dated entry, even if nothing changed:
   "No material change").

**Escalation.** If any signpost is Broken, a flag from step 1 fires without an obvious
cause, or the thesis depends on something that changed: write a short re-underwriting note
(1 page) in a new dated folder under the ticker, update the model inputs that changed,
and decide: reaffirm, change target, change rating, or close. Changes go in as a new
ledger row with the reason. Do not edit old rows.

Every escalation leads the next brief under "Do you need to act?". If `/event-watch` already
sent an alert for the event, the brief follows up with the full re-underwriting result.

Also include the core ETFs from `config/holdings.csv` in the price check (no thesis
work, just price, distributions, and any fund news), so the brief can show the whole picture.
