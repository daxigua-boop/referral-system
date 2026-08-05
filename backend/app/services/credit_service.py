"""Credit ledger operations."""

from app.models.credit_transaction import CreditReason, CreditSourceType, CreditTransaction
from app.repositories.credit_repository import CreditRepository


class CreditService:
    """Writes to the append-only ledger.

    All methods only *stage* rows on the session; committing is the caller's
    responsibility so a referral and its bonus land in the same transaction.
    """

    def __init__(self, credit_repository: CreditRepository) -> None:
        self._credits = credit_repository

    async def award(
        self,
        *,
        user_id: str,
        amount: int,
        reason: CreditReason,
        source_type: CreditSourceType,
        source_id: str,
        description: str | None = None,
    ) -> CreditTransaction | None:
        """Append a ledger entry, idempotently.

        Returns ``None`` when ``amount`` is zero (nothing worth recording) and
        returns the *existing* entry when the same (user, reason, source) tuple
        has already been written - so a retried request can never double-pay.
        The database-level unique constraint guards the same invariant against
        concurrent callers that both pass this check.

        Ordering matters here. The row lock is taken *before* the balance is
        read, because ``balance_after`` is derived from that read: without the
        lock, two concurrent awards to the same user would compute the same
        snapshot and the column would stop reconciling with ``SUM(amount)``.
        Locking first also makes the idempotency check meaningful under
        concurrency - otherwise both callers could miss the existing row and race
        into the unique constraint.
        """
        if amount == 0:
            return None

        await self._credits.lock_user_ledger(user_id)

        existing = await self._credits.find_by_source(
            user_id=user_id,
            reason=reason,
            source_type=source_type,
            source_id=source_id,
        )
        if existing is not None:
            return existing

        current_balance = await self._credits.get_balance(user_id)
        transaction = CreditTransaction(
            user_id=user_id,
            amount=amount,
            balance_after=current_balance + amount,
            reason=reason,
            source_type=source_type,
            source_id=source_id,
            description=description,
        )
        return self._credits.add(transaction)

    async def get_balance(self, user_id: str) -> int:
        return await self._credits.get_balance(user_id)

    async def get_total_earned(self, user_id: str) -> int:
        return await self._credits.get_total_earned(user_id)

    async def list_transactions(
        self, user_id: str, *, limit: int, offset: int
    ) -> tuple[list[CreditTransaction], int]:
        items = await self._credits.list_by_user(user_id, limit=limit, offset=offset)
        total = await self._credits.count_by_user(user_id)
        return items, total
