from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.models.conversation import ConversationMessage, ConversationSession, MessageRole
from rel_database.repositories.base import SQLAlchemyRepository


class ConversationSessionRepository(SQLAlchemyRepository[ConversationSession]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ConversationSession)

    async def commit(self) -> None:
        await self.session.commit()

    async def create(
        self, *, owner_key_id: str, tenant: str, title: str = "New chat"
    ) -> ConversationSession:
        return await self.add(
            ConversationSession(owner_key_id=owner_key_id, tenant=tenant, title=title)
        )

    async def list_for_owner(
        self, owner_key_id: str, tenant: str, limit: int = 100, offset: int = 0
    ) -> list[ConversationSession]:
        query = (
            select(ConversationSession)
            .where(
                ConversationSession.owner_key_id == owner_key_id,
                ConversationSession.tenant == tenant,
                ConversationSession.archived.is_(False),
            )
            .order_by(ConversationSession.updated_at.desc(), ConversationSession.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return list((await self.session.scalars(query)).all())

    async def count_for_owner(self, owner_key_id: str, tenant: str) -> int:
        result = await self.session.scalar(
            select(func.count())
            .select_from(ConversationSession)
            .where(
                ConversationSession.owner_key_id == owner_key_id,
                ConversationSession.tenant == tenant,
                ConversationSession.archived.is_(False),
            )
        )
        return int(result or 0)

    async def get_owned(
        self, session_id: UUID, owner_key_id: str, tenant: str
    ) -> ConversationSession | None:
        query = select(ConversationSession).where(
            ConversationSession.id == session_id,
            ConversationSession.owner_key_id == owner_key_id,
            ConversationSession.tenant == tenant,
            ConversationSession.archived.is_(False),
        )
        return (await self.session.scalars(query)).one_or_none()

    async def delete(self, entity: ConversationSession) -> None:
        await self.session.delete(entity)
        await self.session.flush()

    async def update_summary(self, entity: ConversationSession, summary: str) -> None:
        entity.context_summary = summary
        await self.session.flush()

    async def update_title(self, entity: ConversationSession, title: str) -> None:
        entity.title = title[:200]
        await self.session.flush()

    async def touch(self, entity: ConversationSession) -> None:
        entity.updated_at = datetime.now(UTC)
        await self.session.flush()


class ConversationMessageRepository(SQLAlchemyRepository[ConversationMessage]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ConversationMessage)

    async def next_sequence(self, session_id: UUID) -> int:
        result = await self.session.scalar(
            select(func.coalesce(func.max(ConversationMessage.sequence), -1) + 1).where(
                ConversationMessage.session_id == session_id
            )
        )
        return int(result or 0)

    async def list_for_session(
        self, session_id: UUID, limit: int = 20
    ) -> list[ConversationMessage]:
        query = (
            select(ConversationMessage)
            .where(ConversationMessage.session_id == session_id)
            .order_by(ConversationMessage.sequence.desc())
            .limit(limit)
        )
        return list(reversed((await self.session.scalars(query)).all()))

    async def entities_for_session(self, session_id: UUID) -> list[list]:
        rows = await self.session.scalars(
            select(ConversationMessage.entities)
            .where(
                ConversationMessage.session_id == session_id,
                ConversationMessage.role == MessageRole.USER,
            )
            .order_by(ConversationMessage.sequence)
        )
        return [list(row) for row in rows if row]

    async def count_for_session(self, session_id: UUID) -> int:
        result = await self.session.scalar(
            select(func.count())
            .select_from(ConversationMessage)
            .where(ConversationMessage.session_id == session_id)
        )
        return int(result or 0)

    async def delete_for_session(self, session_id: UUID) -> None:
        await self.session.execute(
            delete(ConversationMessage).where(ConversationMessage.session_id == session_id)
        )
        await self.session.flush()

    async def append(
        self,
        *,
        session_id: UUID,
        sequence: int,
        role: MessageRole,
        content: str,
        resolved_question: str | None = None,
        entities: list | None = None,
        route: str | None = None,
        citations: list | None = None,
        steps: list | None = None,
        data: dict | list | None = None,
        degraded: bool = False,
    ) -> ConversationMessage:
        return await self.add(
            ConversationMessage(
                session_id=session_id,
                sequence=sequence,
                role=role,
                content=content,
                resolved_question=resolved_question,
                entities=entities or [],
                route=route,
                citations=citations or [],
                steps=steps or [],
                data=data,
                degraded=degraded,
            )
        )
