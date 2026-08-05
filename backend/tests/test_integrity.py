"""Tests for constraint identification and its use in error translation.

These cover the seam between the database and the domain errors: the mapping
from "a constraint fired" to "this is what the caller did wrong". It used to be
substring matching on driver messages, which no test could distinguish from a
correct implementation until a rename silently downgraded a 409 to a 500.
"""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AlreadyReferredError,
    CodeGenerationError,
    EmailAlreadyRegisteredError,
    SelfReferralError,
)
from app.db.base import Base
from app.db.integrity import Constraint, identify_constraint
from app.models.credit_transaction import CreditReason, CreditSourceType, CreditTransaction
from app.models.referral import Referral
from app.models.user import User
from app.services.referral_service import ReferralService
from app.services.user_service import UserService

# These tests build ORM objects directly to provoke constraint violations, so the
# hash only has to be *present* and NOT NULL - never verified. Using a literal
# keeps them from paying argon2's deliberate cost dozens of times over.
FAKE_HASH = "$argon2id$not-a-real-hash-only-needs-to-be-non-null"


def _make_user(tag: str) -> User:
    return User(
        name=f"User {tag}",
        email=f"{tag}@example.com",
        email_normalized=f"{tag}@example.com",
        password_hash=FAKE_HASH,
        referral_code=tag.upper(),
    )


class TestConstraintNamesExist:
    """The enum must stay in step with the actual schema.

    This is the test that makes the whole approach safe: renaming a constraint in
    the models without updating :class:`Constraint` fails here, instead of
    quietly turning a business error into a 500 in production.
    """

    def test_every_named_constraint_is_present_in_the_metadata(self) -> None:
        defined: set[str] = set()
        for table in Base.metadata.tables.values():
            defined.update(c.name for c in table.constraints if c.name)
            defined.update(index.name for index in table.indexes if index.name)

        missing = {c.value for c in Constraint} - defined
        assert not missing, f"constraints referenced in code but absent from the schema: {missing}"

    def test_unique_constraints_are_actually_unique(self) -> None:
        """A non-unique index would never raise, making its mapping dead code."""
        expected_unique = {
            Constraint.USER_EMAIL_UNIQUE.value,
            Constraint.USER_REFERRAL_CODE_UNIQUE.value,
        }
        unique_indexes = {
            index.name
            for table in Base.metadata.tables.values()
            for index in table.indexes
            if index.unique
        }
        assert expected_unique <= unique_indexes


class TestIdentifyConstraint:
    """Each violation must be identified from a real driver error, not a mock."""

    async def test_duplicate_email(self, db_session: AsyncSession) -> None:
        db_session.add(_make_user("dup"))
        await db_session.flush()
        db_session.add(
            User(
                name="Other",
                email="dup@example.com",
                email_normalized="dup@example.com",
                password_hash=FAKE_HASH,
                referral_code="OTHER1",
            )
        )

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is Constraint.USER_EMAIL_UNIQUE

    async def test_duplicate_referral_code(self, db_session: AsyncSession) -> None:
        db_session.add(_make_user("codea"))
        await db_session.flush()
        db_session.add(
            User(
                name="Clash",
                email="clash@example.com",
                email_normalized="clash@example.com",
                password_hash=FAKE_HASH,
                referral_code="CODEA",
            )
        )

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is Constraint.USER_REFERRAL_CODE_UNIQUE

    async def test_invitee_referred_twice(self, db_session: AsyncSession) -> None:
        first, second, invitee = _make_user("one"), _make_user("two"), _make_user("three")
        db_session.add_all([first, second, invitee])
        await db_session.flush()

        db_session.add(
            Referral(inviter_id=first.id, invitee_id=invitee.id, referral_code=first.referral_code)
        )
        await db_session.flush()
        db_session.add(
            Referral(
                inviter_id=second.id, invitee_id=invitee.id, referral_code=second.referral_code
            )
        )

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is Constraint.REFERRAL_INVITEE_UNIQUE

    async def test_self_referral_check(self, db_session: AsyncSession) -> None:
        user = _make_user("solo")
        db_session.add(user)
        await db_session.flush()
        db_session.add(
            Referral(inviter_id=user.id, invitee_id=user.id, referral_code=user.referral_code)
        )

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is Constraint.REFERRAL_NO_SELF

    async def test_credit_idempotency(self, db_session: AsyncSession) -> None:
        """The composite unique key must not be confused with a single-column one."""
        user = _make_user("ledger")
        db_session.add(user)
        await db_session.flush()

        for _ in range(2):
            db_session.add(
                CreditTransaction(
                    user_id=user.id,
                    amount=100,
                    balance_after=100,
                    reason=CreditReason.REFERRAL_BONUS,
                    source_type=CreditSourceType.REFERRAL,
                    source_id="same-source",
                )
            )
            if _ == 0:
                await db_session.flush()

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is Constraint.CREDIT_IDEMPOTENCY


class TestTranslationRefusesToGuess:
    """An unrecognised violation must stay a 500, not become a plausible 409.

    Previously any message containing "email" became EMAIL_ALREADY_REGISTERED -
    including violations that had nothing to do with a duplicate email.
    """

    async def test_unknown_constraint_is_not_identified(self, db_session: AsyncSession) -> None:
        # A NOT NULL violation is a real IntegrityError that maps to no business rule.
        db_session.add(
            User(
                name="X",
                email=None,
                email_normalized="x@example.com",
                password_hash=FAKE_HASH,
                referral_code="NULLE",
            )
        )

        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()
        assert identify_constraint(caught.value) is None

    async def test_unknown_constraint_is_re_raised_unchanged(
        self, db_session: AsyncSession
    ) -> None:
        db_session.add(
            User(
                name="X",
                email=None,
                email_normalized="y@example.com",
                password_hash=FAKE_HASH,
                referral_code="NULLF",
            )
        )
        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()

        for translated in (
            UserService._translate_integrity_error(caught.value, email="a@b.com"),
            ReferralService._translate_integrity_error(caught.value, email="a@b.com"),
        ):
            assert translated is caught.value, "an unmodelled violation must surface as a 500"


class TestTranslationMapping:
    """Constraint -> domain error, driven by the identified constraint."""

    async def test_duplicate_email_becomes_conflict(self, db_session: AsyncSession) -> None:
        db_session.add(_make_user("mapa"))
        await db_session.flush()
        db_session.add(
            User(
                name="Dup",
                email="mapa@example.com",
                email_normalized="mapa@example.com",
                password_hash=FAKE_HASH,
                referral_code="MAPB",
            )
        )
        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()

        for translated in (
            UserService._translate_integrity_error(caught.value, email="mapa@example.com"),
            ReferralService._translate_integrity_error(caught.value, email="mapa@example.com"),
        ):
            assert isinstance(translated, EmailAlreadyRegisteredError)
            assert translated.status_code == 409

    async def test_code_collision_becomes_retryable_error(self, db_session: AsyncSession) -> None:
        """Not the user's fault: a random code clash must not read as their mistake."""
        db_session.add(_make_user("mapc"))
        await db_session.flush()
        db_session.add(
            User(
                name="Clash",
                email="other@example.com",
                email_normalized="other@example.com",
                password_hash=FAKE_HASH,
                referral_code="MAPC",
            )
        )
        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()

        translated = ReferralService._translate_integrity_error(caught.value, email="o@b.com")
        assert isinstance(translated, CodeGenerationError)

    async def test_duplicate_invitee_becomes_already_referred(
        self, db_session: AsyncSession
    ) -> None:
        first, second, invitee = _make_user("mapd"), _make_user("mape"), _make_user("mapf")
        db_session.add_all([first, second, invitee])
        await db_session.flush()
        db_session.add(Referral(inviter_id=first.id, invitee_id=invitee.id, referral_code="MAPD"))
        await db_session.flush()
        db_session.add(Referral(inviter_id=second.id, invitee_id=invitee.id, referral_code="MAPE"))
        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()

        translated = ReferralService._translate_integrity_error(caught.value, email="x@b.com")
        assert isinstance(translated, AlreadyReferredError)
        assert translated.status_code == 409

    async def test_self_referral_check_becomes_bad_request(self, db_session: AsyncSession) -> None:
        user = _make_user("mapg")
        db_session.add(user)
        await db_session.flush()
        db_session.add(Referral(inviter_id=user.id, invitee_id=user.id, referral_code="MAPG"))
        with pytest.raises(IntegrityError) as caught:
            await db_session.flush()

        translated = ReferralService._translate_integrity_error(caught.value, email="x@b.com")
        assert isinstance(translated, SelfReferralError)
        assert translated.status_code == 400
