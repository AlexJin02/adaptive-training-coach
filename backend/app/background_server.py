"""Start the local app independently of the invoking terminal or agent session."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

BACKEND_DIR = Path(__file__).resolve().parents[1]
HEALTH_URL = "http://127.0.0.1:8000/api/v1/health"
LOG_PATH = BACKEND_DIR / "data" / "app-background.log"


def healthy() -> bool:
    try:
        with urlopen(HEALTH_URL, timeout=2) as response:
            return response.status == 200 and json.load(response) == {"status": "ok"}
    except (URLError, OSError, ValueError):
        return False


def start(*, timeout: float = 15) -> None:
    if healthy():
        print("Training app is already available at http://127.0.0.1:8000")
        return
    if not (BACKEND_DIR.parent / "frontend" / "dist" / "index.html").is_file():
        raise RuntimeError("Frontend build is missing. Run make app-start from the project root.")
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("ab", buffering=0) as log:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=BACKEND_DIR,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            close_fds=True,
            start_new_session=True,
        )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Training app exited during startup. See {LOG_PATH}")
        if healthy():
            print(f"Training app is running in the background (PID {process.pid}).")
            print("http://127.0.0.1:8000")
            return
        time.sleep(0.25)
    # Do not leave an unverified process competing with the next start attempt.
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)
    raise RuntimeError(f"Training app did not become ready. See {LOG_PATH}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    if args.status:
        ready = healthy()
        print("Training app is available." if ready else "Training app is not running.")
        return 0 if ready else 1
    try:
        start()
    except (OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
