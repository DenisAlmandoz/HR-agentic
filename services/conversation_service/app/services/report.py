from agents.report_agent import ReportAgent

from app.core.container import ConversationContext


def build_report_service(context: ConversationContext) -> ReportAgent:
    return ReportAgent(context.hr_data, context.knowledge, context.exporter)
