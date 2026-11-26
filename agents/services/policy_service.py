from typing import Protocol
from uuid import UUID

from rel_database.repositories.policy import PolicyRepository
from vector_database.base import VectorStore, relevant_policy_documents
from vector_database.schemas.policy import PolicyRead, PolicySearchHit, PolicySearchResponse

from agents.observability import track


class PolicyProvider(Protocol):
    """Contract for policy metadata and semantic retrieval.

    The orchestration service uses an HTTP implementation; the legacy in-process
    deployment uses :class:`PolicyService` backed by ChromaDB directly.
    """

    async def list_active(self) -> list[PolicyRead]: ...

    async def search(self, query: str, top_k: int = 5) -> PolicySearchResponse: ...


class PolicyService:
    def __init__(self, repository: PolicyRepository, vector_store: VectorStore) -> None:
        self._repository = repository
        self._vector_store = vector_store

    async def list_active(self) -> list[PolicyRead]:
        rows = await self._repository.list_active()
        return [
            PolicyRead(
                id=row.id,
                title=row.title,
                category=row.category,
                version=row.version,
                effective_date=row.effective_date,
                status=row.status,
            )
            for row in rows
        ]

    @track(name="policy.search", type="tool", tags=["policy"], create_duplicate_root_span=False)
    async def search(self, query: str, top_k: int = 5) -> PolicySearchResponse:
        documents = await self._vector_store.query(query, top_k=top_k)
        scored = relevant_policy_documents(query, documents)
        hits = [
            PolicySearchHit(
                policy_id=UUID(str(document.metadata.get("policy_id"))),
                title=str(document.metadata.get("title", "")),
                category=str(document.metadata.get("category", "")),
                chunk_index=int(document.metadata.get("chunk_index", 0)),
                content=document.text,
                score=round(document.score, 4),
            )
            for document in scored
        ]
        return PolicySearchResponse(hits=hits, query=query)
