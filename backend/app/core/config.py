"""Environment-backed configuration settings for BondIQ."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_SAMPLE_DATA_DIR = PROJECT_ROOT / "backend" / "app" / "sample_data"
DEFAULT_DB_PATH = PROJECT_ROOT / "bondiq.db"


@dataclass(frozen=True)
class Settings:
    """Application runtime configuration resolved from environment variables."""

    app_name: str
    app_version: str
    environment: str
    database_path: Path
    cors_origins: tuple[str, ...]
    max_csv_bytes: int
    log_level: str
    api_prefix: str
    seed_demo_on_startup: bool
    frontend_dist_dir: Path


def _parse_cors_origins(raw: str) -> tuple[str, ...]:
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return tuple(origins) if origins else (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    )


def get_settings() -> Settings:
    """Load Settings from environment variables with safe local defaults."""
    db_raw = os.getenv("BONDIQ_DATABASE_PATH", str(DEFAULT_DB_PATH))
    max_csv_raw = os.getenv("BONDIQ_MAX_CSV_BYTES", str(5 * 1024 * 1024))
    seed_raw = os.getenv("BONDIQ_SEED_DEMO_ON_STARTUP", "true").strip().lower()
    frontend_raw = os.getenv(
        "BONDIQ_FRONTEND_DIST_DIR",
        str(PROJECT_ROOT / "frontend" / "dist"),
    )

    try:
        max_csv_bytes = max(1024, int(max_csv_raw))
    except ValueError:
        max_csv_bytes = 5 * 1024 * 1024

    return Settings(
        app_name="BondIQ",
        app_version="1.0.0",
        environment=os.getenv("BONDIQ_ENV", "development"),
        database_path=Path(db_raw),
        cors_origins=_parse_cors_origins(
            os.getenv(
                "BONDIQ_CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
            )
        ),
        max_csv_bytes=max_csv_bytes,
        log_level=os.getenv("BONDIQ_LOG_LEVEL", "INFO").upper(),
        api_prefix="/api/v1",
        seed_demo_on_startup=seed_raw in {"1", "true", "yes", "on"},
        frontend_dist_dir=Path(frontend_raw),
    )
