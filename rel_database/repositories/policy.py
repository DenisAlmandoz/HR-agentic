from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.enums import IngestionStatus, PolicyStatus
from rel_database.models import HRPolicy, IngestionJob, PolicyChunk
from rel_database.repositories.base import SQLAlchemyRepository


class PolicyRepository(SQLAlchemyRepository[HRPolicy]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, HRPolicy)

    async def list_active(self) -> list[HRPolicy]:
        rows = await self.session.scalars(
            select(HRPolicy)
            .where(HRPolicy.status == PolicyStatus.ACTIVE)
            .order_by(HRPolicy.category, HRPolicy.title)
        )
        return list(rows)

    async def find_by_hash(self, content_hash: str) -> HRPolicy | None:
        return await self.session.scalar(
            select(HRPolicy).where(HRPolicy.content_hash == content_hash)
        )

    async def list_chunks(self, policy_id: UUID) -> list[PolicyChunk]:
        rows = await self.session.scalars(
            select(PolicyChunk)
            .where(PolicyChunk.policy_id == policy_id)
            .order_by(PolicyChunk.chunk_index)
        )
        return list(rows)

    async def list_active_chunks(self) -> list[PolicyChunk]:
        rows = await self.session.scalars(
            select(PolicyChunk)
            .join(HRPolicy, HRPolicy.id == PolicyChunk.policy_id)
            .where(HRPolicy.status == PolicyStatus.ACTIVE)
            .order_by(HRPolicy.title, PolicyChunk.chunk_index)
        )
        return list(rows)

    async def create_with_chunks(self, policy: HRPolicy, chunks: list[PolicyChunk]) -> HRPolicy:
        self.session.add(policy)
        await self.session.flush()
        for chunk in chunks:
            chunk.policy_id = policy.id
            self.session.add(chunk)
        await self.session.flush()
        return policy

    async def create_job(
        self, source_uri: str, actor: str, status: IngestionStatus = IngestionStatus.RUNNING
    ) -> IngestionJob:
        job = IngestionJob(source_uri=source_uri, actor=actor, status=status)
        self.session.add(job)
        await self.session.flush()
        return job

    async def finish_job(self, job: IngestionJob, *, chunks: int, error: str | None = None) -> None:
        job.status = IngestionStatus.FAILED if error else IngestionStatus.COMPLETED
        job.chunks_written = chunks
        job.error_message = error
        await self.session.flush()

    async def delete_all(self) -> None:
        await self.session.execute(delete(PolicyChunk))
        await self.session.execute(delete(IngestionJob))
        await self.session.execute(delete(HRPolicy))
