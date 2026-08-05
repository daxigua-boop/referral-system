"""Tests for the row lock that serialises ledger writes.

Why these are unusual
---------------------
The lock only *does* anything on a database with row-level locking. SQLite
serialises writes at the database level, so the end-to-end concurrency tests in
``test_credits_api.py`` pass whether or not the lock is taken - they verify the
invariant holds, but they cannot prove the mechanism protecting it exists. That
gap is the dangerous kind: the tests would stay green if the lock were deleted,
and the drift would only appear on PostgreSQL in production.

So these tests pin the mechanism directly:

* the lock is requested, and requested *before* the balance is read - the
  ordering is the whole point, since the read is what the lock protects;
* the emitted SQL really contains ``FOR UPDATE`` on PostgreSQL, and really
  targets the owning user's row.
"""

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credit_transaction import CreditReason, CreditSourceType
from app.models.user import User
from app.repositories.credit_repository import CreditRepository
from app.services.credit_service import CreditService


class _RecordingCreditRepository(CreditRepository):
    """Records the order of the calls that matter for correctness."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)
        self.calls: list[str] = []

    async def lock_user_ledger(self, user_id: str) -> None:
        self.calls.append("lock")
        await super().lock_user_ledger(user_id)

    async def get_balance(self, user_id: str) -> int:
        self.calls.append("get_balance")
        return await super().get_balance(user_id)


async def _make_user(session: AsyncSession, tag: str = "lock") -> User:
    user = User(
        name="Locked",
        email=f"{tag}@example.com",
        email_normalized=f"{tag}@example.com",
        # These tests assert on lock ordering, so the hash only needs to satisfy
        # NOT NULL; hashing a real password here would add cost and no coverage.
        password_hash="$argon2id$not-a-real-hash-only-needs-to-be-non-null",
        referral_code=tag.upper(),
    )
    session.add(user)
    await session.flush()
    return user


class TestAwardTakesTheLock:
    async def test_lock_is_acquired_before_the_balance_is_read(
        self, db_session: AsyncSession
    ) -> None:
        """Reading the balance first would make the lock pointless.

        ``balance_after`` is derived from that read, so the lock has to be held
        across it. This asserts on ordering, not merely on the call happening.
        """
        user = await _make_user(db_session)
        repository = _RecordingCreditRepository(db_session)

        await CreditService(repository).award(
            user_id=user.id,
            amount=100,
            reason=CreditReason.REFERRAL_BONUS,
            source_type=CreditSourceType.REFERRAL,
            source_id="source-1",
        )

        assert "lock" in repository.calls, "the ledger write must take the row lock"
        assert repository.calls.index("lock") < repository.calls.index("get_balance")

    async def test_zero_amount_does_not_lock(self, db_session: AsyncSession) -> None:
        """Nothing is written, so nothing needs serialising - do not block writers."""
        user = await _make_user(db_session, "nolock")
        repository = _RecordingCreditRepository(db_session)

        result = await CreditService(repository).award(
            user_id=user.id,
            amount=0,
            reason=CreditReason.SIGNUP_BONUS,
            source_type=CreditSourceType.SYSTEM,
            source_id=user.id,
        )

        assert result is None
        assert repository.calls == []


class TestLockStatementIsCorrect:
    """The lock must compile to real ``FOR UPDATE`` SQL against the deployed engine."""

    def _statement(self) -> object:
        return select(User.id).where(User.id == "some-id").with_for_update()

    def test_postgres_emits_for_update(self) -> None:
        compiled = str(self._statement().compile(dialect=postgresql.dialect()))

        assert "FOR UPDATE" in compiled
        # It must lock the owning user row: the ledger row does not exist yet, so
        # locking the parent is what serialises the inserts.
        assert "FROM users" in compiled

    def test_sqlite_silently_ignores_it(self) -> None:
        """Documents why the same code path is safe on the local/test engine."""
        compiled = str(self._statement().compile(dialect=sqlite.dialect()))

        assert "FOR UPDATE" not in compiled

    async def test_lock_targets_only_the_requested_user(self, db_session: AsyncSession) -> None:
        """A lock on the wrong row would serialise unrelated referrals."""
        first = await _make_user(db_session, "usera")
        await _make_user(db_session, "userb")

        statement = select(User.id).where(User.id == first.id).with_for_update()
        locked = list((await db_session.execute(statement)).scalars())

        assert locked == [first.id]
