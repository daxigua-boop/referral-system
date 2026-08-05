"""Data access for sessions."""

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession as DbSession
from sqlalchemy.orm import selectinload

from app.models.session import Session


class SessionRepository:
    def __init__(self, session: DbSession) -> None:
        self._session = session

    def add(self, record: Session) -> Session:
        self._session.add(record)
        return record

    async def get_by_token_hash(self, token_hash: str) -> Session | None:
        """Resolve a session, with its user eagerly loaded.

        The user is loaded in the same round trip because every caller needs it -
        this query backs authentication for all protected endpoints, so leaving
        the relationship lazy would either cost a second query or raise
        ``MissingGreenlet`` under async.
        """
        stmt = (
            select(Session)
            .where(Session.token_hash == token_hash)
            .options(selectinload(Session.user))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def revoke(self, record: Session, *, now: datetime) -> None:
        record.revoked_at = now

    async def revoke_all_for_user(self, user_id: str, *, now: datetime) -> None:
        """Invalidate every live session for one user.

        Not used by logout (which revokes only the calling device) but this is
        the operation a password change or a suspected compromise needs, and it
        is the capability that a stateless JWT could not offer.
        """
        stmt = (
            update(Session)
            .where(Session.user_id == user_id, Session.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await self._session.execute(stmt)
