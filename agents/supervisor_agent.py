from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from agents.answer_composer_agent import AnswerComposerAgent
from agents.memory import (
    ConversationContext,
    ConversationContextResolver,
    ConversationTurn,
    EntityReference,
)
from agents.models import HRReport, ToolResult
from agents.observability import wrap_langgraph
from agents.policy_agent import PolicyAgent
from agents.question_router_agent import QuestionRouterAgent, has_structured_hints
from agents.report_agent import ReportAgent
from agents.state import AgentObservation, AgentState, AgentTrace
from agents.structured_query_agent import StructuredQueryAgent
from agents.telemetry import (
    EventKind,
    EventStatus,
    EventTimer,
    ExecutionEvent,
    ExecutionObserver,
    NullObserver,
)

MAX_STEPS = 6
MAX_REPLANS = 2


class SupervisorAgent:
    def __init__(
        self,
        router: QuestionRouterAgent,
        structured: StructuredQueryAgent,
        policy: PolicyAgent,
        composer: AnswerComposerAgent,
        report: ReportAgent,
        context_resolver: ConversationContextResolver | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
        observer: ExecutionObserver | None = None,
    ) -> None:
        self._router = router
        self._structured = structured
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
        if name == "observe":
            observation = result.get("observations") or []
            return str(observation[-1].get("summary", "observed")) if observation else "observed"
        if name == "compose":
            return "answer generated"
        return "collector data returned"

    def _build(self) -> Any:
        graph: StateGraph = StateGraph(AgentState)
        graph.add_node("context", self._observe_node("context", self._context_node))
        graph.add_node("supervisor", self._observe_node("supervisor", self._supervisor_node))
        graph.add_node("structured", self._observe_node("structured", self._structured_node))
        graph.add_node("policy", self._observe_node("policy", self._policy_node))
        graph.add_node("report", self._observe_node("report", self._report_node))
        graph.add_node("observe", self._observe_node("observe", self._observation_node))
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
                "policy": "policy",
                "report": "report",
                "done": "compose",
            },
        )
        for node in ("structured", "policy", "report"):
            graph.add_edge(node, "observe")
        graph.add_edge("observe", "supervisor")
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
                    name="QuestionRouterAgent.plan",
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
                "observations": [],
                "last_result": None,
                "replan_count": 0,
            }
        index = state.step_index + 1
        if index < len(state.steps):
            return {"step_index": index, "next_step": state.steps[index]}
        follow_up = self._replan_steps(state)
        if (
            follow_up
            and state.replan_count < MAX_REPLANS
            and len(state.steps) + len(follow_up) <= MAX_STEPS
        ):
            steps = [*state.steps, *follow_up]
            self._observer.record(
                ExecutionEvent(
                    name="QuestionRouterAgent.replan",
                    kind=EventKind.ROUTE,
                    arguments={"question": state["question"]},
                    metadata={
                        "added_steps": follow_up,
                        "reason": [
                            f"{item['step']}:{item['status']}" for item in state.observations
                        ],
                    },
                )
            )
            return {
                "steps": steps,
                "step_index": index,
                "next_step": follow_up[0],
                "replan_count": state.replan_count + 1,
            }
        return {"step_index": index, "next_step": "done"}

    def _replan_steps(self, state: AgentState) -> list[str]:
        observations = state.observations or []
        executed = {str(item.get("step")) for item in observations}
        candidates: list[str] = []
        if state.route == "hybrid":
            candidates.extend(step for step in ("structured", "policy") if step not in executed)
        for observation in observations:
            status = observation.get("status")
            if status not in {"empty", "error", "insufficient"}:
                continue
            step = str(observation.get("step"))
            if step == "structured" and "policy" not in executed:
                candidates.append("policy")
            elif (
                step == "policy"
                and "structured" not in executed
                and has_structured_hints(state["question"])
            ):
                candidates.append("structured")
        unique = list(dict.fromkeys(candidates))
        return [step for step in unique if step in {"structured", "policy"}][:2]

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
            "last_result": result.model_dump(mode="json"),
        }
        if result.data is not None:
            update["data"] = result.data
        if result.retrieved:
            update["retrieved"] = result.retrieved
        if result.citations:
            update["citations"] = [
                citation.model_dump(mode="json") for citation in result.citations
            ]
        if result.plan:
            update["plan"] = result.plan.model_dump(mode="json")
        return update

    def _record_error(self, agent: str, question: str, error: Exception) -> None:
        self._observer.record(
            ExecutionEvent(
                name=agent,
                kind=EventKind.ERROR,
                status=EventStatus.ERROR,
                arguments={"question": question},
                error=str(error)[:240],
            )
        )

    async def _run_collector(
        self,
        state: AgentState,
        agent: str,
        call: Callable[[], Awaitable[ToolResult]],
    ) -> dict:
        try:
            result = await call()
        except Exception as exc:
            self._record_error(agent, state["question"], exc)
            result = ToolResult(data={"error": str(exc)[:240]})
        return self._collect(state, agent, result)

    async def _structured_node(self, state: AgentState) -> dict:
        return await self._run_collector(
            state, "structured", lambda: self._structured.execute(state["question"])
        )

    async def _policy_node(self, state: AgentState) -> dict:
        return await self._run_collector(
            state, "policy", lambda: self._policy.retrieve(state["question"])
        )

    async def _report_node(self, state: AgentState) -> dict:
        async def build() -> ToolResult:
            report: HRReport = await self._report.build(state["question"])
            return ToolResult(data=report.model_dump(mode="json"))

        return await self._run_collector(state, "report", build)

    @staticmethod
    def _observation(state: AgentState) -> AgentObservation:
        step = state.next_step or "collector"
        agent = step if step in {"structured", "policy", "report"} else "collector"
        result = state.last_result or {}
        data = result.get("data")
        plan = result.get("plan") or {}
        operation = str(plan.get("operation", "")) if isinstance(plan, dict) else ""
        question = str(state.get("question", "")).lower()

        if isinstance(data, dict) and data.get("error"):
            return AgentObservation(
                step=step,
                agent=agent,
                operation=operation,
                status="error",
                summary=str(data["error"])[:160],
            )
        if step == "policy":
            count = len(result.get("retrieved") or [])
            return AgentObservation(
                step=step,
                agent=agent,
                operation=operation,
                status="ok" if count else "empty",
                summary=f"{count} policy excerpt(s) retrieved",
            )
        if data is None or data == [] or data == {}:
            return AgentObservation(
                step=step, agent=agent, operation=operation, status="empty", summary="no data"
            )
        if isinstance(data, dict):
            if "employee" in data and not data.get("employee") and not data.get("matches"):
                return AgentObservation(
                    step=step,
                    agent=agent,
                    operation=operation,
                    status="empty",
                    summary="no matching employee",
                )
            if "employees" in data and not data.get("employees"):
                return AgentObservation(
                    step=step,
                    agent=agent,
                    operation=operation,
                    status="empty",
                    summary="no matching employee",
                )
            if "rows" in data and not data.get("rows"):
                return AgentObservation(
                    step=step,
                    agent=agent,
                    operation=operation,
                    status="empty",
                    summary="no rows returned",
                )
            if operation in {"leave_compliance", "training_gaps"} and isinstance(data.get("rows"), list):
                rows = data["rows"]
                has_policy = bool(data.get("policy_rules")) or data.get("policy_limit_days") is not None
                if operation == "leave_compliance" and any(
                    term in question for term in ("bypass", "exceed", "violat", "compliant")
                ) and rows and not has_policy:
                    return AgentObservation(
                        step=step,
                        agent=agent,
                        operation=operation,
                        status="insufficient",
                        summary="comparison rows found; policy rule evidence missing",
                    )
            for name in ("row_count", "employee_count", "total_employees"):
                if name in data:
                    return AgentObservation(
                        step=step,
                        agent=agent,
                        operation=operation,
                        status="ok",
                        summary=f"{name}={data[name]}",
                    )
        if operation == "training_completions" and isinstance(data, list) and any(
            term in question
            for term in (
                "not completed",
                "didn't complete",
                "did not complete",
                "percentage",
                "percent",
                "highest",
                "department",
            )
        ):
            return AgentObservation(
                step=step,
                agent=agent,
                operation=operation,
                status="insufficient",
                summary="completions only; missing totals/gap breakdown",
            )
        count = len(data) if isinstance(data, list) else 1
        return AgentObservation(
            step=step,
            agent=agent,
            operation=operation,
            status="ok",
            summary=f"{count} record(s) returned",
        )

    async def _observation_node(self, state: AgentState) -> dict:
        observation = self._observation(state)
        return {
            "observations": [*state.observations, observation.model_dump(mode="json")],
            "last_result": None,
        }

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
            "observations": [],
            "last_result": None,
            "replan_count": 0,
            "answer": "",
            "error": None,
            "needs_clarification": False,
            "clarification": None,
        }
        config = {"configurable": {"thread_id": session_id}} if session_id else None
        result = await self._graph.ainvoke(payload, config=config)
        return AgentState.model_validate(result)
