"""Tests for user registration and profile endpoints."""

from httpx import AsyncClient

from tests.conftest import DEFAULT_PASSWORD, create_user, sign_out


class TestCreateUser:
    async def test_creates_user_with_referral_code(self, client: AsyncClient) -> None:
        user = await create_user(client, "Alice", "alice@example.com")

        assert user["name"] == "Alice"
        assert user["email"] == "alice@example.com"
        assert len(user["referral_code"]) == 8
        assert user["id"]

    async def test_password_is_never_echoed_back(self, client: AsyncClient) -> None:
        """Neither the password nor its hash may appear in a response body."""
        user = await create_user(client, "Alice", "alice@example.com")

        assert "password" not in user
        assert "password_hash" not in user
        assert DEFAULT_PASSWORD not in str(user)

    async def test_signup_signs_the_user_in(self, client: AsyncClient) -> None:
        """A new account is usable immediately, with no second login round trip."""
        user = await create_user(client, "Alice", "alice@example.com")

        me = await client.get("/api/v1/auth/me")

        assert me.status_code == 200
        assert me.json()["id"] == user["id"]

    async def test_each_user_gets_a_distinct_code(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = await create_user(client, "Bob", "bob@example.com")

        assert alice["referral_code"] != bob["referral_code"]

    async def test_duplicate_email_is_rejected(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")

        response = await client.post(
            "/api/v1/users",
            json={
                "name": "Alice Again",
                "email": "ALICE@example.com",
                "password": DEFAULT_PASSWORD,
            },
        )

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    async def test_gmail_aliases_cannot_create_duplicate_accounts(
        self, client: AsyncClient
    ) -> None:
        await create_user(client, "Alice", "alice@gmail.com")

        response = await client.post(
            "/api/v1/users",
            json={
                "name": "Alice",
                "email": "al.ice+ref@gmail.com",
                "password": DEFAULT_PASSWORD,
            },
        )

        assert response.status_code == 409

    async def test_invalid_email_is_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/users",
            json={"name": "X", "email": "not-an-email", "password": DEFAULT_PASSWORD},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_blank_name_is_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/users",
            json={"name": "   ", "email": "x@example.com", "password": DEFAULT_PASSWORD},
        )

        assert response.status_code == 422

    async def test_short_password_is_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/users",
            json={"name": "Alice", "email": "alice@example.com", "password": "short"},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    async def test_missing_password_is_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/users", json={"name": "Alice", "email": "alice@example.com"}
        )

        assert response.status_code == 422

    async def test_whitespace_only_password_is_rejected(self, client: AsyncClient) -> None:
        response = await client.post(
            "/api/v1/users",
            json={"name": "Alice", "email": "alice@example.com", "password": "          "},
        )

        assert response.status_code == 422

    async def test_no_user_is_created_when_validation_fails(self, client: AsyncClient) -> None:
        """A rejected signup must not leave a half-registered account behind."""
        await client.post(
            "/api/v1/users",
            json={"name": "Alice", "email": "alice@example.com", "password": "short"},
        )

        # If a row had been written, signing in would succeed or the email would
        # now be taken; neither may be the case.
        retry = await create_user(client, "Alice", "alice@example.com")
        assert retry["email"] == "alice@example.com"


class TestUserProfile:
    async def test_new_user_starts_at_zero(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.get(f"/api/v1/users/{alice['id']}")
        body = response.json()

        assert response.status_code == 200
        assert body["balance"] == 0
        assert body["total_earned"] == 0
        assert body["successful_referrals"] == 0
        assert body["invited_by"] is None
        assert body["referral_link"].endswith(f"/ref/{alice['referral_code']}")

    async def test_unknown_user_is_forbidden_not_disclosed(self, client: AsyncClient) -> None:
        """An id that is not yours returns 403, whether or not it exists.

        Answering 404 for a non-existent id and 403 for a real one would let a
        caller probe which ids are real, so the guard runs before any lookup.
        """
        await create_user(client, "Alice", "alice@example.com")

        response = await client.get("/api/v1/users/does-not-exist")

        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"

    async def test_profile_requires_a_session(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await client.get(f"/api/v1/users/{alice['id']}")

        assert response.status_code == 401
        assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"

    async def test_list_users_is_paginated(self, client: AsyncClient) -> None:
        for i in range(5):
            await create_user(client, f"User {i}", f"user{i}@example.com")

        response = await client.get("/api/v1/users", params={"page": 1, "page_size": 2})
        body = response.json()

        assert len(body["items"]) == 2
        assert body["meta"]["total"] == 5
        assert body["meta"]["total_pages"] == 3
        assert body["meta"]["has_next"] is True

    async def test_list_users_requires_a_session(self, client: AsyncClient) -> None:
        """The directory exposes every member's email, so it is not public."""
        await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await client.get("/api/v1/users")

        assert response.status_code == 401
