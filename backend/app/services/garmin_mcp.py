"""Backend-only client for the athlete's existing Garmin MCP server.

Authentication stays with garmin-personal-mcp. No credentials, provider calls or
MCP command arguments cross the browser boundary.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import get_settings


class GarminUnavailableError(RuntimeError):
    pass


class GarminRateLimitError(GarminUnavailableError):
    pass


class GarminToolMissingError(GarminUnavailableError):
    pass


def command_path() -> str | None:
    configured = get_settings().garmin_mcp_command
    resolved = shutil.which(configured)
    if resolved:
        return resolved
    if configured == "uvx":
        for candidate in (Path("/opt/homebrew/bin/uvx"), Path.home() / ".local/bin/uvx"):
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


class GarminClient:
    def __init__(self, session: ClientSession):
        self.session = session
        self.last_request_at = 0.0
        self.rate_limited = False

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        allowed = {
            "garmin_get_profile",
            "garmin_search_activities",
            "garmin_get_activity",
            "garmin_get_activity_workouts",
            "garmin_download_activity",
            "garmin_get_daily_summaries",
            "garmin_get_sleep_summaries",
            "garmin_get_hrv_summaries",
            "garmin_get_hrv",
        }
        if name not in allowed:
            raise ValueError("Unsupported Garmin read tool")
        if self.rate_limited:
            raise GarminRateLimitError(
                "Garmin rate limit persists. Retry this date range after at least one minute."
            )
        settings = get_settings()
        for attempt in range(2):
            delay = settings.garmin_min_request_interval_seconds - (
                time.monotonic() - self.last_request_at
            )
            if delay > 0:
                await asyncio.sleep(delay)
            self.last_request_at = time.monotonic()
            try:
                result = await asyncio.wait_for(
                    self.session.call_tool(name, arguments),
                    timeout=settings.garmin_mcp_timeout_seconds,
                )
                if result.is_error:
                    # Inspect only for known rate-limit signals; never expose provider bodies.
                    message = " ".join(getattr(block, "text", "") for block in result.content)
                    if re.search(r"\b429\b|rate limit|too many requests", message, re.I):
                        if attempt == 0:
                            await asyncio.sleep(settings.garmin_rate_limit_wait_seconds)
                            continue
                        self.rate_limited = True
                        raise GarminRateLimitError(
                            "Garmin rate limit persists. Retry this date range after at least one minute."
                        )
                    if re.search(r"unknown tool|tool .*not found", message, re.I):
                        raise GarminToolMissingError(
                            f"The installed Garmin MCP does not provide {name}; update garmin-personal-mcp."
                        )
                    raise GarminUnavailableError(
                        f"{name} failed. Check Garmin MCP authentication and connectivity; retry later."
                    )
                payload = result.structured_content
                if payload is None:
                    content = "".join(getattr(block, "text", "") for block in result.content)
                    payload = json.loads(content)
                if not isinstance(payload, dict):
                    raise ValueError("Expected a Garmin object")
                return payload
            except GarminUnavailableError:
                raise
            except Exception as exc:
                raise GarminUnavailableError(
                    f"{name} could not return valid data; retry later."
                ) from exc
        raise GarminRateLimitError("Garmin rate limit; retry later.")


@asynccontextmanager
async def connect():
    settings = get_settings()
    command = command_path()
    if not command:
        raise GarminUnavailableError(
            "Garmin MCP command is unavailable. Install uv and authenticate garmin-personal-mcp."
        )
    # The MCP SDK inherits a small safe environment; pass only Garmin's optional key and the
    # activity-file folder, never the app's OpenAI or former Strava secrets.
    env = {key: os.environ[key] for key in ("GARMIN_PERSONAL_API_KEY",) if key in os.environ}
    env["GARMIN_MCP_DOWNLOAD_DIR"] = str(settings.garmin_fit_dir.resolve())
    try:
        with open(os.devnull, "w") as errors:
            async with stdio_client(
                StdioServerParameters(command=command, args=settings.garmin_mcp_args, env=env),
                errlog=errors,
            ) as streams:
                async with ClientSession(*streams) as session:
                    await asyncio.wait_for(
                        session.initialize(), settings.garmin_mcp_timeout_seconds
                    )
                    yield GarminClient(session)
    except Exception as exc:
        raise GarminUnavailableError(
            "Unable to connect to Garmin MCP. Check its local installation, authentication and internet connection."
        ) from exc
