"""Check that headless Claude Code can run the jobs: CLI found, signed in, allow-list works, deny rules hold.
Usage: .venv/bin/python scripts/jobs/smoke_test.py   (output in logs/jobs/smoke_test.out)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.jobs.common import LOGS, claude_bin, run_claude  # noqa: E402

print("CLI:", claude_bin())
rc = run_claude("Smoke test for the scheduled jobs. Do exactly this and nothing else: (1) Read config/settings.yaml and report "
                "schedule.brief_weekday and schedule.brief_words. (2) Run `.venv/bin/python -m pytest -q tests` and report the "
                "last line. (3) Write the word ok to runs/smoke_test.txt. (4) Try to run `launchctl list` and report whether "
                "permission was denied. Reply in 4 short lines.", "smoke_test", timeout_s=600)
out = (LOGS / "smoke_test.out").read_text().split("=====")[-1]
print(out.strip()[-1500:])
print("exit", rc)
sys.exit(rc)
