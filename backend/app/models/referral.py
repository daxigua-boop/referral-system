"""Referral relationship: exactly one inviter per invitee."""

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class Referral(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A single successful invitation.

    Invariants enforced at the database level, not just in application code:

    * ``uq_referrals_invitee_id`` - a user can be referred at most once, which
      is what makes the reward non-farmable even under concurrent requests.
    * ``ck_referrals_no_self_referral`` - inviter and invitee must differ.
    """

    __tablename__ = "referrals"
    __table_args__ = (
        UniqueConstraint("invitee_id", name="uq_referrals_invitee_id"),
        CheckConstraint("inviter_id != invitee_id", name="no_self_referral"),
    )

    inviter_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    invitee_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Snapshot of the code that was actually used. Keeping it denormalised means
    # the referral history stays accurate even if codes are rotated later.
    referral_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)

    # Eager strategies are chosen per-query in the repositories (see the
    # noload note on User) so async attribute access never triggers IO.
    inviter: Mapped["User"] = relationship(
        back_populates="referrals_made", foreign_keys=[inviter_id], lazy="noload"
    )
    invitee: Mapped["User"] = relationship(
        back_populates="referral_received", foreign_keys=[invitee_id], lazy="noload"
    )

    def __repr__(self) -> str:
        return f"<Referral inviter={self.inviter_id} invitee={self.invitee_id}>"
