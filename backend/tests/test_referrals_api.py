"""Tests for the referral flow - the core of the exercise."""

import asyncio

from httpx import AsyncClient

from tests.conftest import (
    DEFAULT_PASSWORD,
    accept_invite,
    create_user,
    sign_in_as,
    sign_out,
)


class TestReferralCodeLookup:
    async def test_valid_code_reveals_only_the_inviter_name(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        # A visitor holding an invite link has no account yet, so this must work
        # unauthenticated - which is also why it may not leak anything private.
        sign_out(client)

        response = await client.get(f"/api/v1/referrals/code/{alice['referral_code']}")
        body = response.json()

        assert response.status_code == 200
        assert body["valid"] is True
        assert body["inviter_name"] == "Alice"
        assert body["reward_credits"] == 100
        # The landing page is public, so no email / id must leak.
        assert "email" not in body
        assert "inviter_id" not in body

    async def test_lookup_is_case_insensitive(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.get(f"/api/v1/referrals/code/{alice['referral_code'].lower()}")

        assert response.status_code == 200

    async def test_unknown_code_returns_404(self, client: AsyncClient) -> None:
        response = await client.get("/api/v1/referrals/code/NOPE1234")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "REFERRAL_CODE_NOT_FOUND"


class TestAcceptReferral:
    async def test_happy_path_awards_100_credits(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        body = response.json()

        assert response.status_code == 201
        assert body["invitee"]["name"] == "Bob"
        assert body["inviter"]["name"] == "Alice"
        assert body["credits_awarded_to_inviter"] == 100
        assert body["inviter_balance"] == 100

    async def test_accepting_an_invite_signs_the_invitee_in(self, client: AsyncClient) -> None:
        """The invitee lands on their own dashboard without a separate login."""
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        bob = response.json()["invitee"]

        me = await client.get("/api/v1/auth/me")
        assert me.status_code == 200
        assert me.json()["id"] == bob["id"]

    async def test_invitee_can_sign_in_again_later(self, client: AsyncClient) -> None:
        """The password supplied when accepting an invite is a real credential."""
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = (
            await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        ).json()["invitee"]
        sign_out(client)

        signed_in = await sign_in_as(client, "bob@example.com")

        assert signed_in["id"] == bob["id"]

    async def test_invitee_receives_their_own_referral_link(self, client: AsyncClient) -> None:
        """The growth loop: a new user can immediately invite others."""
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        body = response.json()

        assert body["invitee"]["referral_code"] != alice["referral_code"]
        assert body["invitee_referral_link"].endswith(f"/ref/{body['invitee']['referral_code']}")

    async def test_credits_accumulate_across_referrals(self, client: AsyncClient) -> None:
        """The scenario spelled out in the brief: 0 -> 100 -> 200."""
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]

        first = await accept_invite(client, code, "Bob", "bob@example.com")
        second = await accept_invite(client, code, "Charlie", "charlie@example.com")

        assert first.json()["inviter_balance"] == 100
        assert second.json()["inviter_balance"] == 200

        # Accepting an invite leaves the client signed in as the invitee, so
        # reading Alice's own dashboard requires being Alice again.
        await sign_in_as(client, "alice@example.com")
        profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()
        assert profile["balance"] == 200
        assert profile["successful_referrals"] == 2

    async def test_referral_relationship_is_visible_from_both_sides(
        self, client: AsyncClient
    ) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = (
            await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        ).json()["invitee"]

        # Already signed in as Bob after accepting.
        bob_profile = (await client.get(f"/api/v1/users/{bob['id']}")).json()

        await sign_in_as(client, "alice@example.com")
        alice_referrals = (await client.get(f"/api/v1/users/{alice['id']}/referrals")).json()

        assert bob_profile["invited_by"]["name"] == "Alice"
        assert alice_referrals["meta"]["total"] == 1
        assert alice_referrals["items"][0]["invitee"]["name"] == "Bob"

    async def test_multi_level_referrals_do_not_pay_the_grandparent(
        self, client: AsyncClient
    ) -> None:
        """Rewards are single-level by design: Alice -> Bob -> Charlie pays 100 each."""
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = (
            await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        ).json()["invitee"]
        await accept_invite(client, bob["referral_code"], "Charlie", "charlie@example.com")

        await sign_in_as(client, "alice@example.com")
        alice_profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()

        await sign_in_as(client, "bob@example.com")
        bob_profile = (await client.get(f"/api/v1/users/{bob['id']}")).json()

        assert alice_profile["balance"] == 100
        assert bob_profile["balance"] == 100


class TestReferralGuardRails:
    async def test_unknown_code_cannot_create_a_user(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, "BADCODE1", "Bob", "bob@example.com")

        assert response.status_code == 404
        # The whole transaction must roll back - no orphan user left behind.
        users = (await client.get("/api/v1/users")).json()
        assert users["meta"]["total"] == 1, "only Alice may exist"

    async def test_self_referral_is_rejected(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "Alice", "alice@example.com")

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "SELF_REFERRAL_NOT_ALLOWED"

    async def test_self_referral_via_email_alias_is_rejected(self, client: AsyncClient) -> None:
        """Email normalisation closes the obvious way to farm your own link."""
        alice = await create_user(client, "Alice", "alice@gmail.com")

        response = await accept_invite(
            client, alice["referral_code"], "Alice", "al.ice+farm@gmail.com"
        )

        assert response.status_code == 400
        assert response.json()["error"]["code"] == "SELF_REFERRAL_NOT_ALLOWED"

    async def test_existing_email_cannot_be_referred_again(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com")

        response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    async def test_a_referral_cannot_hijack_an_existing_account(self, client: AsyncClient) -> None:
        """Re-registering a known email must not overwrite its password.

        Otherwise the accept endpoint would be an unauthenticated password reset:
        submit somebody's address with a password of your choosing and take over
        the account, collecting a referral bonus on the way.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com", password="bobs-own-password")

        await accept_invite(
            client,
            alice["referral_code"],
            "Bob",
            "bob@example.com",
            password="attacker-chosen-password",
        )
        sign_out(client)

        # The attacker's password must not work...
        hijack = await client.post(
            "/api/v1/auth/login",
            json={"email": "bob@example.com", "password": "attacker-chosen-password"},
        )
        assert hijack.status_code == 401

        # ...and Bob's own must still work.
        await sign_in_as(client, "bob@example.com", "bobs-own-password")

    async def test_no_credits_are_paid_when_referral_fails(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com")

        await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")

        await sign_in_as(client, "alice@example.com")
        profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()
        assert profile["balance"] == 0
        assert profile["successful_referrals"] == 0

    async def test_replayed_request_pays_only_once(self, client: AsyncClient) -> None:
        """Idempotency: a double-submitted form must not pay twice."""
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]

        first = await accept_invite(client, code, "Bob", "bob@example.com")
        replay = await accept_invite(client, code, "Bob", "bob@example.com")

        assert first.status_code == 201
        assert replay.status_code == 409

        await sign_in_as(client, "alice@example.com")
        profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()
        assert profile["balance"] == 100

    async def test_concurrent_duplicate_submissions_pay_once(
        self, concurrent_client: AsyncClient
    ) -> None:
        """Under concurrency the DB constraint - not the read check - saves us.

        Uses a file-backed database so each request really gets its own
        connection; with an in-memory DB the sessions would serialise and the
        race would never happen.
        """
        client = concurrent_client
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]

        results = await asyncio.gather(
            *[accept_invite(client, code, "Bob", "bob@example.com") for _ in range(5)],
            return_exceptions=True,
        )

        successes = [
            r for r in results if not isinstance(r, BaseException) and r.status_code == 201
        ]
        assert len(successes) == 1, "exactly one of the racing requests may win"

        await sign_in_as(client, "alice@example.com")
        profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()
        assert profile["balance"] == 100
        assert profile["successful_referrals"] == 1

    async def test_validation_errors_use_the_shared_envelope(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.post(
            f"/api/v1/referrals/code/{alice['referral_code']}/accept",
            json={"name": "", "email": "bob@example.com", "password": DEFAULT_PASSWORD},
        )

        assert response.status_code == 422
        assert "error" in response.json()


class TestAcceptReferralInputValidation:
    """The accept path must validate exactly like ``POST /users``.

    Both endpoints create a user and echo it back through ``UserResponse``, so a
    payload that the response model cannot serialise has to be rejected *before*
    the transaction commits. A laxer rule here used to let the write land and
    then fail during serialisation, returning 500 while the invitee existed and
    the inviter had already been paid.
    """

    async def test_malformed_email_is_rejected_before_anything_is_written(
        self, client: AsyncClient
    ) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.post(
            f"/api/v1/referrals/code/{alice['referral_code']}/accept",
            json={"name": "Bob", "email": "not-an-email", "password": DEFAULT_PASSWORD},
        )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

        # The critical part: a rejected payload must leave no trace. Asserting
        # only on the status code would still pass while credits leaked.
        profile = (await client.get(f"/api/v1/users/{alice['id']}")).json()
        assert profile["balance"] == 0
        assert profile["successful_referrals"] == 0

        users = (await client.get("/api/v1/users")).json()
        assert users["meta"]["total"] == 1, "only Alice may exist"

    async def test_blank_name_is_rejected(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "   ", "bob@example.com")

        assert response.status_code == 422
        users = (await client.get("/api/v1/users")).json()
        assert users["meta"]["total"] == 1

    async def test_weak_password_is_rejected(self, client: AsyncClient) -> None:
        """The password rule applies to the invited path too, not just signup."""
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(
            client, alice["referral_code"], "Bob", "bob@example.com", password="short"
        )

        assert response.status_code == 422
        users = (await client.get("/api/v1/users")).json()
        assert users["meta"]["total"] == 1, "no invitee, and no bonus, on a rejected payload"

    async def test_accepted_name_is_trimmed(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await accept_invite(client, alice["referral_code"], "  Bob  ", "bob@example.com")

        assert response.status_code == 201
        assert response.json()["invitee"]["name"] == "Bob"

    async def test_overlong_email_is_rejected(self, client: AsyncClient) -> None:
        """Longer than the ``users.email`` column - reject at the edge, not the DB."""
        alice = await create_user(client, "Alice", "alice@example.com")
        long_email = f"{'a' * 320}@example.com"

        response = await accept_invite(client, alice["referral_code"], "Bob", long_email)

        assert response.status_code == 422

    async def test_both_signup_paths_reject_the_same_payloads(self, client: AsyncClient) -> None:
        """Guards against the two schemas drifting apart again."""
        alice = await create_user(client, "Alice", "alice@example.com")
        bad_payloads = [
            {"name": "Bob", "email": "not-an-email", "password": DEFAULT_PASSWORD},
            {"name": "   ", "email": "bob@example.com", "password": DEFAULT_PASSWORD},
            {"name": "Bob", "password": DEFAULT_PASSWORD},
            {"email": "bob@example.com", "password": DEFAULT_PASSWORD},
            # Password rules must match too, now that both paths take one.
            {"name": "Bob", "email": "bob@example.com", "password": "short"},
            {"name": "Bob", "email": "bob@example.com"},
        ]

        for payload in bad_payloads:
            standalone = await client.post("/api/v1/users", json=payload)
            referred = await client.post(
                f"/api/v1/referrals/code/{alice['referral_code']}/accept", json=payload
            )
            assert standalone.status_code == referred.status_code == 422, payload
