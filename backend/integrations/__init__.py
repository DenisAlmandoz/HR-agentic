from backend.core.config import Settings
from backend.integrations.base import AnalyticsExporter
from backend.integrations.fabric import FabricWebhookExporter
from backend.integrations.null import NullAnalyticsExporter


def build_exporter(settings: Settings) -> AnalyticsExporter:
    if settings.fabric_webhook_url:
        return FabricWebhookExporter(settings)
    return NullAnalyticsExporter()
