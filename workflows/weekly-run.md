---
name: weekly-run
description: The weekly deep cycle - screen for new ideas, research the top name, score the track record, and update the model portfolio. Runs weekly on Sunday before /morning-brief; use directly when asked to "run the deep cycle".
---

# /weekly-run (deep cycle)

Runs unattended, every Sunday from 03:00 Chicago, started by `scripts/jobs/weekly.py` (launchd). Follow "When
running unattended" in RESEARCH_DESK_RULES.md. The job calls this skill in two parts so the brief is never late:

- **Part A** (steps 1, 2, 4, 5, 6 below, plus `/monitor` on every active pick and model-portfolio name first):
  no new report. Write `runs/YYYY-MM-DD/deep_cycle.md` for the brief.
- **Part B** is a separate `/research TICKER` call. The job picks the next name from the latest
  `ideas/*/shortlist_priorities.csv` with priority 4 or higher that has no ledger row in the last 90 days. If no
  name qualifies, the report is skipped and the reason goes to the brief. If the report is not done by the 06:10
  brief cutoff, the brief says so and the job emails the report separately when it finishes.

The status of both parts is in `runs/YYYY-MM-DD/status.json` (written by the job).

1. **Preflight.** Check that `.env` keys load, the data sources respond, and WRDS connects
   (if it does not, note it for Desk notes and continue on free sources).
2. **/screen.**
3. **/research** runs as Part B (see above), on at most `settings.schedule.reports_per_deep_cycle` names (1),
   and only for a shortlisted name with priority 4 or higher (`/screen` writes priorities to
   `shortlist_priorities.csv`, columns include `ticker` and `priority`).
4. **Model portfolio.** Re-rank current members and new Buys by mispricing today (after FX
   cost for US names bought with CAD) and conviction. Apply the cap, sector limit, weight
   cap, and replacement hurdle. Write `data/model_portfolio.csv` (ticker, weight,
   suggested account, listing, date added, reason) and log any change as a ledger row
   with `portfolio_action` = Add / Remove / Reweight. Changes are proposals for the user.
5. **/scorecard.**
6. Write `runs/YYYY-MM-DD/deep_cycle.md` (internal notes: what ran, what failed, what changed)
   for the brief to summarize.
7. If the project is a git repository, commit outputs: "Deep cycle YYYY-MM-DD".
