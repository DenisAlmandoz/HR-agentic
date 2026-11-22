from agents.evaluation.models import (
    AgentExecutionRecord,
    ExpectedAnswerStatus,
    RouteName,
    ToolExecutionRecord,
    ToolStatus,
    TrajectoryRecord,
)
from agents.telemetry import ExecutionEvent, ExecutionObserver

NODE_AGENTS = {
    "context": "ConversationContextResolver",
    "supervisor": "QuestionRouter",
    "structured": "StructuredQueryAgent",
    "certifications": "CertificationCountsAgent",
    "policy": "PolicyAgent",
    "report": "ReportService",
    "compose": "AnswerComposer",
}


class TrajectoryCollector(ExecutionObserver):
    """Builds a typed execution trajectory from runtime telemetry events."""

    def __init__(
        self,
        thread_id: str,
        question: str,
        *,
        answer_excerpt_chars: int = 300,
    ) -> None:
        self._thread_id = thread_id
        self._question = question
        self._answer_excerpt_chars = answer_excerpt_chars
        self._events: list[ExecutionEvent] = []

    @property
    def events(self) -> list[ExecutionEvent]:
        return list(self._events)

    def record(self, event: ExecutionEvent) -> None:
        self._events.append(event)

    def reset(self) -> None:
        self._events.clear()

    def build(
        self,
        *,
        route: RouteName | None,
        answer: str,
        answer_status: ExpectedAnswerStatus = ExpectedAnswerStatus.ANSWERED,
        original_question: str = "",
    ) -> TrajectoryRecord:
        agent_calls: list[AgentExecutionRecord] = []
        tool_calls: list[ToolExecutionRecord] = []
        errors: list[str] = []
        policy_titles: list[str] = []
        step_count = 0

        for event in self._events:
            if event.kind == "node":
                step_count += 1
                agent_calls.append(
                    AgentExecutionRecord(
                        agent_name=NODE_AGENTS.get(event.name, event.name),
                        started_at=event.started_at.isoformat(),
                        duration_ms=event.duration_ms,
                        status=(
                            ToolStatus.ERROR if event.status == "error" else ToolStatus.SUCCESS
                        ),
                        output_summary=event.result_summary,
                    )
                )
            elif event.kind == "tool" or (event.kind == "error" and event.name not in NODE_AGENTS):
                tool_calls.append(
                    ToolExecutionRecord(
                        tool_name=event.name,
                        arguments=dict(event.arguments),
                        result_summary=event.result_summary,
                        status=(
                            ToolStatus.ERROR if event.status == "error" else ToolStatus.SUCCESS
                        ),
                        started_at=event.started_at.isoformat(),
                        duration_ms=event.duration_ms,
                        error=event.error,
                    )
                )
                if event.name == "policy_search":
                    titles = event.metadata.get("titles") or []
                    if isinstance(titles, list):
                        policy_titles.extend(str(title) for title in titles[:5])
            if event.status == "error" or event.kind == "error":
                errors.append(event.error or f"{event.name} failed")

        return TrajectoryRecord(
            thread_id=self._thread_id,
            question=self._question,
            original_question=original_question,
            route=route,
            agents_executed=[call.agent_name for call in agent_calls],
            tools_executed=[call.tool_name for call in tool_calls],
            agent_calls=agent_calls,
            tool_calls=tool_calls,
            errors=errors,
            total_duration_ms=round(sum(event.duration_ms for event in self._events), 3),
            step_count=step_count,
            answer_status=answer_status,
            answer_excerpt=answer[: self._answer_excerpt_chars],
            retrieved_policy_titles=list(dict.fromkeys(policy_titles)),
        )
