"""Append-only credit ledger."""

import enum
from typing import TYPE_CHECKING

from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class CreditReason(enum.StrEnum):
    """Why credits moved. Extensible without touching the ledger shape."""

    REFERRAL_BONUS = "REFERRAL_BONUS"
    SIGNUP_BONUS = "SIGNUP_BONUS"
    MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT"
    SPEND = "SPEND"


class CreditSourceType(enum.StrEnum):
    REFERRAL = "REFERRAL"
    USER = "USER"
    SYSTEM = "SYSTEM"


class CreditTransaction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One immutable line in the credit ledger.

    Design decision: balances are *derived* from this ledger rather than stored
    as a mutable counter on ``users``. This gives us a full audit trail, makes
    every balance explainable, and removes the classic lost-update race on a
    counter column. ``balance_after`` is a denormalised snapshot so reading a
    balance is O(1) instead of an aggregate over the whole history, while still
    being reconcilable against ``SUM(amount)``.

    ``uq_credit_transactions_idempotency`` is the second line of defence for
    idempotency: even if the service layer were called twice for the same
    referral, the database refuses to award the bonus twice.
    """

    __tablename__ = "credit_transactions"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "reason",
            "source_type",
            "source_id",
            name="uq_credit_transactions_idempotency",
        ),
    )

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # Signed integer: credits are whole units, so no float rounding issues.
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)

    reason: Mapped[CreditReason] = mapped_column(
        SAEnum(CreditReason, native_enum=False, length=32), nullable=False, index=True
    )
    source_type: Mapped[CreditSourceType] = mapped_column(
        SAEnum(CreditSourceType, native_enum=False, length=32), nullable=False
    )
    source_id: Mapped[str] = mapped_column(String(36), nullable=False)

    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user: Mapped["User"] = relationship(back_populates="credit_transactions")

    def __repr__(self) -> str:
        return f"<CreditTransaction user={self.user_id} amount={self.amount} {self.reason}>"
