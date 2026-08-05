"""User aggregate."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.credit_transaction import CreditTransaction
    from app.models.referral import Referral
    from app.models.session import Session


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    name: Mapped[str] = mapped_column(String(120), nullable=False)

    # `email` stores the raw address the user typed (for display / mailing),
    # `email_normalized` is the uniqueness key. Normalising separately prevents
    # trivial duplicate-account farming via Gmail dots / +aliases.
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    email_normalized: Mapped[str] = mapped_column(
        String(320), nullable=False, unique=True, index=True
    )

    # argon2id digest - never the password itself. Length is generous because
    # the encoded form carries its own parameters and salt, so a future cost
    # increase must not require a migration.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # Login throttling state. Kept on the user row rather than in memory so the
    # limit holds across restarts and across worker processes; an in-process
    # counter silently stops working the moment you run more than one worker.
    failed_login_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    referral_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)

    # All relationships are lazy="noload" on purpose: async SQLAlchemy forbids
    # implicit lazy loading, so every read path must state what it needs via an
    # explicit repository query. That keeps the query count visible instead of
    # hidden behind attribute access.
    referrals_made: Mapped[list["Referral"]] = relationship(
        back_populates="inviter",
        foreign_keys="Referral.inviter_id",
        cascade="all, delete-orphan",
        lazy="noload",
    )
    referral_received: Mapped["Referral | None"] = relationship(
        back_populates="invitee",
        foreign_keys="Referral.invitee_id",
        uselist=False,
        lazy="noload",
    )
    credit_transactions: Mapped[list["CreditTransaction"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="noload",
    )
    sessions: Mapped[list["Session"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    def __repr__(self) -> str:
        # Deliberately omits password_hash so it cannot leak into a log line.
        return f"<User id={self.id} email={self.email} code={self.referral_code}>"
