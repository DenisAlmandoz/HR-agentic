import datetime as dt
import random
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from rel_database.enums import (
    EmploymentStatus,
    EmploymentType,
    EnrollmentStatus,
    LeaveStatus,
    ProficiencyLevel,
)
from rel_database.models import (
    Certification,
    Department,
    Employee,
    EmployeeCertification,
    EmployeeSkill,
    EmployeeStatusHistory,
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    Location,
    Position,
    Skill,
    TrainingEnrollment,
    TrainingProgram,
    TurnoverRecord,
)

DEPARTMENTS = [
    ("Engineering", "ENG", "CC-100"),
    ("People & Culture", "HR", "CC-200"),
    ("Finance", "FIN", "CC-300"),
    ("Sales", "SAL", "CC-400"),
    ("Marketing", "MKT", "CC-500"),
    ("Operations", "OPS", "CC-600"),
    ("Customer Success", "CS", "CC-700"),
    ("Legal & Compliance", "LEG", "CC-800"),
]

POSITIONS = [
    ("Software Engineer", "ENG-IC", "IC3", "Engineering"),
    ("Senior Software Engineer", "ENG-SR", "IC4", "Engineering"),
    ("Engineering Manager", "ENG-MGR", "M1", "Engineering"),
    ("Data Analyst", "DA-IC", "IC2", "Engineering"),
    ("HR Business Partner", "HRBP", "IC3", "People & Culture"),
    ("Talent Acquisition Specialist", "TA-IC", "IC2", "People & Culture"),
    ("Financial Analyst", "FIN-IC", "IC2", "Finance"),
    ("Account Executive", "AE-IC", "IC3", "Sales"),
    ("Product Marketing Manager", "PMM", "IC3", "Marketing"),
    ("Operations Specialist", "OPS-IC", "IC2", "Operations"),
    ("Customer Success Manager", "CSM", "IC3", "Customer Success"),
    ("Compliance Officer", "LEG-IC", "IC3", "Legal & Compliance"),
]

LOCATIONS = [
    ("London HQ", "London", "UK", "Europe/London"),
    ("New York", "New York", "USA", "America/New_York"),
    ("Dublin", "Dublin", "Ireland", "Europe/Dublin"),
    ("Remote", "Remote", "Global", "UTC"),
]

SKILLS = [
    ("Python", "Engineering"),
    ("Azure", "Cloud"),
    ("Machine Learning", "Data"),
    ("SQL", "Data"),
    ("FastAPI", "Engineering"),
    ("React", "Engineering"),
    ("Project Management", "Operations"),
    ("Recruiting", "HR"),
    ("Payroll", "HR"),
    ("Financial Modeling", "Finance"),
    ("Salesforce", "Sales"),
    ("Technical Writing", "Communication"),
]

CERTIFICATIONS = [
    ("Azure Fundamentals AZ-900", "Microsoft", 36),
    ("Azure Data Engineer DP-203", "Microsoft", 24),
    ("Certified Kubernetes Administrator", "CNCF", 36),
    ("AWS Solutions Architect", "AWS", 36),
    ("PMP", "PMI", 36),
    ("SHRM-CP", "SHRM", 36),
    ("GDPR Practitioner", "ICO", 24),
    ("Scrum Master", "Scrum Alliance", 24),
]

LEAVE_TYPES = [
    ("Annual Leave", "ANNUAL", True, 25),
    ("Parental Leave", "PARENTAL", True, 90),
    ("Sick Leave", "SICK", True, 10),
    ("Unpaid Leave", "UNPAID", False, 0),
]

TRAINING_PROGRAMS = [
    ("Security Awareness", "Internal", 2),
    ("Azure Fundamentals", "Microsoft", 12),
    ("Data Protection Essentials", "Internal", 3),
    ("Leadership Basics", "External", 8),
    ("Onboarding Buddy Program", "Internal", 4),
]

FIRST_NAMES = [
    "Amara",
    "Liam",
    "Sofia",
    "Noah",
    "Priya",
    "Mateo",
    "Elena",
    "Dmitri",
    "Yuki",
    "Omar",
    "Freya",
    "Lucas",
    "Aisha",
    "Hugo",
    "Nina",
    "Ravi",
    "Chloe",
    "Ines",
    "Tomas",
    "Zoe",
]
LAST_NAMES = [
    "Okafor",
    "Bennett",
    "Rossi",
    "Kowalski",
    "Sharma",
    "Silva",
    "Novak",
    "Haddad",
    "Tanaka",
    "Murphy",
    "Andersson",
    "Dubois",
    "Costa",
    "Weber",
    "Ivanov",
    "Patel",
    "Martin",
    "Lind",
    "Fischer",
    "Calleja",
]


async def seed_database(session: AsyncSession, employee_count: int = 1000) -> int:
    existing = await session.scalar(select(func.count()).select_from(Employee))
    if existing:
        return int(existing)

    rng = random.Random(42)
    today = dt.date.today()

    departments = [Department(name=n, code=c, cost_center=cc) for n, c, cc in DEPARTMENTS]
    locations = [Location(name=n, city=c, country=co, timezone=tz) for n, c, co, tz in LOCATIONS]
    session.add_all([*departments, *locations])
    await session.flush()

    dept_by_name = {d.name: d for d in departments}
    positions = [
        Position(title=t, code=c, level=lv, department_id=dept_by_name[d].id)
        for t, c, lv, d in POSITIONS
    ]
    session.add_all(positions)
    await session.flush()
    positions_by_dept: dict[uuid.UUID, list[Position]] = {}
    for position in positions:
        positions_by_dept.setdefault(position.department_id, []).append(position)

    skills = [Skill(name=n, category=c) for n, c in SKILLS]
    certifications = [
        Certification(name=n, issuing_body=b, validity_months=v) for n, b, v in CERTIFICATIONS
    ]
    leave_types = [
        LeaveType(name=n, code=c, is_paid=p, default_days=d) for n, c, p, d in LEAVE_TYPES
    ]
    programs = [
        TrainingProgram(title=t, provider=p, duration_hours=h) for t, p, h in TRAINING_PROGRAMS
    ]
    session.add_all([*skills, *certifications, *leave_types, *programs])
    await session.flush()

    employees: list[Employee] = []
    for index in range(employee_count):
        department = departments[index % len(departments)]
        position = rng.choice(positions_by_dept[department.id])
        location = locations[index % len(locations)]
        hire_date = today - dt.timedelta(days=rng.randint(30, 3000))
        first_name = FIRST_NAMES[index % len(FIRST_NAMES)]
        last_name = LAST_NAMES[(index // len(FIRST_NAMES)) % len(LAST_NAMES)]
        status = rng.choices(
            list(EmploymentStatus),
            weights=[78, 8, 5, 1, 6, 2],
            k=1,
        )[0]
        employee = Employee(
            employee_number=f"EMP{index + 1:05d}",
            first_name=first_name,
            last_name=last_name,
            email=f"{first_name.lower()}.{last_name.lower()}{index + 1}@example.com",
            hire_date=hire_date,
            employment_status=status,
            employment_type=rng.choice(list(EmploymentType)),
            department_id=department.id,
            position_id=position.id,
            location_id=location.id,
            termination_date=today - dt.timedelta(days=rng.randint(1, 400))
            if status in {EmploymentStatus.TERMINATED, EmploymentStatus.RETIRED}
            else None,
        )
        employees.append(employee)

    session.add_all(employees)
    await session.flush()

    for index, employee in enumerate(employees):
        employee.manager_id = employees[(index - 1) % len(employees)].id if index % 8 else None

    status_history = [
        EmployeeStatusHistory(
            employee_id=e.id,
            status=e.employment_status,
            effective_date=e.hire_date,
            reason="Initial status",
        )
        for e in employees
    ]
    session.add_all(status_history)

    for employee in employees:
        for skill in rng.sample(skills, k=rng.randint(2, 5)):
            session.add(
                EmployeeSkill(
                    employee_id=employee.id,
                    skill_id=skill.id,
                    proficiency=rng.choice(list(ProficiencyLevel)),
                    years_experience=rng.randint(0, 12),
                )
            )
        if rng.random() < 0.65:
            certification = rng.choice(certifications)
            issued = today - dt.timedelta(days=rng.randint(100, 1000))
            session.add(
                EmployeeCertification(
                    employee_id=employee.id,
                    certification_id=certification.id,
                    issued_on=issued,
                    expires_on=issued
                    + dt.timedelta(days=30 * (certification.validity_months or 24))
                    - dt.timedelta(days=rng.randint(0, 900)),
                    credential_id=f"CRD-{uuid.uuid4().hex[:10]}",
                )
            )
        for leave_type in leave_types:
            session.add(
                LeaveBalance(
                    employee_id=employee.id,
                    leave_type_id=leave_type.id,
                    year=today.year,
                    allocated_days=leave_type.default_days,
                    used_days=rng.randint(0, leave_type.default_days),
                )
            )
        if rng.random() < 0.08:
            start = today + dt.timedelta(days=rng.randint(-5, 30))
            session.add(
                LeaveRequest(
                    employee_id=employee.id,
                    leave_type_id=rng.choice(leave_types[:3]).id,
                    start_date=start,
                    end_date=start + dt.timedelta(days=rng.randint(1, 10)),
                    status=LeaveStatus.APPROVED,
                    reason="Planned absence",
                )
            )
        for program in rng.sample(programs, k=rng.randint(1, 3)):
            completed = rng.random() < 0.6
            session.add(
                TrainingEnrollment(
                    employee_id=employee.id,
                    program_id=program.id,
                    enrolled_on=today - dt.timedelta(days=rng.randint(30, 500)),
                    completed_on=today - dt.timedelta(days=rng.randint(1, 29))
                    if completed
                    else None,
                    status=EnrollmentStatus.COMPLETED if completed else EnrollmentStatus.ENROLLED,
                    score=rng.uniform(60, 100) if completed else None,
                )
            )

    for department in departments:
        for quarter in range(4):
            start = today - dt.timedelta(days=90 * (quarter + 1))
            headcount = rng.randint(40, 180)
            session.add(
                TurnoverRecord(
                    department_id=department.id,
                    period_start=start,
                    period_end=start + dt.timedelta(days=89),
                    headcount_start=headcount,
                    headcount_end=headcount + rng.randint(-8, 8),
                    departures=rng.randint(1, 14),
                    hires=rng.randint(1, 12),
                )
            )

    await session.commit()
    return len(employees)
