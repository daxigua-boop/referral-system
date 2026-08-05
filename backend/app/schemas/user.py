"""User-facing request/response schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator

from app.core.config import settings


class SignupFields(BaseModel):
    """Fields shared by every entry point that creates a user.

    Standalone signup and referral acceptance both persist a ``User`` and both
    echo it back through ``UserResponse``, so they must validate *identically*.
    Keeping the rules in one base class is what stops the two paths from
    drifting - a laxer field on one of them would let a row into the database
    that the response model cannot serialise, failing the request *after* the
    transaction has already committed.

    This is also why adding passwords was a small change: both signup paths pick
    up the new requirement here, so an invited user gets an account they can
    actually sign back into.
    """

    name: str = Field(min_length=1, max_length=120, description="Display name")
    # EmailStr gives RFC-compliant syntax validation for free; semantic
    # normalisation happens in the service layer. The length cap matches the
    # ``users.email`` column so an over-long address is rejected at the edge.
    email: EmailStr = Field(
        max_length=320, description="Email address, used as the unique identity"
    )
    # SecretStr so the value cannot be accidentally rendered by a ``repr()`` in a
    # log line or a traceback. The upper bound matters too: argon2's cost scales
    # with input length, so an unbounded password is a cheap denial-of-service.
    password: SecretStr = Field(
        min_length=settings.password_min_length,
        max_length=settings.password_max_length,
        description=f"At least {settings.password_min_length} characters",
    )

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @field_validator("password")
    @classmethod
    def _reject_blank_password(cls, value: SecretStr) -> SecretStr:
        # Passwords are *not* trimmed - leading/trailing spaces are legitimate
        # characters and silently removing them would break a saved password
        # manager entry. Whitespace-only is rejected as an obvious mistake.
        if not value.get_secret_value().strip():
            raise ValueError("password must not be blank")
        return value


class UserCreateRequest(SignupFields):
    """Payload for standalone signup (no inviter)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Alice",
                "email": "alice@example.com",
                "password": "correct-horse-battery",
            }
        }
    )


class LoginRequest(BaseModel):
    """Credentials for an existing account.

    No length or format constraints beyond the column limit: rejecting a login
    payload for failing today's password policy would lock out any account
    created under an older one.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"email": "alice@example.com", "password": "correct-horse-battery"}
        }
    )

    email: EmailStr = Field(max_length=320)
    password: SecretStr = Field(max_length=settings.password_max_length)


class UserResponse(BaseModel):
    # No password field exists here by design: the hash must never be
    # serialisable, so it is simply absent from every response model.
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: EmailStr
    referral_code: str
    created_at: datetime


class UserSummary(BaseModel):
    """Minimal projection used when a user is embedded in another resource."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: EmailStr
    created_at: datetime


class UserProfileResponse(BaseModel):
    """Profile page payload: identity plus the numbers that matter."""

    user: UserResponse
    referral_link: str
    balance: int = Field(description="Current credit balance derived from the ledger")
    total_earned: int = Field(description="Lifetime credits earned")
    successful_referrals: int
    invited_by: UserSummary | None = Field(
        default=None, description="The inviter, when this user joined via a referral"
    )
