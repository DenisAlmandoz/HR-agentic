from agents.graph import HRAssistantGraph
from agents.observability import track
from rel_database.repositories.audit import AuditRepository

from backend.core.errors import AgentError
from backend.core.security import Principal, Role, require_role
from backend.schemas.chat import AgentStep, ChatRequest, ChatResponse, Citation
from backend.services.conversation_history import ConversationHistoryService
from backend.services.conversation_sessions import ConversationSessionService


class ChatService:
    def __init__(
        self,
        graph: HRAssistantGraph,
        audit: AuditRepository,
        sessions: ConversationSessionService,
        history: ConversationHistoryService,
    ) -> None:
        self._graph = graph
        self._audit = audit
        self._sessions = sessions
        self._history = history

    @track(
        name="chat.ask",
        tags=["api", "chat"],
        metadata={"endpoint": "/v1/chat"},
        create_duplicate_root_span=False,
    )
    async def ask(self, request: ChatRequest, principal: Principal) -> ChatResponse:
        require_role(principal, Role.HR_VIEWER)
        session = (
            await self._sessions.create(principal)
            if request.session_id is None
            else await self._sessions.require_owned(request.session_id, principal)
        )
        context = await self._history.load_context(session)

        try:
            state = await self._graph.ask(
                request.question,
                session_id=str(session.id),
                history=[turn.model_dump() for turn in context.turns],
                context_summary=context.summary,
                known_entities=[entity.model_dump() for entity in context.known_entities],
            )
        except Exception as exc:
            msg = f"Agent execution failed: {exc}"
            raise AgentError(msg) from exc

        citations: list[Citation] = []
        for item in state.get("citations", []):
            try:
                payload = item.model_dump(mode="json") if hasattr(item, "model_dump") else item
                citations.append(Citation.model_validate(payload))
            except (TypeError, ValueError):
                continue

        steps: list[AgentStep] = []
        for trace_item in state.get("trace", []):
            try:
                payload = (
                    trace_item.model_dump(mode="json")
                    if hasattr(trace_item, "model_dump")
                    else trace_item
                )
                steps.append(AgentStep.model_validate(payload))
            except (TypeError, ValueError):
                continue

        data = state.get("data")
        if data is None:
            collected = state.get("collected") or {}
            if isinstance(collected, dict):
                data = (
                    collected.get("structured")
                    or collected.get("department_counts")
                    or collected.get("certification_counts")
                )
        if data is not None and not isinstance(data, (dict, list)):
            data = str(data)

        response = ChatResponse(
            answer=state.get("answer", ""),
            session_id=session.id,
            route=str(state.get("route") or "unknown"),
            citations=citations,
            steps=steps,
            data=data,
            degraded=bool(state.get("error")),
        )
        await self._history.append_exchange(
            session,
            question=request.question,
            response=response,
            resolved_question=state.get("resolved_question") or None,
            entities=state.get("known_entities") or [],
        )
        if not context.turns:
            await self._sessions.rename(session, request.question[:48])

        await self._audit.record(
            actor=principal.key_id,
            action="chat.ask",
            resource_type="conversation",
            resource_id=session.id,
            details={
                "route": response.route,
                "question_length": len(request.question),
                "resolved": bool(state.get("resolved_question")),
            },
        )
        return response
