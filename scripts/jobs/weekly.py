"""Sunday weekly job (launchd, 03:00 America/Chicago; wrapped in caffeinate).

Timeline
  03:00  Part A of the deep cycle: /monitor all picks, /screen, /scorecard, model portfolio (headless Claude).
         Then Part B: one new /research report on the next shortlisted name, only if a name has priority >= 4
         (else the report is skipped and the reason is recorded for the brief).
  06:10  Brief cutoff: the weekly brief is written with whatever is finished. If Part B is still running, the brief
         says the report is in progress and will follow by email.
  <07:00 Brief sent by email (fallback notice if the brief job fails).
  later  If Part B finishes after the brief, the report is emailed separately (summary + PDF).

Usage: python scripts/jobs/weekly.py [--dry-run] [--date YYYY-MM-DD]
  --dry-run: no Claude calls; exercises timing, status files, skip rule and email (notify --dry-run).
"""
from __future__ import annotations

import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)

import argparse
import datetime as dt
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.jobs.common import ROOT, RUNS, log, notify, now, read_json, run_claude, write_json  # noqa: E402

NAME = "weekly"
BRIEF_CUTOFF = dt.time(6, 10)
SEND_BY = dt.time(6, 55)


def latest_shortlist() -> Path | None:
    c = sorted((ROOT / "ideas").glob("*/shortlist_priorities.csv"))
    return c[-1] if c else None


def next_name(shortlist: Path | None) -> tuple[str | None, str]:
    """Next shortlisted name with priority >= 4 not researched in the last 90 days (skip rule)."""
    import pandas as pd
    if shortlist is None:
        return None, "no shortlist found"
    df = pd.read_csv(shortlist)
    led = pd.read_csv(ROOT / "data" / "picks_ledger.csv", keep_default_na=False)
    recent = set(led[pd.to_datetime(led["date"]) >= pd.Timestamp.now().normalize() - pd.Timedelta(days=90)]["ticker"])
    col = "priority" if "priority" in df.columns else df.columns[-1]
    tick = "yf_ticker" if "yf_ticker" in df.columns else "ticker"
    cand = df[(df[col] >= 4) & (~df[tick].isin(recent))].sort_values(col, ascending=False)
    if cand.empty:
        done = df[(df[col] >= 4) & (df[tick].isin(recent))]
        rest = df[~df[tick].isin(recent)].sort_values(col, ascending=False).head(3)
        msg = "no new shortlisted name has priority 4 or higher"
        if not done.empty:
            msg += " (already rated in the last 90 days: " + ", ".join(f"{r[tick]} {int(r[col])}" for _, r in done.iterrows()) + ")"
        msg += "; next highest: " + ", ".join(f"{r[tick]} {int(r[col])}" for _, r in rest.iterrows())
        return None, msg + f" (shortlist {shortlist.parent.name})"
    return str(cand.iloc[0][tick]), f"{cand.iloc[0][tick]} priority {int(cand.iloc[0][col])} from {shortlist.parent.name}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--date")
    ap.add_argument("--force-report", help="dry run only: pretend this ticker qualifies and finishes after the brief")
    a = ap.parse_args(argv)
    day = a.date or now().date().isoformat()
    run = RUNS / day
    st_path = run / "status.json"
    st = read_json(st_path, {}) or {}
    st.update({"date": day, "dry_run": a.dry_run, "started": now().isoformat(timespec="seconds")})
    write_json(st_path, st)
    log(NAME, f"weekly job {day} start (dry_run={a.dry_run})")

    def part_a():
        if a.dry_run:
            time.sleep(1)
            rc = 0
        else:
            rc = run_claude(f"/weekly-run part A for {day}: run /monitor on every active pick and model-portfolio name, "
                            f"/screen (weekly), /scorecard, and update the model portfolio. Do NOT write a new report in "
                            f"this run. Write your results summary to runs/{day}/deep_cycle.md. Unattended run: follow "
                            f"RESEARCH_DESK_RULES.md 'When running unattended'.", "weekly_partA", timeout_s=3 * 3600)
        st["part_a"] = {"exit": rc, "done": now().isoformat(timespec="seconds")}
        write_json(st_path, st)
        name, why = next_name(latest_shortlist())
        if a.dry_run and a.force_report:
            name, why = a.force_report, f"{a.force_report} (forced for the dry run)"
        st["report"] = {"ticker": name, "why": why, "status": "skipped" if name is None else "in_progress"}
        write_json(st_path, st)
        log(NAME, f"report decision: {why}")
        if name is None:
            return
        if a.dry_run:
            time.sleep(10)  # finishes after the 5-second dry-run brief cutoff
            rc = 0
        else:
            rc = run_claude(f"/research {name} (scheduled weekly report; unattended: follow RESEARCH_DESK_RULES.md 'When running "
                            f"unattended'; include red-team and fact-checker review, ledger row and summary.md).",
                            "weekly_partB", timeout_s=10 * 3600)
        rep = sorted((ROOT / "reports" / name.replace(".TO", "")).glob(("*" if a.dry_run else day) + "/report.pdf"))
        st["report"].update({"status": "done" if (rc == 0 and rep) else f"failed (exit {rc})",
                             "path": str(rep[0].relative_to(ROOT)) if rep else None,
                             "done": now().isoformat(timespec="seconds")})
        write_json(st_path, st)

    deep = threading.Thread(target=part_a, daemon=True)
    deep.start()
    cutoff = dt.datetime.combine(now().date(), BRIEF_CUTOFF, tzinfo=now().tzinfo)
    if a.dry_run:
        cutoff = now() + dt.timedelta(seconds=5)
    while deep.is_alive() and now() < cutoff:
        time.sleep(5 if a.dry_run else 60)
    report_in_brief = (st.get("report") or {}).get("status") in ("done", "skipped")
    log(NAME, f"brief start; report status {(st.get('report') or {}).get('status', 'part A not finished')}")

    brief = ROOT / "briefs" / f"{day}.md"
    html = brief.with_suffix(".html")
    if a.dry_run:
        brief.parent.mkdir(exist_ok=True)
        dry_brief = run / "brief_dryrun.md"
        r = st.get("report") or {}
        dry_brief.write_text(f"# Weekly brief dry run {day}\n\nReport: {r.get('status')} ({r.get('why')}).\n")
        rc = notify(dry_brief, NAME, subject=f"[DRY RUN] Weekly brief {day}", dry=True)
    else:
        left = max(300, int((dt.datetime.combine(now().date(), SEND_BY, tzinfo=now().tzinfo) - now()).total_seconds()))
        rc = run_claude(f"/morning-brief weekly brief for {day}. Read runs/{day}/status.json and runs/{day}/deep_cycle.md "
                        f"for this week's deep-cycle results. Report status: {st.get('report')}. If the report was skipped, "
                        f"say why in New on the desk; if it is in progress, say it will follow by separate email. Write "
                        f"briefs/{day}.md and render briefs/{day}.html with scripts/brief_render.py. Do NOT send it; the "
                        f"job sends it.", "weekly_brief", timeout_s=left)
        if html.exists() or brief.exists():
            rc = notify(html if html.exists() else brief, NAME)
        else:
            fb = run / "brief_failed.md"
            fb.write_text(f"# Weekly brief {day} did not complete\n\nThe brief job ended with exit {rc}. Deep-cycle "
                          f"status: {st}. Logs: logs/jobs/. The desk will retry next Sunday; run /morning-brief by hand "
                          "if you want it now.\n")
            rc = notify(fb, NAME, subject=f"Weekly brief {day}: job failed")
    st["brief"] = {"sent": now().isoformat(timespec="seconds"), "notify_exit": rc, "report_included": report_in_brief}
    write_json(st_path, st)

    deep.join(timeout=None if not a.dry_run else 30)
    r = st.get("report") or {}
    if not report_in_brief and r.get("status") == "done" and r.get("path"):
        pdf = ROOT / r["path"]
        summ = pdf.with_name("summary.md")
        rc2 = notify(summ if summ.exists() else pdf, NAME, subject=f"New report: {r['ticker']} ({day})", attach=[pdf],
                     dry=a.dry_run)
        st["report"]["sent_separately"] = {"at": now().isoformat(timespec="seconds"), "notify_exit": rc2}
        write_json(st_path, st)
    log(NAME, f"weekly job {day} end")
    return 0


if __name__ == "__main__":
    sys.exit(main())
