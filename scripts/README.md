# Desk tooling

Run everything with the project virtualenv: `.venv/bin/python -m scripts.<module>`.

| Module | Job |
|---|---|
| `config.py` | settings.yaml / themes.yaml / .env loader and project paths |
| `cache.py` | dated cache in `data/cache/<source>/<date>/`; every external pull goes through it |
| `sources.py` | `SourceLog`: the per-report `sources.json` (sources + facts, family-tagged) |
| `fetch_edgar.py` | SEC EDGAR: tickers, submissions, XBRL companyfacts/frames (US GAAP and IFRS 40-F filers), filing documents. 8 req/s |
| `fetch_market.py` | yfinance prices, info, statements, 52-week range, yields, correlations, beta, USD/CAD. Paced, with backoff and a circuit breaker for Yahoo throttling |
| `fetch_macro.py` | FRED (US 10y, spreads), Bank of Canada Valet (GoC 10y, USD/CAD), Damodaran ERP and industry betas |
| `fetch_api.py` | free API tier (FMP or Alpha Vantage) with a daily call budget; returns None without a key |
| `fetch_academic.py` | WRDS / Dewey (gated by `data.academic_sources`), Harvard Dataverse search |
| `fetch_ir.py` | Canadian filings from company IR sites (refuses SEDAR+ URLs) |
| `validate.py` | cross-source checks: price (needs API key), shares and LTM revenue (vs SEC) |
| `sic.py` | SEC SIC code to sector; EDGAR location code to country |
| `universe.py` | mandate universe -> `data/universe/YYYY-MM-DD.csv` (US classified from SEC, TSX from yfinance) |
| `screen.py` | growth / value / thematic / setup scores -> `_scores.csv`, `ideas/DATE/shortlist.csv`, facts per idea |
| `ratings.py` | rating thresholds, FX drag, account placement, model portfolio construction |
| `ledger.py` | append-only `data/picks_ledger.csv` writer (verifies old rows are untouched) |
| `spec_builder.py` | drafts a model spec from filings and market data, logging every input in sources.json |
| `model_writer.py` | `model.xlsx` per model_spec.md with live formulas and a parallel scenario engine |
| `recalc.py` | recalculates the workbook (LibreOffice if installed, else `formulas`), checks errors and Cover checks |
| `charts.py` | house-style matplotlib charts (SVG + PNG) |
| `report_render.py` | report HTML from `templates/report.html.j2`, PDF via WeasyPrint or headless Chrome, page PNGs, lint |
| `research_kit.py` | sidebar facts from model + sources; ledger row builder |
| `brief_render.py` | brief markdown -> phone-friendly HTML, word-count and style lint |
| `notify.py` | delivery by Gmail SMTP or ntfy (`NOTIFY_METHOD` in .env) |
| `selftest.py` | end-to-end smoke test on one US and one TSX name |

Tests: `.venv/bin/python -m pytest tests -q`.

Known limits
- No second free price source without an API key (Stooq and Nasdaq block automated access);
  prices are labeled single-source until `FMP_API_KEY` is set.
- WeasyPrint needs `brew install pango`; Chrome is used meanwhile.
- LibreOffice is not installed; `formulas` recalculates the model (tested against hand math).
- TSX universe = S&P/TSX Composite constituents (Wikipedia); non-index TSX names are a gap.
