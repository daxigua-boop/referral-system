"""Data access for the credit ledger."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credit_transaction import CreditReason, CreditSourceType, CreditTransaction
from app.models.user import User


class CreditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, transaction: CreditTransaction) -> CreditTransaction:
        self._session.add(transaction)
        return transaction

    async def lock_user_ledger(self, user_id: str) -> None:
        """Serialise concurrent ledger writes for one user.

        ``balance_after`` is a running total, so computing it is a read-then-write
        cycle: two transactions crediting the same user can both read balance
        ``N`` and both write ``N + amount``, leaving two rows claiming the same
        balance. ``SUM(amount)`` stays correct, so nobody is short-changed, but
        the snapshot column silently stops reconciling with the ledger it
        summarises - which is exactly the audit trail this design sells.

        Taking a row lock on the owning user turns those concurrent appends into
        an ordered sequence. The lock is on ``users`` rather than on the ledger
        rows because the row being protected does not exist yet; locking the
        parent is the standard way to serialise inserts into a child table.

        Scope note: the lock is held until the caller's transaction ends, and it
        only blocks writers for the *same* user, so unrelated referrals still run
        in parallel.

        Engine caveat: SQLAlchemy silently omits ``FOR UPDATE`` on SQLite, which
        has no row-level locking. The statement is therefore a no-op there and
        SQLite's coarse write locking is *not* a substitute - interleaved reads
        can still produce a stale snapshot. That is acceptable because SQLite is
        the local/test engine only, but it does mean this invariant is enforced
        by PostgreSQL in deployment and asserted structurally in
        ``tests/test_ledger_locking.py`` rather than reproduced end-to-end.
        """
        stmt = select(User.id).where(User.id == user_id).with_for_update()
        await self._session.execute(stmt)

    async def get_balance(self, user_id: str) -> int:
        """Authoritative balance: the sum of the whole ledger.

        Used when writing a new entry so ``balance_after`` can never drift from
        the ledger it summarises.
        """
        stmt = select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.user_id == user_id
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def get_total_earned(self, user_id: str) -> int:
        """Lifetime credits earned, ignoring spend/negative adjustments."""
        stmt = select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.user_id == user_id,
            CreditTransaction.amount > 0,
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def list_by_user(
        self, user_id: str, *, limit: int, offset: int
    ) -> list[CreditTransaction]:
        stmt = (
            select(CreditTransaction)
            .where(CreditTransaction.user_id == user_id)
            .order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self._session.execute(stmt)).scalars())

    async def count_by_user(self, user_id: str) -> int:
        stmt = (
            select(func.count())
            .select_from(CreditTransaction)
            .where(CreditTransaction.user_id == user_id)
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def find_by_source(
        self,
        *,
        user_id: str,
        reason: CreditReason,
        source_type: CreditSourceType,
        source_id: str,
    ) -> CreditTransaction | None:
        """Idempotency lookup: has this exact award already been granted?"""
        stmt = select(CreditTransaction).where(
            CreditTransaction.user_id == user_id,
            CreditTransaction.reason == reason,
            CreditTransaction.source_type == source_type,
            CreditTransaction.source_id == source_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def sum_all_issued(self) -> int:
        stmt = select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.amount > 0
        )
        return int((await self._session.execute(stmt)).scalar_one())
