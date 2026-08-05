"""User lifecycle: creation and unique referral-code allocation."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import (
    CodeGenerationError,
    EmailAlreadyRegisteredError,
    UserNotFoundError,
)
from app.core.security import hash_password
from app.db.integrity import Constraint, identify_constraint
from app.models.credit_transaction import CreditReason, CreditSourceType
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.credit_service import CreditService
from app.utils.code import generate_referral_code
from app.utils.email import normalize_email

MAX_CODE_ATTEMPTS = 5


class UserService:
    def __init__(
        self,
        session: AsyncSession,
        user_repository: UserRepository,
        credit_service: CreditService,
    ) -> None:
        self._session = session
        self._users = user_repository
        self._credits = credit_service

    async def get_user(self, user_id: str) -> User:
        user = await self._users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError(details={"user_id": user_id})
        return user

    # Note: there is deliberately no `get_user_by_email`. It existed to back
    # `GET /users/lookup?email=`, which let the UI "resume a session" while there
    # was no authentication. That endpoint was an unauthenticated way to turn an
    # email address into a user id, so it was removed along with this method
    # rather than left behind as an unused route into the same data.

    async def allocate_referral_code(self) -> str:
        """Find a code that is not taken yet.

        A pre-check keeps the happy path free of exceptions; the unique index on
        ``users.referral_code`` remains the actual guarantee, and the caller
        retries on IntegrityError.
        """
        for _ in range(MAX_CODE_ATTEMPTS):
            code = generate_referral_code(settings.referral_code_length)
            if not await self._users.referral_code_exists(code):
                return code
        raise CodeGenerationError()

    async def build_user(self, *, name: str, email: str, password: str) -> User:
        """Create an unflushed User, rejecting duplicate emails.

        Staging only - callers decide the transaction boundary, which is what
        lets ``ReferralService`` register a user and pay a bonus atomically.

        The password is hashed here, before the row is staged, so a plaintext
        password never reaches the ORM and cannot end up in a flush log or a
        SQLAlchemy exception message.
        """
        email_normalized = normalize_email(email)
        if await self._users.get_by_email_normalized(email_normalized) is not None:
            raise EmailAlreadyRegisteredError(details={"email": email})

        user = User(
            name=name.strip(),
            email=email.strip(),
            email_normalized=email_normalized,
            password_hash=await hash_password(password),
            referral_code=await self.allocate_referral_code(),
        )
        return self._users.add(user)

    async def register_user(self, *, name: str, email: str, password: str) -> User:
        """Register a standalone user (no inviter) and commit."""
        user = await self.build_user(name=name, email=email, password=password)
        try:
            await self._session.flush()
            await self._grant_signup_bonus(user)
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise self._translate_integrity_error(exc, email=email) from exc
        await self._session.refresh(user)
        return user

    async def _grant_signup_bonus(self, user: User) -> None:
        if settings.signup_bonus_credits <= 0:
            return
        await self._credits.award(
            user_id=user.id,
            amount=settings.signup_bonus_credits,
            reason=CreditReason.SIGNUP_BONUS,
            source_type=CreditSourceType.USER,
            source_id=user.id,
            description="Welcome bonus",
        )
        await self._session.flush()

    @staticmethod
    def _translate_integrity_error(exc: IntegrityError, *, email: str) -> Exception:
        """Map a DB constraint violation to a meaningful domain error.

        Relying on the constraint rather than only on the read-then-write check
        is what makes concurrent duplicate submissions safe. Identification is by
        constraint name (see ``app.db.integrity``) so the mapping cannot rot when
        a constraint is renamed or a driver reformats its messages.
        """
        match identify_constraint(exc):
            case Constraint.USER_EMAIL_UNIQUE:
                return EmailAlreadyRegisteredError(details={"email": email})
            case Constraint.USER_REFERRAL_CODE_UNIQUE:
                # Lost the race for a random code; retrying picks a new one.
                return CodeGenerationError()
            case _:
                return exc

    async def list_users(self, *, limit: int, offset: int) -> tuple[list[User], int]:
        items = await self._users.list_all(limit=limit, offset=offset)
        total = await self._users.count_all()
        return items, total
