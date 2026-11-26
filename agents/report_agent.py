from backend.integrations.base import AnalyticsExporter

from agents.models import HRReport
from agents.observability import track
from agents.services.employee_analytics_service import AnalyticsProvider
from agents.services.policy_service import PolicyProvider


class ReportAgent:
    def __init__(
        self,
        analytics: AnalyticsProvider,
        policies: PolicyProvider,
        exporter: AnalyticsExporter,
    ) -> None:
        self._analytics = analytics
        self._policies = policies
        self._exporter = exporter

    @track(name="report.build", type="tool", tags=["report"], create_duplicate_root_span=False)
    async def build(self, topic: str) -> HRReport:
        policy_hits = await self._policies.search(topic, top_k=3)
        report = HRReport(
            topic=topic,
            headcount_by_department=await self._analytics.department_counts(),
            employment_status=await self._analytics.status_counts(),
            expiring_certifications_90d=await self._analytics.expiring_certifications(90),
            turnover=await self._analytics.turnover(),
            policy_references=policy_hits.hits,
        )
        export_target = await self._exporter.export(report.model_dump(mode="json"))
        return report.model_copy(update={"export_target": export_target})
