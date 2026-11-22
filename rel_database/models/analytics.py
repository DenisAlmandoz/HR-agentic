import datetime
import uuid

from sqlalchemy import Date, ForeignKey, Index, Integer, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from rel_database.base import Base, TimestampMixin, UUIDPKMixin


class TurnoverRecord(Base, UUIDPKMixin, TimestampMixin):
    __tablename__ = "turnover_records"
    __table_args__ = (Index("ix_turnover_department_period", "department_id", "period_start"),)

    department_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("departments.id", ondelete="CASCADE"), nullable=False
    )
    period_start: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    period_end: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    headcount_start: Mapped[int] = mapped_column(Integer, nullable=False)
    headcount_end: Mapped[int] = mapped_column(Integer, nullable=False)
    departures: Mapped[int] = mapped_column(Integer, nullable=False)
    hires: Mapped[int] = mapped_column(Integer, nullable=False)

    department: Mapped["Department"] = relationship(back_populates="turnover_records")

    @property
    def turnover_rate(self) -> float:
        average = (self.headcount_start + self.headcount_end) / 2
        return 0.0 if average == 0 else self.departures / average
