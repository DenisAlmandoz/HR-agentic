from backend.integrations.base import AnalyticsExporter


class NullAnalyticsExporter(AnalyticsExporter):
    async def export(self, payload: dict) -> str:
        return "disabled"
