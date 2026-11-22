import asyncio
from pathlib import Path
from urllib.parse import urlparse

from hr_services_common.contracts import (
    DocumentProcessingEvent,
    IngestionStatusUpdate,
    KnowledgeIndexRequest,
    ProcessingResult,
)
from pypdf import PdfReader
from vector_database.ingestion.chunking import chunk_text
from vector_database.schemas.policy import IngestResponse

from app.clients.knowledge import KnowledgeIndexClient
from app.core.settings import WorkerSettings


class DocumentProcessingError(Exception):
    """Raised for retryable document extraction or indexing failures."""


class DocumentProcessor:
    def __init__(self, client: KnowledgeIndexClient, settings: WorkerSettings) -> None:
        self._client = client
        self._settings = settings

    async def process(self, event: DocumentProcessingEvent) -> ProcessingResult:
        await self._report(event, status="running")
        content = await self._load_content(event)
        chunks = chunk_text(
            content,
            max_chars=self._settings.ingest_max_chunk_chars,
            overlap=self._settings.ingest_chunk_overlap,
        )
        if not chunks:
            raise DocumentProcessingError("document contains no text")
        request = KnowledgeIndexRequest(
            title=event.title,
            category=event.category,
            content="\n\n".join(chunks),
            version=event.version,
            effective_date=event.effective_date,
            source_uri=event.source_uri,
            document_id=event.document_id,
            idempotency_key=event.document_id,
        )
        try:
            response: IngestResponse = await self._client.index(request)
        except Exception as exc:
            raise DocumentProcessingError(str(exc)[:500]) from exc
        await self._report(event, status="completed", chunks=response.chunks)
        return ProcessingResult(
            document_id=event.document_id,
            status="completed",
            chunks=response.chunks,
            policy_id=str(response.policy_id),
        )

    async def _load_content(self, event: DocumentProcessingEvent) -> str:
        if event.content:
            return event.content
        if not event.source_uri:
            raise DocumentProcessingError("event has neither content nor source_uri")
        parsed = urlparse(event.source_uri)
        if parsed.scheme != "file":
            raise DocumentProcessingError("remote source_uri requires inline content")
        relative = f"{parsed.netloc}{parsed.path}".lstrip("/")
        path = Path(relative)
        root = Path(self._settings.allowed_source_root).resolve()
        candidate = (path if path.is_absolute() else root / path).resolve()
        if not candidate.is_relative_to(root):
            raise DocumentProcessingError("source_uri is outside the allowed root")
        if not candidate.is_file():
            raise DocumentProcessingError(f"source file not found: {candidate}")
        suffix = candidate.suffix.lower()
        try:
            if suffix == ".pdf":
                return await asyncio.to_thread(self._read_pdf, candidate)
            if suffix in {".txt", ".md"}:
                return await asyncio.to_thread(candidate.read_text, encoding="utf-8")
        except Exception as exc:
            raise DocumentProcessingError(f"could not extract text: {exc}") from exc
        raise DocumentProcessingError(f"unsupported source type: {suffix}")

    @staticmethod
    def _read_pdf(path: Path) -> str:
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()

    async def _report(
        self,
        event: DocumentProcessingEvent,
        *,
        status: str,
        chunks: int = 0,
        error: str | None = None,
    ) -> None:
        try:
            await self._client.update_status(
                event.document_id,
                IngestionStatusUpdate(status=status, chunks=chunks, error=error),
            )
        except Exception:
            return None
