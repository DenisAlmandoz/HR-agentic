from backend.core.security import Principal, Role, require_role
from fastapi import APIRouter, Depends, Query, Response
from hr_services_common.contracts import (
    IngestionStatusResponse,
    IngestionStatusUpdate,
    KnowledgeIndexRequest,
    KnowledgeSearchRequest,
)
from rel_database.schemas.policy_rule import PolicyRuleResponse
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.base import ScoredDocument
from vector_database.schemas.policy import IngestResponse, PolicyRead, PolicySearchResponse

from app.core.container import KnowledgeContext, get_context, get_principal, get_session
from app.services.knowledge import KnowledgeService


def get_service(
    session: AsyncSession = Depends(get_session),
    context: KnowledgeContext = Depends(get_context),
) -> KnowledgeService:
    return KnowledgeService(session, context.vector_store, context.settings)


router = APIRouter(tags=["knowledge"])


@router.post("/knowledge/search", response_model=PolicySearchResponse)
async def search(
    request: KnowledgeSearchRequest,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> PolicySearchResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.search(request)


@router.post("/knowledge/chunks", response_model=list[ScoredDocument])
async def chunks(
    request: KnowledgeSearchRequest,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> list[ScoredDocument]:
    require_role(principal, Role.HR_VIEWER)
    return await service.chunks(request)


@router.post("/knowledge/index", response_model=IngestResponse)
async def index(
    request: KnowledgeIndexRequest,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> IngestResponse:
    require_role(principal, Role.HR_ADMIN)
    return await service.index(request, principal.key_id)


@router.delete("/knowledge/{document_id}", status_code=204)
async def delete_document(
    document_id: str,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> Response:
    require_role(principal, Role.HR_ADMIN)
    await service.delete(document_id)
    return Response(status_code=204)


@router.get("/knowledge", response_model=list[PolicyRead])
async def list_policies(
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> list[PolicyRead]:
    require_role(principal, Role.HR_VIEWER)
    return await service.list_active()


@router.get("/knowledge/ingestions/{document_id}", response_model=IngestionStatusResponse)
async def ingestion_status(
    document_id: str,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> IngestionStatusResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.ingestion_status(document_id)


@router.put("/knowledge/ingestions/{document_id}", response_model=IngestionStatusResponse)
async def update_ingestion_status(
    document_id: str,
    update: IngestionStatusUpdate,
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> IngestionStatusResponse:
    require_role(principal, Role.HR_ADMIN)
    return await service.record_status(document_id, update)


@router.post("/knowledge/reindex")
async def reindex(
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> dict[str, int]:
    require_role(principal, Role.HR_ADMIN)
    return {"indexed_chunks": await service.reindex()}


@router.get("/knowledge/rules", response_model=PolicyRuleResponse)
async def rules(
    rule_type: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> PolicyRuleResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.rules(rule_type=rule_type, subject=subject)


@router.post("/policies/search", response_model=PolicySearchResponse)
async def legacy_search(
    query: str = Query(min_length=2),
    top_k: int = Query(default=5, ge=1, le=20),
    service: KnowledgeService = Depends(get_service),
    principal: Principal = Depends(get_principal),
) -> PolicySearchResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.search(KnowledgeSearchRequest(query=query, top_k=top_k))
