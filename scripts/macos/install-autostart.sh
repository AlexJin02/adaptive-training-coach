#!/bin/bash
# Install the staged Mac runtime as a per-user launchd service.
set -euo pipefail
umask 077
label=com.adaptive-training-coach.app
domain="gui/$(id -u)"
support="$HOME/Library/Application Support/Adaptive Training Coach"
backend="$support/current/backend"
plist="$HOME/Library/LaunchAgents/$label.plist"
test -x "$backend/.venv/bin/python" && test -s "$support/data/training_coach.db" || {
  echo "Install the runtime and training database in Application Support first." >&2
  exit 1
}

# Never take a port away from an unrelated application.
listener="$(lsof -nP -tiTCP:8000 -sTCP:LISTEN || true)"
if [ -n "$listener" ]; then
  cwd="$(lsof -a -p "$listener" -d cwd -Fn | sed -n 's/^n//p')"
  case "$cwd" in "$support"/release-*/backend) ;; *) echo "Port 8000 is in use by another app." >&2; exit 1 ;; esac
  [[ "$(ps -p "$listener" -o command=)" == *"uvicorn app.main:app"* ]] || exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents"
candidate="$(mktemp "$HOME/Library/LaunchAgents/.training-coach.XXXXXX")"
trap 'rm -f "$candidate"' EXIT
"$backend/.venv/bin/python" - "$candidate" "$label" "$backend" "$support/data" <<'PY'
import os, plistlib, sys
from pathlib import Path

out, label, backend, data = sys.argv[1:]
# Keep the server in the foreground so launchd owns the listening process.
start = """
test -s data/training_coach.db
./.venv/bin/python -m app.migration_bootstrap
./.venv/bin/python -m alembic upgrade head
exec ./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""
with open(out, "wb") as file:
    plistlib.dump({
        "Label": label,
        "ProgramArguments": ["/bin/bash", "-ec", start],
        "WorkingDirectory": backend,
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "EnvironmentVariables": {"PATH": "/opt/homebrew/bin:/usr/local/bin:" + str(Path.home() / ".local/bin") + ":/usr/bin:/bin:/usr/sbin:/sbin"},
        "StandardOutPath": os.path.join(data, "app-background.log"),
        "StandardErrorPath": os.path.join(data, "app-background.log"),
    }, file)
PY
plutil -lint "$candidate"
if [ -f "$plist" ] && ! cmp -s "$candidate" "$plist"; then
  cp -p "$plist" "$support/launch-agent-before-$(date +%Y%m%d-%H%M%S).plist"
fi
if launchctl print "$domain/$label" >/dev/null 2>&1; then
  launchctl bootout "$domain/$label"
elif [ -n "$listener" ]; then
  kill -TERM "$listener"
fi
for _ in {1..40}; do
  lsof -nP -tiTCP:8000 -sTCP:LISTEN >/dev/null || break
  sleep 0.25
done
if lsof -nP -tiTCP:8000 -sTCP:LISTEN >/dev/null; then echo "Port 8000 is still busy." >&2; exit 1; fi
mv "$candidate" "$plist"
launchctl enable "$domain/$label"
launchctl bootstrap "$domain" "$plist"
for _ in {1..40}; do
  if curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:8000/api/v1/health >/dev/null 2>&1; then
    echo "Adaptive Training Coach is ready and will start at login."
    exit 0
  fi
  sleep 0.5
done
echo "Startup failed. See $support/data/app-background.log." >&2
exit 1
