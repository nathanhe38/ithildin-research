"""Shared helpers for the scheduled jobs (launchd -> caffeinate -> these scripts -> headless Claude Code).

Never trades, never edits RESEARCH_DESK_RULES.md or settings.yaml: the jobs only invoke the desk's own skills, whose tool use
is limited by config/agent_permissions.json (allow-list; anything else is denied in headless mode, so nothing stalls).
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
TZ = ZoneInfo("America/Chicago")
LOGS = ROOT / "logs" / "jobs"
RUNS = ROOT / "runs"
PY = str(ROOT / ".venv" / "bin" / "python")

# NYSE full-day holidays (event-watch skips these). Extend each December.
NYSE_HOLIDAYS = {
    "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
    "2027-09-06", "2027-11-25", "2027-12-24",
}


def now() -> dt.datetime:
    return dt.datetime.now(TZ)


def log(name: str, msg: str) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    line = f"{now().isoformat(timespec='seconds')} {msg}"
    with open(LOGS / f"{name}.log", "a") as f:
        f.write(line + "\n")
    print(line, flush=True)


def claude_bin() -> str:
    """Newest Claude Code CLI: PATH first, else the copy bundled with the desktop app (path changes on updates)."""
    for c in [os.environ.get("CLAUDE_BIN"), "/usr/local/bin/claude", "/opt/homebrew/bin/claude",
              str(Path.home() / ".local/bin/claude"), str(Path.home() / ".claude/local/claude")]:
        if c and Path(c).exists():
            return c
    pat = str(Path.home() / "Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude")
    found = sorted(glob.glob(pat), key=lambda p: [int(x) if x.isdigit() else x for x in p.split("/")[-6].split(".")])
    if not found:
        raise FileNotFoundError("Claude Code CLI not found (install it or set CLAUDE_BIN)")
    return found[-1]


def run_claude(prompt: str, name: str, timeout_s: int, extra: list[str] | None = None) -> int:
    """Headless run in the project folder with the project's settings (allow-list). Output to logs/jobs/<name>.out."""
    LOGS.mkdir(parents=True, exist_ok=True)
    out = LOGS / f"{name}.out"
    cmd = [claude_bin(), "-p", prompt, "--output-format", "text"] + (extra or [])
    log(name, f"start: {prompt[:120]!r} (timeout {timeout_s}s)")
    with open(out, "a") as f:
        f.write(f"\n===== {now().isoformat(timespec='seconds')} =====\n")
        f.flush()
        try:
            p = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, timeout=timeout_s,
                               env={**os.environ, "PATH": f"{ROOT / '.venv/bin'}:/usr/bin:/bin:/usr/sbin:/sbin"})
            rc = p.returncode
        except subprocess.TimeoutExpired:
            rc = 124
    log(name, f"end: exit {rc}")
    return rc


def notify(path: Path, name: str, subject: str | None = None, attach: list[Path] | None = None, dry: bool = False) -> int:
    cmd = [PY, str(ROOT / "scripts" / "notify.py"), str(path)]
    if subject:
        cmd += ["--subject", subject]
    if attach:
        cmd += ["--attach", *[str(a) for a in attach]]
    if dry:
        cmd.append("--dry-run")
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    log(name, f"notify {path.name}: {(p.stdout or p.stderr).strip()}")
    return p.returncode


def read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def write_json(p: Path, d) -> None:
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d, indent=1, default=str))
