from uuid import UUID

from rel_database.models.conversation import ConversationSession
from rel_database.repositories.conversation import (
    ConversationMessageRepository,
    ConversationSessionRepository,
)

from backend.core.errors import ForbiddenError, NotFoundError
from backend.core.security import Principal
from backend.services.checkpoints import ConversationCheckpointService


class ConversationSessionService:
    """Creates, authorizes, lists and deletes conversation sessions."""

    def __init__(
        self,
        sessions: ConversationSessionRepository,
        messages: ConversationMessageRepository,
        checkpoints: ConversationCheckpointService,
    ) -> None:
        self._sessions = sessions
        self._messages = messages
        self._checkpoints = checkpoints

    async def create(self, principal: Principal, title: str | None = None) -> ConversationSession:
        session = await self._sessions.create(
            owner_key_id=principal.key_id,
            tenant=principal.tenant,
            title=(title or "New chat").strip()[:200] or "New chat",
        )
        await self._sessions.commit()
        return session

    async def require_owned(self, session_id: UUID, principal: Principal) -> ConversationSession:
        entity = await self._sessions.get(session_id)
        if entity is None or entity.archived:
            raise NotFoundError("Conversation session not found")
        if entity.owner_key_id != principal.key_id or entity.tenant != principal.tenant:
            raise ForbiddenError("Conversation session belongs to another principal")
        return entity

    async def list_owned(
        self, principal: Principal, limit: int = 100, offset: int = 0
    ) -> tuple[list[ConversationSession], int]:
        items = await self._sessions.list_for_owner(
            principal.key_id, principal.tenant, limit=limit, offset=offset
        )
        total = await self._sessions.count_for_owner(principal.key_id, principal.tenant)
        return items, total

    async def rename(self, entity: ConversationSession, title: str) -> None:
        await self._sessions.update_title(entity, title)
        await self._sessions.commit()

    async def set_summary(self, entity: ConversationSession, summary: str) -> None:
        await self._sessions.update_summary(entity, summary)
        await self._sessions.commit()

    async def delete(self, session_id: UUID, principal: Principal) -> None:
        entity = await self.require_owned(session_id, principal)
        await self._messages.delete_for_session(session_id)
        await self._sessions.delete(entity)
        await self._sessions.commit()
        await self._checkpoints.delete_thread(session_id)
