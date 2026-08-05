"""Aggregate stats schemas."""

from pydantic import BaseModel, Field


class LeaderboardEntryResponse(BaseModel):
    user_id: str
    name: str
    successful_referrals: int
    total_earned: int


class PlatformStatsResponse(BaseModel):
    """Numbers for the public landing page."""

    total_users: int
    total_referrals: int
    total_credits_issued: int
    reward_per_referral: int = Field(description="Current reward configured per referral")
