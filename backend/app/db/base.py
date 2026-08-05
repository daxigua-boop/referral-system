"""Declarative base and shared column conventions."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, MetaData, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Explicit constraint naming makes Alembic autogenerate deterministic and lets
# us reference constraints by name when translating IntegrityError -> 409.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def new_uuid() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """Force a timestamp read back from the database into an aware UTC value.

    Every timestamp is *written* as timezone-aware UTC, but not every engine
    returns it that way: PostgreSQL preserves the offset while SQLite has no
    timezone type and hands back a naive value. Comparing that naive value with
    ``datetime.now(UTC)`` raises ``TypeError``.

    Because the only naive timestamps in this system are ones SQLite stripped the
    offset from, treating naive as UTC restores the original value rather than
    guessing. Centralised here so every expiry comparison behaves identically
    instead of each call site inventing its own fix - the failure mode otherwise
    is an engine-specific 500 on a code path (session expiry, account lockout)
    that only runs in production.
    """
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class UUIDPrimaryKeyMixin:
    """Opaque string UUID primary keys.

    Chosen over auto-increment integers so that IDs appearing in URLs leak
    neither user counts nor enumeration paths.
    """

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
        index=True,
    )
