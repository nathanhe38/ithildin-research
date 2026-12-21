"""Event watch (launchd, weekdays 08:35/10:35/12:35/14:35 America/Chicago; wrapped in caffeinate).

Runs /event-watch headless only during US market hours on NYSE trading days (a run that fires late after the Mac
wakes is skipped outside hours). The skill is silent unless an alert threshold in settings.yaml trips; any alert
file it writes under alerts/ during this run is emailed immediately.

Usage: python scripts/jobs/event_watch.py [--dry-run] [--force]
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.jobs.common import NYSE_HOLIDAYS, ROOT, log, notify, now, run_claude  # noqa: E402

NAME = "event_watch"


def market_open(t: dt.datetime) -> bool:
    return t.weekday() < 5 and t.date().isoformat() not in NYSE_HOLIDAYS and dt.time(8, 30) <= t.time() <= dt.time(15, 0)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="run even outside market hours (testing)")
    a = ap.parse_args(argv)
    t = now()
    if not (market_open(t) or a.force):
        log(NAME, f"skip: market closed at {t.isoformat(timespec='minutes')}")
        return 0
    before = {p for p in (ROOT / "alerts").glob("*.md")}
    if a.dry_run:
        log(NAME, "dry run: would run /event-watch headless")
        rc = 0
    else:
        rc = run_claude("/event-watch (scheduled; unattended: silent unless an alert threshold in settings.yaml trips; "
                        "write any alert to alerts/ and do NOT send it, the job sends it).", NAME, timeout_s=40 * 60)
    new = sorted({p for p in (ROOT / "alerts").glob("*.md")} - before)
    for p in new:
        notify(p, NAME, dry=a.dry_run)
    log(NAME, f"done: exit {rc}, {len(new)} new alert(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
