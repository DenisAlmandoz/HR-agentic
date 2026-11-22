import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from hr_services_common.contracts import DocumentProcessingEvent

Ack = Callable[[], Awaitable[None]]
Reject = Callable[..., Awaitable[None]]


class BrokerType(StrEnum):
    LOCAL = "local"
    SERVICE_BUS = "service_bus"


class BrokerMessage:
    def __init__(
        self,
        event: DocumentProcessingEvent,
        *,
        ack: Ack,
        reject: Reject,
        attempts: int = 0,
    ) -> None:
        self.event = event
        self.attempts = attempts
        self._ack = ack
        self._reject = reject

    async def ack(self) -> None:
        await self._ack()

    async def reject(self, *, requeue: bool) -> None:
        await self._reject(requeue=requeue)


class MessageBroker(Protocol):
    """Replaceable messaging boundary shared by producers and the worker."""

    async def publish(self, event: DocumentProcessingEvent) -> None: ...

    def consume(self) -> AsyncIterator[BrokerMessage]: ...

    async def close(self) -> None: ...


class InMemoryBroker:
    """Broker used in tests and single-process development."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[DocumentProcessingEvent] = asyncio.Queue()

    async def publish(self, event: DocumentProcessingEvent) -> None:
        await self._queue.put(event)

    async def consume(self) -> AsyncIterator[BrokerMessage]:
        while True:
            event = await self._queue.get()
            yield BrokerMessage(event, ack=self._noop, reject=self._reject)

    async def close(self) -> None:
        return None

    @staticmethod
    async def _noop() -> None:
        return None

    @staticmethod
    async def _reject(*, requeue: bool) -> None:
        del requeue


class LocalFileBroker:
    """Development broker backed by a spool directory shared with the worker.

    Producers write atomically to ``pending``; consumers move messages to
    ``processing`` before handling them. A crash therefore leaves the message
    in ``processing``, which is recovered to ``pending`` on the next start.
    """

    def __init__(self, path: str, *, poll_interval_seconds: float = 0.5) -> None:
        root = Path(path)
        self._pending = root / "pending"
        self._processing = root / "processing"
        self._dead = root / "dead"
        for directory in (self._pending, self._processing, self._dead):
            directory.mkdir(parents=True, exist_ok=True)
        for path_in_progress in self._processing.glob("*.json"):
            path_in_progress.rename(self._pending / path_in_progress.name)
        self._poll_interval = max(poll_interval_seconds, 0.05)

    async def publish(self, event: DocumentProcessingEvent) -> None:
        payload = json.dumps(event.model_dump(mode="json"))
        temporary = self._pending / f"{uuid4()}.tmp"
        temporary.write_text(payload, encoding="utf-8")
        temporary.rename(self._pending / f"{temporary.stem}.json")

    async def consume(self) -> AsyncIterator[BrokerMessage]:
        while True:
            for path in sorted(self._pending.glob("*.json")):
                processing_path = self._processing / path.name
                path.rename(processing_path)
                event = DocumentProcessingEvent.model_validate(
                    json.loads(processing_path.read_text(encoding="utf-8"))
                )
                yield BrokerMessage(
                    event,
                    ack=self._ack(processing_path),
                    reject=self._reject(processing_path, event),
                    attempts=event.attempt,
                )
            await asyncio.sleep(self._poll_interval)

    async def close(self) -> None:
        return None

    @staticmethod
    def _ack(path: Path) -> Ack:
        async def ack() -> None:
            path.unlink(missing_ok=True)

        return ack

    def _reject(self, path: Path, event: DocumentProcessingEvent) -> Reject:
        async def reject(*, requeue: bool) -> None:
            if requeue:
                event.attempt += 1
                (self._pending / path.name).write_text(
                    json.dumps(event.model_dump(mode="json")), encoding="utf-8"
                )
                path.unlink(missing_ok=True)
            else:
                path.rename(self._dead / path.name)

        return reject


class ServiceBusBroker:
    """Azure Service Bus implementation selected by configuration.

    The SDK is imported lazily so local deployments do not need the optional
    ``azure-servicebus`` dependency.
    """

    def __init__(self, connection_string: str, queue_name: str) -> None:
        try:
            from azure.servicebus import ServiceBusMessage
            from azure.servicebus.aio import ServiceBusClient
        except ImportError as exc:
            msg = "Azure Service Bus selected but azure-servicebus is not installed"
            raise RuntimeError(msg) from exc
        self._client = ServiceBusClient.from_connection_string(connection_string)
        self._queue_name = queue_name
        self._message_type = ServiceBusMessage

    async def publish(self, event: DocumentProcessingEvent) -> None:
        async with self._client.get_queue_sender(self._queue_name) as sender:
            await sender.send_messages(
                self._message_type(json.dumps(event.model_dump(mode="json")))
            )

    async def consume(self) -> AsyncIterator[BrokerMessage]:
        async with self._client.get_queue_receiver(self._queue_name) as receiver:
            while True:
                messages: list[Any] = await receiver.receive_messages(
                    max_message_count=1, max_wait_time=1
                )
                for message in messages:
                    event = DocumentProcessingEvent.model_validate(
                        json.loads(str(message))
                    )

                    async def ack(msg: Any = message) -> None:
                        await receiver.complete_message(msg)

                    async def reject(*, requeue: bool, msg: Any = message) -> None:
                        if requeue:
                            await receiver.abandon_message(msg)
                        else:
                            await receiver.dead_letter_message(
                                msg, reason="max attempts reached"
                            )

                    yield BrokerMessage(
                        event, ack=ack, reject=reject, attempts=int(event.attempt)
                    )

    async def close(self) -> None:
        await self._client.close()


def build_broker(
    *,
    broker: BrokerType | str,
    local_queue_path: str,
    poll_interval_seconds: float = 0.5,
    service_bus_connection_string: str | None = None,
    service_bus_queue: str = "document-ingestion",
) -> MessageBroker:
    if BrokerType(broker) is BrokerType.SERVICE_BUS:
        if not service_bus_connection_string:
            msg = "HR_DOCUMENT_SERVICE_BUS_CONNECTION_STRING is required for service_bus broker"
            raise RuntimeError(msg)
        return ServiceBusBroker(service_bus_connection_string, service_bus_queue)
    return LocalFileBroker(local_queue_path, poll_interval_seconds=poll_interval_seconds)
