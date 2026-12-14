"""Runtime settings, read from MOBIUS_* environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MOBIUS_", env_file=".env", extra="ignore")

    env: Literal["dev", "test", "demo", "prod"] = "dev"
    database_url: str = "postgresql+psycopg://mobius:mobius@localhost:5432/mobius"
    # Hosted poolers cap connections per login (Supabase: often 5). Set these to stay under
    # the cap so extra requests wait for a free connection instead of failing.
    database_pool_size: int | None = None
    database_max_overflow: int | None = None
    engine: Literal["openlca", "numpy", "hybrid"] = "openlca"
    openlca_url: str = "http://localhost:8080"
    openlca_database: str | None = None
    openlca_server_version: str | None = None
    openlca_impact_method_id: str | None = None
    openlca_impact_method_name: str = "IPCC-AR6-GWP100"
    openlca_impact_category_id: str | None = None
    hybrid_method_equivalence_path: str | None = None
    hybrid_desktop_parity_verified: bool = False
    engine_timeout_s: float = 120.0
    engine_retries: int = 1
    cors_origins: list[str] = ["http://localhost:5173"]
    cache_dir: str = "../data/cache"
    allow_internal_educational_use: bool = False
    allow_research_characterisation: bool = False
    internal_access_token: str | None = None
    owner_catalogue_directory: Path | None = None
    owner_catalogue_token: str | None = None
    canonical_release_enabled: bool = False
    canonical_release_key: str | None = None
    canonical_acceptance_batch: str | None = Field(
        default=None, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$"
    )
    default_validation_mode: Literal["HACKATHON", "RESEARCH", "PUBLICATION"] = "PUBLICATION"


@lru_cache
def get_settings() -> Settings:
    return Settings()
