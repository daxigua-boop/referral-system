"""Tests for stats endpoints and the pluggable reward policy."""

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.reward_policy import RewardDecision, TieredRewardPolicy
from tests.conftest import accept_invite, create_user, sign_out


class TestStats:
    async def test_platform_stats_reflect_activity(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")

        body = (await client.get("/api/v1/stats/platform")).json()

        assert body["total_users"] == 2
        assert body["total_referrals"] == 1
        assert body["total_credits_issued"] == 100
        assert body["reward_per_referral"] == 100

    async def test_platform_stats_are_public(self, client: AsyncClient) -> None:
        """The landing page shows these before anyone has signed in.

        They are aggregates only - no names, emails or per-user figures - so
        being public costs nothing.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        sign_out(client)

        response = await client.get("/api/v1/stats/platform")

        assert response.status_code == 200
        assert response.json()["total_users"] == 2

    async def test_leaderboard_ranks_by_referral_count(self, client: AsyncClient) -> None:
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = await create_user(client, "Bob", "bob@example.com")

        await accept_invite(client, alice["referral_code"], "C", "c@example.com")
        await accept_invite(client, alice["referral_code"], "D", "d@example.com")
        await accept_invite(client, bob["referral_code"], "E", "e@example.com")

        board = (await client.get("/api/v1/stats/leaderboard")).json()

        assert board[0]["name"] == "Alice"
        assert board[0]["successful_referrals"] == 2
        assert board[1]["name"] == "Bob"

    async def test_leaderboard_never_exposes_emails(self, client: AsyncClient) -> None:
        """It is public and lists other people, so it must stay minimal.

        Names and counts are the point of a leaderboard; an email address or a
        balance would make it a data leak.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
        sign_out(client)

        board = (await client.get("/api/v1/stats/leaderboard")).json()

        assert board, "expected at least one ranked inviter"
        for entry in board:
            assert "email" not in entry
            assert "balance" not in entry

    async def test_leaderboard_is_empty_without_referrals(self, client: AsyncClient) -> None:
        await create_user(client, "Alice", "alice@example.com")

        assert (await client.get("/api/v1/stats/leaderboard")).json() == []

    async def test_leaderboard_totals_are_not_inflated_by_the_join(
        self, client: AsyncClient
    ) -> None:
        """Two referrals must read as 2 referrals and 200 credits, not 4 and 400.

        The board joins a referral count to a ledger sum. Aggregating both in one
        ``GROUP BY`` would multiply the child tables together, so an inviter with
        N referrals and N ledger rows would report N*N of each. The numbers only
        stay right because the two aggregates are computed separately, which is
        precisely what this asserts.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "C", "c@example.com")
        await accept_invite(client, alice["referral_code"], "D", "d@example.com")

        board = (await client.get("/api/v1/stats/leaderboard")).json()

        assert board[0]["successful_referrals"] == 2
        assert board[0]["total_earned"] == 200

    async def test_leaderboard_ranking_is_stable_between_calls(self, client: AsyncClient) -> None:
        """Inviters tied on count must not shuffle from one request to the next.

        Without an explicit tie-break the order is whatever the engine emits, so
        a tied leaderboard could reorder on every refresh.
        """
        alice = await create_user(client, "Alice", "alice@example.com")
        bob = await create_user(client, "Bob", "bob@example.com")
        await accept_invite(client, alice["referral_code"], "C", "c@example.com")
        await accept_invite(client, bob["referral_code"], "D", "d@example.com")

        first = (await client.get("/api/v1/stats/leaderboard")).json()
        second = (await client.get("/api/v1/stats/leaderboard")).json()

        assert [entry["user_id"] for entry in first] == [entry["user_id"] for entry in second]

    async def test_leaderboard_cost_does_not_grow_with_its_length(
        self,
        client: AsyncClient,
        session_factory: async_sessionmaker[AsyncSession],
    ) -> None:
        """The endpoint must issue the same number of queries for 1 or 5 inviters.

        This is a performance *guarantee*, not a micro-optimisation: the previous
        implementation ranked inviters and then fetched each user and each balance
        individually, so a public, uncached landing-page endpoint cost 1 + 2N
        round trips. Counting statements is the only way to stop that regressing -
        the response body looks identical either way.
        """
        statements: list[str] = []

        @event.listens_for(session_factory.kw["bind"].sync_engine, "before_cursor_execute")
        def _record(conn, cursor, statement, *args):  # type: ignore[no-untyped-def]
            statements.append(statement)

        alice = await create_user(client, "Alice", "alice@example.com")
        await accept_invite(client, alice["referral_code"], "C", "c@example.com")

        statements.clear()
        await client.get("/api/v1/stats/leaderboard")
        one_inviter = len(statements)

        for name, email in (("Bob", "bob@"), ("Dana", "dana@"), ("Erin", "erin@")):
            inviter = await create_user(client, name, f"{email}example.com")
            await accept_invite(
                client, inviter["referral_code"], f"{name}-invitee", f"i-{email}example.com"
            )

        statements.clear()
        board = (await client.get("/api/v1/stats/leaderboard")).json()

        assert len(board) == 4, "expected every inviter on the board"
        assert len(statements) == one_inviter


class TestRewardPolicy:
    """The policy seam exists so reward rules can change without touching the flow."""

    async def test_custom_policy_amount_is_honoured(self, client_with_policy) -> None:
        class DoublePolicy:
            def evaluate(self, *, inviter, invitee, inviter_referral_count) -> RewardDecision:
                return RewardDecision(
                    inviter_credits=250,
                    invitee_credits=0,
                    description="Campaign bonus",
                )

        async with client_with_policy(DoublePolicy()) as client:
            alice = await create_user(client, "Alice", "alice@example.com")
            response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")

            assert response.json()["credits_awarded_to_inviter"] == 250

    async def test_two_sided_rewards_credit_the_invitee_too(self, client_with_policy) -> None:
        class TwoSidedPolicy:
            def evaluate(self, *, inviter, invitee, inviter_referral_count) -> RewardDecision:
                return RewardDecision(
                    inviter_credits=100, invitee_credits=50, description="Two-sided"
                )

        async with client_with_policy(TwoSidedPolicy()) as client:
            alice = await create_user(client, "Alice", "alice@example.com")
            response = await accept_invite(client, alice["referral_code"], "Bob", "bob@example.com")
            body = response.json()

            assert body["credits_awarded_to_invitee"] == 50
            # Accepting leaves the client signed in as the invitee, who is
            # exactly who is allowed to read this balance.
            invitee_balance = (
                await client.get(f"/api/v1/users/{body['invitee']['id']}/credits/balance")
            ).json()
            assert invitee_balance["balance"] == 50

    @pytest.mark.parametrize(
        ("referral_count", "expected"),
        [(0, 100), (3, 100), (4, 150), (9, 150)],
    )
    def test_tiered_policy_pays_milestone_bonus(self, referral_count: int, expected: int) -> None:
        policy = TieredRewardPolicy(base=100, milestone=5, milestone_bonus=50)

        decision = policy.evaluate(
            inviter=None,  # type: ignore[arg-type]
            invitee=type("U", (), {"name": "X"})(),  # type: ignore[arg-type]
            inviter_referral_count=referral_count,
        )

        assert decision.inviter_credits == expected


class TestMeta:
    async def test_health_endpoint(self, client: AsyncClient) -> None:
        response = await client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    async def test_openapi_schema_is_served(self, client: AsyncClient) -> None:
        response = await client.get("/openapi.json")

        assert response.status_code == 200
        assert "/api/v1/referrals/code/{code}/accept" in response.json()["paths"]
