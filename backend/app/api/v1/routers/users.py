"""User endpoints: signup, profile, referral history, credit ledger."""

from fastapi import APIRouter, Response, status

from app.api.cookies import set_session_cookie
from app.api.deps import (
    AuthServiceDep,
    CreditServiceDep,
    CurrentUserDep,
    PaginationDep,
    ReferralServiceDep,
    SelfUserDep,
    StatsServiceDep,
    UserServiceDep,
)
from app.schemas.common import Page, PageMeta
from app.schemas.credit import CreditBalanceResponse, CreditTransactionItem
from app.schemas.referral import ReferralItem
from app.schemas.user import (
    UserCreateRequest,
    UserProfileResponse,
    UserResponse,
    UserSummary,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a user",
    description=(
        "Registers a user without an inviter, allocates their unique referral code "
        "and signs them in - the response carries a session cookie, so a new user "
        "does not have to log in immediately after signing up."
    ),
    responses={409: {"description": "Email already registered"}},
)
async def create_user(
    payload: UserCreateRequest,
    response: Response,
    users: UserServiceDep,
    auth: AuthServiceDep,
) -> UserResponse:
    user = await users.register_user(
        name=payload.name,
        email=payload.email,
        password=payload.password.get_secret_value(),
    )
    login = await auth.open_session_for(user)
    # register_user already committed, so the session needs its own commit.
    await auth.commit()
    set_session_cookie(response, token=login.token, expires_at=login.expires_at)
    return UserResponse.model_validate(user)


@router.get(
    "",
    response_model=Page[UserResponse],
    summary="List users",
    description=(
        "Paginated user directory. Requires a session: an open endpoint listing "
        "every member's email address would be a bulk data leak."
    ),
)
async def list_users(
    users: UserServiceDep,
    pagination: PaginationDep,
    _: CurrentUserDep,
) -> Page[UserResponse]:
    items, total = await users.list_users(limit=pagination.limit, offset=pagination.offset)
    return Page(
        items=[UserResponse.model_validate(user) for user in items],
        meta=PageMeta.build(page=pagination.page, page_size=pagination.page_size, total=total),
    )


@router.get(
    "/{user_id}",
    response_model=UserProfileResponse,
    summary="Get a user profile with referral stats",
    description=(
        "Single aggregated call that backs the dashboard header. Owner-only: this "
        "payload contains an email address and a credit balance, so requesting "
        "somebody else's id returns 403."
    ),
    responses={
        401: {"description": "Not signed in"},
        403: {"description": "Not your account"},
    },
)
async def get_user_profile(
    current_user: SelfUserDep,
    referrals: ReferralServiceDep,
    stats: StatsServiceDep,
) -> UserProfileResponse:
    # `SelfUserDep` has already resolved the session and checked that the path id
    # is the caller's own, so no extra lookup is needed here.
    user = current_user
    user_stats = await stats.get_user_stats(user.id, user.referral_code)
    inviter = await referrals.get_inviter_of(user.id)
    return UserProfileResponse(
        user=UserResponse.model_validate(user),
        referral_link=user_stats.referral_link,
        balance=user_stats.balance,
        total_earned=user_stats.total_earned,
        successful_referrals=user_stats.successful_referrals,
        invited_by=UserSummary.model_validate(inviter) if inviter is not None else None,
    )


@router.get(
    "/{user_id}/referrals",
    response_model=Page[ReferralItem],
    summary="List the users someone has invited",
    description="Owner-only: it names and dates every person the user invited.",
    responses={
        401: {"description": "Not signed in"},
        403: {"description": "Not your account"},
    },
)
async def list_user_referrals(
    current_user: SelfUserDep,
    referrals: ReferralServiceDep,
    pagination: PaginationDep,
) -> Page[ReferralItem]:
    items, total = await referrals.list_referrals(
        current_user.id, limit=pagination.limit, offset=pagination.offset
    )
    return Page(
        items=[ReferralItem.model_validate(item) for item in items],
        meta=PageMeta.build(page=pagination.page, page_size=pagination.page_size, total=total),
    )


@router.get(
    "/{user_id}/credits",
    response_model=Page[CreditTransactionItem],
    summary="List credit ledger entries",
    description=(
        "Append-only history explaining exactly how the balance was reached. "
        "Owner-only - this is the most sensitive read in the API."
    ),
    responses={
        401: {"description": "Not signed in"},
        403: {"description": "Not your account"},
    },
)
async def list_user_credits(
    current_user: SelfUserDep,
    credits: CreditServiceDep,
    pagination: PaginationDep,
) -> Page[CreditTransactionItem]:
    items, total = await credits.list_transactions(
        current_user.id, limit=pagination.limit, offset=pagination.offset
    )
    return Page(
        items=[CreditTransactionItem.model_validate(item) for item in items],
        meta=PageMeta.build(page=pagination.page, page_size=pagination.page_size, total=total),
    )


@router.get(
    "/{user_id}/credits/balance",
    response_model=CreditBalanceResponse,
    summary="Get a credit balance",
    responses={
        401: {"description": "Not signed in"},
        403: {"description": "Not your account"},
    },
)
async def get_credit_balance(
    current_user: SelfUserDep,
    credits: CreditServiceDep,
) -> CreditBalanceResponse:
    return CreditBalanceResponse(
        user_id=current_user.id,
        balance=await credits.get_balance(current_user.id),
        total_earned=await credits.get_total_earned(current_user.id),
    )
