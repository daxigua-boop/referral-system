"""Shared test fixtures.

Each test gets a fresh in-memory SQLite database and an ASGI client wired to it,
so tests are fully isolated and require no external services.
"""

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool, StaticPool

from app.api.deps import get_policy
from app.db.base import Base
from app.db.session import get_session
from app.main import create_app
from app.models import *
from app.services.reward_policy import RewardPolicy


def _enforce_sqlite_constraints(sync_engine) -> None:  # type: ignore[no-untyped-def]
    """SQLite ignores foreign keys unless asked per connection.

    Turning them on makes the test suite exercise the same integrity guarantees
    that Postgres enforces by default in production.
    """

    @event.listens_for(sync_engine, "connect")
    def _set_pragma(dbapi_connection, _):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


@pytest.fixture
async def session_factory() -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    # StaticPool keeps the single in-memory database alive across sessions.
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    _enforce_sqlite_constraints(engine.sync_engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


@pytest.fixture
async def file_session_factory(
    tmp_path: Path,
) -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    """A file-backed database so each session gets its own real connection.

    Needed by the concurrency test: with an in-memory database every session
    shares one connection, so requests could not actually race the way they do
    against a real server.
    """
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        poolclass=NullPool,
    )
    _enforce_sqlite_constraints(engine.sync_engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    yield factory
    await engine.dispose()


def _build_client(factory: async_sessionmaker[AsyncSession]) -> AsyncClient:
    app = create_app()

    async def override_get_session() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def db_session(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession, None]:
    async with session_factory() as session:
        yield session


@pytest.fixture
async def client(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    async with _build_client(session_factory) as async_client:
        yield async_client


@pytest.fixture
async def concurrent_client(
    file_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncClient, None]:
    async with _build_client(file_session_factory) as async_client:
        yield async_client


@pytest.fixture
def client_with_policy(session_factory: async_sessionmaker[AsyncSession]):
    """Factory fixture for tests that need a custom reward policy injected."""

    def _build(policy: RewardPolicy) -> AsyncClient:
        app = create_app()

        async def override_get_session() -> AsyncGenerator[AsyncSession, None]:
            async with session_factory() as session:
                yield session

        app.dependency_overrides[get_session] = override_get_session
        app.dependency_overrides[get_policy] = lambda: policy
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    return _build


# --- Helpers ----------------------------------------------------------------
#
# Signing up now returns a session cookie, and httpx's AsyncClient keeps cookies
# on its jar automatically. That is convenient but easy to trip over: creating a
# second user on the same client silently *replaces* who that client is
# authenticated as. Tests that need two identities should therefore either use
# `sign_out` between them or assert while the right user is still current.

# A single valid password for the whole suite. Tests are about referral and
# authorisation behaviour, not password strength, so varying it would add noise;
# the cases that care about weak or missing passwords state their own value.
DEFAULT_PASSWORD = "test-password-123"


async def create_user(
    client: AsyncClient,
    name: str,
    email: str,
    password: str = DEFAULT_PASSWORD,
) -> dict:
    """Register a user and return the response payload.

    Leaves `client` authenticated as the new user, because `POST /users` sets a
    session cookie.
    """
    response = await client.post(
        "/api/v1/users", json={"name": name, "email": email, "password": password}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def accept_invite(
    client: AsyncClient,
    code: str,
    name: str,
    email: str,
    password: str = DEFAULT_PASSWORD,
):
    return await client.post(
        f"/api/v1/referrals/code/{code}/accept",
        json={"name": name, "email": email, "password": password},
    )


async def login(client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD):
    """Sign in, leaving the session cookie on `client`."""
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


async def sign_in_as(client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD) -> dict:
    """Switch `client` to a given identity, asserting it worked."""
    response = await login(client, email, password)
    assert response.status_code == 200, response.text
    return response.json()


def sign_out(client: AsyncClient) -> None:
    """Drop the session cookie locally, without calling the API.

    Used to assert what an *anonymous* caller can see. Clearing the jar directly
    (rather than POSTing /auth/logout) keeps the server-side session intact, which
    is what tests for cookie-less access actually want.
    """
    client.cookies.clear()
