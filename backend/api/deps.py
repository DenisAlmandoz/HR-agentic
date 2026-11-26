from collections.abc import AsyncIterator
from typing import cast

from agents.factory import build_assistant_graph
from agents.memory import ConversationContextResolver, ConversationSummarizer, EntityResolver
from agents.report_agent import ReportAgent
from agents.services.employee_analytics_service import EmployeeAnalyticsService
from agents.services.policy_service import PolicyService
from fastapi import Depends, Request
from fastapi.security import APIKeyHeader
from rel_database.models import Employee
from rel_database.repositories.audit import AuditRepository
from rel_database.repositories.conversation import (
    ConversationMessageRepository,
    ConversationSessionRepository,
)
from rel_database.repositories.employee import EmployeeRepository
from rel_database.repositories.policy import PolicyRepository
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.ingestion.pipeline import IngestionPipeline

from backend.api.container import AppContext
from backend.core.config import Settings
from backend.core.security import Principal
from backend.services.chat import ChatService
from backend.services.checkpoints import ConversationCheckpointService
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_context(request: Request) -> AppContext:
    return cast(AppContext, request.app.state.context)


def get_settings_dep(context: AppContext = Depends(get_context)) -> Settings:
    return context.settings


async def get_session(context: AppContext = Depends(get_context)) -> AsyncIterator[AsyncSession]:
    async with context.database.session() as session:
        yield session


def get_principal(
    context: AppContext = Depends(get_context),
    api_key: str | None = Depends(api_key_header),
) -> Principal:
    return context.api_keys.authenticate(api_key)


def get_analytics(session: AsyncSession = Depends(get_session)) -> EmployeeAnalyticsService:
    return EmployeeAnalyticsService(EmployeeRepository(session))


def get_policies(
    session: AsyncSession = Depends(get_session), context: AppContext = Depends(get_context)
) -> PolicyService:
    return PolicyService(PolicyRepository(session), context.vector_store)


def get_ingestion(
    session: AsyncSession = Depends(get_session), context: AppContext = Depends(get_context)
) -> IngestionPipeline:
    return IngestionPipeline(
        session, PolicyRepository(session), context.vector_store, context.settings
    )


def get_report_service(
    analytics: EmployeeAnalyticsService = Depends(get_analytics),
    policies: PolicyService = Depends(get_policies),
    context: AppContext = Depends(get_context),
) -> ReportAgent:
    return ReportAgent(analytics, policies, context.exporter)


def get_checkpoint_service(
    context: AppContext = Depends(get_context),
) -> ConversationCheckpointService:
    return ConversationCheckpointService(getattr(context, "checkpointer", None))


def get_conversation_session_service(
    session: AsyncSession = Depends(get_session),
    checkpoints: ConversationCheckpointService = Depends(get_checkpoint_service),
) -> ConversationSessionService:
    return ConversationSessionService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        checkpoints=checkpoints,
    )


def get_conversation_history_service(
    session: AsyncSession = Depends(get_session),
    context: AppContext = Depends(get_context),
) -> ConversationHistoryService:
    return ConversationHistoryService(
        sessions=ConversationSessionRepository(session),
        messages=ConversationMessageRepository(session),
        summarizer=ConversationSummarizer(
            context.llm, threshold=context.settings.conversation_summary_threshold
        ),
        history_limit=context.settings.conversation_history_limit,
    )


def get_context_resolver(
    session: AsyncSession = Depends(get_session), context: AppContext = Depends(get_context)
) -> ConversationContextResolver:
    repository = EmployeeRepository(session)

    async def lookup_by_name(name: str) -> list[Employee]:
        return await repository.lookup_employees(name=name, limit=5)

    return ConversationContextResolver(EntityResolver(lookup_by_name), context.llm)


def get_chat_service(
    session: AsyncSession = Depends(get_session),
    context: AppContext = Depends(get_context),
    analytics: EmployeeAnalyticsService = Depends(get_analytics),
    policies: PolicyService = Depends(get_policies),
    reports: ReportAgent = Depends(get_report_service),
    sessions: ConversationSessionService = Depends(get_conversation_session_service),
    history: ConversationHistoryService = Depends(get_conversation_history_service),
    context_resolver: ConversationContextResolver = Depends(get_context_resolver),
) -> ChatService:
    graph = build_assistant_graph(
        analytics=analytics,
        policies=policies,
        llm=context.llm,
        exporter=context.exporter,
        sql_executor=session,
        context_resolver=context_resolver,
        checkpointer=getattr(context, "checkpointer", None),
    )
    return ChatService(graph, AuditRepository(session), sessions, history)
