"""The core referral flow."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AlreadyReferredError,
    CodeGenerationError,
    EmailAlreadyRegisteredError,
    ReferralCodeNotFoundError,
    SelfReferralError,
)
from app.db.integrity import Constraint, identify_constraint
from app.models.credit_transaction import CreditReason, CreditSourceType
from app.models.referral import Referral
from app.models.user import User
from app.repositories.referral_repository import ReferralRepository
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService
from app.services.credit_service import CreditService
from app.services.reward_policy import RewardPolicy
from app.services.user_service import UserService
from app.utils.code import normalize_referral_code
from app.utils.email import normalize_email


@dataclass(frozen=True)
class AcceptReferralResult:
    """Everything the API needs to describe what just happened."""

    invitee: User
    inviter: User
    referral: Referral
    inviter_credits_awarded: int
    inviter_balance: int
    invitee_credits_awarded: int
    # Plaintext session token for the newly created invitee, for the router to
    # set as a cookie. Present because signing up already proves ownership of the
    # credentials, so forcing an extra login round trip would only add friction
    # to the moment the growth loop depends on.
    session_token: str
    session_expires_at: datetime


class ReferralService:
    def __init__(
        self,
        session: AsyncSession,
        user_repository: UserRepository,
        referral_repository: ReferralRepository,
        user_service: UserService,
        credit_service: CreditService,
        auth_service: AuthService,
        reward_policy: RewardPolicy,
    ) -> None:
        self._session = session
        self._users = user_repository
        self._referrals = referral_repository
        self._user_service = user_service
        self._credits = credit_service
        self._auth = auth_service
        self._policy = reward_policy

    async def resolve_code(self, code: str) -> User:
        """Look up the inviter behind a referral code.

        Powers the landing page so a visitor sees *who* invited them before
        typing anything, and fails fast on a bad link.
        """
        inviter = await self._users.get_by_referral_code(normalize_referral_code(code))
        if inviter is None:
            raise ReferralCodeNotFoundError(details={"code": code})
        return inviter

    async def accept_referral(
        self, *, code: str, name: str, email: str, password: str
    ) -> AcceptReferralResult:
        """Register an invitee, link the referral and pay the inviter - atomically.

        The three writes (user, referral, ledger entry) form one unit of work:
        either all of them land or none do. Without this, a partial failure could
        create a user with no referral link, or a referral with no bonus, and
        there is no safe way to repair that after the fact.

        Guard rails, in order of cost:

        1. unknown code           -> 404
        2. email already taken    -> 409 (no silent account takeover)
        3. self-referral by email -> 400 (cheap, catches the obvious abuse)
        4. DB constraints         -> the real guarantee under concurrency
        """
        inviter = await self.resolve_code(code)

        # Self-referral: the invitee does not exist yet, so identity can only be
        # judged by the normalised email.
        if normalize_email(email) == inviter.email_normalized:
            raise SelfReferralError()

        invitee = await self._user_service.build_user(name=name, email=email, password=password)

        # Counted before the new referral is written, so the policy receives a
        # plain "how many completed referrals did this inviter already have".
        # Deriving it afterwards would mean subtracting the row we just inserted,
        # leaving the result dependent on flush ordering elsewhere in this method.
        previous_referral_count = await self._referrals.count_by_inviter(inviter.id)

        try:
            # Flush to obtain invitee.id while staying inside the transaction.
            await self._session.flush()

            referral = self._referrals.add(
                Referral(
                    inviter_id=inviter.id,
                    invitee_id=invitee.id,
                    referral_code=inviter.referral_code,
                )
            )
            await self._session.flush()

            decision = self._policy.evaluate(
                inviter=inviter,
                invitee=invitee,
                inviter_referral_count=previous_referral_count,
            )

            await self._credits.award(
                user_id=inviter.id,
                amount=decision.inviter_credits,
                reason=CreditReason.REFERRAL_BONUS,
                source_type=CreditSourceType.REFERRAL,
                source_id=referral.id,
                description=decision.description,
            )
            if decision.invitee_credits > 0:
                await self._credits.award(
                    user_id=invitee.id,
                    amount=decision.invitee_credits,
                    reason=CreditReason.SIGNUP_BONUS,
                    source_type=CreditSourceType.REFERRAL,
                    source_id=referral.id,
                    description="Welcome bonus for joining via an invite",
                )

            # Inside the same transaction: if anything below fails, the invitee
            # must not be left with a live session for a user that was rolled back.
            login = await self._auth.open_session_for(invitee)

            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise self._translate_integrity_error(exc, email=email) from exc

        await self._session.refresh(invitee)
        await self._session.refresh(inviter)
        inviter_balance = await self._credits.get_balance(inviter.id)

        return AcceptReferralResult(
            invitee=invitee,
            inviter=inviter,
            referral=referral,
            inviter_credits_awarded=decision.inviter_credits,
            inviter_balance=inviter_balance,
            invitee_credits_awarded=decision.invitee_credits,
            session_token=login.token,
            session_expires_at=login.expires_at,
        )

    async def list_referrals(
        self, inviter_id: str, *, limit: int, offset: int
    ) -> tuple[list[Referral], int]:
        items = await self._referrals.list_by_inviter(inviter_id, limit=limit, offset=offset)
        total = await self._referrals.count_by_inviter(inviter_id)
        return items, total

    async def count_referrals(self, inviter_id: str) -> int:
        return await self._referrals.count_by_inviter(inviter_id)

    async def get_inviter_of(self, user_id: str) -> User | None:
        """Who referred this user, if anyone."""
        referral = await self._referrals.get_by_invitee(user_id)
        return referral.inviter if referral is not None else None

    @staticmethod
    def _translate_integrity_error(exc: IntegrityError, *, email: str) -> Exception:
        """Map a constraint violation to the domain error it represents.

        Identification is by constraint name (see ``app.db.integrity``) rather
        than by searching the driver's message text, so renaming a constraint or
        switching driver cannot silently turn a 409 into a 500.

        An unrecognised violation is returned as-is on purpose: it means an
        invariant we have not modelled just fired, which should surface as a
        logged 500 rather than be guessed at.
        """
        match identify_constraint(exc):
            case Constraint.USER_EMAIL_UNIQUE:
                return EmailAlreadyRegisteredError(details={"email": email})
            case Constraint.REFERRAL_INVITEE_UNIQUE | Constraint.CREDIT_IDEMPOTENCY:
                # Both mean the same thing from the caller's point of view: this
                # invitee has already been referred, so the bonus is already paid.
                return AlreadyReferredError()
            case Constraint.REFERRAL_NO_SELF:
                return SelfReferralError()
            case Constraint.USER_REFERRAL_CODE_UNIQUE:
                # Two signups drew the same random code. Nothing the user did
                # wrong and nothing they can fix - ask them to retry.
                return CodeGenerationError()
            case _:
                return exc
