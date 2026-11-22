from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from rel_database.enums import EmploymentStatus, EnrollmentStatus, LeaveStatus, ProficiencyLevel
from rel_database.models import (
    Certification,
    Department,
    Employee,
    EmployeeCertification,
    EmployeeSkill,
    LeaveRequest,
    Skill,
    TrainingEnrollment,
    TrainingProgram,
    TurnoverRecord,
)
from rel_database.repositories.base import SQLAlchemyRepository
from rel_database.schemas.records import (
    DepartmentCertificationCount,
    DepartmentCount,
    ExpiringCertificationRow,
    SkillMatchRow,
    StatusCount,
    TrainingCompletionRow,
)

PROFICIENCY_WEIGHT = {
    ProficiencyLevel.BEGINNER: 1,
    ProficiencyLevel.INTERMEDIATE: 2,
    ProficiencyLevel.ADVANCED: 3,
    ProficiencyLevel.EXPERT: 4,
}


def _detail_options() -> list[Any]:
    return [
        selectinload(Employee.department),
        selectinload(Employee.position),
        selectinload(Employee.location),
        selectinload(Employee.skills).selectinload(EmployeeSkill.skill),
        selectinload(Employee.certifications).selectinload(EmployeeCertification.certification),
        selectinload(Employee.manager),
    ]


class EmployeeRepository(SQLAlchemyRepository[Employee]):
    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Employee)

    async def count_all(self) -> int:
        return int(await self.session.scalar(select(func.count()).select_from(Employee)) or 0)

    async def count_by_status(self, status: str) -> int:
        try:
            normalized = EmploymentStatus(status.strip().lower())
        except ValueError:
            return 0
        count = await self.session.scalar(
            select(func.count()).where(Employee.employment_status == normalized)
        )
        return int(count or 0)

    async def list_employees(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        department: str | None = None,
        status: EmploymentStatus | None = None,
        skill: str | None = None,
    ) -> tuple[list[Employee], int]:
        query = select(Employee).join(Department, Employee.department_id == Department.id)
        if status:
            query = query.where(Employee.employment_status == status)
        if department:
            query = query.where(Department.name.ilike(f"%{department}%"))
        if skill:
            query = query.join(EmployeeSkill, Employee.id == EmployeeSkill.employee_id).join(
                Skill, EmployeeSkill.skill_id == Skill.id
            )
            query = query.where(Skill.name.ilike(f"%{skill}%"))
        query = (
            query.distinct()
            .order_by(Employee.employee_number)
            .options(
                selectinload(Employee.department),
                selectinload(Employee.position),
                selectinload(Employee.location),
            )
        )

        count_query = select(func.count()).select_from(
            query.order_by(None).limit(None).offset(None).subquery()
        )
        total = int(await self.session.scalar(count_query) or 0)
        rows = await self.session.scalars(query.limit(limit).offset(offset))
        return list(rows), total

    async def get_with_details(self, employee_id: UUID) -> Employee | None:
        result = await self.session.scalars(
            select(Employee).where(Employee.id == employee_id).options(*_detail_options())
        )
        return result.one_or_none()

    async def lookup_employees(
        self,
        *,
        employee_id: UUID | None = None,
        employee_number: str | None = None,
        email: str | None = None,
        name: str | None = None,
        limit: int = 10,
    ) -> list[Employee]:
        conditions = []
        if employee_id is not None:
            conditions.append(Employee.id == employee_id)
        if employee_number:
            conditions.append(Employee.employee_number.ilike(f"%{employee_number}%"))
        if email:
            conditions.append(Employee.email.ilike(f"%{email}%"))
        if name:
            pattern = f"%{name.strip()}%"
            conditions.append(
                func.concat(Employee.first_name, " ", Employee.last_name).ilike(pattern)
            )
            conditions.append(Employee.first_name.ilike(pattern))
            conditions.append(Employee.last_name.ilike(pattern))
        if not conditions:
            return []
        query = (
            select(Employee)
            .where(or_(*conditions))
            .options(*_detail_options())
            .distinct()
            .order_by(Employee.employee_number)
            .limit(limit)
        )
        rows = await self.session.scalars(query)
        return list(rows)

    async def department_counts(self) -> list[DepartmentCount]:
        rows = await self.session.execute(
            select(Department.id, Department.name, func.count(Employee.id))
            .join(Employee, Employee.department_id == Department.id)
            .group_by(Department.id, Department.name)
            .order_by(Department.name)
        )
        return [
            DepartmentCount(department_id=dept_id, department=name, employee_count=count)
            for dept_id, name, count in rows
        ]

    async def status_counts(self) -> list[StatusCount]:
        rows = await self.session.execute(
            select(Employee.employment_status, func.count(Employee.id)).group_by(
                Employee.employment_status
            )
        )
        return [StatusCount(status=status.value, employee_count=count) for status, count in rows]

    async def certification_counts_by_department(self) -> list[DepartmentCertificationCount]:
        rows = await self.session.execute(
            select(Department.name, func.count(EmployeeCertification.id))
            .join(Employee, Employee.department_id == Department.id)
            .outerjoin(EmployeeCertification, EmployeeCertification.employee_id == Employee.id)
            .group_by(Department.id, Department.name)
            .order_by(Department.name)
        )
        return [
            DepartmentCertificationCount(department=department, certification_count=count)
            for department, count in rows
        ]

    async def expiring_certifications(
        self, *, within_days: int, today: date | None = None
    ) -> list[ExpiringCertificationRow]:
        today = today or date.today()
        end = today + timedelta(days=within_days)
        rows = await self.session.execute(
            select(
                Employee.id,
                Employee.first_name,
                Employee.last_name,
                Employee.email,
                Department.name,
                Certification.name,
                EmployeeCertification.expires_on,
            )
            .join(EmployeeCertification, EmployeeCertification.employee_id == Employee.id)
            .join(Certification, Certification.id == EmployeeCertification.certification_id)
            .join(Department, Department.id == Employee.department_id)
            .where(
                EmployeeCertification.expires_on >= today,
                EmployeeCertification.expires_on <= end,
            )
            .order_by(EmployeeCertification.expires_on)
        )
        return [
            ExpiringCertificationRow(
                employee_id=employee_id,
                employee_name=f"{first_name} {last_name}",
                email=email,
                department=department,
                certification=certification,
                expires_on=expires_on,
            )
            for employee_id, first_name, last_name, email, department, certification, expires_on in rows
        ]

    async def employees_with_skill(self, skill_name: str) -> list[Employee]:
        rows = await self.session.scalars(
            select(Employee)
            .join(EmployeeSkill, EmployeeSkill.employee_id == Employee.id)
            .join(Skill, Skill.id == EmployeeSkill.skill_id)
            .where(Skill.name.ilike(f"%{skill_name}%"))
            .order_by(Employee.employee_number)
        )
        return list(rows)

    async def skill_matches(self, skill_names: list[str], limit: int = 20) -> list[SkillMatchRow]:
        if not skill_names:
            return []
        patterns = [name.strip() for name in skill_names if name.strip()]
        if not patterns:
            return []
        rows = await self.session.execute(
            select(Employee, Skill.name, EmployeeSkill.proficiency, EmployeeSkill.years_experience)
            .join(EmployeeSkill, EmployeeSkill.employee_id == Employee.id)
            .join(Skill, Skill.id == EmployeeSkill.skill_id)
            .where(or_(*[Skill.name.ilike(f"%{name}%") for name in patterns]))
            .options(selectinload(Employee.department))
        )
        grouped: dict[UUID, tuple[Employee, dict[str, float]]] = {}
        for employee, skill_name, proficiency, years in rows:
            if employee.id not in grouped:
                grouped[employee.id] = (employee, {})
            score = PROFICIENCY_WEIGHT.get(proficiency, 1) + min(years, 10) / 10
            grouped[employee.id][1][skill_name] = max(
                grouped[employee.id][1].get(skill_name, 0.0), score
            )
        results = [
            SkillMatchRow(
                employee=employee,
                matched_skills=tuple(sorted(matches)),
                score=round(sum(matches.values()), 2),
            )
            for employee, matches in grouped.values()
        ]
        results.sort(key=lambda row: (-row.score, row.employee.employee_number))
        return results[:limit]

    async def active_leave_count(self, on_date: date | None = None) -> int:
        on_date = on_date or date.today()
        count = await self.session.scalar(
            select(func.count(func.distinct(Employee.id))).where(
                or_(
                    Employee.employment_status == EmploymentStatus.ON_LEAVE,
                    Employee.id.in_(
                        select(LeaveRequest.employee_id).where(
                            and_(
                                LeaveRequest.status == LeaveStatus.APPROVED,
                                LeaveRequest.start_date <= on_date,
                                LeaveRequest.end_date >= on_date,
                            )
                        )
                    ),
                )
            )
        )
        return int(count or 0)

    async def turnover_records(
        self, start: date | None = None, end: date | None = None
    ) -> list[TurnoverRecord]:
        query = select(TurnoverRecord).join(
            Department, Department.id == TurnoverRecord.department_id
        )
        if start:
            query = query.where(TurnoverRecord.period_end >= start)
        if end:
            query = query.where(TurnoverRecord.period_start <= end)
        rows = await self.session.scalars(
            query.order_by(Department.name, TurnoverRecord.period_start).options(
                selectinload(TurnoverRecord.department)
            )
        )
        return list(rows)

    async def training_completions(self, program_name: str) -> list[TrainingCompletionRow]:
        rows = await self.session.execute(
            select(
                Employee.id,
                Employee.first_name,
                Employee.last_name,
                TrainingProgram.title,
                TrainingEnrollment.completed_on,
                TrainingEnrollment.score,
            )
            .join(TrainingEnrollment, TrainingEnrollment.employee_id == Employee.id)
            .join(TrainingProgram, TrainingProgram.id == TrainingEnrollment.program_id)
            .where(
                TrainingEnrollment.status == EnrollmentStatus.COMPLETED,
                TrainingProgram.title.ilike(f"%{program_name}%"),
            )
            .order_by(Employee.employee_number)
        )
        return [
            TrainingCompletionRow(
                employee_id=employee_id,
                employee_name=f"{first_name} {last_name}",
                program=program,
                completed_on=completed_on,
                score=score,
            )
            for employee_id, first_name, last_name, program, completed_on, score in rows
            if completed_on is not None
        ]
