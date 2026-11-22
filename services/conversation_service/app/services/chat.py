from agents.factory import build_assistant_graph
from agents.memory import ConversationContextResolver, ConversationSummarizer, EntityResolver
from agents.telemetry import ExecutionObserver
from backend.services.chat import ChatService
from backend.services.checkpoints import ConversationCheckpointService
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService
from rel_database.repositories.audit import AuditRepository
from rel_database.repositories.conversation import (
    ConversationMessageRepository,
    ConversationSessionRepository,
)
from rel_database.schemas.employee import EmployeeRead
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.hr_data import HRDataClient
from app.core.container import ConversationContext


async def employee_name_matches(client: HRDataClient, name: str) -> list[EmployeeRead]:
    result = await client.lookup_employee(name=name)
    if result.employee is not None:
        return [result.employee]
    return list(result.matches)


def build_chat_service(
    context: ConversationContext,
    session: AsyncSession,
    observer: ExecutionObserver | None = None,
) -> ChatService:
    async def lookup_by_name(name: str) -> list[EmployeeRead]:
        return await employee_name_matches(context.hr_data, name)

    resolver = ConversationContextResolver(EntityResolver(lookup_by_name), context.llm)
    graph = build_assistant_graph(
        analytics=context.hr_data,
        policies=context.knowledge,
        llm=context.llm,
        exporter=context.exporter,
        sql_executor=context.hr_data,
        context_resolver=resolver,
        checkpointer=context.checkpointer,
        observer=observer,
    )
    checkpoints = ConversationCheckpointService(context.checkpointer)
    sessions = ConversationSessionService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        checkpoints=checkpoints,
    )
    history = ConversationHistoryService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        summarizer=ConversationSummarizer(
            context.llm, threshold=context.settings.conversation_summary_threshold
        ),
        history_limit=context.settings.conversation_history_limit,
    )
    return ChatService(graph, AuditRepository(session), sessions, history)


def build_session_service(
    context: ConversationContext, session: AsyncSession
) -> ConversationSessionService:
    return ConversationSessionService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        checkpoints=ConversationCheckpointService(context.checkpointer),
    )


def build_history_service(
    context: ConversationContext, session: AsyncSession
) -> ConversationHistoryService:
    return ConversationHistoryService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        summarizer=ConversationSummarizer(
            context.llm, threshold=context.settings.conversation_summary_threshold
        ),
        history_limit=context.settings.conversation_history_limit,
    )
