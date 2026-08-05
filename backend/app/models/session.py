"""Server-side session records.

Why a table instead of a JWT
----------------------------
A JWT would avoid this table, but it cannot be revoked: logging out, or kicking
every device after a password leak, both require the server to remember which
tokens are still valid. Since this application already has a database on the
request path, "stateless" buys nothing here and costs the ability to revoke.

Only a digest of the token is stored - see ``app.core.security``.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, as_utc

if TYPE_CHECKING:
    from app.models.user import User


class Session(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "sessions"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # SHA-256 of the token the client holds. Unique so a digest collision or a
    # replayed insert cannot produce two rows for one token, and indexed because
    # every authenticated request looks the session up by this column.
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Set on logout rather than deleting the row: revocation stays visible, which
    # is the same reasoning as the append-only credit ledger. A deleted session
    # cannot answer "was this token revoked, or did it never exist?".
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    user: Mapped["User"] = relationship(back_populates="sessions", lazy="noload")

    def is_active(self, *, now: datetime) -> bool:
        # `as_utc` because SQLite returns naive timestamps; see app.db.base.
        return self.revoked_at is None and as_utc(self.expires_at) > now

    def __repr__(self) -> str:
        # Never render token_hash: it is the credential's only stored form.
        return f"<Session user={self.user_id} expires={self.expires_at}>"
