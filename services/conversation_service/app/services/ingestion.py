from uuid import uuid4

from hr_services_common.contracts import (
    DocumentProcessingEvent,
    IngestionStatusResponse,
    KnowledgeIndexRequest,
)
from hr_services_common.messaging import MessageBroker


class IngestionDispatcher:
    """Accepts an ingestion request and hands it to the replaceable broker."""

    def __init__(self, broker: MessageBroker) -> None:
        self._broker = broker

    async def dispatch(self, request: KnowledgeIndexRequest) -> IngestionStatusResponse:
        document_id = request.document_id or request.idempotency_key or uuid4().hex
        event = DocumentProcessingEvent(
            document_id=document_id,
            title=request.title,
            category=request.category,
            version=request.version,
            effective_date=request.effective_date,
            source_uri=request.source_uri,
            content=request.content,
        )
        await self._broker.publish(event)
        return IngestionStatusResponse(document_id=document_id, status="queued")
