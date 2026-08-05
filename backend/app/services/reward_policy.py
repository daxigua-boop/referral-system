"""Reward policy: how many credits a successful referral is worth.

Isolated behind a small protocol so that the *rule* can evolve without touching
the transactional flow that applies it. Today it is a flat amount from config;
tomorrow it could be tiered ("50 more credits after your 10th invite"),
time-boxed campaigns, or two-sided rewards, all without reopening
``ReferralService``.
"""

from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings
from app.models.user import User


@dataclass(frozen=True)
class RewardDecision:
    """What the policy decided to grant for one referral event."""

    inviter_credits: int
    invitee_credits: int
    description: str


class RewardPolicy(Protocol):
    def evaluate(
        self, *, inviter: User, invitee: User, inviter_referral_count: int
    ) -> RewardDecision:
        """Return the credits to grant for this referral."""
        ...


class FlatRewardPolicy:
    """Grant a constant amount per successful referral (the spec's default)."""

    def __init__(
        self,
        inviter_credits: int | None = None,
        invitee_credits: int | None = None,
    ) -> None:
        self._inviter_credits = (
            settings.referral_reward_credits if inviter_credits is None else inviter_credits
        )
        self._invitee_credits = (
            settings.signup_bonus_credits if invitee_credits is None else invitee_credits
        )

    def evaluate(
        self, *, inviter: User, invitee: User, inviter_referral_count: int
    ) -> RewardDecision:
        return RewardDecision(
            inviter_credits=self._inviter_credits,
            invitee_credits=self._invitee_credits,
            description=f"Referral bonus for inviting {invitee.name}",
        )


class TieredRewardPolicy:
    """Example of a richer rule, kept to show the seam is real.

    Pays a bonus multiplier once an inviter passes a milestone. Not wired up by
    default - swap it in via :func:`get_reward_policy` or dependency override.
    """

    def __init__(self, base: int = 100, milestone: int = 5, milestone_bonus: int = 50) -> None:
        self._base = base
        self._milestone = milestone
        self._milestone_bonus = milestone_bonus

    def evaluate(
        self, *, inviter: User, invitee: User, inviter_referral_count: int
    ) -> RewardDecision:
        amount = self._base
        # inviter_referral_count excludes the referral being created right now.
        if (inviter_referral_count + 1) % self._milestone == 0:
            amount += self._milestone_bonus
        return RewardDecision(
            inviter_credits=amount,
            invitee_credits=settings.signup_bonus_credits,
            description=f"Referral bonus for inviting {invitee.name}",
        )


def get_reward_policy() -> RewardPolicy:
    """Single place to choose the active policy."""
    return FlatRewardPolicy()
