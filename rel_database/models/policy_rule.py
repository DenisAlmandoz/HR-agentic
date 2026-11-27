import uuid

from sqlalchemy import Float, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin


class PolicyRule(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "policy_rules"

    policy_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("hr_policies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("policy_chunks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    rule_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False, default="days")
    comparison: Mapped[str] = mapped_column(String(40), nullable=False, default="max")
    period: Mapped[str] = mapped_column(String(40), nullable=False, default="year")
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    source_excerpt: Mapped[str] = mapped_column(Text, nullable=False, default="")

    policy: Mapped["HRPolicy"] = relationship(back_populates="rules")
    source_chunk: Mapped["PolicyChunk"] = relationship()
