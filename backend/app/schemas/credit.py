"""Credit ledger schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.credit_transaction import CreditReason


class CreditTransactionItem(BaseModel):
    """One immutable ledger line, as shown in the activity feed."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    amount: int = Field(description="Signed delta; positive means credits earned")
    balance_after: int = Field(description="Balance snapshot right after this entry")
    reason: CreditReason
    description: str | None = None
    created_at: datetime


class CreditBalanceResponse(BaseModel):
    user_id: str
    balance: int
    total_earned: int
