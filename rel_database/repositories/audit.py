from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.models import AuditLog
from rel_database.repositories.base import SQLAlchemyRepository


class AuditRepository(SQLAlchemyRepository[AuditLog]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AuditLog)

    async def record(
        self,
        *,
        actor: str,
        action: str,
        resource_type: str,
        resource_id: UUID | None = None,
        details: dict | None = None,
    ) -> AuditLog:
        return await self.add(
            AuditLog(
                actor=actor,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                details=details or {},
            )
        )
