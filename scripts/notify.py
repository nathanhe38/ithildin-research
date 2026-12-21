"""Deliver a brief or alert. Usage: python scripts/notify.py <path> [--dry-run] [--subject TEXT] [--attach FILE ...]

Method is chosen by NOTIFY_METHOD in .env:
  email -> Gmail SMTP (SSL, port 465) with an app password. Needs NOTIFY_EMAIL_FROM,
           NOTIFY_EMAIL_TO, GMAIL_APP_PASSWORD. HTML files are sent as the message body;
           Markdown is sent as plain text. A sibling .pdf is attached if present.
  ntfy  -> push to https://ntfy.sh/<NTFY_TOPIC> (or NTFY_SERVER). Sends the title and
           the first ~3,000 characters as plain text; pick a long, unguessable topic name.
  none  -> (default) log only.
Every send (or skip) is logged to logs/notify.log. Secrets live only in .env.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html as htmllib
import os
import re
import smtplib
import ssl

import certifi
import sys
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.config import brand, env  # noqa: E402

LOG = ROOT / "logs" / "notify.log"


def _log(msg: str) -> None:
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a") as f:
        f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")


def _title(path: Path) -> str:
    kind = "Alert" if "alerts" in path.parts else "Weekly brief" if "briefs" in path.parts else "Desk"
    return f"{brand()['name']}: {kind} {path.stem}"


def _plain(path: Path) -> str:
    t = path.read_text()
    if path.suffix == ".html":
        t = re.sub(r"(?s)<(style|script).*?</\1>", "", t)
        t = re.sub(r"<br\s*/?>|</p>|</h\d>|</tr>|</li>", "\n", t)
        t = htmllib.unescape(re.sub(r"<[^>]+>", " ", t))
        t = re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", t))
    return t.strip()


def send_email(path: Path, dry: bool, subject: str | None = None, attach: list[Path] | None = None) -> str:
    frm, to, pw = env("NOTIFY_EMAIL_FROM"), env("NOTIFY_EMAIL_TO"), env("GMAIL_APP_PASSWORD")
    pw = (pw or "").replace(" ", "")  # Google shows app passwords in 4 groups; spaces are not part of it
    title = subject or _title(path)
    extra = [p for p in (attach or []) if p.exists()]
    if dry and frm and to and not pw:
        return (f"dry-run email to {to}: {title}; attachments {[p.name for p in extra] or 'none'} "
                "(GMAIL_APP_PASSWORD not set yet; a real send would fail)")
    if not (frm and to and pw):
        raise RuntimeError("email needs NOTIFY_EMAIL_FROM, NOTIFY_EMAIL_TO, GMAIL_APP_PASSWORD in .env")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = title, frm, to
    msg.set_content(_plain(path))
    if path.suffix == ".html":
        msg.add_alternative(path.read_text(), subtype="html")
    pdf = path.with_suffix(".pdf")
    if pdf.exists():
        msg.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf", filename=pdf.name)
    for p in extra:
        main, sub = ("application", "pdf") if p.suffix == ".pdf" else ("text", "plain")
        msg.add_attachment(p.read_bytes(), maintype=main, subtype=sub, filename=p.name)
    if dry:
        return f"dry-run email to {to}: {msg['Subject']}"
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(cafile=certifi.where()), timeout=30) as s:
        s.login(frm, pw)
        s.send_message(msg)
    return f"email sent to {to}"


def send_ntfy(path: Path, dry: bool) -> str:
    import requests
    topic = env("NTFY_TOPIC")
    if not topic:
        raise RuntimeError("ntfy needs NTFY_TOPIC in .env")
    server = env("NTFY_SERVER") or "https://ntfy.sh"
    body = _plain(path)[:3000]
    prio = "high" if "alerts" in path.parts else "default"
    if dry:
        return f"dry-run ntfy to {server}/<topic>: {_title(path)} ({len(body)} chars)"
    r = requests.post(f"{server}/{topic}", data=body.encode(),
                      headers={"Title": _title(path), "Priority": prio, "Tags": "chart_with_upwards_trend"},
                      timeout=30)
    r.raise_for_status()
    return "ntfy sent"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--subject")
    ap.add_argument("--attach", nargs="*", default=[])
    a = ap.parse_args(argv)
    path = Path(a.path).resolve()
    if not path.exists():
        print(f"no such file: {path}", file=sys.stderr)
        return 2
    method = (env("NOTIFY_METHOD") or "none").lower()
    try:
        if method == "email":
            res = send_email(path, a.dry_run, a.subject, [Path(x).resolve() for x in a.attach])
        elif method == "ntfy":
            res = send_ntfy(path, a.dry_run)
        else:
            res = "NOTIFY_METHOD is none: file left on disk"
    except Exception as e:  # never crash the scheduled run over delivery
        _log(f"FAILED {method} {path.name}: {e}")
        print(f"notify failed: {e}", file=sys.stderr)
        return 1
    _log(f"{method} {path.name}: {res}")
    print(res)
    return 0


if __name__ == "__main__":
    sys.exit(main())
