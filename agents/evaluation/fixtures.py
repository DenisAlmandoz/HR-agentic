from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from backend.core.config import Environment, Settings
from backend.integrations.null import NullAnalyticsExporter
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
    LeaveBalance,
    LeaveRequest,
    LeaveType,
    Location,
    PolicyChunk,
    PolicyRule,
    Position,
    Skill,
    TrainingEnrollment,
    TrainingProgram,
    TurnoverRecord,
)
from rel_database.repositories.employee import EmployeeRepository
from rel_database.repositories.policy import PolicyRepository
from rel_database.session import Database
from sqlalchemy.ext.asyncio import AsyncSession
from vector_database.base import VectorDocument
from vector_database.embeddings import DeterministicEmbeddings
from vector_database.memory import InMemoryVectorStore

from agents.answer_composer_agent import AnswerComposerAgent
from agents.llm.base import LLMProvider
from agents.memory import ConversationContextResolver, EntityResolver
from agents.policy_agent import PolicyAgent
from agents.question_router_agent import QuestionRouterAgent
from agents.report_agent import ReportAgent
from agents.services.employee_analytics_service import EmployeeAnalyticsService
from agents.services.policy_service import PolicyService
from agents.structured_query_agent import StructuredQueryAgent
from agents.supervisor_agent import SupervisorAgent
from agents.telemetry import ExecutionObserver
from agents.tools.sql_query_tool import SqlQueryTool

EMPLOYEE_NUMBER = "EMP00004"
EMPLOYEE_NAME = "Anna Novak"
PARENTAL_POLICY_TITLE = "Parental Leave Policy"
PARENTAL_POLICY_TEXT = (
    "Eligible employees receive 16 weeks of paid parental leave after birth or adoption."
)
ANNUAL_POLICY_TEXT = "Annual leave accrues at 2.08 days per month and requires 14 days notice."


@dataclass
class GoldenFixture:
    """Deterministic, isolated runtime used by regression cases."""

    settings: Settings
    database: Database
    session: AsyncSession
    llm: LLMProvider
    vector_store: InMemoryVectorStore
    exporter: NullAnalyticsExporter
    checkpointer: InMemorySaver
    employee_ids: dict[str, UUID]
    policy_ids: dict[str, UUID]

    def build_graph(self, observer: ExecutionObserver) -> SupervisorAgent:
        repository = EmployeeRepository(self.session)
        analytics = EmployeeAnalyticsService(repository)
        policies = PolicyService(PolicyRepository(self.session), self.vector_store)

        async def lookup_by_name(name: str) -> list[Employee]:
            return await repository.lookup_employees(name=name, limit=5)

        resolver = ConversationContextResolver(EntityResolver(lookup_by_name), self.llm)
        return SupervisorAgent(
            router=QuestionRouterAgent(self.llm),
            structured=StructuredQueryAgent(
                analytics,
                self.llm,
                SqlQueryTool(self.session, self.llm),
                observer=observer,
                policies=policies,
            ),
            policy=PolicyAgent(policies, observer=observer),
            composer=AnswerComposerAgent(self.llm),
            report=ReportAgent(analytics, policies, self.exporter),
            context_resolver=resolver,
            checkpointer=self.checkpointer,
            observer=observer,
        )


def golden_settings() -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url="sqlite+aiosqlite:///:memory:",
        llm_api_key=None,
        embedding_provider="local",
        chroma_mode="local",
    )


@asynccontextmanager
async def golden_fixture() -> AsyncIterator[GoldenFixture]:
    settings = golden_settings()
    database = Database(settings)
    async with database.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    async with database.session() as session:
        employee_ids, policy_ids = await _seed(session)
        embeddings = DeterministicEmbeddings(dimensions=32)
        vector_store = InMemoryVectorStore(embeddings)
        await _seed_vectors(vector_store, policy_ids)
        fixture = GoldenFixture(
            settings=settings,
            database=database,
            session=session,
            llm=LLMProvider(),
            vector_store=vector_store,
            exporter=NullAnalyticsExporter(),
            checkpointer=InMemorySaver(),
            employee_ids=employee_ids,
            policy_ids=policy_ids,
        )
        try:
            yield fixture
        finally:
            await database.dispose()


async def _seed(session: AsyncSession) -> tuple[dict[str, UUID], dict[str, UUID]]:
    today = date.today()
    engineering = Department(name="Engineering", code="ENG")
    people = Department(name="People & Culture", code="HR")
    location = Location(name="London HQ", city="London", country="UK", timezone="Europe/London")
    session.add_all([engineering, people, location])
    await session.flush()

    engineer_position = Position(
        title="Software Engineer", code="ENG-IC", department_id=engineering.id
    )
    hr_position = Position(title="HR Partner", code="HRBP", department_id=people.id)
    python_skill = Skill(name="Python", category="Engineering")
    azure_skill = Skill(name="Azure", category="Cloud")
    azure_certification = Certification(
        name="Azure Fundamentals AZ-900", issuing_body="Microsoft", validity_months=36
    )
    security_certification = Certification(
        name="Security+ Foundation", issuing_body="Industry Board", validity_months=36
    )
    annual_leave = LeaveType(name="Annual Leave", code="ANNUAL", default_days=25)
    training = TrainingProgram(title="Security Awareness", provider="Internal", duration_hours=2)
    session.add_all(
        [
            engineer_position,
            hr_position,
            python_skill,
            azure_skill,
            azure_certification,
            security_certification,
            annual_leave,
            training,
        ]
    )
    await session.flush()

    alice = _employee(
        "EMP00001",
        "Alice",
        "Stone",
        "alice@example.com",
        today - timedelta(days=500),
        EmploymentStatus.ACTIVE,
        engineering.id,
        engineer_position.id,
        location.id,
    )
    bob = _employee(
        "EMP00002",
        "Bob",
        "Reed",
        "bob@example.com",
        today - timedelta(days=300),
        EmploymentStatus.ON_LEAVE,
        engineering.id,
        engineer_position.id,
        location.id,
    )
    carol = _employee(
        "EMP00003",
        "Carol",
        "Diaz",
        "carol@example.com",
        today - timedelta(days=200),
        EmploymentStatus.ACTIVE,
        people.id,
        hr_position.id,
        location.id,
    )
    anna = _employee(
        EMPLOYEE_NUMBER,
        "Anna",
        "Novak",
        "anna.novak@example.com",
        today - timedelta(days=400),
        EmploymentStatus.ACTIVE,
        engineering.id,
        engineer_position.id,
        location.id,
    )
    session.add_all([alice, bob, carol, anna])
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
                certification_id=azure_certification.id,
                issued_on=today - timedelta(days=700),
                expires_on=today + timedelta(days=45),
            ),
            EmployeeCertification(
                employee_id=anna.id,
                certification_id=azure_certification.id,
                issued_on=today - timedelta(days=400),
                expires_on=today + timedelta(days=695),
            ),
            EmployeeCertification(
                employee_id=anna.id,
                certification_id=security_certification.id,
                issued_on=today - timedelta(days=200),
                expires_on=today + timedelta(days=895),
            ),
            LeaveBalance(
                employee_id=alice.id,
                leave_type_id=annual_leave.id,
                year=today.year,
                allocated_days=25,
                used_days=10,
            ),
            LeaveBalance(
                employee_id=bob.id,
                leave_type_id=annual_leave.id,
                year=today.year,
                allocated_days=25,
                used_days=30,
            ),
            LeaveRequest(
                employee_id=alice.id,
                leave_type_id=annual_leave.id,
                start_date=today - timedelta(days=1),
                end_date=today + timedelta(days=5),
                status="approved",
            ),
            TrainingEnrollment(
                employee_id=carol.id,
                program_id=training.id,
                enrolled_on=today - timedelta(days=60),
                completed_on=today - timedelta(days=10),
                status=EnrollmentStatus.COMPLETED,
                score=91.5,
            ),
            TrainingEnrollment(
                employee_id=alice.id,
                program_id=training.id,
                enrolled_on=today - timedelta(days=30),
                completed_on=today - timedelta(days=5),
                status=EnrollmentStatus.COMPLETED,
                score=88.0,
            ),
        ]
    )
    session.add_all(
        [
            TurnoverRecord(
                department_id=engineering.id,
                period_start=today - timedelta(days=90),
                period_end=today - timedelta(days=1),
                headcount_start=2,
                headcount_end=2,
                departures=1,
                hires=1,
            ),
            TurnoverRecord(
                department_id=people.id,
                period_start=today - timedelta(days=90),
                period_end=today - timedelta(days=1),
                headcount_start=1,
                headcount_end=1,
                departures=0,
                hires=0,
            ),
        ]
    )
    await session.flush()

    annual = _policy("Annual Leave Policy", "leave", today, "seed://annual-leave")
    parental = _policy(PARENTAL_POLICY_TITLE, "leave", today, "seed://parental-leave")
    session.add_all([annual, parental])
    await session.flush()
    session.add_all(
        [
            PolicyChunk(
                policy_id=annual.id,
                chunk_index=0,
                section_heading="Annual Leave Policy",
                content=ANNUAL_POLICY_TEXT,
                metadata_={"title": annual.title, "category": annual.category},
            ),
            PolicyChunk(
                policy_id=parental.id,
                chunk_index=0,
                section_heading=PARENTAL_POLICY_TITLE,
                content=PARENTAL_POLICY_TEXT,
                metadata_={"title": parental.title, "category": parental.category},
            ),
            PolicyRule(
                policy_id=annual.id,
                rule_type="leave_entitlement",
                subject="annual_leave",
                value=25.0,
                unit="days",
                comparison="max",
                period="year",
                confidence=1.0,
                source_excerpt=ANNUAL_POLICY_TEXT,
            ),
            PolicyRule(
                policy_id=parental.id,
                rule_type="leave_entitlement",
                subject="parental_leave",
                value=16.0,
                unit="weeks",
                comparison="max",
                period="year",
                confidence=1.0,
                source_excerpt=PARENTAL_POLICY_TEXT,
            ),
        ]
    )
    await session.commit()

    return (
        {"alice": alice.id, "bob": bob.id, "carol": carol.id, "anna": anna.id},
        {"annual": annual.id, "parental": parental.id},
    )


def _employee(
    number: str,
    first_name: str,
    last_name: str,
    email: str,
    hire_date: date,
    status: EmploymentStatus,
    department_id: UUID,
    position_id: UUID,
    location_id: UUID,
) -> Employee:
    return Employee(
        employee_number=number,
        first_name=first_name,
        last_name=last_name,
        email=email,
        hire_date=hire_date,
        employment_status=status,
        employment_type=EmploymentType.FULL_TIME,
        department_id=department_id,
        position_id=position_id,
        location_id=location_id,
    )


def _policy(title: str, category: str, effective_date: date, source_uri: str) -> HRPolicy:
    return HRPolicy(
        title=title,
        category=category,
        version="1.0",
        effective_date=effective_date,
        status="active",
        source_uri=source_uri,
        content_hash="eval-fixture",
    )


async def _seed_vectors(
    vector_store: InMemoryVectorStore,
    policy_ids: dict[str, UUID],
) -> None:
    await vector_store.upsert(
        [
            VectorDocument(
                id="eval-parental-leave-0",
                text=PARENTAL_POLICY_TEXT,
                metadata={
                    "policy_id": str(policy_ids["parental"]),
                    "title": PARENTAL_POLICY_TITLE,
                    "category": "leave",
                    "chunk_index": 0,
                },
            ),
            VectorDocument(
                id="eval-annual-leave-0",
                text=ANNUAL_POLICY_TEXT,
                metadata={
                    "policy_id": str(policy_ids["annual"]),
                    "title": "Annual Leave Policy",
                    "category": "leave",
                    "chunk_index": 0,
                },
            ),
        ]
    )
