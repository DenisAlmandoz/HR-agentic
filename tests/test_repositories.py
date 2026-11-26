import datetime as dt

from agents.llm.base import LLMProvider
from agents.services.employee_analytics_service import EmployeeAnalyticsService
from agents.tools.sql_query_tool import SqlQueryTool, _validate_sql
from rel_database.repositories.employee import EmployeeRepository


async def test_department_counts(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))
    rows = await service.department_counts()
    assert {row.department: row.employee_count for row in rows} == {
        "Engineering": 2,
        "People & Culture": 1,
    }


async def test_expiring_certifications(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))
    rows = await service.expiring_certifications(within_days=90)
    assert len(rows) == 1
    assert rows[0].employee_name == "Bob Reed"


async def test_skill_matches(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))
    rows = await service.skill_matches(["Python", "Azure"])
    assert next(row.employee_name for row in rows) == "Alice Stone"
    assert all(row.match_score > 0 for row in rows)


async def test_active_leave(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))
    result = await service.active_leave(dt.date.today())
    assert result.employees_on_leave == 2


async def test_employee_lookup(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))

    by_name = await service.lookup_employee(name="Alice Stone")
    assert by_name.employee is not None
    assert by_name.employee.employee_number == "EMP00001"
    assert "Python" in by_name.employee.skills

    by_email = await service.lookup_employee(email="bob@example.com")
    assert by_email.employee is not None
    assert by_email.employee.last_name == "Reed"

    by_id = await service.lookup_employee(employee_id=sample_data["alice"])
    assert by_id.employee is not None
    assert by_id.employee.first_name == "Alice"

    missing = await service.lookup_employee(name="Nobody Here")
    assert missing.employee is None
    assert missing.matches == []


async def test_employee_certifications(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))

    bob = await service.employee_certifications(name="Bob Reed")
    assert len(bob.employees) == 1
    assert bob.employees[0].certification_count == 1
    assert bob.employees[0].certifications == ["Azure Fundamentals AZ-900"]

    alice = await service.employee_certifications(name="Alice Stone")
    assert len(alice.employees) == 1
    assert alice.employees[0].certification_count == 0


async def test_sql_query_tool_location(session, sample_data) -> None:
    tool = SqlQueryTool(session, LLMProvider())
    result = await tool.execute("How many employees are in each location?")
    assert result.error is None
    assert {row["location"]: row["employee_count"] for row in result.rows} == {"London HQ": 3}


async def test_sql_query_tool_leave_balance_includes_employee_number(session, sample_data) -> None:
    tool = SqlQueryTool(session, LLMProvider())
    plan = await tool.plan(
        "Show me each employee's leave balance by leave type, including remaining days."
    )
    assert plan is not None
    assert "e.employee_number" in plan.sql


def test_sql_validation_blocks_mutations() -> None:
    assert _validate_sql("DELETE FROM employees") is None
    assert _validate_sql("SELECT id FROM employees; DROP TABLE employees") is None
    assert (
        _validate_sql("SELECT id FROM employees WHERE employee_number = 'EMP00001'")
        == "SELECT id FROM employees WHERE employee_number = 'EMP00001'"
    )
    assert _validate_sql("SELECT id FROM employees") == "SELECT id FROM employees"


async def test_training_completions(session, sample_data) -> None:
    service = EmployeeAnalyticsService(EmployeeRepository(session))
    rows = await service.training_completions("Security Awareness")
    assert len(rows) == 1
    assert rows[0].score == 91.5
