"""Repositories: the only place that knows how data is queried.

Keeping SQL out of the services means the business rules can be read (and
tested) without any knowledge of SQLAlchemy, and a future migration to another
store would be contained to this package.
"""

from app.repositories.credit_repository import CreditRepository
from app.repositories.referral_repository import ReferralRepository
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository

__all__ = [
    "CreditRepository",
    "ReferralRepository",
    "SessionRepository",
    "UserRepository",
]
