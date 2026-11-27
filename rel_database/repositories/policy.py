from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.enums import IngestionStatus, PolicyStatus
from rel_database.models import HRPolicy, IngestionJob, PolicyChunk, PolicyRule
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

    async def create_with_chunks(
        self, policy: HRPolicy, chunks: list[PolicyChunk], rules: list[PolicyRule] | None = None
    ) -> HRPolicy:
        self.session.add(policy)
        await self.session.flush()
        for chunk in chunks:
            chunk.policy_id = policy.id
            self.session.add(chunk)
        for rule in rules or []:
            rule.policy_id = policy.id
            self.session.add(rule)
        await self.session.flush()
        return policy

    async def replace_rules(self, policy_id: UUID, rules: list[PolicyRule]) -> None:
        await self.session.execute(delete(PolicyRule).where(PolicyRule.policy_id == policy_id))
        for rule in rules:
            rule.policy_id = policy_id
            self.session.add(rule)
        await self.session.flush()

    async def list_rules(self, policy_id: UUID | None = None, rule_type: str | None = None) -> list[PolicyRule]:
        stmt = select(PolicyRule).join(HRPolicy, HRPolicy.id == PolicyRule.policy_id)
        if policy_id is not None:
            stmt = stmt.where(PolicyRule.policy_id == policy_id)
        if rule_type is not None:
            stmt = stmt.where(PolicyRule.rule_type == rule_type)
        stmt = stmt.where(HRPolicy.status == PolicyStatus.ACTIVE).order_by(HRPolicy.title)
        rows = await self.session.scalars(stmt)
        return list(rows)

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
        await self.session.execute(delete(PolicyRule))
        await self.session.execute(delete(PolicyChunk))
        await self.session.execute(delete(IngestionJob))
        await self.session.execute(delete(HRPolicy))
