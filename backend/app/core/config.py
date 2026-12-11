"""
Runtime configuration.

All settings come from environment variables so the same image runs in every
environment. Values are parsed once into an immutable ``Settings`` object.
Secrets are read here but are never logged or returned by any endpoint.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} must be an integer.") from error
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}.")
    return value


def _float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise RuntimeError(f"{name} must be a number.") from error
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}.")
    return value


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


def _first_env(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def _origins() -> tuple[str, ...]:
    raw = os.getenv("FRONTEND_URLS", "http://localhost:8080,http://127.0.0.1:8080")
    # A wildcard origin is incompatible with credentialed CORS; drop it.
    return tuple(
        origin.strip().rstrip("/")
        for origin in raw.split(",")
        if origin.strip() and origin.strip() != "*"
    )


@dataclass(frozen=True)
class Settings:
    # --- Environment -----------------------------------------------------
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())
    log_json: bool = field(default_factory=lambda: _bool("LOG_JSON", True))

    # --- CORS --------------------------------------------------------------
    cors_origins: tuple[str, ...] = field(default_factory=_origins)

    # --- Auth (Supabase) ----------------------------------------------------
    supabase_url: str = field(
        default_factory=lambda: _first_env("SUPABASE_URL", "VITE_SUPABASE_URL").rstrip("/")
    )
    supabase_anon_key: str = field(
        default_factory=lambda: _first_env("SUPABASE_ANON_KEY", "VITE_SUPABASE_ANON_KEY")
    )
    # When set, access tokens are verified locally (HS256) without a network
    # round trip to Supabase on every request.
    supabase_jwt_secret: str = field(default_factory=lambda: _first_env("SUPABASE_JWT_SECRET"))
    auth_cache_ttl_seconds: int = field(
        default_factory=lambda: _int("AUTH_CACHE_TTL_SECONDS", 60)
    )
    auth_cache_max_entries: int = field(
        default_factory=lambda: _int("AUTH_CACHE_MAX_ENTRIES", 10_000, minimum=1)
    )
    max_token_length: int = 8192

    # --- Request limits ----------------------------------------------------
    max_request_body_bytes: int = field(
        default_factory=lambda: _int("MAX_REQUEST_BODY_BYTES", 256 * 1024, minimum=1024)
    )
    max_urls_per_request: int = field(
        default_factory=lambda: _int("MAX_URLS_PER_REQUEST", 5, minimum=1)
    )
    max_url_length: int = field(default_factory=lambda: _int("MAX_URL_LENGTH", 2048, minimum=16))
    max_requirements_length: int = field(
        default_factory=lambda: _int("MAX_REQUIREMENTS_LENGTH", 1000, minimum=1)
    )

    # --- Scraping limits ---------------------------------------------------
    scrape_max_response_bytes: int = field(
        default_factory=lambda: _int("SCRAPE_MAX_RESPONSE_BYTES", 2 * 1024 * 1024, minimum=1024)
    )
    scrape_total_timeout_seconds: float = field(
        default_factory=lambda: _float("SCRAPE_TOTAL_TIMEOUT_SECONDS", 25.0, minimum=1.0)
    )
    scrape_max_redirects: int = field(default_factory=lambda: _int("SCRAPE_MAX_REDIRECTS", 5))
    scrape_per_request_concurrency: int = field(
        default_factory=lambda: _int("SCRAPE_PER_REQUEST_CONCURRENCY", 3, minimum=1)
    )
    scrape_global_concurrency: int = field(
        default_factory=lambda: _int("SCRAPE_GLOBAL_CONCURRENCY", 8, minimum=1)
    )

    # --- Rate limits (per authenticated user unless noted) -------------------
    rate_limit_enabled: bool = field(default_factory=lambda: _bool("RATE_LIMIT_ENABLED", True))
    analyze_requests_per_minute: int = field(
        default_factory=lambda: _int("ANALYZE_REQUESTS_PER_MINUTE", 6, minimum=1)
    )
    analyze_urls_per_hour: int = field(
        default_factory=lambda: _int("ANALYZE_URLS_PER_HOUR", 60, minimum=1)
    )
    analyze_max_in_flight_per_user: int = field(
        default_factory=lambda: _int("ANALYZE_MAX_IN_FLIGHT_PER_USER", 2, minimum=1)
    )
    compare_requests_per_minute: int = field(
        default_factory=lambda: _int("COMPARE_REQUESTS_PER_MINUTE", 60, minimum=1)
    )
    # Unauthenticated endpoint: limited per client IP.
    public_requests_per_minute: int = field(
        default_factory=lambda: _int("PUBLIC_REQUESTS_PER_MINUTE", 60, minimum=1)
    )

    # --- Database ----------------------------------------------------------
    db_pool_size: int = field(default_factory=lambda: _int("DB_POOL_SIZE", 5, minimum=1))
    db_max_overflow: int = field(default_factory=lambda: _int("DB_MAX_OVERFLOW", 5))
    db_pool_recycle_seconds: int = field(
        default_factory=lambda: _int("DB_POOL_RECYCLE_SECONDS", 1800, minimum=1)
    )
    # Legacy convenience for local development only. Production schemas are
    # managed by Alembic (see backend/MIGRATIONS.md).
    auto_create_tables: bool = field(
        default_factory=lambda: _bool("AUTO_CREATE_TABLES", False)
    )

    # --- AI evidence extraction (off unless AI_PROVIDER is set) -------------
    # none | anthropic | openai_compatible
    ai_provider: str = field(
        default_factory=lambda: os.getenv("AI_PROVIDER", "none").strip().lower() or "none"
    )
    ai_model: str = field(
        default_factory=lambda: os.getenv("AI_MODEL", "claude-opus-5-5").strip()
    )
    # Claude Opus 5.5 defaults to "medium"; set explicitly so behaviour is
    # stable across model upgrades.
    ai_effort: str = field(default_factory=lambda: os.getenv("AI_EFFORT", "medium").strip())
    ai_timeout_seconds: float = field(
        default_factory=lambda: _float("AI_TIMEOUT_SECONDS", 90.0, minimum=1.0)
    )
    ai_max_output_tokens: int = field(
        default_factory=lambda: _int("AI_MAX_OUTPUT_TOKENS", 16000, minimum=1024)
    )
    # Page text beyond this is not sent; truncation is recorded, never silent.
    ai_max_content_chars: int = field(
        default_factory=lambda: _int("AI_MAX_CONTENT_CHARS", 60000, minimum=1000)
    )
    ai_max_repair_attempts: int = field(
        default_factory=lambda: _int("AI_MAX_REPAIR_ATTEMPTS", 1, minimum=0)
    )
    ai_explanations_enabled: bool = field(
        default_factory=lambda: _bool("AI_EXPLANATIONS_ENABLED", True)
    )
    ai_global_concurrency: int = field(
        default_factory=lambda: _int("AI_GLOBAL_CONCURRENCY", 4, minimum=1)
    )
    # OpenAI-compatible endpoint (e.g. a local vLLM / llama.cpp server).
    openai_compat_base_url: str = field(
        default_factory=lambda: os.getenv("OPENAI_COMPAT_BASE_URL", "").strip().rstrip("/")
    )
    openai_compat_api_key: str = field(
        default_factory=lambda: os.getenv("OPENAI_COMPAT_API_KEY", "").strip()
    )
    openai_compat_model: str = field(
        default_factory=lambda: os.getenv("OPENAI_COMPAT_MODEL", "").strip()
    )

    # --- Langfuse tracing (off unless both keys are set) --------------------
    langfuse_public_key: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    )
    langfuse_secret_key: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    )
    langfuse_host: str = field(
        default_factory=lambda: os.getenv("LANGFUSE_HOST", "").strip()
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
