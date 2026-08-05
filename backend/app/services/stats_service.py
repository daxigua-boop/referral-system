"""Read-model aggregation for the dashboard and public stats."""

from dataclasses import dataclass

from app.repositories.credit_repository import CreditRepository
from app.repositories.referral_repository import ReferralRepository
from app.repositories.user_repository import UserRepository


@dataclass(frozen=True)
class UserStats:
    balance: int
    total_earned: int
    successful_referrals: int
    referral_link: str


@dataclass(frozen=True)
class LeaderboardEntry:
    user_id: str
    name: str
    successful_referrals: int
    total_earned: int


@dataclass(frozen=True)
class PlatformStats:
    total_users: int
    total_referrals: int
    total_credits_issued: int


class StatsService:
    """Composes several repositories into the shapes the UI actually needs.

    Doing this server-side keeps the dashboard to a single request instead of
    four chatty round-trips.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        referral_repository: ReferralRepository,
        credit_repository: CreditRepository,
        public_app_url: str,
    ) -> None:
        self._users = user_repository
        self._referrals = referral_repository
        self._credits = credit_repository
        self._public_app_url = public_app_url.rstrip("/")

    def build_referral_link(self, code: str) -> str:
        return f"{self._public_app_url}/ref/{code}"

    async def get_user_stats(self, user_id: str, referral_code: str) -> UserStats:
        return UserStats(
            balance=await self._credits.get_balance(user_id),
            total_earned=await self._credits.get_total_earned(user_id),
            successful_referrals=await self._referrals.count_by_inviter(user_id),
            referral_link=self.build_referral_link(referral_code),
        )

    async def get_leaderboard(self, limit: int = 10) -> list[LeaderboardEntry]:
        rows = await self._referrals.top_inviters(limit=limit)
        entries: list[LeaderboardEntry] = []
        for user_id, count in rows:
            user = await self._users.get_by_id(user_id)
            if user is None:
                continue
            entries.append(
                LeaderboardEntry(
                    user_id=user.id,
                    name=user.name,
                    successful_referrals=count,
                    total_earned=await self._credits.get_total_earned(user_id),
                )
            )
        return entries

    async def get_platform_stats(self) -> PlatformStats:
        return PlatformStats(
            total_users=await self._users.count_all(),
            total_referrals=await self._referrals.count_all(),
            total_credits_issued=await self._credits.sum_all_issued(),
        )
