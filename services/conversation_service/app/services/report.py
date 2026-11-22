from agents.tools.report import ReportService

from app.core.container import ConversationContext


def build_report_service(context: ConversationContext) -> ReportService:
    return ReportService(context.hr_data, context.knowledge, context.exporter)
