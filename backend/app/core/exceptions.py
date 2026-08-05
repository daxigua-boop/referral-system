"""Domain-level exceptions.

Services raise these framework-agnostic errors; a single FastAPI exception
handler translates them into the unified HTTP error envelope. This keeps the
service layer free of any HTTP concern and therefore trivially unit-testable.
"""

from typing import Any


class DomainError(Exception):
    """Base class for all expected business errors."""

    status_code: int = 400
    code: str = "DOMAIN_ERROR"
    message: str = "A domain error occurred."

    def __init__(
        self,
        message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.message
        self.details = details or {}
        super().__init__(self.message)


class NotFoundError(DomainError):
    status_code = 404
    code = "NOT_FOUND"
    message = "Resource not found."


class UserNotFoundError(NotFoundError):
    code = "USER_NOT_FOUND"
    message = "User not found."


class ReferralCodeNotFoundError(NotFoundError):
    code = "REFERRAL_CODE_NOT_FOUND"
    message = "This invite link is invalid or has expired."


class ConflictError(DomainError):
    status_code = 409
    code = "CONFLICT"
    message = "Resource conflict."


class EmailAlreadyRegisteredError(ConflictError):
    code = "EMAIL_ALREADY_REGISTERED"
    message = "This email address is already registered."


class AlreadyReferredError(ConflictError):
    code = "ALREADY_REFERRED"
    message = "This user has already been referred by someone else."


class ValidationError(DomainError):
    # 422 spelled out rather than the Starlette constant, whose name differs
    # across versions.
    status_code = 422
    code = "VALIDATION_ERROR"
    message = "Invalid request payload."


class SelfReferralError(DomainError):
    status_code = 400
    code = "SELF_REFERRAL_NOT_ALLOWED"
    message = "You cannot accept your own invite link."


class InvalidCredentialsError(DomainError):
    """Wrong password *or* unknown email - deliberately indistinguishable.

    Separate messages ("no such account" vs "wrong password") would turn the
    login endpoint into a membership oracle: an attacker could confirm which
    addresses are registered without ever guessing a password.
    """

    status_code = 401
    code = "INVALID_CREDENTIALS"
    message = "Incorrect email or password."


class AccountLockedError(DomainError):
    """Too many failed attempts for this account.

    Reported distinctly from a bad password on purpose: the caller has already
    proven they know the address, so this leaks nothing new, and hiding it would
    leave a legitimate user unable to tell "wrong password" from "temporarily
    locked out".
    """

    status_code = 429
    code = "ACCOUNT_LOCKED"
    message = "Too many failed sign-in attempts. Please try again later."


class NotAuthenticatedError(DomainError):
    status_code = 401
    code = "NOT_AUTHENTICATED"
    message = "You must be signed in to do that."


class ForbiddenError(DomainError):
    status_code = 403
    code = "FORBIDDEN"
    message = "You do not have access to this resource."


class CodeGenerationError(DomainError):
    status_code = 500
    code = "CODE_GENERATION_FAILED"
    message = "Could not allocate a unique referral code, please retry."
