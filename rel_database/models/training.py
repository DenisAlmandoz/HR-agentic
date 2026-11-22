import datetime
import uuid

from sqlalchemy import Date, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin, sa_enum
from rel_database.enums import EnrollmentStatus


class TrainingProgram(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "training_programs"

    title: Mapped[str] = mapped_column(String(180), nullable=False, unique=True, index=True)
    provider: Mapped[str | None] = mapped_column(String(160), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    enrollments: Mapped[list["TrainingEnrollment"]] = relationship(back_populates="program")


class TrainingEnrollment(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "training_enrollments"
    __table_args__ = (Index("ix_training_enrollments_program", "program_id", "status"),)

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    program_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("training_programs.id", ondelete="RESTRICT"), nullable=False
    )
    enrolled_on: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    completed_on: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    status: Mapped[EnrollmentStatus] = mapped_column(
        sa_enum(EnrollmentStatus, "enrollment_status"), nullable=False
    )
    score: Mapped[float | None] = mapped_column(Float, nullable=True)

    employee: Mapped["Employee"] = relationship(back_populates="enrollments")
    program: Mapped["TrainingProgram"] = relationship(back_populates="enrollments")
