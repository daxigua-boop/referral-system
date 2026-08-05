"""Data access for referral relationships."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.credit_transaction import CreditTransaction
from app.models.referral import Referral
from app.models.user import User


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

    async def top_inviters(self, limit: int = 10) -> list[tuple[str, str, int, int]]:
        """The leaderboard, as ``(user_id, name, referral_count, total_earned)``.

        Deliberately one query rather than a ranking followed by a lookup per
        row. The obvious version - rank inviters, then fetch each user and each
        balance - costs ``1 + 2N`` sequential round trips for an endpoint that is
        public, uncached and on the landing page, so its cost grows with the
        leaderboard size for no reason.

        The two aggregates are computed in separate subqueries and joined to
        ``users`` rather than joined directly: counting referrals and summing
        ledger rows in the same ``GROUP BY`` would multiply the two child tables
        together and inflate both numbers.

        The join to the referral counts is inner, which is what keeps the
        semantics of a leaderboard - only users who actually referred somebody
        appear - while the join to earnings is outer, because credits can be
        spent back down to nothing without unmaking the referral.
        """
        referral_counts = (
            select(
                Referral.inviter_id.label("user_id"),
                func.count(Referral.id).label("referrals"),
            )
            .group_by(Referral.inviter_id)
            .subquery()
        )
        earnings = (
            select(
                CreditTransaction.user_id.label("user_id"),
                func.coalesce(func.sum(CreditTransaction.amount), 0).label("earned"),
            )
            .where(CreditTransaction.amount > 0)
            .group_by(CreditTransaction.user_id)
            .subquery()
        )

        stmt = (
            select(
                User.id,
                User.name,
                referral_counts.c.referrals,
                func.coalesce(earnings.c.earned, 0),
            )
            .join(referral_counts, referral_counts.c.user_id == User.id)
            .outerjoin(earnings, earnings.c.user_id == User.id)
            # created_at breaks ties so the ranking is stable between calls
            # instead of depending on whatever order the engine happens to emit.
            .order_by(referral_counts.c.referrals.desc(), User.created_at.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1], int(row[2]), int(row[3])) for row in rows]

    async def count_all(self) -> int:
        stmt = select(func.count()).select_from(Referral)
        return int((await self._session.execute(stmt)).scalar_one())
