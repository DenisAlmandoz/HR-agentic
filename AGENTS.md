# Agent Architecture

This document describes the agent layer: one supervisor, three specialist collectors, one tool, and one composer. For the full system/API/data architecture, see [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Design principles

1. **One supervisor.** `SupervisorAgent` runs `context -> supervisor -> collectors -> compose`.
2. **One owner per job.** Structured questions, including certification counts, belong to `StructuredQueryAgent`. Policy retrieval belongs to `PolicyAgent`. Reports belong to `ReportAgent`.
3. **No duplicate certification path.** There is no `CertificationCountsAgent` and no separate certification collector. `certification_counts_by_department` is one `OperationName` handled by `StructuredQueryAgent`.
4. **Explicit names.** Real agent modules end in `_agent.py`; real tool modules end in `_tool.py`. Shared data-access classes live in `agents/services/` and are not tools.
5. **Grounded and offline-first.** Collectors return repository, Chroma, or guarded SQL data. The composer uses only that data; every LLM call has a deterministic fallback.
6. **Read-only.** `SqlQueryTool` accepts only validated `SELECT`/`WITH` queries.

## 2. Topology

```mermaid
flowchart LR
    Q[Question] --> SUP[SupervisorAgent]
    SUP --> ROUTE[QuestionRouterAgent]
    ROUTE -->|structured| STRUCT[StructuredQueryAgent]
    ROUTE -->|policy| POLICY[PolicyAgent]
    ROUTE -->|report| REPORT[ReportAgent]
    STRUCT --> COMPOSE[AnswerComposerAgent]
    POLICY --> COMPOSE
    REPORT --> COMPOSE
    COMPOSE --> RESPONSE[Answer + citations + data]
```

The optional `context` node resolves follow-up questions before routing. A plan can contain up to four steps, but rule-based plans are normally one step (`structured`, `policy`, or `report`), except `hybrid`, which is `structured + policy`.

## 3. File ownership

| File | Class | Owns |
|---|---|---|
| `agents/supervisor_agent.py` | `SupervisorAgent` | LangGraph supervisor loop and collection. |
| `agents/question_router_agent.py` | `QuestionRouterAgent` | Route classification and step planning. |
| `agents/structured_query_agent.py` | `StructuredQueryAgent` | Every structured operation, including certification counts. |
| `agents/policy_agent.py` | `PolicyAgent` | Policy retrieval and citations. |
| `agents/report_agent.py` | `ReportAgent` | `HRReport` construction and export. |
| `agents/answer_composer_agent.py` | `AnswerComposerAgent` | Deterministic answer plus optional LLM rewrite. |
| `agents/tools/sql_query_tool.py` | `SqlQueryTool` | Guarded SQL fallback. Used only by `StructuredQueryAgent`. |
| `agents/services/employee_analytics_service.py` | `EmployeeAnalyticsService` | Shared analytics data service, not a tool. |
| `agents/services/policy_service.py` | `PolicyService` | Shared policy search service, not a tool. |

`agents/factory.py` wires these classes. No agent owns a tool that another agent also uses.

## 4. Supervisor loop

`SupervisorAgent` is a LangGraph `StateGraph(AgentState)`.

| Node | Role |
|---|---|
| `context` | Resolves pronouns and known entities from conversation history. |
| `supervisor` | Calls `QuestionRouterAgent.plan` on the first pass; advances the step index after each collector. |
| `structured` | Runs one `StructuredQueryAgent` operation. |
| `policy` | Runs `PolicyAgent.retrieve`. |
| `report` | Runs `ReportAgent.build`. |
| `observe` | Converts the last collector result into an `AgentObservation` (ok/empty/error). |
| `compose` | Runs `AnswerComposerAgent.compose`. |

`_collect` stores `collected[step]`, appends an `AgentTrace`, keeps the latest non-null `data`, and stores `retrieved`, `citations`, `plan`, and `last_result`. The trace operation is `result.plan.operation.value` for structured steps and the agent name otherwise.

The loop is `context -> supervisor -> collector -> observe -> supervisor -> ... -> compose`. The first supervisor pass plans; later passes either advance the step index or, when the plan is exhausted, deterministically add follow-up steps from the observations. A failed or empty structured collector can add `policy`; an empty policy collector can add `structured` when the question has structured hints; a hybrid plan missing either side adds it. Replanning is capped by `MAX_REPLANS=2` and `MAX_STEPS=6`, and never calls an LLM. Collector exceptions become error observations instead of aborting the request.

## 5. Router

`QuestionRouterAgent` has `route(question)` and `plan(question)`.

Route precedence:

1. `hr report`, `generate a report`, `full report` -> `report`.
2. `draft`, `write an email`, `write a message`, `compose` -> `policy`.
3. Structured and policy hints -> `hybrid`.
4. Structured hint -> `structured`.
5. Otherwise -> `policy`.

Allowed steps are `structured`, `policy`, and `report`. `hybrid` expands to `structured + policy`. A certification question that mentions a department stays a single `structured` step; `StructuredQueryAgent._rule_plan` selects `certification_counts_by_department`.

Structured hints include employee/profile, location, position, leave balance, manager, enrollment, counts, expiring, certification, skill, turnover, training, on leave, and department. Policy hints include policy, procedure, onboarding, entitlement, leave days, reimbursement, expense, travel, and rule.

## 6. Structured operations

All operations are defined in `agents/models.py::OperationName` and handled by `StructuredQueryAgent._handlers`.

| Operation | Arguments | Result |
|---|---|---|
| `employee_lookup` | `employee_id`, `employee_number`, `email`, `name` | One employee or candidate matches. |
| `employee_certifications` | same lookup filters | Per-employee certification counts and names. |
| `sql_query` | `question` | `SqlResult` with `sql`, `columns`, `rows`, `row_count`, `error`. |
| `certification_counts_by_department` | none | Rows with `department`, `employees`, `certifications`, `avg_certifications_per_employee`. |
| `department_counts` | none | Employee count by department. |
| `status_counts` | none | Employee count by employment status. |
| `active_employee_count` | `status` (default `ACTIVE`) | Count for one status. |
| `headcount` | none | Total employees. |
| `expiring_certifications` | `within_days` (default 90) | Certifications expiring in the window. |
| `skill_match` | `skills` (list or string, max 10) | Matching employees with scores. |
| `active_leave` | none | Current leave count. |
| `turnover` | none | Turnover records by department. |
| `training_completions` | `program_name` (default Security Awareness) | Completion records. |

Rule planning checks department certification questions before generic department rules. Employee-specific certification follow-ups still use `employee_certifications`; expiring certifications still use `expiring_certifications`.

## 7. SQL tool

`SqlQueryTool` is the only tool. It belongs to `StructuredQueryAgent` and is used when a question needs a shape not covered by a named operation, such as headcount by location, leave balances, enrollments, or reporting lines.

Planning order:

1. Deterministic template in `_template_sql`.
2. LLM-generated SQL with `SCHEMA_CATALOG` when an LLM is available.
3. Validation by `_validate_sql`.
4. `SqlResult(error="no_safe_sql_query_available")` when no safe query exists.

Validation requires `SELECT` or `WITH`, forbids semicolons/comments/write keywords, and allows only tables in `ALLOWED_TABLES`. Execution wraps the query as `SELECT * FROM (<validated sql>) AS _sql_tool_result LIMIT <row_limit>`.

## 8. Answer composition

`AnswerComposerAgent` first builds a deterministic answer from all collector observations, then optionally asks the LLM to rewrite it using only the supplied observations, collected data, and policy excerpts. `certification_counts_by_department` is summarized by `_summarize_structured` like every other operation; there is no cross-collector averaging branch.

If the LLM rewrite fails, the deterministic answer is preserved and `error="llm_composition_unavailable"` is returned, surfacing as `degraded=true` in `ChatResponse`.

## 9. Example flows

**Average certifications by department**

1. Router returns `structured`.
2. `StructuredQueryAgent._rule_plan` selects `certification_counts_by_department`.
3. The handler joins department headcount with certification counts and computes averages.
4. The composer returns the answer and rows in one trace step.

**Headcount by location**

1. Router returns `structured`.
2. `_rule_plan` selects `sql_query`.
3. `SqlQueryTool` uses a deterministic template, validates SQL, and executes it with a row limit.
4. The composer summarizes the first rows.

**Hybrid with SQL and policies**

1. Router returns `hybrid`; plan is `structured + policy`.
2. `StructuredQueryAgent` uses a deterministic SQL template for the structured part.
3. `PolicyAgent` retrieves vector excerpts from Chroma.
4. The composer combines both observation summaries and returns rows plus citations in one response.

**Empty structured result**

1. Structured collector observes `empty` or `error`.
2. Supervisor appends `policy` without an LLM call.
3. The composer answers from the policy evidence; if both sources are empty it returns a grounded no-answer message.

## 10. Testing

Run:

```bash
PYTHONPATH=. .venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/mypy
```

Relevant suites: `tests/test_agents.py`, `tests/test_supervisor_loop.py`, `tests/test_repositories.py`, `tests/test_api.py`, and `tests/evaluation/`.

## 11. Observability and evaluation

`agents/observability.py` sends one Opik trace tree per chat request to the `HR-agentic` project. `agents/telemetry.py` defines the observer boundary used by the graph and agents. `agents/evaluation/` turns those events into typed trajectories and scores them against `evals/datasets/hr_golden_dataset.json`.

Run regression evaluation with `PYTHONPATH=. uv run python -m agents.evaluation.regression_runner`; filters are `--case`, `--category`, and `--tag`.

## 12. Adding a capability

1. Add an `OperationName` in `agents/models.py`.
2. Add a Pydantic result contract if needed.
3. Add repository or service logic if the data is not exposed.
4. Register a handler in `StructuredQueryAgent._handlers`.
5. Add keyword rules in `_rule_plan` and router hints if needed.
6. Add an operation summary in `agents/answer_composer_agent.py`.
7. Add tests in `tests/test_agents.py`, `tests/test_repositories.py`, and `tests/test_api.py`.

Do not add a second agent or tool for a capability that fits an existing operation.

## 13. Documentation and skills

Start with the repository skill and the simple deployment guide:

- `SKILL.MD`: repo-wide quick start, ownership rules, commands, and links.
- `DEPLOYMENT.md`: simple copy/paste local and Azure deployment steps.
- `docs/RUN_LOCAL.md` and `docs/RUN_AZURE.md`: detailed runbooks.

Service-specific skills live next to the code:

- `services/conversation_service/SKILL.MD`
- `services/hr_data_service/SKILL.MD`
- `services/knowledge_service/SKILL.MD`
- `services/document_worker/SKILL.MD`
- `services/common/SKILL.MD`
- `frontend/SKILL.MD`

When changing a service, read its skill first. When changing deployment, update `DEPLOYMENT.md` and the detailed runbook together.
