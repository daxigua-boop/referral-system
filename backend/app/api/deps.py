"""FastAPI dependency wiring.

Constructing the object graph in one place keeps routers thin and makes every
collaborator overridable in tests via ``app.dependency_overrides``.
"""

from typing import Annotated

from fastapi import Cookie, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import ForbiddenError
from app.db.session import get_session
from app.models.user import User
from app.repositories.credit_repository import CreditRepository
from app.repositories.referral_repository import ReferralRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginationParams
from app.services.auth_service import AuthService
from app.services.credit_service import CreditService
from app.services.referral_service import ReferralService
from app.services.reward_policy import RewardPolicy, get_reward_policy
from app.services.stats_service import StatsService
from app.services.user_service import UserService

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_user_repository(session: SessionDep) -> UserRepository:
    return UserRepository(session)


def get_referral_repository(session: SessionDep) -> ReferralRepository:
    return ReferralRepository(session)


def get_credit_repository(session: SessionDep) -> CreditRepository:
    return CreditRepository(session)


def get_session_repository(session: SessionDep) -> SessionRepository:
    return SessionRepository(session)


UserRepoDep = Annotated[UserRepository, Depends(get_user_repository)]
ReferralRepoDep = Annotated[ReferralRepository, Depends(get_referral_repository)]
CreditRepoDep = Annotated[CreditRepository, Depends(get_credit_repository)]
SessionRepoDep = Annotated[SessionRepository, Depends(get_session_repository)]


def get_credit_service(credits: CreditRepoDep) -> CreditService:
    return CreditService(credits)


CreditServiceDep = Annotated[CreditService, Depends(get_credit_service)]


def get_auth_service(
    session: SessionDep,
    users: UserRepoDep,
    sessions: SessionRepoDep,
) -> AuthService:
    return AuthService(session, users, sessions)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_user_service(
    session: SessionDep,
    users: UserRepoDep,
    credit_service: CreditServiceDep,
) -> UserService:
    return UserService(session, users, credit_service)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_policy() -> RewardPolicy:
    return get_reward_policy()


def get_referral_service(
    session: SessionDep,
    users: UserRepoDep,
    referrals: ReferralRepoDep,
    user_service: UserServiceDep,
    credit_service: CreditServiceDep,
    auth_service: AuthServiceDep,
    policy: Annotated[RewardPolicy, Depends(get_policy)],
) -> ReferralService:
    return ReferralService(
        session=session,
        user_repository=users,
        referral_repository=referrals,
        user_service=user_service,
        credit_service=credit_service,
        auth_service=auth_service,
        reward_policy=policy,
    )


ReferralServiceDep = Annotated[ReferralService, Depends(get_referral_service)]


def get_stats_service(
    users: UserRepoDep,
    referrals: ReferralRepoDep,
    credits: CreditRepoDep,
) -> StatsService:
    return StatsService(users, referrals, credits, settings.public_app_url)


StatsServiceDep = Annotated[StatsService, Depends(get_stats_service)]

PaginationDep = Annotated[PaginationParams, Depends()]


# --- Authentication ---------------------------------------------------------
#
# The session cookie is read here and nowhere else, so the fact that identity
# arrives in a cookie (rather than a header, or a path parameter as before) is a
# single-line change away from being something else entirely.

SessionCookie = Annotated[str | None, Cookie(alias=settings.session_cookie_name)]


async def get_current_user(auth: AuthServiceDep, token: SessionCookie = None) -> User:
    """Resolve the caller, or raise 401.

    Endpoints that declare this dependency are protected by construction: there
    is no way to forget the check, because the user object can only be obtained
    through it.
    """
    return await auth.resolve_session(token)


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_self(user_id: str, current_user: CurrentUserDep) -> User:
    """Authorise access to another user's resource by path id.

    This is the dependency that turns the old UI-level privacy guard into a real
    one: a balance, an email and a full transaction history are only ever served
    to their owner. Previously any id could be fetched with curl.

    404 is *not* used to hide the existence of other accounts here, because
    referral codes already reveal that an inviter exists; a plain 403 is the
    honest answer and avoids pretending to a guarantee we do not make.
    """
    if user_id != current_user.id:
        raise ForbiddenError(
            message="You can only access your own account.",
            details={"user_id": user_id},
        )
    return current_user


SelfUserDep = Annotated[User, Depends(require_self)]
