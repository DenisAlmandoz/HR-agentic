from time import perf_counter
from typing import Protocol

from agents.evaluation.fixtures import GoldenFixture
from agents.evaluation.models import ExecutionOutcome, ExpectedAnswerStatus, GoldenTestCase
from agents.evaluation.trajectory_collector import TrajectoryCollector
from agents.state import AgentState
from agents.telemetry import ExecutionObserver


class AgentExecutor(Protocol):
    """Runs one golden case through the real application graph."""

    async def run(
        self,
        case: GoldenTestCase,
        thread_id: str,
        observer: ExecutionObserver,
    ) -> ExecutionOutcome: ...


class GraphAgentExecutor:
    """Deterministic executor backed by the real LangGraph and isolated fixtures."""

    def __init__(self, fixture: GoldenFixture) -> None:
        self._fixture = fixture

    async def run(
        self,
        case: GoldenTestCase,
        thread_id: str,
        observer: ExecutionObserver,
    ) -> ExecutionOutcome:
        del observer
        collector = TrajectoryCollector(thread_id, case.input)
        graph = self._fixture.build_graph(collector)
        started = perf_counter()
        try:
            state: AgentState = await graph.ask(case.input, session_id=thread_id)
        except Exception as exc:
            elapsed = (perf_counter() - started) * 1000
            trajectory = collector.build(
                route=None,
                answer="",
                answer_status=ExpectedAnswerStatus.ERROR,
                original_question=case.input,
            )
            return ExecutionOutcome(
                thread_id=thread_id,
                question=case.input,
                answer=f"Agent execution failed: {exc}",
                route=None,
                trajectory=trajectory,
                degraded=True,
                execution_time_ms=round(elapsed, 3),
            )

        elapsed = (perf_counter() - started) * 1000
        answer = state.get("answer", "") or ""
        if state.get("needs_clarification"):
            status = ExpectedAnswerStatus.CLARIFICATION
        elif state.get("error"):
            status = ExpectedAnswerStatus.ERROR
        else:
            status = ExpectedAnswerStatus.ANSWERED
        trajectory = collector.build(
            route=state.get("route"),
            answer=answer,
            answer_status=status,
            original_question=state.get("original_question") or case.input,
        )
        citations = [
            str(item.get("title", ""))
            for item in state.get("citations", [])
            if isinstance(item, dict) and item.get("title")
        ]
        return ExecutionOutcome(
            thread_id=thread_id,
            question=case.input,
            answer=answer,
            route=state.get("route"),
            trajectory=trajectory,
            citations=citations,
            degraded=bool(state.get("error")),
            execution_time_ms=round(elapsed, 3),
        )
