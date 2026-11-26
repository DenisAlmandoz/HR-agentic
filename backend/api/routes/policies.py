from agents.services.policy_service import PolicyService
from fastapi import APIRouter, Depends, Query
from vector_database.ingestion.pipeline import IngestionPipeline
from vector_database.schemas.policy import (
    IngestRequest,
    IngestResponse,
    PolicyRead,
    PolicySearchResponse,
)

from backend.api.deps import get_ingestion, get_policies, get_principal
from backend.core.security import Principal, Role, require_role

router = APIRouter(prefix="/v1/policies", tags=["policies"])


@router.get("", response_model=list[PolicyRead])
async def list_policies(
    service: PolicyService = Depends(get_policies),
    principal: Principal = Depends(get_principal),
) -> list[PolicyRead]:
    require_role(principal, Role.HR_VIEWER)
    return await service.list_active()


@router.post("/search", response_model=PolicySearchResponse)
async def search_policies(
    query: str = Query(min_length=2),
    top_k: int = Query(default=5, ge=1, le=20),
    service: PolicyService = Depends(get_policies),
    principal: Principal = Depends(get_principal),
) -> PolicySearchResponse:
    require_role(principal, Role.HR_VIEWER)
    return await service.search(query, top_k)


@router.post("/ingest", response_model=IngestResponse)
async def ingest_policy(
    request: IngestRequest,
    pipeline: IngestionPipeline = Depends(get_ingestion),
    principal: Principal = Depends(get_principal),
) -> IngestResponse:
    require_role(principal, Role.HR_ADMIN)
    return await pipeline.ingest(request, principal.key_id)


@router.post("/reindex")
async def reindex_policies(
    pipeline: IngestionPipeline = Depends(get_ingestion),
    principal: Principal = Depends(get_principal),
) -> dict:
    require_role(principal, Role.HR_ADMIN)
    return {"indexed_chunks": await pipeline.reindex()}
