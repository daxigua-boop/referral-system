"""Tests for the credit ledger."""

import asyncio

from httpx import AsyncClient

from tests.conftest import accept_invite, create_user, sign_in_as, sign_out


class TestCreditLedger:
    async def test_new_user_has_an_empty_ledger(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")

        response = await client.get(f"/api/v1/users/{alice['id']}/credits")
        body = response.json()

        assert response.status_code == 200
        assert body["items"] == []
        assert body["meta"]["total"] == 0

    async def test_each_referral_appends_one_entry(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]
        await accept_invite(client, code, "Bob", "bob@example.com")
        await accept_invite(client, code, "Charlie", "charlie@example.com")

        # Accepting an invite signs the client in as the invitee, so read Alice's
        # own ledger as Alice - nobody else is allowed to.
        await sign_in_as(client, "alice@example.com")
        body = (await client.get(f"/api/v1/users/{alice['id']}/credits")).json()

        assert body["meta"]["total"] == 2
        assert all(item["amount"] == 100 for item in body["items"])
        assert all(item["reason"] == "REFERRAL_BONUS" for item in body["items"])

    async def test_entries_explain_who_triggered_them(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")

        await sign_in_as(client, "alice@example.com")
        body = (await client.get(f"/api/v1/users/{alice['id']}/credits")).json()

        assert "Bob" in body["items"][0]["description"]

    async def test_balance_after_snapshots_the_running_total(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]
        await accept_invite(client, code, "Bob", "bob@example.com")
        await accept_invite(client, code, "Charlie", "charlie@example.com")
        await accept_invite(client, code, "Dave", "dave@example.com")

        await sign_in_as(client, "alice@example.com")
        body = (await client.get(f"/api/v1/users/{alice['id']}/credits")).json()
        # Newest first.
        snapshots = [item["balance_after"] for item in body["items"]]

        assert snapshots == [300, 200, 100]

    async def test_derived_balance_matches_the_ledger_sum(self, client: AsyncClient) -> None:
        """The ledger is the source of truth; the balance must reconcile with it."""
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]
        for i in range(4):
            await accept_invite(client, code, f"User {i}", f"user{i}@example.com")

        await sign_in_as(client, "alice@example.com")
        ledger = (await client.get(f"/api/v1/users/{alice['id']}/credits")).json()
        balance = (await client.get(f"/api/v1/users/{alice['id']}/credits/balance")).json()

        assert balance["balance"] == sum(item["amount"] for item in ledger["items"])
        assert balance["balance"] == 400
        assert balance["total_earned"] == 400

    async def test_ledger_is_paginated_newest_first(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]
        for i in range(5):
            await accept_invite(client, code, f"User {i}", f"user{i}@example.com")

        await sign_in_as(client, "alice@example.com")
        page = (
            await client.get(
                f"/api/v1/users/{alice['id']}/credits", params={"page": 1, "page_size": 2}
            )
        ).json()

        assert len(page["items"]) == 2
        assert page["items"][0]["balance_after"] == 500
        assert page["meta"]["has_next"] is True

    async def test_another_users_ledger_is_forbidden(self, client: AsyncClient) -> None:
        """The strongest privacy assertion in the suite.

        A ledger is a full transaction history. Before authentication existed the
        dashboard hid it in the UI while this endpoint served it to anyone who
        knew a user id.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com")  # client is now Bob

        response = await client.get(f"/api/v1/users/{alice['id']}/credits")

        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"

    async def test_ledger_requires_a_session(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        sign_out(client)

        response = await client.get(f"/api/v1/users/{alice['id']}/credits")

        assert response.status_code == 401

    async def test_balance_of_another_user_is_forbidden(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await create_user(client, "Bob", "bob@example.com")

        response = await client.get(f"/api/v1/users/{alice['id']}/credits/balance")

        assert response.status_code == 403


class TestLedgerReconcilesUnderConcurrency:
    """``balance_after`` must stay a truthful running total when awards race.

    Computing the snapshot is a read-then-write cycle, so concurrent awards to
    the same inviter can both read the same balance and write the same
    ``balance_after`` - leaving a ledger where the audit trail no longer adds up,
    even though ``SUM(amount)`` is still correct.

    Honest limitation: these run against SQLite, whose write locking happens to
    serialise these requests, so they would still pass if the row lock in
    ``CreditService.award`` were removed. They are regression cover for the
    observable invariant, *not* proof that the protection exists - that is
    asserted structurally in ``test_ledger_locking.py``, because the lock only
    has teeth on an engine with row-level locking (PostgreSQL in deployment).
    """

    async def test_snapshots_form_a_gapless_sequence(self, concurrent_client: AsyncClient) -> None:
        client = concurrent_client
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]

        results = await asyncio.gather(
            *[accept_invite(client, code, f"User {i}", f"user{i}@example.com") for i in range(5)],
            return_exceptions=True,
        )
        accepted = [r for r in results if not isinstance(r, BaseException) and r.status_code == 201]
        assert len(accepted) == 5, "all five invitees are distinct, so none may be rejected"

        await sign_in_as(client, "alice@example.com")
        ledger = (
            await client.get(f"/api/v1/users/{alice['id']}/credits", params={"page_size": 50})
        ).json()
        snapshots = sorted(item["balance_after"] for item in ledger["items"])

        # Each award is 100, so the snapshots must be 100..500 with no repeats.
        # A duplicate here is the signature of a lost update.
        assert snapshots == [100, 200, 300, 400, 500]

    async def test_latest_snapshot_equals_the_derived_balance(
        self, concurrent_client: AsyncClient
    ) -> None:
        """The reconciliation invariant the README promises: snapshot == SUM(amount)."""
        client = concurrent_client
        alice = await create_user(client, "Alice", "alice@example.com")
        code = alice["referral_code"]

        await asyncio.gather(
            *[accept_invite(client, code, f"User {i}", f"user{i}@example.com") for i in range(5)],
            return_exceptions=True,
        )

        await sign_in_as(client, "alice@example.com")
        ledger = (
            await client.get(f"/api/v1/users/{alice['id']}/credits", params={"page_size": 50})
        ).json()
        balance = (await client.get(f"/api/v1/users/{alice['id']}/credits/balance")).json()

        highest_snapshot = max(item["balance_after"] for item in ledger["items"])
        assert (
            highest_snapshot
            == balance["balance"]
            == sum(item["amount"] for item in ledger["items"])
        )

    async def test_two_sided_rewards_do_not_corrupt_either_ledger(
        self, concurrent_client: AsyncClient
    ) -> None:
        """Two inviters racing in parallel must not block or corrupt each other.

        The lock is per-user, so these referrals are independent; this guards
        against a fix that over-serialises or locks the wrong row.
        """
        client = concurrent_client
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = await create_user(client, "Bob", "bob@example.com")

        await asyncio.gather(
            *[
                accept_invite(client, alice["referral_code"], f"A{i}", f"a{i}@example.com")
                for i in range(3)
            ],
            *[
                accept_invite(client, bob["referral_code"], f"B{i}", f"b{i}@example.com")
                for i in range(3)
            ],
            return_exceptions=True,
        )

        for inviter, email in ((alice, "alice@example.com"), (bob, "bob@example.com")):
            await sign_in_as(client, email)
            ledger = (
                await client.get(f"/api/v1/users/{inviter['id']}/credits", params={"page_size": 50})
            ).json()
            snapshots = sorted(item["balance_after"] for item in ledger["items"])
            assert snapshots == [100, 200, 300], f"{inviter['name']}'s ledger drifted"
