# Agent Architecture

This document explains the agent layer in detail: the supervisor loop, routing rules, specialist agents, tools, state, composition, and LLM fallback behavior. For the full system/API/data architecture, see [ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Design principles

1. **Supervisor, not free-form agent swarm.** `QuestionRouter` decides which collectors are needed; `HRAssistantGraph` runs at most four steps.
2. **Grounded answers.** Collectors return data from repositories, Chroma, or guarded SQL. The composer uses only collected data and policy excerpts.
3. **Offline-first.** Every LLM call has a deterministic fallback, so the app works without an external model key.
4. **Read-only by default.** Structured operations are analytics reads; `SqlQueryTool` enforces a `SELECT`/`WITH`-only validator.
5. **Pydantic contracts everywhere.** State, plans, tool results, citations, reports, and SQL results are typed models.
6. **Additive tools.** Existing tools remain available; new capabilities are registered as additional `OperationName` values and handlers.

## 2. Agent topology

```mermaid
flowchart TD
    Q["Natural-language question"] --> SUP["supervisor node<br/>agents/graph.py"]

    SUP -->|"next_step"| R["QuestionRouter.plan<br/>agents/router.py"]
    R --> P{"SupervisorPlan<br/>route + steps"}

    P -->|"structured"| S["structured node<br/>StructuredQueryAgent"]
    P -->|"department_counts"| S
    P -->|"certification_counts"| C["certifications node<br/>CertificationCountsAgent"]
    P -->|"policy"| POL["policy node<br/>PolicyAgent"]
    P -->|"report"| REP["report node<br/>ReportService"]

    S --> H{"OperationName"}
    H --> L["employee_lookup"]
    H --> EC["employee_certifications"]
    H --> SQL["sql_query"]
    H --> DC["department_counts"]
    H --> SC["status_counts"]
    H --> HC["headcount"]
    H --> EX["expiring_certifications"]
    H --> SM["skill_match"]
    H --> AL["active_leave"]
    H --> TU["turnover"]
    H --> TR["training_completions"]

    L --> A["EmployeeAnalyticsService + EmployeeRepository"]
    EC --> A
    DC --> A
    SC --> A
    HC --> A
    EX --> A
    SM --> A
    AL --> A
    TU --> A
    TR --> A
    SQL --> ST["SqlQueryTool<br/>validator + templates + LLM plan"]

    C --> A
    POL --> PS["PolicyService -> Chroma"]
    REP --> RS["ReportService -> analytics + policies + exporter"]

    S --> SUP
    C --> SUP
    POL --> SUP
    REP --> SUP

    SUP -->|"done"| COMP["compose node<br/>AnswerComposer"]
    COMP --> ANS["ChatResponse<br/>answer + steps + citations + data"]
```

## 3. Supervisor loop

`agents/graph.py::HRAssistantGraph` is a LangGraph `StateGraph(AgentState)` with these nodes:

| Node | Implementation | Role |
|---|---|---|
| `supervisor` | `_supervisor_node` | On first pass calls `QuestionRouter.plan`, stores `route`, `steps`, `step_index=0`, `next_step=steps[0]`, and clears `trace`. On later passes advances `step_index` or sets `next_step="done"`. |
| `structured` | `StructuredQueryAgent.execute` | Runs one structured operation. If `next_step == "department_counts"`, forces `OperationName.DEPARTMENT_COUNTS`. |
| `certifications` | `CertificationCountsAgent.execute` | Collects certification counts by department. |
| `policy` | `PolicyAgent.retrieve` | Retrieves policy excerpts and citations. |
| `report` | `ReportService.build` | Builds an `HRReport` and wraps it in `ToolResult`. |
| `compose` | `AnswerComposer.compose` | Produces final `ComposeResult`. |

Conditional edges from `supervisor`:

```mermaid
stateDiagram-v2
    [*] --> supervisor
    supervisor --> structured: structured / department_counts
    supervisor --> certifications: certification_counts
    supervisor --> policy: policy
    supervisor --> report: report
    supervisor --> compose: done
    structured --> supervisor
    certifications --> supervisor
    policy --> supervisor
    report --> supervisor
    compose --> [*]
```

A plan is capped at four steps in the supervisor (`plan.steps[:4]`); `SupervisorPlan` itself also validates `1 <= len(steps) <= 4`.

### Collection and trace

`HRAssistantGraph._collect` writes:

- `collected[step] = result.data` when data is not `None`.
- `AgentTrace(agent=..., step=..., operation=...)` appended to `trace`.
- `data` with the most recent collector result.
- `retrieved`, `citations`, and `plan` when present.

`operation` is `result.plan.operation.value` when a `QueryPlan` exists; otherwise it is the agent name (`certifications`, `policy`, `report`). This is why the UI trace can show both `sql_query` and `certifications`.

## 4. State model

`agents/state.py::AgentState` is a Pydantic model that also supports dict-style access via `StateModel.get` and `__getitem__`.

| Field | Type | Purpose |
|---|---|---|
| `question` | `str` | Original user question. |
| `route` | `structured \| policy \| hybrid \| report \| None` | Router classification. |
| `steps` | `list[str]` | Planned collector names. |
| `step_index` | `int` | Current position in `steps`. |
| `next_step` | `str` | Next graph node or `done`. |
| `plan` | `dict` | Last `QueryPlan` from a collector. |
| `data` | `dict \| list \| None` | Most recent collector data. |
| `collected` | `dict[str, dict \| list \| None]` | All collector outputs keyed by step. |
| `trace` | `list[AgentTrace]` | UI-visible execution trace. |
| `retrieved` | `list[dict]` | Policy search hits. |
| `citations` | `list[dict]` | Structured citations. |
| `answer` | `str` | Final answer. |
| `error` | `str \| None` | Set by composer when LLM rewriting fails. |

## 5. Router

`agents/router.py::QuestionRouter` has two methods:

### `route(question) -> str`

If an LLM is available, asks for JSON `{"route": "structured|policy|hybrid|report"}` with `max_tokens=64`. Invalid or unrecognized responses fall back to keyword routing.

Rule precedence in `_rule_route`:

1. `hr report`, `generate a report`, `full report` → `report`.
2. `draft`, `write an email`, `write a message`, `compose` → `policy`.
3. Structured hint **and** policy hint → `hybrid`.
4. Structured hint → `structured`.
5. Otherwise → `policy`.

### `plan(question) -> SupervisorPlan`

1. Compute `_rule_steps(question, route)`.
2. If the rule fallback has more than one step, return it immediately. Route is forced to `hybrid` when `policy` is present, otherwise `structured`.
3. Otherwise, if an LLM is available, ask for `{"steps": [...]}` with allowed names `structured`, `department_counts`, `certification_counts`, `policy`, `report` (`max_tokens=200`).
4. Validate 1–4 steps; otherwise return the rule fallback.

`_rule_steps` behavior:

| Condition | Steps |
|---|---|
| `certification` + `department` + average/per-person terms | `["department_counts", "certification_counts"]` |
| `certification` + `department` | `["certification_counts"]` |
| route `hybrid` | `["structured", "policy"]` |
| route `report` | `["report"]` |
| route `policy` | `["policy"]` |
| default | `["structured"]` |

Important hint groups:

- **Structured:** employee/profile, location/office/city/country, position/job title, leave balance, manager/reporting, enrollment, how many, expiring, certification, skill names, turnover, training, on leave, department, headcount.
- **Policy:** policy, procedure, onboarding, entitled, annual/parental leave, how many days, reimbursement, expense, travel, rule.
- **Draft:** draft, write an email, write a message, compose.
- **Report:** hr report, generate a report, full report.

The multi-step rule bypass exists so deterministic combinations (notably average certifications per department) work offline.

## 6. Specialist agents

### `StructuredQueryAgent`

File: `agents/structured.py`.

`execute(question, operation=None)`:

1. If `operation` is forced, build `QueryPlan(operation=operation)` with empty arguments.
2. Otherwise call `_plan`, which tries the LLM and falls back to `_rule_plan`.
3. Dispatch through the `_handlers` registry.
4. Return `ToolResult(plan=plan, data=convert_to_json(data))`.

LLM planning asks for `{"operation", "arguments"}` and advertises operations plus arguments `name`, `email`, `employee_number`, `employee_id`, `within_days`, `skills`, `status`, `program_name`, and `days`. Note that the handler reads `within_days`, not `days`.

Rule-planning order:

1. Employee lookup prefixes: `tell me about`, `details for`, `profile of`, `who is`, `look up employee`, `find employee`, `employee details`, `show me employee`, `show me the profile of`. Extracts email, UUID, `EMP#####`, or a two-word name. If certification terms plus asking terms (`how many`, `what`, `which`, `list`, `count`, `tell me about`, `details for`, `show me`) are present, uses `employee_certifications`.
2. `on leave` → `active_leave`.
3. `turnover` → `turnover`.
4. `expir`/`renewal` → `expiring_certifications`, with `within_days` = 365 for “year”, 180 for “six month”, otherwise 90.
5. `enrollment`/`enrolled` → `sql_query`.
6. `training`/`completed` → `training_completions`, matching known program names or defaulting to Security Awareness.
7. Known skills → `skill_match`.
8. Location/office/city/country, position/job title, leave balance/remaining leave, manager/reports to/reporting → `sql_query`.
9. `status` → `status_counts`.
10. `active` + count/headcount/total/how many → `active_employee_count` with `status="ACTIVE"`.
11. `department` → `department_counts`.
12. Headcount/total/how many → `headcount`.
13. **Fallback → `sql_query`.**

### `CertificationCountsAgent`

File: `agents/certifications.py`. Calls `EmployeeAnalyticsService.certification_counts_by_department()` and returns a `ToolResult` with no `QueryPlan`.

### `PolicyAgent`

File: `agents/policy.py`. Calls `PolicyService.search(question, top_k=5)`; all hits go to `retrieved`, and the first three become `PolicyCitation` objects with a 400-character excerpt.

### `ReportService`

File: `agents/tools/report.py`. Builds an `HRReport` from department headcount, employment status, expiring certifications, turnover, and three policy hits. Optionally exports via `AnalyticsExporter`.

## 7. Tool catalog

All structured operations are defined in `agents/models.py::OperationName`.

| Operation | Arguments | Data source | Result shape |
|---|---|---|---|
| `employee_lookup` | `employee_id`, `employee_number`, `email`, or `name` | `EmployeeRepository.lookup_employees` via analytics service | `EmployeeLookupResult` with one `employee` or candidate `matches`. |
| `employee_certifications` | same lookup filters | `EmployeeRepository.lookup_employees` plus certification rows | `EmployeeCertificationSummary` with per-employee count and names. |
| `sql_query` | `question` | `SqlQueryTool` | `SqlResult` with `sql`, `columns`, `rows`, `row_count`, `error`. |
| `department_counts` | none | `EmployeeRepository.department_counts` | `DepartmentCount` rows. |
| `status_counts` | none | `EmployeeRepository.status_counts` | `StatusCount` rows. |
| `active_employee_count` | `status` (default `ACTIVE`) | `EmployeeRepository.count_by_status` | `StatusHeadcountSummary` with status and count. |
| `headcount` | none | `EmployeeRepository.count_all` | `HeadcountSummary`. |
| `expiring_certifications` | `within_days` (default 90) | `EmployeeRepository.expiring_certifications` | `ExpiringCertification` rows. |
| `skill_match` | `skills` (list or string, max 10) | `EmployeeRepository.skill_matches` | `SkillMatch` rows with score. |
| `active_leave` | none | `EmployeeRepository.active_leave_count` | `ActiveLeaveSummary`. |
| `turnover` | none | `EmployeeRepository.turnover_records` | `TurnoverSummary` rows. |
| `training_completions` | `program_name` (default Security Awareness) | `EmployeeRepository.training_completions` | `TrainingCompletion` rows. |

Non-operation collectors:

| Collector | Source | Notes |
|---|---|---|
| certification counts by department | `EmployeeAnalyticsService` | Used by the two-step average-certifications flow. |
| policy retrieval | `PolicyService` + Chroma | Provides `retrieved` and `citations`. |
| report building | `ReportService` | Used by `route="report"`. |

## 8. SQL tool

File: `agents/tools/sql.py::SqlQueryTool`.

The SQL tool is an additive fallback for questions not covered by the existing tools, for example headcount by location, position, leave balances, training enrollments, or manager reporting lines.

### Planning

1. Try deterministic templates in `_template_sql`.
2. If no template matches and an LLM is available, send the question plus `SCHEMA_CATALOG` and ask for `{"sql", "explanation"}` with `max_tokens=400`.
3. Validate LLM SQL with `_validate_sql`.
4. If validation fails or no LLM is available, return `SqlResult(error="no_safe_sql_query_available")`.

### Safety rules

`_validate_sql` normalizes whitespace and then requires:

- Starts with `SELECT` or `WITH`.
- No semicolons after stripping one trailing semicolon; no `--`, `/*`, or `*/`.
- No `INTO`, `OUTFILE`, or `DUMPFILE`.
- No forbidden keywords: `ALTER`, `ATTACH`, `BEGIN`, `CALL`, `COMMIT`, `COPY`, `CREATE`, `DELETE`, `DETACH`, `DROP`, `EXEC`, `EXECUTE`, `GRANT`, `INSERT`, `MERGE`, `PRAGMA`, `REPLACE`, `REVOKE`, `ROLLBACK`, `SAVEPOINT`, `SET`, `TRUNCATE`, `UPDATE`, `VACUUM`.
- Every table after `FROM` or `JOIN` is in `ALLOWED_TABLES`.

Allowed tables: `employees`, `departments`, `positions`, `locations`, `skills`, `employee_skills`, `certifications`, `employee_certifications`, `leave_balances`, `leave_types`, `leave_requests`, `training_programs`, `training_enrollments`, `turnover_records`, `employee_status_history`.

Excluded: policy tables, audit logs, and compensation records.

Execution wraps the validated query as:

```sql
SELECT * FROM (<validated sql>) AS _sql_tool_result LIMIT <row_limit>
```

`row_limit` defaults to 100 and is clamped to 1–200.

### Deterministic templates

| Trigger | Query result |
|---|---|
| Location/office/city/country + count/headcount/breakdown | Employee count by location, city, country. |
| Position/job title + count/headcount/breakdown | Employee count by position and department. |
| Leave balance/remaining leave | Allocated, used, and remaining days by employee number, name, and leave type. |
| Enrollment/enrolled/in progress | Training enrollment status by employee and program. |
| Manager/reports to/reporting | Employee-to-manager reporting lines. |

Employee-level templates include `employee_number` because seeded names intentionally repeat.

### Example SQL question

**Question:** `How many employees are in each location?`

**Result columns:** `location`, `city`, `country`, `employee_count`.

Another useful test is: **“Show me each employee’s leave balance by leave type, including allocated, used, and remaining days.”**

## 9. Answer composer

File: `agents/composer.py::AnswerComposer`.

The composer always computes a deterministic answer first, then optionally lets the LLM rewrite it.

```mermaid
flowchart LR
    S["AgentState"] --> D["deterministic_compose"]
    D --> AVG{"Certification averages<br/>available?"}
    AVG -->|yes| A1["Build avg_certifications_per_employee rows + answer"]
    AVG -->|no| A2["deterministic_answer"]
    A2 --> OPS["Operation-specific summary<br/>_summarize_structured"]
    OPS --> POL["Append policy excerpts if retrieved"]
    POL --> DRAFT{"draft / write an email?"}
    DRAFT -->|yes| WRAP["Wrap in email template"]
    DRAFT -->|no| BASE["Plain answer"]
    A1 --> LLM{"LLM available?"}
    WRAP --> LLM
    BASE --> LLM
    LLM -->|no| FINAL["ComposeResult"]
    LLM -->|yes| REWRITE["Rewrite with grounded context<br/>truncated to 12000 chars"]
    REWRITE --> FINAL
```

Operation summaries cover every `OperationName`, including `_summarize_sql` for SQL rows. SQL summaries show the first 10 rows and first 6 columns, with `employee_number` included where relevant.

If the LLM rewrite fails, the deterministic answer is preserved and `error="llm_composition_unavailable"` is set, which surfaces as `degraded=true` in `ChatResponse`.

## 10. Example flows

### Multi-step: average certifications per department

```mermaid
sequenceDiagram
    participant U as User
    participant R as Router
    participant G as Graph
    participant D as department_counts
    participant C as certification_counts
    participant M as Composer

    U->>R: "Average certifications per employee by department?"
    R-->>G: steps = [department_counts, certification_counts]
    G->>D: force OperationName.DEPARTMENT_COUNTS
    D-->>G: headcount rows
    G->>C: collect certification counts
    C-->>G: count rows
    G->>M: state.collected has both datasets
    M-->>U: per-department averages + overall average
```

### Single-step: SQL fallback

```mermaid
sequenceDiagram
    participant U as User
    participant R as Router
    participant S as StructuredQueryAgent
    participant T as SqlQueryTool
    participant DB as DB
    participant M as Composer

    U->>R: "How many employees are in each location?"
    R-->>S: route structured, step structured
    S->>S: _rule_plan -> sql_query (no LLM needed)
    S->>T: execute(question)
    T->>T: _template_sql -> validated SELECT
    T->>DB: wrapped SELECT with LIMIT
    DB-->>T: rows
    T-->>S: SqlResult
    S-->>M: ToolResult(plan=sql_query, data=SqlResult)
    M-->>U: "Found N row(s)..."
```

## 11. Testing

Relevant tests:

- `tests/test_agents.py` — router rules, multi-collector plans, lookup extraction, SQL fallback planning, expiring-cert days, deterministic composer.
- `tests/test_repositories.py` — repository analytics, employee/certification lookups, SQL tool templates and validation.
- `tests/test_api.py` — health, auth, analytics, structured chat, multi-dataset chat, SQL fallback chat, policy citations, role enforcement, ingestion.
- `tests/test_ingestion_documents.py` — policy manifest and PDF extraction.

Run:

```bash
PYTHONPATH=. .venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/mypy
```

## 12. How to add a new tool

1. Add the operation to `agents/models.py::OperationName`.
2. Add any request/result Pydantic models to `agents/models.py` or `rel_database/schemas/`.
3. Add repository/service logic if the data is not already exposed.
4. Register a handler in `StructuredQueryAgent._handlers`.
5. Add keyword rules in `_rule_plan` and/or router hints in `agents/router.py`.
6. Add an operation summary in `agents/composer.py::_summarize_structured`.
7. Add tests in `tests/test_agents.py`, `tests/test_repositories.py`, and `tests/test_api.py` as appropriate.
8. Do not remove existing tools unless the user explicitly asks; prefer additive fallback behavior.

## 13. Opik observability

All agent executions are traced to the Opik Cloud project **`HR-agentic`** in workspace **`denis-almandoz`**. `agents/observability.py` loads `.env`, provides the `@track` wrapper, and wraps the compiled LangGraph with `track_langgraph`. Tracing is skipped under pytest and can be disabled with `OPIK_TRACK_DISABLE=true`.

```mermaid
flowchart TD
    A["chat.ask<br/>ChatService"] --> B["LangGraph<br/>graph + nodes"]
    B --> C["router.route / router.plan"]
    B --> D["structured.execute"]
    D --> E["structured.plan"]
    E --> F["llm.generate<br/>when configured"]
    D --> G["sql.plan"]
    G --> H["sql.execute"]
    B --> I["policy.search"]
    B --> J["report.build"]
    B --> K["composer.compose"]
    A --> L[("Opik Cloud<br/>HR-agentic")]
    B --> L
    F --> L
    H --> L
```

What is captured:

- API request: `chat.ask` with endpoint metadata.
- Supervisor: full LangGraph execution plus node spans (`supervisor`, `structured`, `policy`, `report`, `compose`).
- Routing: `router.route`, `router.plan`.
- Structured planning: `structured.execute`, `structured.plan`, and real LLM `generate` calls.
- Tools: `sql.plan`, `sql.execute`, `policy.search`, `report.build`.
- Composition: `composer.compose`.

A single chat request produces one trace tree in the `HR-agentic` project. Nested spans inherit the parent project context, so traces do not split across projects.

## 14. Evaluation and AgentOps

`agents/evaluation/` adds deterministic regression evaluation alongside Opik tracing. `agents/telemetry.py` defines the neutral `ExecutionObserver`/`ExecutionEvent` boundary; `HRAssistantGraph`, `StructuredQueryAgent`, and `PolicyAgent` emit sanitized node, route, and tool events without importing any scoring or reporting code. `TrajectoryCollector` turns those events into a typed trajectory, and five independent scorers evaluate answer quality and execution quality against `evals/datasets/hr_golden_dataset.json`.

Run everything with `PYTHONPATH=. uv run python -m agents.evaluation.regression_runner`; filters are `--case`, `--category`, and `--tag`. JSON reports land in `evals/results/` (gitignored) and mandatory failures produce a non-zero exit code. See [ARCHITECTURE.md](ARCHITECTURE.md#11-agent-evaluation-and-agentops) for the dataset schema, scorer semantics, fixture details, adapter strategy, and failure interpretation.
