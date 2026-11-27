import datetime as dt
import hashlib
import uuid

from backend.core.config import Settings
from backend.core.errors import IngestionError
from rel_database.enums import IngestionStatus, PolicyStatus
from rel_database.models import HRPolicy, PolicyChunk, PolicyRule
from rel_database.repositories.policy import PolicyRepository
from sqlalchemy.ext.asyncio import AsyncSession

from vector_database.base import VectorDocument, VectorStore
from vector_database.ingestion.chunking import chunk_text
from vector_database.ingestion.rule_extraction import extract_policy_rules
from vector_database.schemas.policy import IngestRequest, IngestResponse


class IngestionPipeline:
    def __init__(
        self,
        session: AsyncSession,
        repository: PolicyRepository,
        vector_store: VectorStore,
        settings: Settings,
    ) -> None:
        self._session = session
        self._repository = repository
        self._vector_store = vector_store
        self._settings = settings

    def _documents(self, policy: HRPolicy, chunks: list[PolicyChunk]) -> list[VectorDocument]:
        return [
            VectorDocument(
                id=f"{policy.id}:{chunk.chunk_index}",
                text=chunk.content,
                metadata={
                    "policy_id": str(policy.id),
                    "title": policy.title,
                    "category": policy.category,
                    "chunk_index": chunk.chunk_index,
                    "version": policy.version,
                    "source_uri": policy.source_uri or "",
                },
            )
            for chunk in chunks
        ]

    async def ingest(self, request: IngestRequest, actor: str) -> IngestResponse:
        fingerprint = "|".join([request.title, request.category, request.version, request.content])
        content_hash = hashlib.sha256(fingerprint.encode()).hexdigest()
        existing = await self._repository.find_by_hash(content_hash)
        if existing:
            chunks = await self._repository.list_chunks(existing.id)
            indexed = await self._vector_store.upsert(self._documents(existing, chunks))
            return IngestResponse(policy_id=existing.id, chunks=indexed, indexed=True)

        job = await self._repository.create_job(
            source_uri=request.source_uri or f"manual://{request.title}", actor=actor
        )
        try:
            policy = HRPolicy(
                title=request.title,
                category=request.category,
                version=request.version,
                effective_date=request.effective_date,
                status=PolicyStatus.ACTIVE,
                source_uri=request.source_uri,
                content_hash=content_hash,
            )
            parts = chunk_text(
                request.content,
                max_chars=self._settings.ingest_max_chunk_chars,
                overlap=self._settings.ingest_chunk_overlap,
            )
            chunks = [
                PolicyChunk(
                    id=uuid.uuid4(),
                    chunk_index=index,
                    section_heading=request.title,
                    content=part,
                    metadata_={
                        "category": request.category,
                        "title": request.title,
                        "version": request.version,
                    },
                )
                for index, part in enumerate(parts)
            ]
            rules = [
                PolicyRule(
                    source_chunk_id=None,
                    rule_type=rule.rule_type,
                    subject=rule.subject,
                    value=rule.value,
                    unit=rule.unit,
                    comparison=rule.comparison,
                    period=rule.period,
                    confidence=rule.confidence,
                    source_excerpt=rule.source_excerpt,
                )
                for rule in extract_policy_rules(request.title, request.content)
            ]
            policy = await self._repository.create_with_chunks(policy, chunks, rules)
            await self._session.commit()
            indexed = await self._vector_store.upsert(self._documents(policy, chunks))
            await self._repository.finish_job(job, chunks=indexed)
            await self._session.commit()
            return IngestResponse(policy_id=policy.id, chunks=indexed, indexed=True)
        except Exception as exc:
            await self._session.rollback()
            if job.status is IngestionStatus.RUNNING:
                try:
                    await self._repository.finish_job(job, chunks=0, error=str(exc))
                    await self._session.commit()
                except Exception:
                    await self._session.rollback()
            msg = f"Policy ingestion failed: {exc}"
            raise IngestionError(msg) from exc

    async def reindex(self) -> int:
        chunks = await self._repository.list_active_chunks()
        grouped: dict[uuid.UUID, list[PolicyChunk]] = {}
        for chunk in chunks:
            grouped.setdefault(chunk.policy_id, []).append(chunk)
        indexed = 0
        for policy_id, policy_chunks in grouped.items():
            policy = await self._repository.get(policy_id)
            if policy is None:
                continue
            indexed += await self._vector_store.upsert(self._documents(policy, policy_chunks))
        return indexed


def default_effective_date() -> dt.date:
    return dt.date.today()
