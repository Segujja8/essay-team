"""Application settings loaded from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="UKPI_", extra="ignore")

    environment: str = "development"
    log_level: str = "INFO"
    log_json: bool = True

    database_url: str = "postgresql+psycopg://ukpi:ukpi@localhost:5432/ukpi"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    config_dir: Path = BACKEND_DIR / "config"
    mock_data_dir: Path = REPO_DIR / "data" / "mock"

    # Provider selection. Comma separated provider keys per capability.
    listing_providers: str = "mock"
    sold_providers: str = "mock"
    rent_providers: str = "mock"
    epc_providers: str = "mock"
    flood_providers: str = "mock"
    planning_providers: str = "mock"
    geocoder: str = "mock"
    hpi_provider: str = "mock"

    # Real provider credentials / endpoints (never commit values).
    epc_api_email: str | None = None
    epc_api_key: str | None = None
    epc_api_base_url: str = "https://epc.opendatacommunities.org/api/v1"
    land_registry_sparql_url: str = "https://landregistry.data.gov.uk/landregistry/query"
    postcodes_io_url: str = "https://api.postcodes.io"
    ea_flood_url: str = "https://environment.data.gov.uk/flood-monitoring"
    planning_data_url: str = "https://www.planning.data.gov.uk"
    listings_csv_path: Path | None = None
    rents_csv_path: Path | None = None

    http_timeout_seconds: float = 20.0
    http_user_agent: str = "UK-Property-Intelligence/0.1 (+self-hosted)"
    http_max_requests_per_second: float = 2.0

    # LLM (optional). Without a key, LLM features degrade to deterministic fallbacks.
    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"
    llm_enabled: bool = False

    # Alerts
    alert_min_score: float = 70.0
    alert_min_price_drop_pct: float = 3.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
