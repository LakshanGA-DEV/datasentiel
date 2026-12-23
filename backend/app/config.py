"""Settings, read from environment variables that start with ``DS_``."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from datasentinel_engine.ingestion import IngestLimits


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://datasentinel:datasentinel@localhost:5432/datasentinel"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = Path("data")
    sample_dir: Path = Path(__file__).resolve().parents[2] / "sample_data"

    allow_registration: bool = True
    session_hours: int = Field(default=24 * 7, ge=1)
    cookie_secure: bool = Field(default=False, description="Set to true when served over HTTPS.")
    cors_origins: list[str] = Field(default_factory=list, description="Empty: same-origin only.")

    max_upload_mb: int = Field(default=200, ge=1)
    max_rows: int = Field(default=10_000_000, ge=1)
    max_columns: int = Field(default=1_000, ge=1)
    max_uncompressed_mb: int = Field(default=4_096, ge=1)
    parse_block_mb: int = Field(default=8, ge=1, le=256, description="CSV files are parsed in blocks of this size.")
    concurrent_uploads: int = Field(default=2, ge=1, description="Files parsed at once by one API process.")
    max_malformed_fraction: float = Field(default=0.10, ge=0, le=1)

    rate_limit_per_minute: int = Field(default=600, ge=1)
    login_attempts_per_minute: int = Field(default=10, ge=1)
    uploads_per_minute: int = Field(default=30, ge=1)

    job_timeout_seconds: int = Field(default=1_800, ge=5)
    job_stale_seconds: int = Field(default=60, ge=5, description="No heartbeat for this long: the worker died.")
    job_max_attempts: int = Field(default=3, ge=1)

    log_level: str = "INFO"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def ingest_limits(self) -> IngestLimits:
        return IngestLimits(
            max_rows=self.max_rows,
            max_columns=self.max_columns,
            max_uncompressed_bytes=self.max_uncompressed_mb * 1024 * 1024,
            max_malformed_fraction=self.max_malformed_fraction,
            parse_block_bytes=self.parse_block_mb * 1024 * 1024,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
