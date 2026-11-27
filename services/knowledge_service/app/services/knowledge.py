from uuid import UUID

from backend.core.config import Settings
from backend.core.errors import IngestionError, NotFoundError
from hr_services_common.contracts import (
    IngestionStatusResponse,
    IngestionStatusUpdate,
    KnowledgeIndexRequest,
    KnowledgeSearchRequest,
)
from rel_database.enums import IngestionStatus
from rel_database.models import HRPolicy, IngestionJob, PolicyChunk, PolicyRule
from rel_database.repositories.policy import PolicyRepository
from rel_database.schemas.policy_rule import PolicyRuleRead, PolicyRuleResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.base import (
    ScoredDocument,
    VectorDocument,
    VectorStore,
    relevant_policy_documents,
)
from vector_database.ingestion.pipeline import IngestionPipeline
from vector_database.ingestion.rule_extraction import extract_policy_rules
from vector_database.schemas.policy import (
    IngestRequest,
    IngestResponse,
    PolicyRead,
    PolicySearchHit,
    PolicySearchResponse,
)


class KnowledgeService:
    def __init__(
        self, session: AsyncSession, vector_store: VectorStore, settings: Settings
    ) -> None:
        self._session = session
        self._vector_store = vector_store
        self._repository = PolicyRepository(session)
        self._settings = settings

    @staticmethod
    def _document_uri(document_id: str) -> str:
        return f"doc://{document_id}"

    async def search(self, request: KnowledgeSearchRequest) -> PolicySearchResponse:
        documents = await self._vector_store.query(
            request.query, top_k=request.top_k, filter_metadata=request.filter_metadata
        )
        scored = relevant_policy_documents(request.query, documents)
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
        return PolicySearchResponse(hits=hits, query=request.query)

    async def chunks(self, request: KnowledgeSearchRequest) -> list[ScoredDocument]:
        return await self._vector_store.query(
            request.query, top_k=request.top_k, filter_metadata=request.filter_metadata
        )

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

    async def index(self, request: KnowledgeIndexRequest, actor: str) -> IngestResponse:
        source_uri = (
            self._document_uri(request.document_id)
            if request.document_id
            else request.source_uri
        )
        if request.document_id:
            existing = await self._session.scalar(
                select(HRPolicy).where(HRPolicy.source_uri == source_uri)
            )
            if existing is not None:
                chunks = await self._repository.list_chunks(existing.id)
                rules = await self._repository.list_rules(policy_id=existing.id)
                if not rules:
                    extracted = [
                        PolicyRule(
                            policy_id=existing.id,
                            rule_type=rule.rule_type,
                            subject=rule.subject,
                            value=rule.value,
                            unit=rule.unit,
                            comparison=rule.comparison,
                            period=rule.period,
                            confidence=rule.confidence,
                            source_excerpt=rule.source_excerpt,
                        )
                        for rule in extract_policy_rules(existing.title, "\n".join(c.content for c in chunks))
                    ]
                    if extracted:
                        await self._repository.replace_rules(existing.id, extracted)
                        await self._session.commit()
                indexed = await self._vector_store.upsert(_documents(existing, chunks))
                return IngestResponse(policy_id=existing.id, chunks=indexed, indexed=True)

        ingest_request = IngestRequest(
            title=request.title,
            category=request.category,
            content=request.content,
            version=request.version,
            effective_date=request.effective_date,
            source_uri=source_uri,
        )
        pipeline = IngestionPipeline(
            self._session, self._repository, self._vector_store, self._settings
        )
        try:
            return await pipeline.ingest(ingest_request, actor)
        except IngestionError:
            raise
        except Exception as exc:
            msg = f"Document indexing failed: {exc}"
            raise IngestionError(msg) from exc

    async def delete(self, document_id: str) -> int:
        source_uri = self._document_uri(document_id)
        policies = list(
            (
                await self._session.scalars(
                    select(HRPolicy).where(HRPolicy.source_uri == source_uri)
                )
            ).all()
        )
        if not policies:
            raise NotFoundError(f"Document {document_id} not indexed")
        document_ids: list[str] = []
        for policy in policies:
            for chunk in await self._repository.list_chunks(policy.id):
                document_ids.append(f"{policy.id}:{chunk.chunk_index}")
        self._vector_store.delete(document_ids)
        for policy in policies:
            await self._session.execute(delete(PolicyRule).where(PolicyRule.policy_id == policy.id))
            await self._session.execute(delete(PolicyChunk).where(PolicyChunk.policy_id == policy.id))
            await self._session.execute(delete(HRPolicy).where(HRPolicy.id == policy.id))
        await self._session.commit()
        return len(document_ids)

    async def rules(self, *, rule_type: str | None = None, subject: str | None = None) -> PolicyRuleResponse:
        rows = await self._repository.list_rules(rule_type=rule_type)
        policies = {p.id: p for p in await self._repository.list_active()}
        rules: list[PolicyRuleRead] = []
        for row in rows:
            if subject and row.subject != subject:
                continue
            policy = policies.get(row.policy_id)
            if policy is None:
                continue
            rules.append(
                PolicyRuleRead(
                    policy_id=str(row.policy_id),
                    policy_title=policy.title,
                    rule_type=row.rule_type,
                    subject=row.subject,
                    value=row.value,
                    unit=row.unit,
                    comparison=row.comparison,
                    period=row.period,
                    confidence=row.confidence,
                    source_excerpt=row.source_excerpt,
                )
            )
        return PolicyRuleResponse(rules=rules)

    async def reindex(self) -> int:
        chunks = await self._repository.list_active_chunks()
        grouped: dict[UUID, list[PolicyChunk]] = {}
        for chunk in chunks:
            grouped.setdefault(chunk.policy_id, []).append(chunk)
        indexed = 0
        for policy_id, policy_chunks in grouped.items():
            policy = await self._repository.get(policy_id)
            if policy is None:
                continue
            indexed += await self._vector_store.upsert(_documents(policy, policy_chunks))
            rules = await self._repository.list_rules(policy_id=policy_id)
            if not rules:
                extracted = [
                    PolicyRule(
                        policy_id=policy.id,
                        rule_type=rule.rule_type,
                        subject=rule.subject,
                        value=rule.value,
                        unit=rule.unit,
                        comparison=rule.comparison,
                        period=rule.period,
                        confidence=rule.confidence,
                        source_excerpt=rule.source_excerpt,
                    )
                    for rule in extract_policy_rules(policy.title, "\n".join(c.content for c in policy_chunks))
                ]
                if extracted:
                    await self._repository.replace_rules(policy.id, extracted)
        await self._session.commit()
        return indexed

    async def record_status(
        self, document_id: str, update: IngestionStatusUpdate
    ) -> IngestionStatusResponse:
        source_uri = self._document_uri(document_id)
        job = await self._session.scalar(
            select(IngestionJob)
            .where(IngestionJob.source_uri == source_uri)
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )
        if job is None:
            job = await self._repository.create_job(
                source_uri, "document-worker", status=IngestionStatus.PENDING
            )
        if update.status == "completed":
            await self._repository.finish_job(job, chunks=update.chunks)
        elif update.status == "failed":
            await self._repository.finish_job(
                job, chunks=update.chunks, error=update.error or "ingestion failed"
            )
        else:
            job.status = (
                IngestionStatus.RUNNING
                if update.status in {"running", "queued"}
                else IngestionStatus.PENDING
            )
            job.error_message = update.error
            await self._session.flush()
        await self._session.commit()
        return await self.ingestion_status(document_id)

    async def ingestion_status(self, document_id: str) -> IngestionStatusResponse:
        job = await self._session.scalar(
            select(IngestionJob)
            .where(IngestionJob.source_uri == self._document_uri(document_id))
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )
        if job is None:
            return IngestionStatusResponse(document_id=document_id, status="not_found")
        status = job.status.value if isinstance(job.status, IngestionStatus) else str(job.status)
        return IngestionStatusResponse(
            document_id=document_id,
            status=status,
            chunks=job.chunks_written,
            error=job.error_message,
        )


def _documents(policy: HRPolicy, chunks: list[PolicyChunk]) -> list[VectorDocument]:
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
