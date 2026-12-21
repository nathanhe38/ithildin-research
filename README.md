# Ithildin Research

An AI equity research pipeline that finds, models and writes up mispriced US and Canadian
mid-cap stocks, then argues against its own conclusions before anything is published.

Built in Python by Nathan He (University of Chicago, Economics and Computer Science), using
an AI coding agent as the research analyst and plain Python for everything that must be exact.

**Sample output:** [Wesdome Gold Mines (TSX: WDO), Sell initiation, 10 pages](samples/Wesdome_Gold_Initiation.pdf)

## What it does

1. **Screen.** Builds a universe of NYSE, Nasdaq and TSX stocks with market caps from USD 2B to 10B,
   then scores them on growth/quality, value and thematic screens (`scripts/universe.py`, `scripts/screen.py`).
2. **Gather and source.** Pulls SEC EDGAR filings (XBRL), market data, FRED and Bank of Canada
   rates, and Damodaran industry data. Every figure is logged with its source in `sources.json`
   (`scripts/fetch_*.py`, `scripts/sources.py`).
3. **Model.** Writes an Excel workbook with live formulas: DCF or NAV (for miners), bull, base and
   bear scenarios, WACC with an explicit beta rule, and a parallel Python engine that checks the
   workbook's numbers (`scripts/model_writer.py`, `scripts/nav_model.py`, `scripts/recalc.py`).
4. **Rate.** Rates on *mispricing today*: probability-weighted value per share against the current price,
   net of FX costs. A Buy or Sell also needs a stated variant view and a dated catalyst (`scripts/ratings.py`).
5. **Challenge.** A **red-team agent** writes the strongest opposite case, and a **fact-checker agent**
   traces every number back to a logged source (`agents/`).
6. **Publish and track.** Renders a cited HTML/PDF report (`scripts/report_render.py`) and records the
   call in an append-only ledger that is scored against the market over time (`scripts/ledger.py`).

Scheduled jobs (`scripts/jobs/`) run a weekly cycle and a market-hours event watch that only
alerts on large moves or major events.

## Repository layout

| Path | Contents |
|---|---|
| `RESEARCH_DESK_RULES.md` | Operating rules for the research agent: sourcing, ratings, mandate, schedule |
| `agents/` | Red-team and fact-checker reviewer instructions |
| `workflows/` | Step-by-step procedures: screen, research, monitor, scorecard, weekly run, brief, event watch |
| `scripts/` | Python tooling (see `scripts/README.md`) |
| `templates/` | Report and model specifications, HTML/CSS report template |
| `config/` | Mandate and rating thresholds (`settings.yaml`), themes, agent permission allow-list |
| `tests/` | Unit tests for the model and rating rules |
| `samples/` | Example report |

## Guardrails

- Never trades and never logs into a brokerage. It produces research only.
- No number without a source, no invented quotes, and every price is date-stamped.
- The ledger is append-only, so past calls can't be edited after the fact.
- The agent's tool permissions are an explicit allow-list (`config/agent_permissions.json`).

## Running it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # add free API keys (FRED, FMP or Alpha Vantage)
.venv/bin/python -m pytest tests -q
```

See `SETUP.md` for the full setup. Personal holdings, API keys, cached data and generated runs are
not included in this repository.

*Not investment advice. Reports are produced by an automated process for the author's personal use.*
