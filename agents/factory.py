from backend.integrations.base import AnalyticsExporter
from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy.ext.asyncio import AsyncSession

from agents.certifications import CertificationCountsAgent
from agents.composer import AnswerComposer
from agents.graph import HRAssistantGraph
from agents.llm.base import LLMProvider
from agents.memory import ConversationContextResolver
from agents.policy import PolicyAgent
from agents.router import QuestionRouter
from agents.structured import StructuredQueryAgent
from agents.telemetry import ExecutionObserver
from agents.tools.analytics import AnalyticsProvider
from agents.tools.policy import PolicyProvider
from agents.tools.report import ReportService
from agents.tools.sql import SqlExecutor, SqlQueryTool


def build_assistant_graph(
    *,
    analytics: AnalyticsProvider,
    policies: PolicyProvider,
    llm: LLMProvider,
    exporter: AnalyticsExporter,
    sql_executor: AsyncSession | SqlExecutor | None = None,
    context_resolver: ConversationContextResolver | None = None,
    checkpointer: BaseCheckpointSaver | None = None,
    observer: ExecutionObserver | None = None,
) -> HRAssistantGraph:
    """Wire the supervisor and specialist agents for either deployment mode.

    The same graph is used by the legacy in-process application and by the
    conversation service, where analytics/policy providers are HTTP clients and
    SQL is executed inside the HR data service.
    """

    return HRAssistantGraph(
        router=QuestionRouter(llm),
        structured=StructuredQueryAgent(
            analytics, llm, SqlQueryTool(sql_executor, llm) if sql_executor else None, observer
        ),
        certifications=CertificationCountsAgent(analytics),
        policy=PolicyAgent(policies, observer),
        composer=AnswerComposer(llm),
        report=ReportService(analytics, policies, exporter),
        context_resolver=context_resolver,
        checkpointer=checkpointer,
        observer=observer,
    )
