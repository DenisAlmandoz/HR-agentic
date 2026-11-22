import asyncio
import contextlib
import logging
import signal

from hr_services_common.contracts import IngestionStatusUpdate, ProcessingResult
from hr_services_common.http import ServiceHttpClient
from hr_services_common.messaging import BrokerMessage, MessageBroker, build_broker

from app.clients.knowledge import KnowledgeIndexClient
from app.core.settings import WorkerSettings, get_settings
from app.processors.documents import DocumentProcessor

logger = logging.getLogger(__name__)


async def handle_message(
    message: BrokerMessage,
    processor: DocumentProcessor,
    client: KnowledgeIndexClient,
    settings: WorkerSettings,
) -> ProcessingResult:
    try:
        result = await processor.process(message.event)
    except Exception as exc:
        error = str(exc)[:500]
        attempts = message.attempts + 1
        if attempts < settings.max_attempts:
            logger.warning("document %s retry %s: %s", message.event.document_id, attempts, error)
            await message.reject(requeue=True)
        else:
            logger.error("document %s failed: %s", message.event.document_id, error)
            try:
                await client.update_status(
                    message.event.document_id,
                    IngestionStatusUpdate(status="failed", error=error),
                )
            except Exception:
                logger.exception("could not report failure for %s", message.event.document_id)
            await message.reject(requeue=False)
        return ProcessingResult(
            document_id=message.event.document_id, status="failed", error=error
        )
    await message.ack()
    logger.info(
        "document %s indexed: %s chunks", message.event.document_id, result.chunks
    )
    return result


async def run(
    settings: WorkerSettings | None = None,
    broker: MessageBroker | None = None,
) -> None:
    settings = settings or get_settings()
    http = ServiceHttpClient(
        settings.knowledge_service_url,
        service_name="knowledge-service",
        timeout=settings.request_timeout_seconds,
        max_retries=settings.http_max_retries,
        headers={"X-API-Key": settings.api_key},
    )
    client = KnowledgeIndexClient(http)
    broker = broker or build_broker(
        broker=settings.broker,
        local_queue_path=settings.local_queue_path,
        poll_interval_seconds=settings.poll_interval_seconds,
        service_bus_connection_string=settings.service_bus_connection_string,
        service_bus_queue=settings.service_bus_queue,
    )
    processor = DocumentProcessor(client, settings)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signal_name in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(signal_name, stop.set)
    try:
        async for message in broker.consume():
            if stop.is_set():
                break
            await handle_message(message, processor, client, settings)
    finally:
        await broker.close()
        await client.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())


if __name__ == "__main__":
    main()
