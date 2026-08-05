"""Mapping database integrity violations to the constraint that caused them.

Why this exists
---------------
The database is the *real* guarantee behind several business invariants (one
inviter per invitee, one account per email, one bonus per referral). When a
constraint fires, the service layer has to turn it into a specific domain error
- a duplicate email is a 409 the user can act on, while an unexpected violation
is a 500 we want to hear about.

Doing that by searching for substrings like ``"email" in str(exc)`` happens to
work today, but it is guesswork: it silently degrades to a generic 500 the moment
a constraint is renamed or the driver reformats its message, and it can just as
easily match the *wrong* constraint. Neither failure shows up in tests.

So identification is centralised here and driven by the constraint's real name,
with three layers of fallback because every driver reports differently:

* **asyncpg / psycopg (PostgreSQL)** expose the constraint name as structured
  data - the reliable path, and the one that runs in production.
* **SQLite** exposes nothing structured. Its message names the offending
  ``table.column`` for unique violations and the constraint name for check
  violations, so both spellings are matched.

``tests/test_integrity.py`` asserts every name below still exists in the ORM
metadata, so renaming a constraint breaks the build instead of quietly
downgrading a 409 into a 500.
"""

import enum
import re

from sqlalchemy.exc import IntegrityError


class Constraint(enum.StrEnum):
    """Database constraints whose violation carries a business meaning.

    Values are the exact names emitted by the naming convention in
    ``app.db.base``, which is what the drivers report back to us.
    """

    USER_EMAIL_UNIQUE = "ix_users_email_normalized"
    USER_REFERRAL_CODE_UNIQUE = "ix_users_referral_code"
    REFERRAL_INVITEE_UNIQUE = "uq_referrals_invitee_id"
    REFERRAL_NO_SELF = "ck_referrals_no_self_referral"
    CREDIT_IDEMPOTENCY = "uq_credit_transactions_idempotency"


# SQLite reports unique violations as "UNIQUE constraint failed: <table>.<col>"
# rather than naming the index, so the columns behind each constraint are mapped
# too. Order matters for the composite key: the most specific match wins.
_COLUMN_SIGNATURES: tuple[tuple[Constraint, tuple[str, ...]], ...] = (
    (
        Constraint.CREDIT_IDEMPOTENCY,
        (
            "credit_transactions.user_id",
            "credit_transactions.reason",
            "credit_transactions.source_type",
            "credit_transactions.source_id",
        ),
    ),
    (Constraint.USER_EMAIL_UNIQUE, ("users.email_normalized",)),
    (Constraint.USER_REFERRAL_CODE_UNIQUE, ("users.referral_code",)),
    (Constraint.REFERRAL_INVITEE_UNIQUE, ("referrals.invitee_id",)),
)


def _structured_constraint_name(exc: IntegrityError) -> str | None:
    """Read the constraint name from the driver, when it provides one.

    asyncpg attaches its own exception as ``__cause__`` with a
    ``constraint_name`` attribute; psycopg exposes the same through ``diag``.
    SQLite provides neither, hence the ``None``.
    """
    original = exc.orig
    if original is None:
        return None

    cause = getattr(original, "__cause__", None)
    for candidate in (cause, original):
        name = getattr(candidate, "constraint_name", None)
        if name:
            return str(name)
        diagnostics = getattr(candidate, "diag", None)
        name = getattr(diagnostics, "constraint_name", None)
        if name:
            return str(name)
    return None


def identify_constraint(exc: IntegrityError) -> Constraint | None:
    """Return the constraint behind ``exc``, or ``None`` if unrecognised.

    ``None`` deliberately means "we do not know": callers must re-raise rather
    than assume a benign cause, so an unmodelled violation surfaces as a 500 and
    gets logged instead of being reported as a misleading 409.
    """
    name = _structured_constraint_name(exc)
    if name is not None:
        try:
            return Constraint(name)
        except ValueError:
            # A real constraint we have not modelled - treat as unknown rather
            # than falling through to fuzzy text matching, which could mislabel it.
            return None

    message = str(exc.orig)
    for constraint in Constraint:
        if constraint.value in message:
            return constraint

    # SQLite unique violations: match on the columns named in the message.
    normalised = message.lower()
    columns = set(re.findall(r"\b\w+\.\w+\b", normalised))
    for constraint, signature in _COLUMN_SIGNATURES:
        if columns and columns.issubset({column.lower() for column in signature}):
            return constraint
    return None
