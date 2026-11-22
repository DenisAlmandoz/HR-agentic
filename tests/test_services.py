import importlib
import importlib.util
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
from agents.memory import ConversationContext, ConversationTurn, EntityResolver
from hr_services_common.contracts import (
    DocumentProcessingEvent,
    IngestionStatusUpdate,
    KnowledgeIndexRequest,
)
from hr_services_common.messaging import InMemoryBroker, LocalFileBroker
from rel_database.schemas.employee import EmployeeLookupResult, EmployeeRead
from vector_database.schemas.policy import IngestResponse

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def service_loader() -> Callable[[str, str], ModuleType]:
    saved_modules = {
        key: value for key, value in sys.modules.items() if key == "app" or key.startswith("app.")
    }
    saved_path = list(sys.path)
    for key in list(saved_modules):
        del sys.modules[key]

    def load(service: str, module_name: str) -> ModuleType:
        root = ROOT / "services" / service
        sys.path.insert(0, str(root))
        spec = importlib.util.spec_from_file_location(
            "app", root / "app" / "__init__.py", submodule_search_locations=[str(root / "app")]
        )
        assert spec is not None and spec.loader is not None
        package = importlib.util.module_from_spec(spec)
        sys.modules["app"] = package
        spec.loader.exec_module(package)
        return importlib.import_module(module_name)

    yield load

    for key in list(sys.modules):
        if key == "app" or key.startswith("app."):
            del sys.modules[key]
    sys.modules.update(saved_modules)
    sys.path[:] = saved_path


async def test_local_file_broker_roundtrip(tmp_path: Path) -> None:
    broker = LocalFileBroker(str(tmp_path / "queue"), poll_interval_seconds=0.01)
    event = DocumentProcessingEvent(
        document_id="doc-1",
        title="Policy",
        category="leave",
        effective_date=date.today(),
        content="Annual leave accrues monthly.",
    )
    await broker.publish(event)

    messages = broker.consume()
    message = await anext(messages)
    assert message.event.document_id == "doc-1"
    await message.ack()
    assert not list((tmp_path / "queue" / "pending").glob("*.json"))
    await broker.close()


async def test_document_processor_indexes_inline_content(
    service_loader: Callable[[str, str], ModuleType],
) -> None:
    settings_module = service_loader("document_worker", "app.core.settings")
    processors_module = service_loader("document_worker", "app.processors.documents")
    settings = settings_module.WorkerSettings(knowledge_service_url="http://knowledge")
    statuses: list[IngestionStatusUpdate] = []

    class FakeClient:
        async def index(self, request: object) -> IngestResponse:
            assert "Annual leave" in str(request)
            return IngestResponse(policy_id=uuid4(), chunks=1, indexed=True)

        async def update_status(self, document_id: str, update: IngestionStatusUpdate) -> None:
            assert document_id == "doc-2"
            statuses.append(update)

    processor = processors_module.DocumentProcessor(FakeClient(), settings)
    result = await processor.process(
        DocumentProcessingEvent(
            document_id="doc-2",
            title="Annual Leave Policy",
            category="leave",
            effective_date=date.today(),
            content="Annual leave accrues at 2.08 days per month.",
        )
    )
    assert result.status == "completed"
    assert result.chunks == 1
    assert [update.status for update in statuses] == ["running", "completed"]


async def test_conversation_name_lookup_supports_follow_up_pronouns(
    service_loader: Callable[[str, str], ModuleType],
) -> None:
    chat_module = service_loader("conversation_service", "app.services.chat")
    employee = EmployeeRead.model_construct(first_name="Noah", last_name="Okafor")
    lookup_result = EmployeeLookupResult(query="Noah Okafor", matches=[employee])

    class FakeClient:
        async def lookup_employee(self, *, name: str | None = None) -> EmployeeLookupResult:
            assert name == "Noah Okafor"
            return lookup_result

    async def lookup(name: str) -> list[EmployeeRead]:
        return await chat_module.employee_name_matches(FakeClient(), name)

    resolver = EntityResolver(lookup)
    context = ConversationContext(
        turns=[ConversationTurn(role="user", content="Tell me about Noah Okafor.")]
    )
    resolution = await resolver.resolve("What certifications does he have?", context)

    assert [item.first_name for item in await lookup("Noah Okafor")] == ["Noah"]
    assert resolution.question == "What certifications does Noah Okafor have?"
    assert not resolution.needs_clarification


async def test_ingestion_dispatcher_publishes_event(
    service_loader: Callable[[str, str], ModuleType],
) -> None:
    ingestion_module = service_loader("conversation_service", "app.services.ingestion")
    broker = InMemoryBroker()
    dispatcher = ingestion_module.IngestionDispatcher(broker)
    status = await dispatcher.dispatch(
        KnowledgeIndexRequest(
            title="Parental Leave",
            category="leave",
            content="Sixteen weeks of paid leave.",
            effective_date=date.today(),
            document_id="doc-3",
        )
    )
    assert status.status == "queued"
    messages = broker.consume()
    message = await anext(messages)
    assert message.event.document_id == "doc-3"
    await message.ack()
