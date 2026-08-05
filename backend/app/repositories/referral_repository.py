"""Data access for referral relationships."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.referral import Referral


class ReferralRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, referral: Referral) -> Referral:
        self._session.add(referral)
        return referral

    async def get_by_invitee(self, invitee_id: str) -> Referral | None:
        """Who referred this user, with the inviter eagerly loaded.

        Eager loading is explicit here because lazy loads are not permitted in
        async SQLAlchemy - they would raise ``MissingGreenlet`` at attribute
        access time, far away from the query that caused it.
        """
        stmt = (
            select(Referral)
            .where(Referral.invitee_id == invitee_id)
            .options(selectinload(Referral.inviter))
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_by_inviter(self, inviter_id: str, *, limit: int, offset: int) -> list[Referral]:
        stmt = (
            select(Referral)
            .where(Referral.inviter_id == inviter_id)
            .options(selectinload(Referral.invitee))
            .order_by(Referral.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def count_by_inviter(self, inviter_id: str) -> int:
        stmt = select(func.count()).select_from(Referral).where(Referral.inviter_id == inviter_id)
        return int((await self._session.execute(stmt)).scalar_one())

    async def top_inviters(self, limit: int = 10) -> list[tuple[str, int]]:
        """(inviter_id, referral_count) ordered desc - powers the leaderboard."""
        stmt = (
            select(Referral.inviter_id, func.count(Referral.id).label("total"))
            .group_by(Referral.inviter_id)
            .order_by(func.count(Referral.id).desc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def count_all(self) -> int:
        stmt = select(func.count()).select_from(Referral)
        return int((await self._session.execute(stmt)).scalar_one())
