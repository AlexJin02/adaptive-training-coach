#!/bin/bash
# Start the existing runtime's tunnel and prevent system sleep on AC power.
set -euo pipefail
umask 077
support="$HOME/Library/Application Support/Adaptive Training Coach"
python="$support/current/backend/.venv/bin/python"
cloudflared="$(command -v cloudflared || true)"
test -n "$cloudflared" && test -x "$python" || {
  echo "Install cloudflared and the staged app runtime first." >&2; exit 1;
}
test -s "$support/cloudflare/tunnel-token" || {
  echo "Save the Cloudflare tunnel token to $support/cloudflare/tunnel-token first." >&2; exit 1;
}
chmod 600 "$support/cloudflare/tunnel-token"
"$python" - "$support" "$cloudflared" <<'PY'
import os
import plistlib
import subprocess
import sys
from pathlib import Path

support, cloudflared = map(Path, sys.argv[1:])
agents = Path.home() / "Library/LaunchAgents"
agents.mkdir(parents=True, exist_ok=True)
domain = f"gui/{os.getuid()}"
jobs = {
    "com.adaptive-training-coach.tunnel": [
        str(cloudflared), "tunnel", "--no-autoupdate", "run",
        "--token-file", str(support / "cloudflare/tunnel-token"),
    ],
    # -s prevents system sleep only on AC power; display sleep is unaffected.
    "com.adaptive-training-coach.keep-awake": ["/usr/bin/caffeinate", "-s"],
}
for label, command in jobs.items():
    path = agents / f"{label}.plist"
    spec = {
        "Label": label, "ProgramArguments": command,
        "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 15,
        "WorkingDirectory": str(support),
    }
    if label.endswith(".tunnel"):
        log = str(support / "data/cloudflared.log")
        spec.update(StandardOutPath=log, StandardErrorPath=log)
    content = plistlib.dumps(spec)
    loaded = subprocess.run(["launchctl", "print", f"{domain}/{label}"], capture_output=True).returncode == 0
    if path.exists() and path.read_bytes() == content and loaded:
        print(f"Already running: {label}")
        continue
    if loaded:
        subprocess.run(["launchctl", "bootout", f"{domain}/{label}"], check=True)
    temporary = path.with_suffix(".plist.tmp")
    temporary.write_bytes(content)
    temporary.chmod(0o600)
    temporary.replace(path)
    subprocess.run(["launchctl", "enable", f"{domain}/{label}"], check=True)
    subprocess.run(["launchctl", "bootstrap", domain, str(path)], check=True)
    print(f"Started: {label}")
PY
