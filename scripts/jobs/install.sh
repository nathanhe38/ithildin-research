#!/bin/zsh
# Install (or reinstall) the desk's launchd jobs for this user. Run by the user: zsh scripts/jobs/install.sh
#   com.heequity.weekly      Sunday 03:00 (deep cycle, then the weekly brief by 07:00)
#   com.heequity.eventwatch  weekdays 08:35, 10:35, 12:35, 14:35 (silent unless an alert trips)
# Both run under /usr/bin/caffeinate -ims so the Mac does not sleep mid-run. Times are local (America/Chicago).
# Uninstall: zsh scripts/jobs/install.sh --uninstall
set -e
R="$(cd "$(dirname "$0")/../.." && pwd)"
LA="$HOME/Library/LaunchAgents"
U=$(id -u)
mkdir -p "$R/logs/jobs" "$LA"

if [[ "$1" == "--uninstall" ]]; then
  for l in weekly eventwatch; do
    launchctl bootout "gui/$U/com.heequity.$l" 2>/dev/null || true
    rm -f "$LA/com.heequity.$l.plist"
    echo "removed com.heequity.$l"
  done
  exit 0
fi

head='<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>'

cat > "$LA/com.heequity.weekly.plist" <<EOF
$head
  <key>Label</key><string>com.heequity.weekly</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-ims</string>
    <string>$R/.venv/bin/python</string><string>$R/scripts/jobs/weekly.py</string>
  </array>
  <key>WorkingDirectory</key><string>$R</string>
  <key>StartCalendarInterval</key>
  <dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>3</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$R/logs/jobs/launchd_weekly.out</string>
  <key>StandardErrorPath</key><string>$R/logs/jobs/launchd_weekly.err</string>
  <key>RunAtLoad</key><false/>
</dict>
</plist>
EOF

{
  echo "$head"
  cat <<EOF
  <key>Label</key><string>com.heequity.eventwatch</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-ims</string>
    <string>$R/.venv/bin/python</string><string>$R/scripts/jobs/event_watch.py</string>
  </array>
  <key>WorkingDirectory</key><string>$R</string>
  <key>StartCalendarInterval</key>
  <array>
EOF
  for d in 1 2 3 4 5; do for h in 8 10 12 14; do
    echo "    <dict><key>Weekday</key><integer>$d</integer><key>Hour</key><integer>$h</integer><key>Minute</key><integer>35</integer></dict>"
  done; done
  cat <<EOF
  </array>
  <key>StandardOutPath</key><string>$R/logs/jobs/launchd_eventwatch.out</string>
  <key>StandardErrorPath</key><string>$R/logs/jobs/launchd_eventwatch.err</string>
  <key>RunAtLoad</key><false/>
</dict>
</plist>
EOF
} > "$LA/com.heequity.eventwatch.plist"

for l in weekly eventwatch; do
  plutil -lint "$LA/com.heequity.$l.plist"
  launchctl bootout "gui/$U/com.heequity.$l" 2>/dev/null || true
  launchctl bootstrap "gui/$U" "$LA/com.heequity.$l.plist"
  echo "loaded com.heequity.$l"
done
launchctl list | grep heequity
echo "Next: run the pmset wake command (needs your password): sudo pmset repeat wakeorpoweron U 02:45:00"
