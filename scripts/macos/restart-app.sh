#!/bin/bash
# Stop the running app (if any) and start it again, e.g. after an update.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
BACKEND="$(cd "$HERE/../../backend" && pwd)"
SUPPORT="$HOME/Library/Application Support/Adaptive Training Coach"
job="gui/$(id -u)/com.adaptive-training-coach.app"
if [ -L "$SUPPORT/current" ] && launchctl print "$job" >/dev/null 2>&1; then
  "$BACKEND/.venv/bin/python" "$HERE/stage-runtime.py"
  exec /bin/bash "$HERE/install-autostart.sh"
fi
PIDS="$(lsof -ti tcp:8000 -sTCP:LISTEN 2>/dev/null || true)"
if [ -n "$PIDS" ]; then
  for pid in $PIDS; do
    cwd="$(lsof -a -p "$pid" -d cwd -Fn | sed -n 's/^n//p')"
    case "$cwd" in
      "$BACKEND"|"$SUPPORT"/release-*/backend) ;;
      *) echo "Port 8000 belongs to another application." >&2; exit 1 ;;
    esac
    [[ "$(ps -p "$pid" -o command=)" == *"uvicorn app.main:app"* ]] || exit 1
  done
  kill $PIDS
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    lsof -ti tcp:8000 -sTCP:LISTEN >/dev/null 2>&1 || break
    sleep 0.5
  done
  if lsof -ti tcp:8000 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "The app is still shutting down. Retry after active requests finish." >&2
    exit 1
  fi
fi
if [ -L "$SUPPORT/current" ]; then
  "$BACKEND/.venv/bin/python" "$HERE/stage-runtime.py"
fi
/bin/bash "$HERE/start-app.sh"
