import asyncio
import json
from collections.abc import AsyncIterator
from uuid import UUID

from agents.models import HRReport
from agents.telemetry import ExecutionEvent
from backend.core.security import Principal, Role, require_role
from backend.schemas.chat import ChatRequest, ChatResponse
from backend.schemas.conversation import (
    ConversationHistoryRead,
    ConversationSessionCreate,
    ConversationSessionList,
    ConversationSessionRead,
)
from backend.services.chat import ChatService
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from hr_services_common.contracts import IngestionStatusResponse, KnowledgeIndexRequest
from rel_database.schemas.analytics import DepartmentSummary
from rel_database.schemas.employee import EmployeeDetail, EmployeeList
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.schemas.policy import PolicyRead, PolicySearchResponse

from app.api.deps import (
    get_chat_service,
    get_history_service,
    get_principal,
    get_session_service,
)
from app.core.container import ConversationContext, get_context, get_session
from app.services.chat import build_chat_service
from app.services.ingestion import IngestionDispatcher
from app.services.report import build_report_service

router = APIRouter()
proxy_router = APIRouter()


class QueueObserver:
    """Streams sanitized agent events to an SSE response."""

    def __init__(self, queue: asyncio.Queue[ExecutionEvent]) -> None:
        self._queue = queue

    def record(self, event: ExecutionEvent) -> None:
        self._queue.put_nowait(event)


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    service: ChatService = Depends(get_chat_service),
    principal: Principal = Depends(get_principal),
) -> ChatResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.ask(request, principal)


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    context: ConversationContext = Depends(get_context),
    session: AsyncSession = Depends(get_session),
    principal: Principal = Depends(get_principal),
) -> StreamingResponse:
    require_role(principal, Role.HR_VIEWER)
    queue: asyncio.Queue[ExecutionEvent] = asyncio.Queue()
    service = build_chat_service(context, session, observer=QueueObserver(queue))
    task = asyncio.create_task(service.ask(request, principal))

    async def events() -> AsyncIterator[str]:
        yield _sse("status", {"status": "started"})
        while not task.done() or not queue.empty():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=0.05)
            except TimeoutError:
                continue
            yield _sse("step", event.model_dump(mode="json"))
        try:
            response = await task
        except Exception as exc:
            yield _sse("error", {"code": "agent_error", "message": str(exc)[:300]})
            return
        yield _sse("result", response.model_dump(mode="json"))

    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/me")
async def me(principal: Principal = Depends(get_principal)) -> dict[str, str]:
    return {"key_id": principal.key_id, "role": principal.role.name.lower(), "tenant": principal.tenant}


@router.post("/conversations", response_model=ConversationSessionRead, status_code=201)
async def create_conversation(
    request: ConversationSessionCreate,
    service: ConversationSessionService = Depends(get_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionRead:
    require_role(principal, Role.HR_VIEWER)
    session = await service.create(principal, request.title)
    return ConversationSessionRead.model_validate(session)


@router.get("/conversations", response_model=ConversationSessionList)
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: ConversationSessionService = Depends(get_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionList:
    require_role(principal, Role.HR_VIEWER)
    items, total = await service.list_owned(principal, limit=limit, offset=offset)
    return ConversationSessionList(
        items=[ConversationSessionRead.model_validate(item) for item in items],
        total=total,
    )


@router.get("/conversations/{session_id}", response_model=ConversationSessionRead)
async def get_conversation(
    session_id: UUID,
    service: ConversationSessionService = Depends(get_session_service),
    principal: Principal = Depends(get_principal),
) -> ConversationSessionRead:
    require_role(principal, Role.HR_VIEWER)
    return ConversationSessionRead.model_validate(
        await service.require_owned(session_id, principal)
    )


@router.get("/conversations/{session_id}/messages", response_model=ConversationHistoryRead)
async def get_messages(
    session_id: UUID,
    sessions: ConversationSessionService = Depends(get_session_service),
    history: ConversationHistoryService = Depends(get_history_service),
    principal: Principal = Depends(get_principal),
) -> ConversationHistoryRead:
    require_role(principal, Role.HR_VIEWER)
    session = await sessions.require_owned(session_id, principal)
    return await history.get_history(session)


@router.delete("/conversations/{session_id}", status_code=204)
async def delete_conversation(
    session_id: UUID,
    service: ConversationSessionService = Depends(get_session_service),
    principal: Principal = Depends(get_principal),
) -> Response:
    require_role(principal, Role.HR_VIEWER)
    await service.delete(session_id, principal)
    return Response(status_code=204)


@router.post("/reports", response_model=HRReport)
async def generate_report(
    topic: str,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> HRReport:
    require_role(principal, Role.HR_ANALYST)
    service = build_report_service(context)
    return await service.build(topic)


@proxy_router.get("/v1/departments", response_model=list[DepartmentSummary])
@proxy_router.get("/api/v1/departments", response_model=list[DepartmentSummary])
async def departments(
    request: Request,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> list[DepartmentSummary]:
    require_role(principal, Role.HR_VIEWER)
    payload = await context.hr_data.passthrough(
        "GET", "/api/v1/analytics/departments", params=dict(request.query_params)
    )
    return [DepartmentSummary.model_validate(item) for item in payload]


@proxy_router.get("/v1/employees", response_model=EmployeeList)
@proxy_router.get("/api/v1/employees", response_model=EmployeeList)
async def employees(
    request: Request,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> EmployeeList:
    require_role(principal, Role.HR_VIEWER)
    payload = await context.hr_data.passthrough(
        "GET", "/api/v1/employees", params=dict(request.query_params)
    )
    return EmployeeList.model_validate(payload)


@proxy_router.get("/v1/employees/{employee_id}", response_model=EmployeeDetail)
@proxy_router.get("/api/v1/employees/{employee_id}", response_model=EmployeeDetail)
async def employee(
    employee_id: UUID,
    request: Request,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> EmployeeDetail:
    require_role(principal, Role.HR_VIEWER)
    payload = await context.hr_data.passthrough(
        "GET", f"/api/v1/employees/{employee_id}", params=dict(request.query_params)
    )
    return EmployeeDetail.model_validate(payload)


@proxy_router.get("/v1/analytics/{path:path}")
@proxy_router.get("/api/v1/analytics/{path:path}")
async def analytics_proxy(
    path: str,
    request: Request,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> object:
    require_role(principal, Role.HR_VIEWER)
    return await context.hr_data.passthrough(
        "GET", f"/api/v1/analytics/{path}", params=dict(request.query_params)
    )


@proxy_router.get("/v1/policies", response_model=list[PolicyRead])
@proxy_router.get("/api/v1/policies", response_model=list[PolicyRead])
async def policies(
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> list[PolicyRead]:
    require_role(principal, Role.HR_VIEWER)
    return await context.knowledge.list_active()


@proxy_router.post("/v1/policies/search", response_model=PolicySearchResponse)
@proxy_router.post("/api/v1/policies/search", response_model=PolicySearchResponse)
async def policy_search(
    request: Request,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> PolicySearchResponse:
    require_role(principal, Role.HR_VIEWER)
    params = dict(request.query_params)
    payload = await context.knowledge.passthrough(
        "POST",
        "/api/v1/knowledge/search",
        json={"query": params.get("query", ""), "top_k": int(params.get("top_k", 5))},
    )
    return PolicySearchResponse.model_validate(payload)


@proxy_router.post("/v1/policies/ingest", response_model=IngestionStatusResponse)
@proxy_router.post("/api/v1/policies/ingest", response_model=IngestionStatusResponse)
async def policy_ingest(
    request: KnowledgeIndexRequest,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> IngestionStatusResponse:
    require_role(principal, Role.HR_ADMIN)
    return await IngestionDispatcher(context.document_events).dispatch(request)


@proxy_router.post("/v1/policies/reindex")
@proxy_router.post("/api/v1/policies/reindex")
async def policy_reindex(
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> dict[str, int]:
    require_role(principal, Role.HR_ADMIN)
    return {"indexed_chunks": await context.knowledge.reindex()}


@proxy_router.get("/v1/knowledge/ingestions/{document_id}")
async def ingestion_status(
    document_id: str,
    context: ConversationContext = Depends(get_context),
    principal: Principal = Depends(get_principal),
) -> object:
    require_role(principal, Role.HR_VIEWER)
    return await context.knowledge.passthrough(
        "GET", f"/api/v1/knowledge/ingestions/{document_id}"
    )


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"
