import httpx

from backend.core.config import Settings
from backend.integrations.base import AnalyticsExporter


class FabricWebhookExporter(AnalyticsExporter):
    def __init__(self, settings: Settings) -> None:
        if not settings.fabric_webhook_url:
            msg = "HR_FABRIC_WEBHOOK_URL is required"
            raise ValueError(msg)
        self._url = settings.fabric_webhook_url

    async def export(self, payload: dict) -> str:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(self._url, json=payload)
            response.raise_for_status()
        return self._url
