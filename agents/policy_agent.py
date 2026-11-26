from datetime import UTC, datetime
from time import perf_counter

from agents.models import PolicyCitation, ToolResult
from agents.services.policy_service import PolicyProvider
from agents.telemetry import (
    EventKind,
    EventStatus,
    ExecutionEvent,
    ExecutionObserver,
    NullObserver,
    sanitize_arguments,
)


class PolicyAgent:
    def __init__(
        self,
        service: PolicyProvider,
        observer: ExecutionObserver | None = None,
    ) -> None:
        self._service = service
        self._observer = observer or NullObserver()

    async def retrieve(self, question: str, top_k: int = 5) -> ToolResult:
        started_at = datetime.now(UTC)
        started = perf_counter()
        try:
            response = await self._service.search(question, top_k=top_k)
        except Exception as exc:
            self._observer.record(
                ExecutionEvent(
                    name="policy_search",
                    kind=EventKind.ERROR,
                    status=EventStatus.ERROR,
                    started_at=started_at,
                    duration_ms=round((perf_counter() - started) * 1000, 3),
                    arguments=sanitize_arguments({"question": question, "top_k": top_k}),
                    error=str(exc)[:240],
                )
            )
            raise
        hits = [hit.model_dump(mode="json") for hit in response.hits]
        titles = [str(hit["title"]) for hit in hits[:5]]
        self._observer.record(
            ExecutionEvent(
                name="policy_search",
                kind=EventKind.TOOL,
                started_at=started_at,
                duration_ms=round((perf_counter() - started) * 1000, 3),
                arguments=sanitize_arguments({"question": question, "top_k": top_k}),
                result_summary=f"{len(hits)} policy excerpt(s) retrieved",
                metadata={"titles": titles},
            )
        )
        citations = [
            PolicyCitation(
                policy_id=str(hit["policy_id"]),
                title=str(hit["title"]),
                category=str(hit["category"]),
                chunk_index=int(hit["chunk_index"]),
                excerpt=str(hit["content"])[:400],
            )
            for hit in hits[:3]
        ]
        return ToolResult(retrieved=hits, citations=citations)
