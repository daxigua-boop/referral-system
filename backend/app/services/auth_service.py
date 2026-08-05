"""Authentication: sign in, sign out, and resolving a session to a user.

Password verification and session handling live here rather than in the router
because they are business rules (how many failures before a lockout, how long a
session lasts), not HTTP concerns. As everywhere else in this codebase, the
service raises plain domain errors and never imports FastAPI.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession as DbSession

from app.core.config import settings
from app.core.exceptions import (
    AccountLockedError,
    InvalidCredentialsError,
    NotAuthenticatedError,
)
from app.core.security import (
    generate_session_token,
    hash_session_token,
    verify_password,
)
from app.db.base import as_utc
from app.models.session import Session
from app.models.user import User
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.utils.email import normalize_email


@dataclass(frozen=True)
class LoginResult:
    """The user plus the *plaintext* token the router must put in a cookie.

    The plaintext exists only in this object and in the client's cookie; the
    database holds nothing but its digest.
    """

    user: User
    token: str
    expires_at: datetime


class AuthService:
    def __init__(
        self,
        session: DbSession,
        user_repository: UserRepository,
        session_repository: SessionRepository,
    ) -> None:
        self._session = session
        self._users = user_repository
        self._sessions = session_repository

    async def login(self, *, email: str, password: str) -> LoginResult:
        """Verify credentials and open a session.

        Ordering is deliberate:

        1. **Lockout first.** Checking it before touching the password means a
           locked account costs an attacker a cheap rejection instead of a
           ~100ms argon2 verification, so the throttle cannot itself be turned
           into a CPU-exhaustion vector.
        2. **Always verify a hash**, even when no user matched. ``verify_password``
           runs against a dummy hash in that case, so an unregistered address
           takes the same time as a registered one - otherwise response latency
           becomes a membership oracle.
        3. **Reset the failure counter on success**, so a legitimate user who
           mistypes twice and then succeeds is not one attempt from a lockout.
        """
        user = await self._users.get_by_email_normalized(normalize_email(email))
        now = datetime.now(UTC)

        if user is not None and self._is_locked(user, now=now):
            raise AccountLockedError(
                details={"retry_after_seconds": self._retry_after_seconds(user, now=now)}
            )

        # Runs even when `user is None`, to keep the timing indistinguishable.
        password_ok = await verify_password(password, user.password_hash if user else None)

        if user is None or not password_ok:
            if user is not None:
                await self._record_failure(user, now=now)
                await self._session.commit()
            raise InvalidCredentialsError()

        user.failed_login_attempts = 0
        user.locked_until = None
        result = await self._open_session(user, now=now)
        await self._session.commit()
        return result

    async def open_session_for(self, user: User) -> LoginResult:
        """Start a session for a user who was just created.

        Signing up already proves ownership of the credentials, so requiring an
        immediate second round trip to /auth/login would be theatre. This is what
        lets an invited user land on their dashboard - with their own invite link
        - in a single request, keeping the growth loop intact.

        Does not commit: the caller owns the transaction, which is what allows a
        referral, its payout and this session to be one atomic unit.
        """
        return await self._open_session(user, now=datetime.now(UTC))

    async def commit(self) -> None:
        """Commit the staged session.

        Needed by the standalone signup path only, where ``register_user`` has
        already committed the user in its own transaction, so the session row
        that follows needs one of its own. The referral path does not call this -
        there the session is committed together with the referral and its payout.
        """
        await self._session.commit()

    async def resolve_session(self, token: str | None) -> User:
        """Turn a cookie into a user, or refuse.

        Every rejection path raises the *same* error. Distinguishing "no cookie"
        from "expired" from "revoked" would tell an attacker probing with stolen
        tokens which ones were once real.
        """
        if not token:
            raise NotAuthenticatedError()

        record = await self._sessions.get_by_token_hash(hash_session_token(token))
        if record is None or not record.is_active(now=datetime.now(UTC)):
            raise NotAuthenticatedError()
        return record.user

    async def logout(self, token: str | None) -> None:
        """Revoke the calling device's session.

        Idempotent: an unknown or already-revoked token is a no-op rather than an
        error, because a client trying to sign out should always be able to
        reach a signed-out state.

        Only this session is revoked, not the user's others - logging out of a
        laptop should not sign you out on your phone.
        """
        if not token:
            return
        record = await self._sessions.get_by_token_hash(hash_session_token(token))
        if record is None or record.revoked_at is not None:
            return
        await self._sessions.revoke(record, now=datetime.now(UTC))
        await self._session.commit()

    async def _open_session(self, user: User, *, now: datetime) -> LoginResult:
        token = generate_session_token()
        expires_at = now + timedelta(days=settings.session_ttl_days)
        self._sessions.add(
            Session(
                user_id=user.id,
                token_hash=hash_session_token(token),
                expires_at=expires_at,
            )
        )
        return LoginResult(user=user, token=token, expires_at=expires_at)

    @staticmethod
    def _is_locked(user: User, *, now: datetime) -> bool:
        return user.locked_until is not None and as_utc(user.locked_until) > now

    @staticmethod
    def _retry_after_seconds(user: User, *, now: datetime) -> int:
        if user.locked_until is None:
            return 0
        return max(0, int((as_utc(user.locked_until) - now).total_seconds()))

    async def _record_failure(self, user: User, *, now: datetime) -> None:
        """Count a failed attempt and lock the account once the limit is hit.

        Counted per account in the database rather than per IP in memory: an
        in-process counter resets on deploy and is not shared between workers,
        so it would stop throttling exactly when the service is busiest.

        The trade-off is worth naming: per-account locking means a third party
        who knows your address can deliberately lock you out. Real systems pair
        this with per-IP limits and a CAPTCHA rather than relying on it alone.
        """
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.max_failed_logins:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_login_attempts = 0
