from agents.memory import (
    ConversationContext,
    ConversationSummarizer,
    ConversationTurn,
    EntityReference,
)
from rel_database.models.conversation import ConversationMessage, ConversationSession, MessageRole
from rel_database.repositories.conversation import (
    ConversationMessageRepository,
    ConversationSessionRepository,
)

from backend.schemas.chat import ChatResponse
from backend.schemas.conversation import ConversationHistoryRead, ConversationMessageRead


def _to_message_read(row: ConversationMessage) -> ConversationMessageRead:
    return ConversationMessageRead(
        id=row.id,
        sequence=row.sequence,
        role=row.role.value,
        content=row.content,
        resolved_question=row.resolved_question,
        route=row.route,
        degraded=row.degraded,
        created_at=row.created_at,
    )


class ConversationHistoryService:
    """Loads and persists the message history belonging to one session."""

    def __init__(
        self,
        sessions: ConversationSessionRepository,
        messages: ConversationMessageRepository,
        summarizer: ConversationSummarizer,
        history_limit: int = 20,
    ) -> None:
        self._sessions = sessions
        self._messages = messages
        self._summarizer = summarizer
        self._history_limit = max(2, history_limit)

    async def load_context(self, session: ConversationSession) -> ConversationContext:
        rows = await self._messages.list_for_session(session.id, limit=self._history_limit)
        turns = [
            ConversationTurn(role=row.role.value, content=row.content)
            for row in rows
            if row.role in (MessageRole.USER, MessageRole.ASSISTANT)
        ]
        entities: list[EntityReference] = []
        for group in await self._messages.entities_for_session(session.id):
            for item in group:
                entities.append(EntityReference.model_validate(item))
        return ConversationContext(
            turns=turns,
            summary=session.context_summary,
            known_entities=entities,
        )

    async def append_exchange(
        self,
        session: ConversationSession,
        *,
        question: str,
        response: ChatResponse,
        resolved_question: str | None = None,
        entities: list | None = None,
    ) -> None:
        sequence = await self._messages.next_sequence(session.id)
        await self._messages.append(
            session_id=session.id,
            sequence=sequence,
            role=MessageRole.USER,
            content=question,
            resolved_question=resolved_question,
            entities=entities or [],
        )
        await self._messages.append(
            session_id=session.id,
            sequence=sequence + 1,
            role=MessageRole.ASSISTANT,
            content=response.answer,
            route=response.route,
            citations=[item.model_dump(mode="json") for item in response.citations],
            steps=[item.model_dump(mode="json") for item in response.steps],
            data=response.data,
            degraded=response.degraded,
        )

        count = await self._messages.count_for_session(session.id)
        if self._summarizer.should_summarize(count):
            context = await self.load_context(session)
            summary = await self._summarizer.summarize(
                session.context_summary,
                context.turns,
                [entity.display for entity in context.known_entities],
            )
            await self._sessions.update_summary(session, summary)
        await self._sessions.touch(session)
        await self._sessions.commit()

    async def get_history(
        self, session: ConversationSession, limit: int = 200
    ) -> ConversationHistoryRead:
        rows = await self._messages.list_for_session(session.id, limit=min(max(limit, 1), 500))
        return ConversationHistoryRead(
            session_id=session.id,
            title=session.title,
            summary=session.context_summary,
            messages=[_to_message_read(row) for row in rows],
        )
