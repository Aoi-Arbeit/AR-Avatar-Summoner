from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- core
    environment: str = "development"            # development | production
    database_url: str = "postgresql+psycopg://avatar:avatar@localhost:5432/avatar"
    # empty -> in-memory rate limiting (local dev / single container only)
    redis_url: str = ""

    # --- auth
    jwt_secret: str = Field(default="dev-only-change-me-dev-only-change-me-0123456789", min_length=32)
    jwt_ttl_seconds: int = 86400
    character_ttl_days: int = 30

    # --- bot protection (Cloudflare Turnstile). Test secret always passes.
    turnstile_secret: str = "1x0000000000000000000000000000000AA"
    turnstile_enabled: bool = True

    # --- network
    trusted_ip_header: str = ""   # e.g. "CF-Connecting-IP" — only when the API is reachable *only* via that proxy
    trust_x_forwarded_for: bool = False
    cors_origins: str = "http://localhost:5173,https://localhost:5173"

    # --- urls
    public_app_url: str = "http://localhost:5173"   # used to build qr_payload (…/ar#id=…&code=…)
    asset_base_url: str = "/assets/v1"               # CDN prefix for .glb / thumbnails / draco
    asset_version: str = "v1"

    # --- rate limits (spec 7.1)
    auth_ip_fail_limit: int = 5
    auth_ip_fail_window: int = 60
    auth_ip_block_seconds: int = 900
    auth_char_fail_limit: int = 10
    auth_char_fail_window: int = 900
    auth_char_block_seconds: int = 900
    create_ip_limit: int = 10
    create_ip_window: int = 3600

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
