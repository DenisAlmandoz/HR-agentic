import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, Uuid, func
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def sa_enum(enum_type: type[Enum], name: str, length: int = 32) -> SAEnum:
    return SAEnum(
        enum_type,
        name=name,
        native_enum=False,
        length=length,
        values_callable=lambda values: [member.value for member in values],
        validate_strings=True,
    )


class UUIDPKMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
