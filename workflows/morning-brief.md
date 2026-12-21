---
name: morning-brief
description: The weekly Sunday "morning newspaper" for the user - a readable brief on their picks, markets, and new ideas for the past week, ready by breakfast. Runs weekly after the deep cycle. Use for the scheduled run or when asked for "the brief" or "what's new".
---

# /morning-brief

Runs unattended (see RESEARCH_DESK_RULES.md), started by `scripts/jobs/weekly.py` at the 06:10 brief cutoff after the deep
cycle. Must be written by `settings.schedule.brief_ready_by_local`; the job sends it.

## 1. Do the work
1. Read `runs/YYYY-MM-DD/status.json` and `runs/YYYY-MM-DD/deep_cycle.md` (monitor, screen, scorecard and model
   portfolio results from this morning's deep cycle). Do not re-run the deep cycle. If Part A did not finish, run a
   quick price check on active picks and say so under Desk notes.
2. This week's report (`status.json` > `report`): if done, include it under New on the desk; if `skipped`, say so
   and why (no shortlisted name with priority 4 or higher); if still in progress, say it will follow by separate
   email.
3. Pull the market backdrop for the past week (since the last brief): S&P 500, S&P/TSX, IJH, XIC, US 10-year,
   GoC 10-year, WTI, gold, USD/CAD. Note the 1 to 3 macro stories that matter for the
   holdings, and skip the rest.

## 2. Write the brief: `briefs/YYYY-MM-DD.md` and a rendered `briefs/YYYY-MM-DD.html`

Audience: the user, reading on their phone at Sunday breakfast. The brief covers the full week.
**Hard limit: `schedule.brief_words.quiet` (900) words** on a quiet week,
`schedule.brief_words.news` (1,200) when there is real news. Check with
`python -m scripts.brief_render briefs/YYYY-MM-DD.md [--news]`. Plain English, short paragraphs, no jargon without a
3-word explanation, no em dashes. Newspaper tone: lead with what changed.

Layout, in this order (skip any section with nothing in it, never pad):

**Headline.** One sentence. The single most important thing since the last brief. On a
quiet week say so: "Quiet week: no action needed."

**Do you need to act?** Yes or No. If yes, at most 3 bullets, each with the action
(e.g. "Consider trimming X: target hit"), the reason in one line, and the account and
listing it concerns. The desk never trades; this only flags decisions for the user.

**Your portfolio.** A compact table: ticker, rating, price, change since last brief,
return since rating (CAD), target, upside left. Change is over the week. Then 1 to 2 sentences per name that had
news, and nothing for names that did not.

**This week.** Alerts sent during the week (with follow-ups), earnings, filings, signposts confirmed or broken, catalysts
that played out. One short paragraph per event.

**Markets in 60 seconds.** 3 to 4 sentences on the backdrop, tied to the holdings.

**On deck.** Dated list of the next 7 days (through next Sunday's brief): earnings, catalysts, signpost reports,
ex-dividend dates for holdings, and the date of the next brief.

**New on the desk.** Each new report: rating, target, the
one-sentence thesis, whether it would enter the model portfolio and what it would
replace, suggested account and listing, link to the PDF. Then the top 3 screen ideas,
one line each.

**Track record.** Model portfolio return vs a 50/50 IJH/XIC
blend since inception, in CAD, plus hit rate. One line.

**Desk notes.** Anything that needs the user outside the market: documents to download
manually, data sources that failed, choices made without asking.

## 3. Deliver
- Render `briefs/YYYY-MM-DD.html` with `python -m scripts.brief_render briefs/YYYY-MM-DD.md [--news]`.
- Do not send it in a scheduled run: `scripts/jobs/weekly.py` emails it. (When the user asks for a brief by hand,
  run `settings.notify.command` with the HTML path.)
- If the project is a git repository, commit the brief.
- Read the brief once as the user would. Cut anything they could skip without losing
  information. Check the word count.
