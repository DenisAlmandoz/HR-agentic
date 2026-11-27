import datetime as dt

from agents.answer_composer_agent import NO_POLICY_ANSWER
from fastapi.testclient import TestClient


def test_health_endpoints(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


def test_authentication(client: TestClient) -> None:
    assert client.get("/v1/me").status_code == 403
    response = client.get("/v1/me", headers={"X-API-Key": "viewer-key"})
    assert response.status_code == 200
    assert response.json()["role"] == "hr_viewer"


def test_department_analytics(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.get("/v1/analytics/departments", headers=viewer_headers)
    assert response.status_code == 200
    assert {row["department"]: row["employee_count"] for row in response.json()} == {
        "Engineering": 2,
        "People & Culture": 1,
    }


def test_turnover_analytics(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.get("/v1/analytics/turnover", headers=viewer_headers)
    assert response.status_code == 200
    payload = response.json()
    assert [row["department"] for row in payload] == ["Engineering", "People & Culture"]
    assert payload[0]["turnover_rate"] == 0.5
    assert payload[1]["turnover_rate"] == 0.0


def test_employee_list(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.get("/v1/employees?skill=Python", headers=viewer_headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert payload["items"][0]["department"] == "Engineering"


def test_chat_structured_route(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "How many employees are in each department?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "structured"
    assert "Engineering" in payload["answer"]


def test_chat_employee_display_string_routes_to_structured(
    client: TestClient, viewer_headers, sample_data
) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "Noah Okafor (EMP00004)"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "structured"


def test_chat_certification_averages_use_single_structured_step(
    client: TestClient, viewer_headers, sample_data
) -> None:
    response = client.post(
        "/v1/chat",
        json={
            "question": (
                "How many certifications on average per person does each person "
                "have in each department?"
            )
        },
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert [step["agent"] for step in payload["steps"]] == ["structured"]
    assert [step["operation"] for step in payload["steps"]] == [
        "certification_counts_by_department"
    ]
    assert "Average certifications per employee by department" in payload["answer"]
    averages = {
        row["department"]: row["avg_certifications_per_employee"] for row in payload["data"]
    }
    assert averages == {"Engineering": 0.5, "People & Culture": 0.0}


def test_chat_employee_lookup(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "Tell me about Alice Stone."},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert [step["operation"] for step in payload["steps"]] == ["employee_lookup"]
    assert "Alice Stone" in payload["answer"]
    assert "Engineering" in payload["answer"]
    assert "Python" in payload["answer"]


def test_chat_employee_certification_follow_up(
    client: TestClient, viewer_headers, sample_data
) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "Tell me about Bob Reed. HOw many certifications does he possess?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert [step["operation"] for step in payload["steps"]] == ["employee_certifications"]
    assert "Bob Reed" in payload["answer"]
    assert "1 certification(s)" in payload["answer"]
    assert "Azure Fundamentals AZ-900" in payload["answer"]


def test_chat_sql_query_fallback(client: TestClient, viewer_headers, sample_data) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "How many employees are in each location?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert [step["operation"] for step in payload["steps"]] == ["sql_query"]
    assert "London HQ" in payload["answer"]
    assert "3" in payload["answer"]


def test_chat_policy_route(client: TestClient, viewer_headers, sample_data, context) -> None:
    from vector_database.base import VectorDocument

    document = VectorDocument(
        id="policy-0",
        text="Annual leave accrues at 2.08 days per month and requires 14 days notice.",
        metadata={
            "policy_id": str(sample_data["policy"]),
            "title": "Annual Leave Policy",
            "category": "leave",
        },
    )
    import asyncio

    asyncio.run(context.vector_store.upsert([document]))

    response = client.post(
        "/v1/chat",
        json={"question": "What is the annual leave policy?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "policy"
    assert payload["citations"][0]["title"] == "Annual Leave Policy"


def test_chat_unknown_policy_says_so_politely(
    client: TestClient, viewer_headers, sample_data
) -> None:
    response = client.post(
        "/v1/chat",
        json={"question": "What is the zorblatt policy?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "policy"
    assert NO_POLICY_ANSWER in payload["answer"] or "No relevant policy document was found" in payload["answer"]


def test_chat_policy_answer_uses_retrieved_text(
    client: TestClient, viewer_headers, sample_data, context
) -> None:
    import asyncio

    from vector_database.base import VectorDocument

    document = VectorDocument(
        id="policy-0",
        text="Annual leave accrues at 2.08 days per month and requires 14 days notice.",
        metadata={
            "policy_id": str(sample_data["policy"]),
            "title": "Annual Leave Policy",
            "category": "leave",
        },
    )
    asyncio.run(context.vector_store.upsert([document]))

    response = client.post(
        "/v1/chat",
        json={"question": "How much annual leave do employees get?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "policy"
    assert "Annual Leave Policy" in payload["answer"]
    assert "2.08" in payload["answer"]
    assert "14 days" in payload["answer"]
    assert "Expense and Travel Policy" not in payload["answer"]
    assert "Employee Onboarding Policy" not in payload["answer"]


def test_chat_hybrid_combines_structured_data_and_policy_evidence(
    client: TestClient, viewer_headers, sample_data, context
) -> None:
    import asyncio

    from vector_database.base import VectorDocument

    document = VectorDocument(
        id="policy-0",
        text="Annual leave accrues at 2.08 days per month and requires 14 days notice.",
        metadata={
            "policy_id": str(sample_data["policy"]),
            "title": "Annual Leave Policy",
            "category": "leave",
        },
    )
    asyncio.run(context.vector_store.upsert([document]))

    response = client.post(
        "/v1/chat",
        json={"question": "How many active employees are there and what is the annual leave policy?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["route"] == "hybrid"
    assert [step["agent"] for step in payload["steps"]] == ["structured", "policy"]
    count = payload["data"]["employee_count"]
    assert count >= 1
    assert f"ACTIVE employees: {count}" in payload["answer"]
    assert "2.08" in payload["answer"]
    assert payload["citations"][0]["title"] == "Annual Leave Policy"
    assert payload["degraded"] is False


def test_chat_hybrid_joins_sql_rows_with_policy_evidence(
    client: TestClient, viewer_headers, sample_data, context
) -> None:
    import asyncio

    from vector_database.base import VectorDocument

    document = VectorDocument(
        id="policy-0",
        text="Business travel must be approved in advance by the budget owner.",
        metadata={
            "policy_id": str(sample_data["policy"]),
            "title": "Expense and Travel Policy",
            "category": "finance",
        },
    )
    asyncio.run(context.vector_store.upsert([document]))

    response = client.post(
        "/v1/chat",
        json={"question": "How many employees are in each location and what is the travel policy?"},
        headers=viewer_headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert [step["operation"] for step in payload["steps"]] == ["sql_query", "policy"]
    assert "London HQ" in payload["answer"]
    assert "Expense and Travel Policy" in payload["answer"]
    assert payload["citations"][0]["title"] == "Expense and Travel Policy"


def test_role_enforcement(client: TestClient, viewer_headers, admin_headers) -> None:
    assert client.get("/v1/me", headers={"X-API-Key": "bad"}).status_code == 403
    assert client.post("/v1/reports?topic=headcount", headers=viewer_headers).status_code == 403
    response = client.post("/v1/reports?topic=headcount", headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["topic"] == "headcount"


def test_policy_ingest_and_search(
    client: TestClient, admin_headers, viewer_headers, context, session
) -> None:
    response = client.post(
        "/v1/policies/ingest",
        json={
            "title": "Parental Leave Policy",
            "category": "leave",
            "content": "Eligible employees receive 16 weeks of paid parental leave after birth or adoption.",
            "effective_date": dt.date.today().isoformat(),
        },
        headers=admin_headers,
    )
    assert response.status_code == 200
    assert response.json()["chunks"] == 1

    search = client.post("/v1/policies/search?query=parental+leave", headers=viewer_headers)
    assert search.status_code == 200
    assert search.json()["hits"][0]["title"] == "Parental Leave Policy"
