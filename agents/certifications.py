from agents.models import ToolResult
from agents.tools.analytics import AnalyticsProvider


class CertificationCountsAgent:
    def __init__(self, analytics: AnalyticsProvider) -> None:
        self._analytics = analytics

    async def execute(self) -> ToolResult:
        rows = await self._analytics.certification_counts_by_department()
        return ToolResult(data=[row.model_dump() for row in rows])
