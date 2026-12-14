#!/bin/bash
set -euo pipefail
label=com.adaptive-training-coach.app
domain="gui/$(id -u)"
launchctl disable "$domain/$label"
if launchctl print "$domain/$label" >/dev/null 2>&1; then
  launchctl bootout "$domain/$label"
fi
echo "Automatic startup disabled."
