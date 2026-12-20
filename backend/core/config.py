"""
Core Configuration
==================
Reads all settings from environment variables / .env file.
Uses pydantic-settings for typed, validated configuration.
"""

import re
from functools import lru_cache
from typing import List
from urllib.parse import urlsplit

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# One bare address: no display name, list separators, angle brackets or whitespace.
_SINGLE_ADDRESS = re.compile(r"[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"'.]+")

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ─────────────────────────────────────────
    APP_NAME: str = "AI Startup Valuation Platform"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True

    # ── Server ──────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # ── CORS ────────────────────────────────────────────────
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    # ── Database ────────────────────────────────────────────
    DATABASE_URL: str = "sqlite:///./data/startup_valuation.db"

    # Alembic migrations and pg_dump need a session-level connection: on Supabase use the
    # session pooler (port 5432) or the direct connection, not the transaction pooler (6543).
    MIGRATION_DATABASE_URL: SecretStr = SecretStr("")
    # "require" encrypts the connection; "verify-full" also checks the server certificate
    # against DATABASE_SSL_ROOT_CERT (Supabase: download the CA certificate from the dashboard).
    DATABASE_SSL_MODE: str = "require"
    DATABASE_SSL_ROOT_CERT: str = ""

    # ── AI Provider ─────────────────────────────────────────
    AI_PROVIDER: str = "mock"          # mock | openai | anthropic | google
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-20241022"
    GOOGLE_API_KEY: str = ""
    GOOGLE_MODEL: str = "gemini-1.5-pro"

    # ── Valuation Engine ────────────────────────────────────
    DEFAULT_DISCOUNT_RATE: float = 0.15
    DEFAULT_TERMINAL_GROWTH_RATE: float = 0.03

    # ── Security ────────────────────────────────────────────
    SESSION_MAX_AGE_DAYS: int = 14

    # ── Email (Phase 4A) ────────────────────────────────────
    # EMAIL_PROVIDER: "log" (development: write a notice to the server log, send nothing),
    # "resend" (send through the Resend API), "disabled" (send nothing), "memory" (tests).
    EMAIL_PROVIDER: str = "log"
    RESEND_API_KEY: SecretStr = SecretStr("")
    EMAIL_FROM: str = ""                      # e.g. "Startup Valuation <no-reply@yourdomain.com>"
    EMAIL_REPLY_TO: str = ""
    # Public address of the web app, used to build links in emails. Required in production.
    APP_BASE_URL: str = "http://localhost:5173"
    # Kept for env-var compatibility; mandatory email verification is disabled.
    EMAIL_VERIFICATION_REQUIRED: bool | None = None
    PASSWORD_RESET_TOKEN_MINUTES: int = 30
    EMAIL_VERIFICATION_TOKEN_HOURS: int = 24
    # Admin notices: one email to this address when an account is created and one when its
    # address is verified. Empty (the default) switches them off. The notices carry the user's
    # ID, email, name, registration time and verification status — never passwords, hashes,
    # tokens or session data. Each kind is capped per hour; extra notices are skipped and logged.
    ADMIN_NOTIFICATION_EMAIL: str = ""
    ADMIN_NOTIFICATIONS_PER_HOUR: int = 20
    # Explicit comma-separated emails granted administrator privileges (in addition
    # to users.is_admin = true in the database). ADMIN_NOTIFICATION_EMAIL never grants access.
    ADMIN_EMAILS: str = ""

    # ── Rate limiting and client IP (Phase 4A) ─────────────
    RATE_LIMIT_ENABLED: bool = True
    # Header set by your hosting proxy that carries the visitor's IP (for example
    # "x-forwarded-for" on Vercel, which overwrites it). Leave empty to use the socket peer.
    CLIENT_IP_HEADER: str = ""
    # Alternative to CLIENT_IP_HEADER: the number of trusted proxies that append to
    # X-Forwarded-For. The client IP is taken that many entries from the right.
    TRUSTED_PROXY_COUNT: int = 0
    LOGIN_FAILURES_PER_ACCOUNT: int = 10
    LOGIN_FAILURE_WINDOW_MINUTES: int = 15

    # ── Monitoring (Phase 4B) ───────────────────────────────
    # Sentry error reporting is active only when SENTRY_DSN is set.
    SENTRY_DSN: SecretStr = SecretStr("")
    SENTRY_ENVIRONMENT: str = ""              # defaults to ENVIRONMENT
    SENTRY_RELEASE: str = ""                  # e.g. the git commit; optional
    SENTRY_TRACES_SAMPLE_RATE: float = 0.0    # 0 = errors only (no performance tracing)
    HEALTH_DB_TIMEOUT_SECONDS: float = 3.0
    LOG_LEVEL: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @property
    def email_verification_required(self) -> bool:
        return False

    @property
    def admin_emails_set(self) -> set[str]:
        return {e.strip().lower() for e in self.ADMIN_EMAILS.split(",") if e.strip()}

    @property
    def app_base_url(self) -> str:
        return self.APP_BASE_URL.rstrip("/")

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        if self.ENVIRONMENT.lower() == "production":
            if self.DEBUG:
                raise ValueError("DEBUG must be false in production.")
            origins = self.cors_origins_list
            if not origins or any(
                origin == "*" or urlsplit(origin).scheme != "https" or not urlsplit(origin).netloc
                for origin in origins
            ):
                raise ValueError("Production CORS_ORIGINS must list explicit HTTPS trusted origins.")
        if self.SESSION_MAX_AGE_DAYS < 1 or self.SESSION_MAX_AGE_DAYS > 30:
            raise ValueError("SESSION_MAX_AGE_DAYS must be between 1 and 30.")
        if not 30 <= self.PASSWORD_RESET_TOKEN_MINUTES <= 60:
            raise ValueError("PASSWORD_RESET_TOKEN_MINUTES must be between 30 and 60.")
        if not 1 <= self.EMAIL_VERIFICATION_TOKEN_HOURS <= 72:
            raise ValueError("EMAIL_VERIFICATION_TOKEN_HOURS must be between 1 and 72.")
        admin = self.ADMIN_NOTIFICATION_EMAIL.strip()
        if admin and not _SINGLE_ADDRESS.fullmatch(admin):
            raise ValueError("ADMIN_NOTIFICATION_EMAIL must be one plain email address, e.g. admin@example.com.")
        if not 1 <= self.ADMIN_NOTIFICATIONS_PER_HOUR <= 200:
            raise ValueError("ADMIN_NOTIFICATIONS_PER_HOUR must be between 1 and 200.")
        if self.EMAIL_PROVIDER.lower() not in {"log", "resend", "disabled", "memory"}:
            raise ValueError("EMAIL_PROVIDER must be one of: log, resend, disabled, memory.")
        if not 0 <= self.TRUSTED_PROXY_COUNT <= 5:
            raise ValueError("TRUSTED_PROXY_COUNT must be between 0 and 5.")
        if self.CLIENT_IP_HEADER and self.TRUSTED_PROXY_COUNT:
            raise ValueError("Set CLIENT_IP_HEADER or TRUSTED_PROXY_COUNT, not both.")
        if not 3 <= self.LOGIN_FAILURES_PER_ACCOUNT <= 50:
            raise ValueError("LOGIN_FAILURES_PER_ACCOUNT must be between 3 and 50.")
        if not 5 <= self.LOGIN_FAILURE_WINDOW_MINUTES <= 120:
            raise ValueError("LOGIN_FAILURE_WINDOW_MINUTES must be between 5 and 120.")
        if self.DATABASE_SSL_MODE not in {"require", "verify-full"}:
            raise ValueError("DATABASE_SSL_MODE must be require or verify-full.")
        if self.DATABASE_SSL_MODE == "verify-full" and not self.DATABASE_SSL_ROOT_CERT:
            raise ValueError("DATABASE_SSL_MODE=verify-full needs DATABASE_SSL_ROOT_CERT.")
        if not 0.0 <= self.SENTRY_TRACES_SAMPLE_RATE <= 1.0:
            raise ValueError("SENTRY_TRACES_SAMPLE_RATE must be between 0 and 1.")
        if not 0.5 <= self.HEALTH_DB_TIMEOUT_SECONDS <= 10:
            raise ValueError("HEALTH_DB_TIMEOUT_SECONDS must be between 0.5 and 10.")
        if self.LOG_LEVEL.upper() not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR.")
        dsn = self.SENTRY_DSN.get_secret_value()
        if dsn and urlsplit(dsn).scheme != "https":
            raise ValueError("SENTRY_DSN must be an https:// DSN.")
        if self.is_production:
            if self.EMAIL_PROVIDER.lower() != "resend":
                raise ValueError("Production requires EMAIL_PROVIDER=resend for verification and password-reset emails.")
            if not self.RESEND_API_KEY.get_secret_value() or not self.EMAIL_FROM:
                raise ValueError("Production requires RESEND_API_KEY and EMAIL_FROM.")
            base = urlsplit(self.APP_BASE_URL)
            if base.scheme != "https" or not base.netloc:
                raise ValueError("Production APP_BASE_URL must be the public HTTPS address of the web app.")
            if not self.CLIENT_IP_HEADER and not self.TRUSTED_PROXY_COUNT:
                raise ValueError("Production requires CLIENT_IP_HEADER or TRUSTED_PROXY_COUNT so rate limits see the "
                                 "visitor's IP rather than the hosting proxy's.")
            if not self.RATE_LIMIT_ENABLED:
                raise ValueError("Rate limiting cannot be switched off in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings singleton."""
    return Settings()


# Module-level convenience alias
settings: Settings = get_settings()
