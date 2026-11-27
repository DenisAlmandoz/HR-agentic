import datetime
import uuid

from sqlalchemy import JSON, Date, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin, sa_enum
from rel_database.enums import IngestionStatus, PolicyStatus
from rel_database.models.policy_rule import PolicyRule


class HRPolicy(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "hr_policies"

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    effective_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    status: Mapped[PolicyStatus] = mapped_column(
        sa_enum(PolicyStatus, "policy_status"), nullable=False, default=PolicyStatus.ACTIVE
    )
    source_uri: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    chunks: Mapped[list["PolicyChunk"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan"
    )
    rules: Mapped[list["PolicyRule"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan"
    )


class PolicyChunk(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "policy_chunks"
    __table_args__ = (Index("ix_policy_chunks_policy_index", "policy_id", "chunk_index"),)

    policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("hr_policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_heading: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON, nullable=False, default=dict)

    policy: Mapped["HRPolicy"] = relationship(back_populates="chunks")


class IngestionJob(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "ingestion_jobs"

    source_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[IngestionStatus] = mapped_column(
        sa_enum(IngestionStatus, "ingestion_status"), nullable=False
    )
    chunks_written: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor: Mapped[str | None] = mapped_column(String(120), nullable=True)
