"""Referral request/response schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.user import SignupFields, UserResponse, UserSummary


class ReferralCodeInfoResponse(BaseModel):
    """Landing-page preview: validates a link and names the inviter.

    Deliberately exposes only the inviter's display name - never their email or
    id - because this endpoint is reachable by anyone holding the link.
    """

    code: str
    valid: bool
    inviter_name: str
    reward_credits: int = Field(description="Credits the inviter earns when you join")


class AcceptReferralRequest(SignupFields):
    """Payload for registering via an invite link.

    Inherits its validation from :class:`SignupFields` so this path cannot
    accept a name, email or password that ``POST /users`` would reject.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Bob",
                "email": "bob@example.com",
                "password": "correct-horse-battery",
            }
        }
    )


class ReferralItem(BaseModel):
    """One row of the inviter's referral history."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    invitee: UserSummary
    referral_code: str
    created_at: datetime


class AcceptReferralResponse(BaseModel):
    """Result of a successful referral, including the reward that was paid."""

    invitee: UserResponse
    inviter: UserSummary
    referral_id: str
    credits_awarded_to_inviter: int
    inviter_balance: int
    credits_awarded_to_invitee: int
    invitee_referral_link: str = Field(
        description="The new user's own invite link, so they can start referring immediately"
    )
