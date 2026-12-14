#!/bin/bash
# Start Adaptive Training Coach in the background: apply pending database migrations,
# then serve http://127.0.0.1:8000. Used by the login item and by restart-app.sh.
set -euo pipefail
job="gui/$(id -u)/com.adaptive-training-coach.app"
if launchctl print "$job" >/dev/null 2>&1; then
  exec launchctl kickstart "$job"
fi
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.cargo/bin:/usr/bin:/bin:/usr/sbin:/sbin"
BACKEND="$(cd "$(dirname "$0")/../../backend" && pwd)"
SUPPORT="$HOME/Library/Application Support/Adaptive Training Coach"
if [ -L "$SUPPORT/current" ]; then
  test -s "$SUPPORT/data/training_coach.db" || { echo "Installed database unavailable." >&2; exit 1; }
  BACKEND="$SUPPORT/current/backend"
fi
cd "$BACKEND"
mkdir -p data
{
  echo "=== $(date '+%Y-%m-%d %H:%M:%S') start ==="
  ./.venv/bin/python -m app.migration_bootstrap
  ./.venv/bin/python -m alembic upgrade head
} >> data/app-background.log 2>&1
exec ./.venv/bin/python -m app.background_server
