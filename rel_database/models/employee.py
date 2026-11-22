import datetime

from sqlalchemy import Date, ForeignKey, Index, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin, sa_enum
from rel_database.enums import EmploymentStatus, EmploymentType


class Employee(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "employees"
    __table_args__ = (
        Index("ix_employees_department_status", "department_id", "employment_status"),
        Index("ix_employees_position", "position_id"),
    )

    employee_number: Mapped[str] = mapped_column(
        String(32), nullable=False, unique=True, index=True
    )
    first_name: Mapped[str] = mapped_column(String(80), nullable=False)
    last_name: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(180), nullable=False, unique=True, index=True)
    hire_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    termination_date: Mapped[datetime.date | None] = mapped_column(Date, nullable=True)
    employment_status: Mapped[EmploymentStatus] = mapped_column(
        sa_enum(EmploymentStatus, "employment_status"), nullable=False, index=True
    )
    employment_type: Mapped[EmploymentType] = mapped_column(
        sa_enum(EmploymentType, "employment_type"), nullable=False
    )
    department_id = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    position_id = mapped_column(ForeignKey("positions.id", ondelete="RESTRICT"), nullable=False)
    location_id = mapped_column(ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False)
    manager_id = mapped_column(Uuid, ForeignKey("employees.id", ondelete="SET NULL"), nullable=True)

    department: Mapped["Department"] = relationship(back_populates="employees")
    position: Mapped["Position"] = relationship(back_populates="employees")
    location: Mapped["Location"] = relationship(back_populates="employees")
    manager: Mapped["Employee | None"] = relationship(
        back_populates="reports", remote_side=lambda: [Employee.id]
    )
    reports: Mapped[list["Employee"]] = relationship(back_populates="manager")
    status_history: Mapped[list["EmployeeStatusHistory"]] = relationship(back_populates="employee")
    compensation: Mapped[list["CompensationRecord"]] = relationship(back_populates="employee")
    skills: Mapped[list["EmployeeSkill"]] = relationship(back_populates="employee")
    certifications: Mapped[list["EmployeeCertification"]] = relationship(back_populates="employee")
    leave_balances: Mapped[list["LeaveBalance"]] = relationship(back_populates="employee")
    leave_requests: Mapped[list["LeaveRequest"]] = relationship(
        back_populates="employee", foreign_keys="[LeaveRequest.employee_id]"
    )
    enrollments: Mapped[list["TrainingEnrollment"]] = relationship(back_populates="employee")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class EmployeeStatusHistory(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "employee_status_history"

    employee_id = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[EmploymentStatus] = mapped_column(
        sa_enum(EmploymentStatus, "employment_status"), nullable=False
    )
    effective_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(240), nullable=True)

    employee: Mapped["Employee"] = relationship(back_populates="status_history")


class CompensationRecord(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "compensation_records"

    employee_id = mapped_column(
        Uuid, ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    annual_salary: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    effective_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)

    employee: Mapped["Employee"] = relationship(back_populates="compensation")
