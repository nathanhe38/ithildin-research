---
name: scorecard
description: Mark every rating in the picks ledger to market and score the track record against benchmarks. Use weekly, or when asked how the research has performed or whether the process is working.
---

# /scorecard

## The ledger: `data/picks_ledger.csv` (append-only)

Columns:
`row_id, date, ticker, exchange, currency, action (Initiate|Reaffirm|Change|Close),
rating, conviction, style, price_at_rating, price_target, bull_value, base_value,
bear_value, bull_prob, base_prob, bear_prob, expected_return (12-month, display; from 2026-11-16 the
rating basis "mispricing today" is recorded at the start of `reason`), signposts (JSON list of
{kpi, threshold, due}), catalysts (JSON list of {event, date}), benchmark, report_path,
reason`

## Scoring (write `data/scorecard.md` and `data/scorecard.csv`)

For each rating row, compute total return (with dividends, in local currency) from the
rating date to today, and the same for its benchmark (settings.yaml: US mid caps vs the
S&P MidCap 400 ETF, Canadian names vs the S&P/TSX Composite ETF). Excess return = stock
minus benchmark. For Sell ratings, score the inverse.

Report:
- **Hit rate:** share of Buys that beat their benchmark, share of Sells that lagged it,
  at 3, 6, 12, and 18 months.
- **Average excess return** by rating, by style, by conviction, by country.
- **Target accuracy:** for ratings at least 12 months old, actual price vs target, and
  whether the price ended inside the bear-to-bull range (it should about 80% of the time;
  if it is much lower, the scenario ranges are too narrow).
- **Calibration:** do High-conviction calls outperform Medium and Low? If not, say so.
- **Signpost record:** share of signposts Confirmed vs Broken, and how often a Broken
  signpost preceded underperformance.
- **Lessons:** 3 bullets on what the record suggests changing (screen weights,
  probabilities, sectors to avoid). Propose changes; do not apply them. The user decides.

Be blunt. With fewer than 20 closed calls, say the sample is too small to conclude
anything, and still show the numbers.

Score the **model portfolio** as a whole too: time-weighted return in CAD since
inception vs a 50/50 blend of the two benchmarks, plus its volatility and worst drawdown.

If `config/holdings.csv` exists, add a separate section: the user's actual positions vs the
desk's current ratings, flagging any holding the desk rates Sell and any concentration
above the settings limit.
