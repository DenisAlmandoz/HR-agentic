import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin, sa_enum


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ConversationSession(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "conversation_sessions"
    __table_args__ = (Index("ix_conversation_sessions_owner_tenant", "owner_key_id", "tenant"),)

    owner_key_id: Mapped[str] = mapped_column(String(120), nullable=False)
    tenant: Mapped[str] = mapped_column(
        String(120), nullable=False, default="default", server_default="default"
    )
    title: Mapped[str] = mapped_column(
        String(200), nullable=False, default="New chat", server_default="New chat"
    )
    context_summary: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=""
    )
    archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ConversationMessage.sequence",
    )


class ConversationMessage(UUIDPKMixin, Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "sequence", name="uq_conversation_message_sequence"),
        Index("ix_conversation_messages_session_sequence", "session_id", "sequence"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[MessageRole] = mapped_column(
        sa_enum(MessageRole, "message_role", length=16), nullable=False
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    entities: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    route: Mapped[str | None] = mapped_column(String(32), nullable=True)
    citations: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    steps: Mapped[list] = mapped_column(JSON, nullable=False, default=list, server_default="[]")
    data: Mapped[dict | list | None] = mapped_column(JSON, nullable=True)
    degraded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    session: Mapped[ConversationSession] = relationship(back_populates="messages")
