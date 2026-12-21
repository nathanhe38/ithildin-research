---
name: event-watch
description: Lightweight check every few hours during market hours for big events on active picks. Silent unless an alert threshold in settings.yaml is crossed, then sends a short alert. Use for the scheduled watch job only.
---

# /event-watch

This job is supposed to be silent almost every time. Keep it cheap: no web research
unless something trips.

1. For each active pick and model-portfolio name, pull the latest price and check the
   `alerts` thresholds in settings.yaml (one-day move in sigma and absolute terms,
   drawdown from rating price, target hit).
2. Check for new filings since the last watch (EDGAR for US and cross-listed names,
   company IR news pages for Canadian names) and headlines matching `alerts.events`.
3. If nothing trips: append one line to `logs/event_watch_checks.log` and stop. No message.
4. If something trips:
   - Spend up to 5 searches finding out why.
   - Write `alerts/YYYY-MM-DD-HHMM-TICKER.md`, under 150 words: what happened, the likely
     cause, what it means for the thesis (signpost hit or broken?), and whether the user
     should look before the next brief. Never suggest acting on a price move alone.
   - In a scheduled run, do not send it: `scripts/jobs/event_watch.py` emails every new alert file at once.
     When run by hand, send it with `settings.notify.command`.
   - If it is an earnings release or a broken signpost, queue a re-underwrite: the next
     `/monitor` run handles it in full and the next brief leads with it.
5. Respect `alerts.max_alerts_per_day`. Beyond that, batch remaining items into the next brief.
   Never alert twice on the same event.
