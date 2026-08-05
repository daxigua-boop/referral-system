"""Public statistics endpoints."""

from fastapi import APIRouter, Query

from app.api.deps import StatsServiceDep
from app.core.config import settings
from app.schemas.stats import LeaderboardEntryResponse, PlatformStatsResponse

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get(
    "/platform",
    response_model=PlatformStatsResponse,
    summary="Platform-wide totals",
)
async def get_platform_stats(stats: StatsServiceDep) -> PlatformStatsResponse:
    platform = await stats.get_platform_stats()
    return PlatformStatsResponse(
        total_users=platform.total_users,
        total_referrals=platform.total_referrals,
        total_credits_issued=platform.total_credits_issued,
        reward_per_referral=settings.referral_reward_credits,
    )


@router.get(
    "/leaderboard",
    response_model=list[LeaderboardEntryResponse],
    summary="Top inviters",
    description="Ranks users by successful referrals; a light growth-loop touch.",
)
async def get_leaderboard(
    stats: StatsServiceDep,
    limit: int = Query(default=10, ge=1, le=50),
) -> list[LeaderboardEntryResponse]:
    entries = await stats.get_leaderboard(limit=limit)
    return [
        LeaderboardEntryResponse(
            user_id=entry.user_id,
            name=entry.name,
            successful_referrals=entry.successful_referrals,
            total_earned=entry.total_earned,
        )
        for entry in entries
    ]
