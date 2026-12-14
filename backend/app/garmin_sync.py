"""Run `python -m app.garmin_sync --start YYYY-MM-DD --end YYYY-MM-DD`."""

import argparse
import json
from datetime import date, timedelta

from app.config import get_settings
from app.db import SessionLocal
from app.services import garmin
from app.services.garmin_mcp import GarminUnavailableError


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync Garmin MCP evidence into local SQLite")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    args = parser.parse_args()
    with SessionLocal() as db:
        end = args.end or garmin._today(db)
        start = args.start or end - timedelta(days=get_settings().garmin_sync_default_days - 1)
        if start > end:
            parser.error("start must be on or before end")
        partial = False
        while start <= end:
            chunk_end = min(end, start + timedelta(days=get_settings().garmin_sync_max_days - 1))
            try:
                result = garmin.sync(db, start, chunk_end)
            except (ValueError, GarminUnavailableError) as exc:
                print(json.dumps({"status": "FAILED", "error": str(exc)}), flush=True)
                return 1
            print(json.dumps(result), flush=True)
            if result["status"] == "FAILED" or any(
                "rate limit" in error.lower() for error in result["errors"]
            ):
                return 1
            partial = partial or result["status"] != "SUCCESS"
            start = chunk_end + timedelta(days=1)
        return 2 if partial else 0


if __name__ == "__main__":
    raise SystemExit(main())
