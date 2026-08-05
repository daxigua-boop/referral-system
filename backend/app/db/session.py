"""Async SQLAlchemy engine / session management."""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def _engine_kwargs() -> dict[str, object]:
    """SQLite and Postgres need different pool settings."""
    kwargs: dict[str, object] = {"echo": settings.db_echo, "future": True}
    if settings.database_url.startswith("sqlite"):
        # SQLite has no real connection pool; a static pool keeps in-memory DBs
        # alive across sessions which is what the test-suite relies on.
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20
    return kwargs


engine: AsyncEngine = create_async_engine(settings.database_url, **_engine_kwargs())  # type: ignore[arg-type]

SessionFactory: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding a request-scoped session.

    The session is *not* committed here: transaction boundaries belong to the
    service layer, which is the only place that knows what an atomic unit of
    business work is.
    """
    async with SessionFactory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
