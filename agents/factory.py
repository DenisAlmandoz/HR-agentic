from backend.integrations.base import AnalyticsExporter
from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy.ext.asyncio import AsyncSession

from agents.answer_composer_agent import AnswerComposerAgent
from agents.llm.base import LLMProvider
from agents.memory import ConversationContextResolver
from agents.policy_agent import PolicyAgent
from agents.question_router_agent import QuestionRouterAgent
from agents.report_agent import ReportAgent
from agents.services.employee_analytics_service import AnalyticsProvider
from agents.services.policy_service import PolicyProvider
from agents.structured_query_agent import StructuredQueryAgent
from agents.supervisor_agent import SupervisorAgent
from agents.telemetry import ExecutionObserver
from agents.tools.sql_query_tool import SqlExecutor, SqlQueryTool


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
) -> SupervisorAgent:
    """Wire the supervisor and specialist agents for either deployment mode.

    The same graph is used by the legacy in-process application and by the
    conversation service, where analytics/policy providers are HTTP clients and
    SQL is executed inside the HR data service.
    """

    return SupervisorAgent(
        router=QuestionRouterAgent(llm),
        structured=StructuredQueryAgent(
            analytics,
            llm,
            SqlQueryTool(sql_executor, llm) if sql_executor else None,
            observer,
            policies=policies,
        ),
        policy=PolicyAgent(policies, observer),
        composer=AnswerComposerAgent(llm),
        report=ReportAgent(analytics, policies, exporter),
        context_resolver=context_resolver,
        checkpointer=checkpointer,
        observer=observer,
    )
