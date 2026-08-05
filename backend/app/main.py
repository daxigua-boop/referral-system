"""Application entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.error_handlers import register_exception_handlers
from app.db.base import Base
from app.db.session import engine
from app.models import *

logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Create tables on boot.

    Trade-off: ``create_all`` keeps "clone and run" a single command, which is
    what this exercise optimises for. A real deployment would run Alembic
    migrations instead - see the README for the migration path.
    """
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    logger.info("Database schema ready (%s)", settings.database_url.split("://", 1)[0])
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    """App factory - lets tests build an isolated instance per run."""
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "A referral system where users share invite links and earn credits "
            "when someone signs up through them.\n\n"
            "**Design highlights**\n"
            "- Credits live in an append-only ledger; balances are derived, never mutated.\n"
            "- Accepting an invite creates the user, the referral link and the bonus "
            "in a single transaction.\n"
            "- Idempotency is enforced by database constraints, not just application checks."
        ),
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["meta"], summary="Liveness probe")
    async def health() -> dict[str, str]:
        return {"status": "ok", "environment": settings.environment}

    return app


app = create_app()
