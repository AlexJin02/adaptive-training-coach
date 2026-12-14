from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
DEFAULT_DB_PATH = BACKEND_DIR / "data" / "training_coach.db"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Adaptive Training Coach"
    api_prefix: str = "/api/v1"
    database_url: str = f"sqlite:///{DEFAULT_DB_PATH}"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]
    )
    athlete_timezone: str = "Europe/London"
    openai_api_key: str | None = None
    openai_model: str = "gpt-6.1-terra"
    openai_planner_model: str = "gpt-6.1-terra"
    openai_vision_model: str = "gpt-6.1-terra"
    openai_extraction_reasoning_effort: str = "low"
    openai_transcribe_model: str = "gpt-4o-mini-transcribe"
    retain_raw_screenshots: bool = False
    retain_raw_audio: bool = False
    load_demo_data: bool = False
    # Re-read downloaded FIT files in the background after a parser upgrade.
    fit_reparse_on_startup: bool = True
    garmin_mcp_command: str = "uvx"
    garmin_mcp_args: list[str] = Field(default_factory=lambda: ["--offline", "garmin-personal-mcp"])
    garmin_mcp_timeout_seconds: float = Field(60, gt=0, le=300)
    garmin_sync_default_days: int = Field(28, ge=1, le=31)
    garmin_sync_max_days: int = Field(31, ge=1, le=366)
    garmin_min_request_interval_seconds: float = Field(1, ge=0, le=10)
    garmin_rate_limit_wait_seconds: float = Field(60, ge=60, le=60)
    garmin_detail_limit: int = Field(12, ge=0, le=100)
    garmin_activity_page_size: int = Field(100, ge=1, le=100)
    garmin_activity_max_pages: int = Field(10, ge=1, le=100)
    garmin_match_seconds: int = Field(120, ge=0, le=600)
    garmin_match_distance_fraction: float = Field(0.02, ge=0, le=0.1)
    # Original activity files (ZIP + .fit) hold Garmin's per-lap data. The MCP server writes
    # them here and the backend parses laps from them; the files are kept as source evidence.
    garmin_fit_dir: Path = BACKEND_DIR / "data" / "garmin_fit"
    garmin_fit_limit: int = Field(12, ge=0, le=100)
    # Nights per sync for which the full overnight HRV readings are fetched (newest first).
    garmin_hrv_night_limit: int = Field(7, ge=0, le=31)
    media_dir: Path = BACKEND_DIR / "data" / "media"

    @field_validator(
        "openai_model",
        "openai_planner_model",
        "openai_vision_model",
        "openai_transcribe_model",
        mode="before",
    )
    @classmethod
    def blank_model_uses_default(cls, value: str | None, info) -> str:  # noqa: ANN001
        if value:
            return value
        defaults = {
            "openai_model": "gpt-6.1-terra",
            "openai_planner_model": "gpt-6.1-terra",
            "openai_vision_model": "gpt-6.1-terra",
            "openai_transcribe_model": "gpt-4o-mini-transcribe",
        }
        return defaults[info.field_name]

    def ensure_local_directories(self) -> None:
        if self.database_url.startswith("sqlite:///"):
            db_path = Path(self.database_url.removeprefix("sqlite:///"))
            if str(db_path) != ":memory:":
                db_path.parent.mkdir(parents=True, exist_ok=True)
        self.media_dir.mkdir(parents=True, exist_ok=True)
        self.garmin_fit_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_local_directories()
    return settings
