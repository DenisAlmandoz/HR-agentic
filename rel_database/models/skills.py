import datetime
import uuid

from sqlalchemy import Date, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin, sa_enum
from rel_database.enums import ProficiencyLevel


class Skill(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "skills"

    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)

    employee_links: Mapped[list["EmployeeSkill"]] = relationship(back_populates="skill")


class EmployeeSkill(Base):
    __tablename__ = "employee_skills"
    __table_args__ = (
        UniqueConstraint("employee_id", "skill_id", name="uq_employee_skill"),
        Index("ix_employee_skills_skill", "skill_id", "proficiency"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True
    )
    proficiency: Mapped[ProficiencyLevel] = mapped_column(
        sa_enum(ProficiencyLevel, "proficiency_level"), nullable=False
    )
    years_experience: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)

    employee: Mapped["Employee"] = relationship(back_populates="skills")
    skill: Mapped["Skill"] = relationship(back_populates="employee_links")


class Certification(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "certifications"

    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True, index=True)
    issuing_body: Mapped[str] = mapped_column(String(160), nullable=False)
    validity_months: Mapped[int | None] = mapped_column(Integer, nullable=True)

    employee_links: Mapped[list["EmployeeCertification"]] = relationship(
        back_populates="certification"
    )


class EmployeeCertification(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "employee_certifications"
    __table_args__ = (
        Index("ix_employee_certifications_expiry", "expires_on"),
        UniqueConstraint("employee_id", "certification_id", "issued_on", name="uq_employee_cert"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    certification_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("certifications.id", ondelete="RESTRICT"), nullable=False
    )
    issued_on: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    expires_on: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    credential_id: Mapped[str | None] = mapped_column(String(120), nullable=True)

    employee: Mapped["Employee"] = relationship(back_populates="certifications")
    certification: Mapped["Certification"] = relationship(back_populates="employee_links")
