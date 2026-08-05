"""Tests for authentication: sessions, credential handling and throttling.

These cover the properties that make the feature worth having, rather than just
"login returns 200": that failures are indistinguishable, that a session can
actually be revoked, and that the account lockout engages.
"""

import asyncio

import pytest
from httpx import AsyncClient

from app.core.config import settings
from app.core.security import hash_password, verify_password
from tests.conftest import DEFAULT_PASSWORD, create_user, login, sign_in_as, sign_out


class TestPasswordHashing:
    """Unit-level properties of the hashing primitives."""

    async def test_hash_is_not_the_password(self) -> None:
        digest = await hash_password("hunter2-hunter2")

        assert digest != "hunter2-hunter2"
        assert "hunter2" not in digest

    async def test_hash_is_salted(self) -> None:
        """Equal passwords must not produce equal hashes.

        Without a per-hash salt, identical passwords would be visibly identical
        in the database, and one cracked hash would reveal every account sharing
        it.
        """
        first = await hash_password(DEFAULT_PASSWORD)
        second = await hash_password(DEFAULT_PASSWORD)

        assert first != second

    async def test_correct_password_verifies(self) -> None:
        digest = await hash_password(DEFAULT_PASSWORD)

        assert await verify_password(DEFAULT_PASSWORD, digest) is True

    async def test_wrong_password_does_not_verify(self) -> None:
        digest = await hash_password(DEFAULT_PASSWORD)

        assert await verify_password("not-the-password", digest) is False

    async def test_missing_hash_never_verifies(self) -> None:
        """The unknown-user path must fail even though it runs a real comparison."""
        assert await verify_password(DEFAULT_PASSWORD, None) is False

    async def test_long_password_is_not_truncated(self) -> None:
        """Two passwords differing only past byte 72 must not be interchangeable.

        This is the concrete reason for choosing argon2 over bcrypt: bcrypt
        silently ignores input beyond 72 bytes, so these two would verify against
        each other's hashes.
        """
        base = "a" * 72
        digest = await hash_password(base + "-first")

        assert await verify_password(base + "-second", digest) is False

    async def test_malformed_hash_fails_closed(self) -> None:
        """A corrupt stored hash must deny access, not raise a 500."""
        assert await verify_password(DEFAULT_PASSWORD, "not-a-valid-hash") is False


class TestLogin:
    async def test_correct_credentials_sign_in(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await login(client, "alice@example.com")

        assert response.status_code == 200
        assert response.json()["id"] == alice["id"]

    async def test_login_sets_an_httponly_cookie(self, client: AsyncClient) -> None:
        """The token must be unreadable by JavaScript, unlike a localStorage value."""
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await login(client, "alice@example.com")
        cookie_header = response.headers["set-cookie"].lower()

        assert settings.session_cookie_name in cookie_header
        assert "httponly" in cookie_header
        assert "samesite=lax" in cookie_header

    async def test_email_is_normalised_for_login(self, client: AsyncClient) -> None:
        """Signing in must accept the same aliases that identify the account."""
        alice = await create_user(client, "Alice", "alice@gmail.com")
        sign_out(client)

        response = await login(client, "AL.ICE+tag@gmail.com")

        assert response.status_code == 200
        assert response.json()["id"] == alice["id"]

    async def test_wrong_password_is_rejected(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await login(client, "alice@example.com", "wrong-password")

        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_CREDENTIALS"

    async def test_unknown_email_is_indistinguishable_from_a_wrong_password(
        self, client: AsyncClient
    ) -> None:
        """Both must return the identical response.

        Any difference - status, code or message - turns this endpoint into an
        oracle for which addresses are registered.
        """
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        wrong_password = await login(client, "alice@example.com", "wrong-password")
        unknown_email = await login(client, "nobody@example.com", "wrong-password")

        assert wrong_password.status_code == unknown_email.status_code == 401
        assert wrong_password.json() == unknown_email.json()

    async def test_failed_login_does_not_set_a_cookie(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await login(client, "alice@example.com", "wrong-password")

        assert settings.session_cookie_name not in response.cookies

    async def test_a_successful_login_clears_earlier_failures(self, client: AsyncClient) -> None:
        """Mistyping twice then succeeding must not leave the account near lockout."""
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        for _ in range(settings.max_failed_logins - 1):
            await login(client, "alice@example.com", "wrong-password")
        assert (await login(client, "alice@example.com")).status_code == 200

        # The counter reset, so the allowance is full again rather than exhausted.
        sign_out(client)
        for _ in range(settings.max_failed_logins - 1):
            attempt = await login(client, "alice@example.com", "wrong-password")
            assert attempt.status_code == 401, "lockout engaged too early"


class TestLoginThrottling:
    async def test_account_locks_after_repeated_failures(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        for _ in range(settings.max_failed_logins):
            await login(client, "alice@example.com", "wrong-password")

        response = await login(client, "alice@example.com", "wrong-password")

        assert response.status_code == 429
        assert response.json()["error"]["code"] == "ACCOUNT_LOCKED"

    async def test_lockout_rejects_even_the_correct_password(self, client: AsyncClient) -> None:
        """Otherwise the throttle would not slow an attacker down at all."""
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        for _ in range(settings.max_failed_logins):
            await login(client, "alice@example.com", "wrong-password")

        response = await login(client, "alice@example.com", DEFAULT_PASSWORD)

        assert response.status_code == 429

    async def test_lockout_reports_when_to_retry(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        for _ in range(settings.max_failed_logins):
            await login(client, "alice@example.com", "wrong-password")
        response = await login(client, "alice@example.com", "wrong-password")

        retry_after = response.json()["error"]["details"]["retry_after_seconds"]
        assert 0 < retry_after <= settings.login_lockout_minutes * 60

    async def test_lockout_is_per_account(self, client: AsyncClient) -> None:
        """One account being attacked must not lock everyone else out."""
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)
        await create_user(client, "Bob", "bob@example.com")
        sign_out(client)

        for _ in range(settings.max_failed_logins + 1):
            await login(client, "alice@example.com", "wrong-password")

        assert (await login(client, "bob@example.com")).status_code == 200


class TestSessionLifecycle:
    async def test_me_returns_the_signed_in_user(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.get("/api/v1/auth/me")

        assert response.status_code == 200
        assert response.json()["id"] == alice["id"]

    async def test_me_without_a_cookie_is_401(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await client.get("/api/v1/auth/me")

        assert response.status_code == 401
        assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"

    async def test_a_forged_token_is_rejected(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)
        client.cookies.set(settings.session_cookie_name, "made-up-token")

        response = await client.get("/api/v1/auth/me")

        assert response.status_code == 401

    async def test_logout_revokes_the_session_server_side(self, client: AsyncClient) -> None:
        """The point of a session table: the old token must stop working.

        Asserted by replaying the captured token rather than by trusting that the
        client dropped its cookie - a JWT would still be accepted here.
        """
        await create_user(client, "Alice", "alice@example.com")
        token = client.cookies[settings.session_cookie_name]

        assert (await client.post("/api/v1/auth/logout")).status_code == 204

        client.cookies.set(settings.session_cookie_name, token)
        assert (await client.get("/api/v1/auth/me")).status_code == 401

    async def test_logout_clears_the_cookie(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")

        await client.post("/api/v1/auth/logout")

        assert settings.session_cookie_name not in client.cookies

    async def test_logout_without_a_session_still_succeeds(self, client: AsyncClient) -> None:
        """Signing out must be idempotent - a client should always reach that state."""
        response = await client.post("/api/v1/auth/logout")

        assert response.status_code == 204

    async def test_logout_twice_still_succeeds(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        token = client.cookies[settings.session_cookie_name]

        await client.post("/api/v1/auth/logout")
        client.cookies.set(settings.session_cookie_name, token)

        assert (await client.post("/api/v1/auth/logout")).status_code == 204

    async def test_logging_out_one_device_leaves_others_signed_in(
        self, session_factory, client: AsyncClient
    ) -> None:
        """Two sessions for one user are independent."""
        from tests.conftest import _build_client

        await create_user(client, "Alice", "alice@example.com")

        async with _build_client(session_factory) as other_device:
            await login(other_device, "alice@example.com")
            assert (await other_device.get("/api/v1/auth/me")).status_code == 200

            await client.post("/api/v1/auth/logout")

            assert (await client.get("/api/v1/auth/me")).status_code == 401
            assert (await other_device.get("/api/v1/auth/me")).status_code == 200

    async def test_each_login_issues_a_distinct_token(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")
        first = client.cookies[settings.session_cookie_name]
        sign_out(client)

        await login(client, "alice@example.com")
        second = client.cookies[settings.session_cookie_name]

        assert first != second

    async def test_revoke_all_for_user_only_affects_that_user(
        self, client: AsyncClient, db_session
    ) -> None:
        """The "sign out everywhere" primitive revokes one user's sessions only.

        `revoke_all_for_user` has no endpoint behind it yet - the README lists it
        as the operation a password change would need - so the only thing
        keeping it from silently rotting is a test that pins what it does:
        every live session for the target user dies, nobody else's does.
        """
        from datetime import UTC, datetime

        from sqlalchemy import select

        from app.models.session import Session
        from app.repositories.session_repository import SessionRepository

        alice = await create_user(client, "Alice", "alice@example.com")
        await sign_in_as(client, "alice@example.com")  # a second live session for Alice
        bob = await create_user(client, "Bob", "bob@example.com")  # client is now Bob

        await SessionRepository(db_session).revoke_all_for_user(alice["id"], now=datetime.now(UTC))

        rows = (await db_session.execute(select(Session))).scalars().all()
        alice_sessions = [row for row in rows if row.user_id == alice["id"]]
        bob_sessions = [row for row in rows if row.user_id == bob["id"]]

        assert alice_sessions, "expected Alice to hold live sessions"
        assert all(row.revoked_at is not None for row in alice_sessions)
        assert bob_sessions, "expected Bob to hold a live session"
        assert all(row.revoked_at is None for row in bob_sessions)


class TestSessionTokenStorage:
    async def test_the_raw_token_is_never_stored(self, client: AsyncClient, db_session) -> None:
        """A leaked database must not yield usable session tokens.

        The same reasoning as password hashing, applied to the cookie.
        """
        from sqlalchemy import select

        from app.models.session import Session

        await create_user(client, "Alice", "alice@example.com")
        token = client.cookies[settings.session_cookie_name]

        stored = (await db_session.execute(select(Session.token_hash))).scalars().all()

        assert stored, "expected a session row"
        assert token not in stored


class TestAuthorisationBoundary:
    """Cross-user reads must fail, not merely be hidden by the UI."""

    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/users/{id}",
            "/api/v1/users/{id}/referrals",
            "/api/v1/users/{id}/credits",
            "/api/v1/users/{id}/credits/balance",
        ],
    )
    async def test_every_private_endpoint_rejects_another_user(
        self, client: AsyncClient, path: str
    ) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com")  # client is now Bob

        response = await client.get(path.format(id=alice["id"]))

        assert response.status_code == 403, path

    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/users/{id}",
            "/api/v1/users/{id}/referrals",
            "/api/v1/users/{id}/credits",
            "/api/v1/users/{id}/credits/balance",
        ],
    )
    async def test_every_private_endpoint_requires_a_session(
        self, client: AsyncClient, path: str
    ) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await client.get(path.format(id=alice["id"]))

        assert response.status_code == 401, path

    async def test_owner_still_has_access(self, client: AsyncClient) -> None:
        """The guard must not lock users out of their own data."""
        alice = await create_user(client, "Alice", "alice@example.com")

        for path in (
            f"/api/v1/users/{alice['id']}",
            f"/api/v1/users/{alice['id']}/referrals",
            f"/api/v1/users/{alice['id']}/credits",
            f"/api/v1/users/{alice['id']}/credits/balance",
        ):
            assert (await client.get(path)).status_code == 200, path

    async def test_concurrent_logins_are_all_valid(self, concurrent_client: AsyncClient) -> None:
        """Opening several sessions at once must not corrupt the session table."""
        client = concurrent_client
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        responses = await asyncio.gather(
            *[login(client, "alice@example.com") for _ in range(5)],
            return_exceptions=True,
        )

        assert all(not isinstance(r, BaseException) and r.status_code == 200 for r in responses)
