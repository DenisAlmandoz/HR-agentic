from typing import Generic, TypeVar
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.base import Base

T = TypeVar("T", bound=Base)


class SQLAlchemyRepository(Generic[T]):
    def __init__(self, session: AsyncSession, model: type[T]) -> None:
        self.session = session
        self.model = model

    async def get(self, entity_id: UUID) -> T | None:
        return await self.session.get(self.model, entity_id)

    async def add(self, entity: T) -> T:
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def list_all(self, limit: int = 100, offset: int = 0) -> list[T]:
        result = await self.session.scalars(select(self.model).limit(limit).offset(offset))
        return list(result)
