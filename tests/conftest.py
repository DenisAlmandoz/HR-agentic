import datetime as dt
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
import pytest_asyncio
from agents.llm.base import LLMProvider
from backend.api.container import AppContext
from backend.core.config import Environment, Settings
from backend.core.security import APIKeyManager
from backend.integrations.null import NullAnalyticsExporter
from backend.main import app
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from rel_database.base import Base
from rel_database.enums import EmploymentStatus, EmploymentType, EnrollmentStatus, ProficiencyLevel
from rel_database.models import (
    Certification,
    Department,
    Employee,
    EmployeeCertification,
    EmployeeSkill,
    HRPolicy,
    LeaveRequest,
    LeaveType,
    Location,
    PolicyChunk,
    Position,
    Skill,
    TrainingEnrollment,
    TrainingProgram,
    TurnoverRecord,
)
from rel_database.session import Database
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.embeddings import DeterministicEmbeddings
from vector_database.memory import InMemoryVectorStore

COMMON_PATH = Path(__file__).resolve().parents[1] / "services" / "common"
if str(COMMON_PATH) not in sys.path:
    sys.path.insert(0, str(COMMON_PATH))


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url="sqlite+aiosqlite:///:memory:",
        llm_api_key=None,
        embedding_provider="local",
        chroma_mode="local",
        api_keys={
            "admin-key": {"role": "hr_admin", "tenant": "default"},
            "viewer-key": {"role": "hr_viewer", "tenant": "default"},
        },
    )


@pytest_asyncio.fixture
async def database(settings: Settings) -> Database:
    database = Database(settings)
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield database
    await database.dispose()


@pytest_asyncio.fixture
async def session(database: Database) -> AsyncSession:
    async with database.session() as session:
        yield session


@pytest.fixture
def context(settings: Settings, database: Database) -> AppContext:
    embeddings = DeterministicEmbeddings(dimensions=32)
    return SimpleNamespace(
        settings=settings,
        database=database,
        api_keys=APIKeyManager(settings.api_keys),
        llm=LLMProvider(),
        embeddings=embeddings,
        vector_store=InMemoryVectorStore(embeddings),
        exporter=NullAnalyticsExporter(),
        checkpointer=InMemorySaver(),
    )


@pytest.fixture
def client(context: AppContext) -> TestClient:
    app.state.context = context
    return TestClient(app)


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"X-API-Key": "admin-key"}


@pytest.fixture
def viewer_headers() -> dict[str, str]:
    return {"X-API-Key": "viewer-key"}


@pytest_asyncio.fixture
async def sample_data(session: AsyncSession) -> dict[str, UUID]:
    today = dt.date.today()
    engineering = Department(name="Engineering", code="ENG")
    hr = Department(name="People & Culture", code="HR")
    location = Location(name="London HQ", city="London", country="UK", timezone="Europe/London")
    session.add_all([engineering, hr, location])
    await session.flush()

    engineer_position = Position(
        title="Software Engineer", code="ENG-IC", department_id=engineering.id
    )
    hr_position = Position(title="HR Partner", code="HRBP", department_id=hr.id)
    session.add_all([engineer_position, hr_position])
    await session.flush()

    python_skill = Skill(name="Python", category="Engineering")
    azure_skill = Skill(name="Azure", category="Cloud")
    certification = Certification(
        name="Azure Fundamentals AZ-900", issuing_body="Microsoft", validity_months=36
    )
    annual = LeaveType(name="Annual Leave", code="ANNUAL", default_days=25)
    training = TrainingProgram(title="Security Awareness", provider="Internal", duration_hours=2)
    session.add_all([python_skill, azure_skill, certification, annual, training])
    await session.flush()

    alice = Employee(
        employee_number="EMP00001",
        first_name="Alice",
        last_name="Stone",
        email="alice@example.com",
        hire_date=today - dt.timedelta(days=500),
        employment_status=EmploymentStatus.ACTIVE,
        employment_type=EmploymentType.FULL_TIME,
        department_id=engineering.id,
        position_id=engineer_position.id,
        location_id=location.id,
    )
    bob = Employee(
        employee_number="EMP00002",
        first_name="Bob",
        last_name="Reed",
        email="bob@example.com",
        hire_date=today - dt.timedelta(days=300),
        employment_status=EmploymentStatus.ON_LEAVE,
        employment_type=EmploymentType.FULL_TIME,
        department_id=engineering.id,
        position_id=engineer_position.id,
        location_id=location.id,
    )
    carol = Employee(
        employee_number="EMP00003",
        first_name="Carol",
        last_name="Diaz",
        email="carol@example.com",
        hire_date=today - dt.timedelta(days=200),
        employment_status=EmploymentStatus.ACTIVE,
        employment_type=EmploymentType.FULL_TIME,
        department_id=hr.id,
        position_id=hr_position.id,
        location_id=location.id,
    )
    session.add_all([alice, bob, carol])
    await session.flush()

    session.add_all(
        [
            EmployeeSkill(
                employee_id=alice.id,
                skill_id=python_skill.id,
                proficiency=ProficiencyLevel.EXPERT,
                years_experience=8,
            ),
            EmployeeSkill(
                employee_id=alice.id,
                skill_id=azure_skill.id,
                proficiency=ProficiencyLevel.ADVANCED,
                years_experience=4,
            ),
            EmployeeSkill(
                employee_id=carol.id,
                skill_id=python_skill.id,
                proficiency=ProficiencyLevel.BEGINNER,
                years_experience=1,
            ),
            EmployeeCertification(
                employee_id=bob.id,
                certification_id=certification.id,
                issued_on=today - dt.timedelta(days=700),
                expires_on=today + dt.timedelta(days=45),
            ),
            LeaveRequest(
                employee_id=alice.id,
                leave_type_id=annual.id,
                start_date=today - dt.timedelta(days=1),
                end_date=today + dt.timedelta(days=5),
                status="approved",
            ),
            TrainingEnrollment(
                employee_id=carol.id,
                program_id=training.id,
                enrolled_on=today - dt.timedelta(days=60),
                completed_on=today - dt.timedelta(days=10),
                status=EnrollmentStatus.COMPLETED,
                score=91.5,
            ),
        ]
    )

    session.add_all(
        [
            TurnoverRecord(
                department_id=engineering.id,
                period_start=today - dt.timedelta(days=90),
                period_end=today - dt.timedelta(days=1),
                headcount_start=2,
                headcount_end=2,
                departures=1,
                hires=1,
            ),
            TurnoverRecord(
                department_id=hr.id,
                period_start=today - dt.timedelta(days=90),
                period_end=today - dt.timedelta(days=1),
                headcount_start=1,
                headcount_end=1,
                departures=0,
                hires=0,
            ),
        ]
    )
    await session.flush()

    policy = HRPolicy(
        title="Annual Leave Policy",
        category="leave",
        version="1.0",
        effective_date=today - dt.timedelta(days=100),
        status="active",
        source_uri="seed://annual-leave",
        content_hash="test-hash",
    )
    session.add(policy)
    await session.flush()
    session.add(
        PolicyChunk(
            policy_id=policy.id,
            chunk_index=0,
            section_heading="Annual Leave Policy",
            content="Annual leave accrues at 2.08 days per month and requires 14 days notice.",
            metadata_={"title": "Annual Leave Policy", "category": "leave"},
        )
    )
    await session.commit()

    return {
        "engineering": engineering.id,
        "hr": hr.id,
        "alice": alice.id,
        "bob": bob.id,
        "carol": carol.id,
        "policy": policy.id,
    }
