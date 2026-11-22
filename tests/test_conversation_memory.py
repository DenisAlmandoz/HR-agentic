import asyncio
import uuid
from types import SimpleNamespace

from agents.llm.base import LLMProvider, LLMResponse
from agents.memory import (
    ConversationContext,
    ConversationContextResolver,
    ConversationTurn,
    EntityReference,
    EntityResolver,
)
from backend.integrations.checkpoint import build_checkpointer, to_psycopg_dsn
from backend.schemas.chat import ChatResponse
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver


def _chat(
    client: TestClient,
    headers: dict[str, str],
    question: str,
    session_id: uuid.UUID | None = None,
) -> ChatResponse:
    payload: dict[str, str] = {"question": question}
    if session_id is not None:
        payload["session_id"] = str(session_id)
    response = client.post("/v1/chat", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return ChatResponse.model_validate(response.json())


async def test_entity_resolver_substitutes_pronoun_from_session_history() -> None:
    async def lookup(name: str) -> list:
        assert name == "Anna Novak"
        return [SimpleNamespace(first_name="Anna", last_name="Novak")]

    resolver = EntityResolver(lookup)
    context = ConversationContext(
        turns=[ConversationTurn(role="user", content="Tell me about Anna Novak.")],
        known_entities=[
            EntityReference(kind="employee_name", value="Anna Novak", display="Anna Novak")
        ],
    )
    result = await resolver.resolve("Does she have any expiring this year?", context)
    assert result.question == "Does Anna Novak have any expiring this year?"
    assert result.entities[0].display == "Anna Novak"
    assert not result.needs_clarification


async def test_entity_resolver_ignores_employee_in_policy_names() -> None:
    resolver = EntityResolver()
    context = ConversationContext()
    result = await resolver.resolve("What does the employee onboarding policy say?", context)
    assert result.question == "What does the employee onboarding policy say?"
    assert not result.needs_clarification


async def test_resolver_prefers_latest_identifier_after_data_chip_selection() -> None:
    looked_up: list[str] = []

    async def lookup(name: str) -> list:
        looked_up.append(name)
        return [SimpleNamespace(first_name="Noah", last_name="Okafor") for _ in range(3)]

    resolver = EntityResolver(lookup)
    context = ConversationContext(
        turns=[
            ConversationTurn(role="user", content="Tell me about Noah Okafor."),
            ConversationTurn(role="assistant", content="Found 3 employee(s) matching Noah Okafor."),
            ConversationTurn(role="user", content="Noah Okafor (EMP00004)"),
            ConversationTurn(role="assistant", content="Noah Okafor (EMP00004) works in Sales."),
        ]
    )
    result = await resolver.resolve("What certifications does he have?", context)

    assert result.question == "What certifications does EMP00004 have?"
    assert not result.needs_clarification
    assert not looked_up


async def test_entity_resolver_requests_clarification_without_history() -> None:
    resolver = EntityResolver()
    result = await resolver.resolve(
        "Does she have any expiring certifications?", ConversationContext()
    )
    assert result.needs_clarification
    assert "she" in (result.clarification or "")
    assert result.question == "Does she have any expiring certifications?"


async def test_context_resolver_rejects_ungrounded_llm_rewrite() -> None:
    class UngroundedLLM(LLMProvider):
        @property
        def available(self) -> bool:
            return True

        async def generate(self, messages, *, temperature=0.0, max_tokens=None) -> LLMResponse:
            return LLMResponse(text='{"question": "What is her department?"}', model="fake")

    resolver = EntityResolver()
    context = ConversationContext(
        turns=[ConversationTurn(role="user", content="Tell me about Alice Stone.")],
        known_entities=[
            EntityReference(kind="employee_name", value="Alice Stone", display="Alice Stone")
        ],
    )
    result = await ConversationContextResolver(resolver, UngroundedLLM()).resolve(
        "What department does she work in?", context
    )
    assert result.question == "What department does Alice Stone work in?"


def test_checkpointer_configuration(settings) -> None:
    assert (
        to_psycopg_dsn("postgresql+asyncpg://hr:hr@localhost:5432/hr")
        == "postgresql://hr:hr@localhost:5432/hr"
    )
    assert (
        to_psycopg_dsn("postgresql+psycopg://hr:hr@localhost:5432/hr")
        == "postgresql://hr:hr@localhost:5432/hr"
    )
    handle = asyncio.run(build_checkpointer(settings))
    assert isinstance(handle.saver, InMemorySaver)
    asyncio.run(handle.close())


def test_chat_creates_session_and_persists_history(
    client: TestClient, viewer_headers: dict[str, str]
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.")
    assert first.session_id

    messages = client.get(f"/v1/conversations/{first.session_id}/messages", headers=viewer_headers)
    assert messages.status_code == 200
    payload = messages.json()
    assert [item["role"] for item in payload["messages"]] == ["user", "assistant"]
    assert payload["messages"][0]["content"] == "Tell me about Alice Stone."
    assert "Alice Stone" in payload["messages"][1]["content"]

    sessions = client.get("/v1/conversations", headers=viewer_headers)
    assert sessions.status_code == 200
    assert sessions.json()["total"] == 1
    assert sessions.json()["items"][0]["title"] == "Tell me about Alice Stone."


def test_follow_up_resolves_pronoun_within_session(
    client: TestClient, viewer_headers: dict[str, str], sample_data
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.")
    second = _chat(
        client,
        viewer_headers,
        "What department does she work in?",
        session_id=first.session_id,
    )
    assert any(step.operation == "employee_lookup" for step in second.steps)
    assert "Engineering" in second.answer

    history = client.get(
        f"/v1/conversations/{first.session_id}/messages", headers=viewer_headers
    ).json()
    assert (
        history["messages"][2]["resolved_question"] == "What department does Alice Stone work in?"
    )


def test_follow_up_after_data_chip_selection_uses_employee_number(
    client: TestClient, viewer_headers: dict[str, str], sample_data
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.")
    _chat(client, viewer_headers, "Alice Stone (EMP00001)", session_id=first.session_id)
    third = _chat(
        client,
        viewer_headers,
        "What certifications does he have?",
        session_id=first.session_id,
    )

    assert third.route == "structured"
    assert any(step.operation == "employee_certifications" for step in third.steps)
    history = client.get(
        f"/v1/conversations/{first.session_id}/messages", headers=viewer_headers
    ).json()
    assert history["messages"][4]["resolved_question"] == "What certifications does EMP00001 have?"


def test_new_session_has_no_access_to_previous_memory(
    client: TestClient, viewer_headers: dict[str, str], sample_data
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.")
    second = _chat(client, viewer_headers, "Does she have any expiring certifications?")
    assert second.session_id != first.session_id
    assert second.steps == []
    assert "not sure who" in second.answer.lower()

    history = client.get(
        f"/v1/conversations/{second.session_id}/messages", headers=viewer_headers
    ).json()
    assert [item["role"] for item in history["messages"]] == ["user", "assistant"]


def test_memory_restored_after_service_restart(
    client: TestClient, viewer_headers: dict[str, str], context: SimpleNamespace, sample_data
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.")
    client.app.state.context = SimpleNamespace(**vars(context))
    second = _chat(
        client,
        viewer_headers,
        "What department does she work in?",
        session_id=first.session_id,
    )
    assert "Engineering" in second.answer
    assert any(step.operation == "employee_lookup" for step in second.steps)


def test_session_ownership_is_enforced(
    client: TestClient,
    viewer_headers: dict[str, str],
    admin_headers: dict[str, str],
    sample_data,
) -> None:
    session = _chat(client, admin_headers, "Tell me about Alice Stone.").session_id

    assert (
        client.get(f"/v1/conversations/{session}/messages", headers=viewer_headers).status_code
        == 403
    )
    assert client.get(f"/v1/conversations/{session}", headers=viewer_headers).status_code == 403
    assert client.delete(f"/v1/conversations/{session}", headers=viewer_headers).status_code == 403
    assert (
        client.post(
            "/v1/chat",
            json={"question": "What department does she work in?", "session_id": str(session)},
            headers=viewer_headers,
        ).status_code
        == 403
    )


def test_delete_session_removes_history_and_checkpoints(
    client: TestClient, viewer_headers: dict[str, str], context: SimpleNamespace, sample_data
) -> None:
    session = _chat(client, viewer_headers, "Tell me about Alice Stone.").session_id
    _chat(client, viewer_headers, "What department does she work in?", session_id=session)
    config = {"configurable": {"thread_id": str(session)}}
    assert asyncio.run(context.checkpointer.aget_tuple(config)) is not None

    response = client.delete(f"/v1/conversations/{session}", headers=viewer_headers)
    assert response.status_code == 204
    assert (
        client.get(f"/v1/conversations/{session}/messages", headers=viewer_headers).status_code
        == 404
    )
    assert asyncio.run(context.checkpointer.aget_tuple(config)) is None
    assert client.get("/v1/conversations", headers=viewer_headers).json()["total"] == 0


def test_checkpoints_are_isolated_per_session(
    client: TestClient, viewer_headers: dict[str, str], context: SimpleNamespace, sample_data
) -> None:
    first = _chat(client, viewer_headers, "Tell me about Alice Stone.").session_id
    second = _chat(client, viewer_headers, "How many employees are there?").session_id
    assert first != second
    assert (
        asyncio.run(context.checkpointer.aget_tuple({"configurable": {"thread_id": str(first)}}))
        is not None
    )
    assert (
        asyncio.run(context.checkpointer.aget_tuple({"configurable": {"thread_id": str(second)}}))
        is not None
    )
