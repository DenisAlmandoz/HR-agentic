from hr_services_common.contracts import IngestionStatusUpdate, KnowledgeIndexRequest
from hr_services_common.http import ServiceHttpClient
from vector_database.schemas.policy import IngestResponse


class KnowledgeIndexClient:
    def __init__(self, http: ServiceHttpClient) -> None:
        self._http = http

    async def index(self, request: KnowledgeIndexRequest) -> IngestResponse:
        payload = await self._http.request("POST", "/api/v1/knowledge/index", json=request.model_dump(mode="json"))
        return IngestResponse.model_validate(payload)

    async def update_status(
        self, document_id: str, update: IngestionStatusUpdate
    ) -> None:
        await self._http.request(
            "PUT",
            f"/api/v1/knowledge/ingestions/{document_id}",
            json=update.model_dump(mode="json"),
        )

    async def close(self) -> None:
        await self._http.close()
