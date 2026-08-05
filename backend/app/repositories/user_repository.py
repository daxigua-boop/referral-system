"""Data access for users."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: str) -> User | None:
        return await self._session.get(User, user_id)

    async def get_by_email_normalized(self, email_normalized: str) -> User | None:
        stmt = select(User).where(User.email_normalized == email_normalized)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_referral_code(self, code: str) -> User | None:
        stmt = select(User).where(User.referral_code == code)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def referral_code_exists(self, code: str) -> bool:
        stmt = select(func.count()).select_from(User).where(User.referral_code == code)
        return bool((await self._session.execute(stmt)).scalar_one())

    def add(self, user: User) -> User:
        """Stage a new user. Flushing/committing is the service's decision."""
        self._session.add(user)
        return user

    async def list_all(self, limit: int = 50, offset: int = 0) -> list[User]:
        stmt = select(User).order_by(User.created_at.desc()).limit(limit).offset(offset)
        return list((await self._session.execute(stmt)).scalars())

    async def count_all(self) -> int:
        stmt = select(func.count()).select_from(User)
        return int((await self._session.execute(stmt)).scalar_one())
