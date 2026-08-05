"""Referral endpoints: link preview and the acceptance flow."""

from fastapi import APIRouter, Response, status

from app.api.cookies import set_session_cookie
from app.api.deps import ReferralServiceDep, StatsServiceDep
from app.core.config import settings
from app.schemas.referral import (
    AcceptReferralRequest,
    AcceptReferralResponse,
    ReferralCodeInfoResponse,
)
from app.schemas.user import UserResponse, UserSummary

router = APIRouter(prefix="/referrals", tags=["referrals"])


@router.get(
    "/code/{code}",
    response_model=ReferralCodeInfoResponse,
    summary="Validate an invite code",
    description=(
        "Called by the landing page before the form is shown, so an invalid link "
        "fails immediately and a valid one can greet the visitor by the inviter's name.\n\n"
        "Deliberately public - it has to work for a visitor who has no account yet - "
        "and returns only the inviter's display name, never their email or balance."
    ),
    responses={404: {"description": "Unknown or expired referral code"}},
)
async def get_referral_code_info(
    code: str, referrals: ReferralServiceDep
) -> ReferralCodeInfoResponse:
    inviter = await referrals.resolve_code(code)
    return ReferralCodeInfoResponse(
        code=inviter.referral_code,
        valid=True,
        inviter_name=inviter.name,
        reward_credits=settings.referral_reward_credits,
    )


@router.post(
    "/code/{code}/accept",
    response_model=AcceptReferralResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Accept an invite and register",
    description=(
        "Atomically creates the new user, records the referral relationship, "
        "credits the inviter and opens a session. Either all of it happens or none "
        "does - so a signed-in cookie can never refer to a user that was rolled back."
    ),
    responses={
        400: {"description": "Self-referral is not allowed"},
        404: {"description": "Unknown or expired referral code"},
        409: {"description": "Email already registered"},
    },
)
async def accept_referral(
    code: str,
    payload: AcceptReferralRequest,
    response: Response,
    referrals: ReferralServiceDep,
    stats: StatsServiceDep,
) -> AcceptReferralResponse:
    result = await referrals.accept_referral(
        code=code,
        name=payload.name,
        email=payload.email,
        password=payload.password.get_secret_value(),
    )
    set_session_cookie(response, token=result.session_token, expires_at=result.session_expires_at)
    return AcceptReferralResponse(
        invitee=UserResponse.model_validate(result.invitee),
        inviter=UserSummary.model_validate(result.inviter),
        referral_id=result.referral.id,
        credits_awarded_to_inviter=result.inviter_credits_awarded,
        inviter_balance=result.inviter_balance,
        credits_awarded_to_invitee=result.invitee_credits_awarded,
        invitee_referral_link=stats.build_referral_link(result.invitee.referral_code),
    )
