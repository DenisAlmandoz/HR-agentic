from collections.abc import Callable
from typing import Any, cast

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from agents.certifications import CertificationCountsAgent
from agents.composer import AnswerComposer
from agents.memory import (
    ConversationContext,
    ConversationContextResolver,
    ConversationTurn,
    EntityReference,
)
from agents.models import HRReport, OperationName, ToolResult
from agents.observability import wrap_langgraph
from agents.policy import PolicyAgent
from agents.router import QuestionRouter
from agents.state import AgentState, AgentTrace
from agents.structured import StructuredQueryAgent
from agents.telemetry import (
    EventKind,
    EventTimer,
    ExecutionEvent,
    ExecutionObserver,
    NullObserver,
)
from agents.tools.report import ReportService


class HRAssistantGraph:
    def __init__(
        self,
        router: QuestionRouter,
        structured: StructuredQueryAgent,
        certifications: CertificationCountsAgent,
        policy: PolicyAgent,
        composer: AnswerComposer,
        report: ReportService,
        context_resolver: ConversationContextResolver | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
        observer: ExecutionObserver | None = None,
    ) -> None:
        self._router = router
        self._structured = structured
        self._certifications = certifications
        self._policy = policy
        self._composer = composer
        self._report = report
        self._context_resolver = context_resolver
        self._checkpointer = checkpointer
        self._observer = observer or NullObserver()
        self._graph = self._build()

    def _observe_node(
        self,
        name: str,
        node: Callable[..., Any],
    ) -> Callable[..., Any]:
        observer = self._observer

        async def wrapped(state: AgentState) -> dict[str, Any]:
            with EventTimer(
                name,
                EventKind.NODE,
                observer,
                arguments={"question": state.get("question", ""), "step": state.next_step},
            ) as timer:
                result = await node(state)
                timer.summarize(self._node_summary(name, result))
                return result

        return wrapped

    @staticmethod
    def _node_summary(name: str, result: dict[str, Any]) -> str:
        if name == "supervisor":
            return f"route={result.get('route')}; steps={result.get('steps')}"
        if name == "context":
            return f"clarification={bool(result.get('needs_clarification'))}"
        if name == "compose":
            return "answer generated"
        return "collector data returned"

    def _build(self) -> Any:
        graph: StateGraph = StateGraph(AgentState)
        graph.add_node("context", self._observe_node("context", self._context_node))
        graph.add_node("supervisor", self._observe_node("supervisor", self._supervisor_node))
        graph.add_node("structured", self._observe_node("structured", self._structured_node))
        graph.add_node(
            "certifications", self._observe_node("certifications", self._certification_node)
        )
        graph.add_node("policy", self._observe_node("policy", self._policy_node))
        graph.add_node("report", self._observe_node("report", self._report_node))
        graph.add_node("compose", self._observe_node("compose", self._compose_node))

        graph.add_edge(START, "context")
        graph.add_conditional_edges(
            "context",
            lambda state: "clarify" if state.get("needs_clarification") else "continue",
            {"clarify": "compose", "continue": "supervisor"},
        )
        graph.add_conditional_edges(
            "supervisor",
            lambda state: state.get("next_step", "done"),
            {
                "structured": "structured",
                "department_counts": "structured",
                "certification_counts": "certifications",
                "policy": "policy",
                "report": "report",
                "done": "compose",
            },
        )
        for node in ("structured", "certifications", "policy", "report"):
            graph.add_edge(node, "supervisor")
        graph.add_edge("compose", END)
        return wrap_langgraph(graph.compile(checkpointer=self._checkpointer))

    async def _context_node(self, state: AgentState) -> dict:
        question = state["question"]
        if self._context_resolver is None:
            return {
                "question": question,
                "original_question": question,
                "resolved_question": question,
            }
        context = ConversationContext(
            turns=[ConversationTurn.model_validate(item) for item in state.get("history") or []],
            summary=state.get("context_summary") or "",
            known_entities=[
                EntityReference.model_validate(item) for item in state.get("known_entities") or []
            ],
        )
        resolution = await self._context_resolver.resolve(question, context)
        return {
            "question": resolution.question,
            "original_question": resolution.original_question,
            "resolved_question": resolution.question,
            "known_entities": [entity.model_dump() for entity in resolution.entities],
            "needs_clarification": resolution.needs_clarification,
            "clarification": resolution.clarification,
        }

    async def _supervisor_node(self, state: AgentState) -> dict:
        if not state.steps:
            plan = await self._router.plan(state["question"])
            steps = plan.steps[:4]
            self._observer.record(
                ExecutionEvent(
                    name="QuestionRouter.plan",
                    kind=EventKind.ROUTE,
                    arguments={"question": state["question"]},
                    metadata={"route": plan.route, "steps": steps},
                )
            )
            return {
                "route": plan.route,
                "steps": steps,
                "step_index": 0,
                "next_step": steps[0],
                "trace": [],
            }
        index = state.step_index + 1
        if index >= len(state.steps):
            return {"step_index": index, "next_step": "done"}
        return {"step_index": index, "next_step": state.steps[index]}

    @staticmethod
    def _collect(state: AgentState, agent: str, result: ToolResult) -> dict:
        step = state.next_step or agent
        collected = dict(state.collected)
        if result.data is not None:
            collected[step] = result.data
        trace = list(state.trace)
        operation = result.plan.operation.value if result.plan else agent
        trace.append(AgentTrace(agent=agent, step=step, operation=operation).model_dump())
        update: dict[str, Any] = {
            "collected": collected,
            "trace": trace,
            "data": result.data,
        }
        if result.retrieved:
            update["retrieved"] = result.retrieved
        if result.citations:
            update["citations"] = [
                citation.model_dump(mode="json") for citation in result.citations
            ]
        if result.plan:
            update["plan"] = result.plan.model_dump(mode="json")
        return update

    async def _structured_node(self, state: AgentState) -> dict:
        operation = (
            OperationName.DEPARTMENT_COUNTS if state.next_step == "department_counts" else None
        )
        result = await self._structured.execute(state["question"], operation=operation)
        return self._collect(state, "structured", result)

    async def _certification_node(self, state: AgentState) -> dict:
        result = await self._certifications.execute()
        return self._collect(state, "certifications", result)

    async def _policy_node(self, state: AgentState) -> dict:
        result = await self._policy.retrieve(state["question"])
        return self._collect(state, "policy", result)

    async def _report_node(self, state: AgentState) -> dict:
        report: HRReport = await self._report.build(state["question"])
        result = ToolResult(data=report.model_dump(mode="json"))
        return self._collect(state, "report", result)

    async def _compose_node(self, state: AgentState) -> dict:
        if state.clarification:
            return {"answer": state.clarification, "data": None}
        result = await self._composer.compose(state)
        return result.model_dump(exclude_none=True)

    async def ask(
        self,
        question: str,
        *,
        session_id: str | None = None,
        history: list[dict] | None = None,
        context_summary: str = "",
        known_entities: list[dict] | None = None,
    ) -> AgentState:
        payload: dict[str, Any] = {
            "question": question,
            "session_id": session_id,
            "history": history or [],
            "context_summary": context_summary,
            "known_entities": known_entities or [],
            "steps": [],
            "step_index": 0,
            "next_step": "done",
            "plan": {},
            "data": None,
            "collected": {},
            "trace": [],
            "retrieved": [],
            "citations": [],
            "answer": "",
            "error": None,
            "needs_clarification": False,
            "clarification": None,
        }
        config = {"configurable": {"thread_id": session_id}} if session_id else None
        return cast(AgentState, await self._graph.ainvoke(payload, config=config))
