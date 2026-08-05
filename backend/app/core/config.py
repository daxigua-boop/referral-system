"""Application settings, loaded from environment variables / .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration.

    Every value is overridable via environment variables so the same image can
    run against SQLite locally and PostgreSQL in Docker / production.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Referral System API"
    api_v1_prefix: str = "/api/v1"
    environment: str = "development"
    debug: bool = True

    # aiosqlite for zero-dependency local dev, asyncpg when DATABASE_URL points to Postgres.
    database_url: str = "sqlite+aiosqlite:///./referral.db"
    db_echo: bool = False

    # Business rules. Kept in config so the reward amount is never hardcoded in logic.
    referral_reward_credits: int = 100
    signup_bonus_credits: int = 0

    referral_code_length: int = 8
    # Public base URL used to render shareable invite links.
    public_app_url: str = "http://localhost:5173"

    # --- Authentication ---------------------------------------------------
    # Session lifetime. Long enough that a demo user is not logged out mid-flow,
    # short enough that a stolen cookie eventually stops working.
    session_ttl_days: int = 14
    session_cookie_name: str = "referral_session"
    # Cookies are only sent over HTTPS outside development. Kept as a setting so
    # the same image can run locally over plain HTTP and still be secure in
    # deployment without a code change.
    session_cookie_secure: bool = False
    # "lax" lets the cookie ride along on top-level navigations (so following an
    # invite link keeps you signed in) while still blocking cross-site POSTs.
    session_cookie_samesite: str = "lax"

    password_min_length: int = 8
    # argon2 hashes the full input, but an unbounded password is a cheap DoS
    # vector: hashing cost grows with length.
    password_max_length: int = 128

    # Login throttling. Counted per account in the database rather than per IP in
    # memory, so the limit survives a restart and holds across worker processes.
    max_failed_logins: int = 5
    login_lockout_minutes: int = 15

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://localhost:4173",
    ]

    default_page_size: int = 20
    max_page_size: int = 100


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor so the .env file is parsed only once."""
    return Settings()


settings = get_settings()
