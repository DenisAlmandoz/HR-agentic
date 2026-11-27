from typing import Any

from hr_services_common.contracts import KnowledgeIndexRequest
from hr_services_common.http import ServiceHttpClient
from rel_database.schemas.policy_rule import PolicyRuleResponse
from vector_database.schemas.policy import IngestResponse, PolicyRead, PolicySearchResponse


class KnowledgeClient:
    """HTTP implementation of the policy provider contract used by the agents."""

    def __init__(self, client: ServiceHttpClient) -> None:
        self._http = client

    async def passthrough(self, method: str, path: str, **kwargs: Any) -> Any:
        return await self._http.request(method, path, **kwargs)

    async def search(self, query: str, top_k: int = 5) -> PolicySearchResponse:
        payload = await self._http.request(
            "POST", "/api/v1/knowledge/search", json={"query": query, "top_k": top_k}
        )
        return PolicySearchResponse.model_validate(payload)

    async def list_active(self) -> list[PolicyRead]:
        payload = await self._http.request("GET", "/api/v1/knowledge")
        return [PolicyRead.model_validate(item) for item in payload]

    async def index(self, request: KnowledgeIndexRequest) -> IngestResponse:
        payload = await self._http.request(
            "POST", "/api/v1/knowledge/index", json=request.model_dump(mode="json")
        )
        return IngestResponse.model_validate(payload)

    async def delete(self, document_id: str) -> None:
        await self._http.request("DELETE", f"/api/v1/knowledge/{document_id}")

    async def reindex(self) -> int:
        payload = await self._http.request("POST", "/api/v1/knowledge/reindex")
        return int(payload.get("indexed_chunks", 0))

    async def rules(self, *, rule_type: str | None = None, subject: str | None = None) -> PolicyRuleResponse:
        params: dict[str, str] = {}
        if rule_type:
            params["rule_type"] = rule_type
        if subject:
            params["subject"] = subject
        payload = await self._http.request("GET", "/api/v1/knowledge/rules", params=params)
        return PolicyRuleResponse.model_validate(payload)
