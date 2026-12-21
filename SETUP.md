# Setup

## 1. Put the folder in place
1. Unzip `equity-research/` somewhere permanent, e.g. `~/equity-research`.
2. Copy your five sample reports into `references/`. RESEARCH_DESK_RULES.md treats them as a style
   reference only.
3. `cd ~/equity-research && git init` (the desk commits its own outputs).

## 2. Fill in the TODOs
- `config/settings.yaml`
  - `owner.sec_user_agent`: your name and a real email (SEC requires it).
  - `account_map.account_a`: confirm it is a taxable (non-registered) account.
  - `accounts`: TFSA and RRSP contribution room, your broker's real CAD/USD conversion
    cost, and whether you keep USD cash.
  - `notify.command`: how you want briefs and alerts delivered (see step 5).
  - `data.academic_sources`: leave as `research_only` until you've read the WRDS and Dewey terms.
- `config/holdings.csv`: change `combined` to `tfsa`, `rrsp`, or `non_registered` for
  each ETF line (split a line if one ETF sits in two accounts). Update it whenever you
  trade. The desk never sees your brokerage directly.
- `config/themes.yaml`: edit the themes to the ones you care about.

## 3. Keys
Copy `.env.example` to `.env` and add your keys: FMP (or Alpha Vantage) free tier, a free
FRED API key, your WRDS username, and Dewey if you have API access. Never commit `.env`.

## 4. First session (interactive)
Open Claude Code in the folder and paste:

> Read RESEARCH_DESK_RULES.md, both templates, and every skill. Then build the tooling in `scripts/`:
> cached data fetchers for each source, the universe and screen builder, the Excel model
> writer, chart helpers, the HTML/PDF report renderer, the brief renderer, and
> `scripts/notify.py`. Install `requirements.txt`. Test each piece on one US name and one
> TSX name you can check by hand, and show me the results. Then run `/research` on one
> stock of my choice as a trial, and show me the PDF before we automate anything.

Read the trial report closely against the samples. Tell Claude what to change, and have
it update the templates (not just the one report). Do 2 or 3 trial reports before
trusting the automation.

## 5. Delivery (`notify.command`)
Ask Claude Code to build one of these into `scripts/notify.py`:
- **Email:** sends the brief's HTML to your inbox through Gmail SMTP with an app password.
- **Phone push:** a free push service like ntfy, so alerts reach your phone and the
  brief arrives as a link.

## 6. Schedule
Claude Code runs headless with `claude -p "<prompt>"`. Check the current Claude Code docs
for the exact flags that pre-approve the tools the desk needs (file edits, Bash, web
search). Prefer a narrow allow-list over skipping permissions entirely.

Example crontab (times are Chicago time; your computer must be awake and online):

```
CRON_TZ=America/Chicago
# Morning brief every other day, 5:30 am (ready well before breakfast)
30 5 */2 * *   cd ~/equity-research && claude -p "/morning-brief" >> logs/brief.log 2>&1
# Event watch every 2 hours in US market hours, weekdays
30 8-14/2 * * 1-5   cd ~/equity-research && claude -p "/event-watch" >> logs/watch.log 2>&1
```

Notes:
- `*/2` in the day field means odd-numbered days, so at the end of a 31-day month you'll
  get briefs two days in a row. That's harmless.
- On a Mac, a laptop that is asleep at 5:30 skips the run. Either set the Mac to wake
  before then (System Settings > Battery/Energy schedule) or run the jobs on an always-on
  machine or a GitHub Actions schedule with the Claude Code GitHub Action.
- A deep-cycle brief (screen + a full report) takes much longer than a normal one. If
  it runs past breakfast, start the job earlier.

## 7. What you'll see
- Every other morning: `briefs/YYYY-MM-DD` in your inbox or on your phone, under 600 words.
- Occasionally: a short alert when something big happens to a pick.
- Weekly (inside a brief): one new initiation report (PDF plus Excel model), the screen
  shortlist, model portfolio changes, and the track record.
- Everything is in the folder and in git history, so you can see how each call aged.

## Caveats
- The desk is a research assistant, not an advisor. It will be wrong, sometimes
  confidently. The scorecard exists so you can see how often.
- Account placement rules are general information about withholding and registered
  accounts, not tax advice. Check anything consequential with your broker or a tax
  professional.
- Free data breaks. The desk is told to cross-check, but read the sources on any pick
  before you put money in.
