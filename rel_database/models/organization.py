from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin


class Department(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "departments"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    cost_center: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parent_department_id = mapped_column(
        ForeignKey("departments.id", ondelete="SET NULL"), nullable=True
    )

    parent: Mapped["Department | None"] = relationship(
        back_populates="children", remote_side=lambda: [Department.id]
    )
    children: Mapped[list["Department"]] = relationship(back_populates="parent")
    employees: Mapped[list["Employee"]] = relationship(back_populates="department")
    positions: Mapped[list["Position"]] = relationship(back_populates="department")
    turnover_records: Mapped[list["TurnoverRecord"]] = relationship(back_populates="department")


class Location(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "locations"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    country: Mapped[str] = mapped_column(String(80), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    employees: Mapped[list["Employee"]] = relationship(back_populates="location")


class Position(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "positions"

    title: Mapped[str] = mapped_column(String(120), nullable=False)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    department_id = mapped_column(ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    department: Mapped["Department"] = relationship(back_populates="positions")
    employees: Mapped[list["Employee"]] = relationship(back_populates="position")
