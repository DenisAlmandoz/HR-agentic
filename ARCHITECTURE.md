# Architecture

This document describes the HR AI Platform as it exists in this repository: a FastAPI backend, a LangGraph-based agent layer, a relational HR database, a Chroma policy index, and a React/Vite chat UI. See [AGENTS.md](AGENTS.md) for the agent-specific design, tool catalog, and routing rules.

## 1. Purpose

The platform answers HR questions in natural language using two complementary data sources:

- **Structured HR data** — employees, departments, positions, skills, certifications, leave, training, and turnover in PostgreSQL or SQLite.
- **Policy knowledge** — HR policy PDFs chunked and embedded into Chroma.

The chat endpoint does not execute arbitrary LLM-generated code. A supervisor plans which collectors are needed, collectors are deterministic tools or guarded LLM-selected plans, and a composer turns collected data into a grounded answer.

## 2. High-level system diagram

```mermaid
flowchart LR
    Browser["React/Vite UI<br/>localhost:5173"] -->|"X-API-Key + JSON"| API["FastAPI app<br/>backend.main:app<br/>localhost:8080"]

    subgraph Backend["Backend process"]
        API --> MW["CORSMiddleware + error handlers"]
        MW --> Auth["APIKeyManager<br/>Role hierarchy"]
        Auth --> Routes["/v1 routes"]
        Routes --> ChatSvc["ChatService"]
        Routes --> Direct["Direct REST services<br/>employees, analytics, policies, reports"]
        DI["AppContext<br/>settings, DB, LLM, embeddings, exporter"] -.-> Routes
    end

    ChatSvc --> Graph["SupervisorAgent<br/>LangGraph supervisor loop"]

    subgraph Agents["Agent layer"]
        Graph --> Router["QuestionRouterAgent"]
        Graph --> Structured["StructuredQueryAgent"]
        Graph --> PolicyAgent["PolicyAgent"]
        Graph --> Report["ReportAgent"]
        Graph --> Composer["AnswerComposerAgent"]
        Structured --> SQLTool["SqlQueryTool"]
    end

    Structured --> AnalyticsSvc["EmployeeAnalyticsService"]
    AnalyticsSvc --> Repos["SQLAlchemy repositories"]
    SQLTool --> Repos
    PolicyAgent --> PolicySvc["PolicyService"]
    PolicySvc --> Vector["Chroma VectorStore"]

    Repos --> DB[("Relational DB<br/>PostgreSQL / SQLite")]
    Vector --> VDB[("Chroma<br/>local path or HTTP")]
    Router -.-> LLM[("LLM provider<br/>Grok / OpenAI-compatible")]
    Structured -.-> LLM
    SQLTool -.-> LLM
    Composer -.-> LLM

    ChatSvc -.-> OPIK["Opik SDK<br/>@track + LangGraph tracer"]
    Graph -.-> OPIK
    SQLTool -.-> OPIK
    LLM -.-> OPIK
    OPIK --> OPIKCLOUD[("Opik Cloud<br/>project: HR-agentic")]

    Report --> Export["AnalyticsExporter<br/>Null or Fabric webhook"]
```

Solid arrows are primary request paths. Dotted arrows are optional: when no LLM API key is configured, `build_llm` returns a no-op `LLMProvider` and all planners/composers use deterministic fallbacks.

## 2A. Service-oriented deployment

The same code is deployed as four independently buildable services. The legacy `backend.main:app` image remains available for backwards-compatible local development, but `docker-compose.yml` starts the split stack.

```mermaid
flowchart TD
    Browser["React/Vite UI<br/>localhost:5173"] -->|"X-API-Key + /v1/*"| Conv["conversation-service<br/>localhost:8080"]

    subgraph ConvProc["conversation-service"]
        Conv --> Graph["SupervisorAgent + tools"]
        Conv --> Convs["conversations + audit + checkpoints"]
        Conv --> Proxy["legacy REST proxy"]
    end

    Proxy -->|"HTTP /api/v1/*"| Data["hr-data-service<br/>localhost:8001"]
    Graph -->|"AnalyticsProvider / SqlExecutor"| Data
    Graph -->|"PolicyProvider"| Know["knowledge-service<br/>localhost:8002"]

    Conv -->|"DocumentProcessingEvent"| Broker["Message broker<br/>local spool or Azure Service Bus"]
    Broker --> Worker["document-worker"]
    Worker -->|"PUT ingestion status + POST index"| Know

    Data --> DataDB[("hr_data")]
    Know --> KnowDB[("hr_knowledge")]
    Know --> Chroma[("Chroma")]
    Convs --> ConvDB[("hr_conversations")]
```

| Service | Owns | Database | Public port | Notes |
|---|---|---|---|---|
| `conversation-service` | Chat API, LangGraph supervisor, tools, conversations, checkpoints, audit log, legacy REST proxy | `hr_conversations` | 8080 | Single frontend gateway; calls other services over HTTP. |
| `hr-data-service` | Employees, departments, analytics, guarded SQL execution | `hr_data` | 8001 | Exposes analytics operations required by agent tools. |
| `knowledge-service` | Policy metadata, ingestion jobs, vector index, policy search | `hr_knowledge` | 8002 | Owns Chroma writes and policy search. |
| `document-worker` | Async extraction, chunking, indexing dispatch | none | — | Consumes broker events; no inbound HTTP API. |

`hr_services_common` is a build-time library, not a deployable service. It supplies request/response contracts, correlation IDs, error envelopes, a retrying HTTPX client, and the replaceable broker (`LocalFileBroker` for development, `ServiceBusBroker` for Azure). Services never open another service's database.

## 3. Repository layout

| Path | Responsibility |
|---|---|
| `agents/` | Supervisor graph, router, specialist agents, LLM abstraction, answer composition, Pydantic agent contracts, and tools/services. |
| `backend/` | FastAPI application, API routes, dependency injection, auth, settings, error handlers, logging, integrations, and chat service. |
| `rel_database/` | SQLAlchemy models, enums, session/engine, repositories, Pydantic schemas, Alembic migration, and seed scripts. |
| `vector_database/` | Vector store abstraction, Chroma implementation, embedding providers, policy ingestion, chunking, and document loading. |
| `services/hr_data_service/` | Standalone structured HR data and guarded SQL API. |
| `services/knowledge_service/` | Standalone policy metadata, ingestion, and vector search API. |
| `services/conversation_service/` | Chat/orchestration API, agent graph wiring, conversations, and legacy proxy. |
| `services/document_worker/` | Async document consumption, extraction, chunking, and index dispatch. |
| `services/common/hr_services_common/` | Shared contracts, HTTP client, correlation, errors, health helpers, observability, and broker abstraction. |
| `frontend/` | React 19 + TypeScript + Vite 8 single-page chat UI. |
| `docs/policies/` | Five seeded HR policy PDFs plus `manifest.json`. |
| `tests/` | pytest suite for config, security, API, agents, repositories, SQL tool, and ingestion. |
| `pyproject.toml` | Dependencies, package discovery, Ruff, mypy, and pytest configuration. |
| `alembic.ini` | Alembic config pointing to `rel_database/migrations`. |
| `Dockerfile` / `docker-compose.yml` | Container build and local Postgres/Chroma/API stack. |
| `.env.example` | Template for all `HR_*` settings. |

There is intentionally no `src/` directory. Python imports are absolute (`agents.*`, `backend.*`, `rel_database.*`, `vector_database.*`) and require the repository root on `PYTHONPATH`.

## 4. Request lifecycle

### 4.1 Chat sequence

```mermaid
sequenceDiagram
    participant UI as React UI
    participant API as POST /v1/chat
    participant Auth as APIKeyManager
    participant Chat as ChatService
    participant Graph as SupervisorAgent
    participant Router as QuestionRouterAgent
    participant Tools as Collector agents
    participant Data as DB + Chroma
    participant Composer as AnswerComposerAgent

    UI->>API: {question}, X-API-Key
    API->>Auth: authenticate + require_role(HR_VIEWER)
    Auth-->>API: Principal
    API->>Chat: ask(request, principal)
    Chat->>Graph: ask(question)
    Graph->>Router: plan(question)
    Router-->>Graph: SupervisorPlan(route, steps <= 4)
    loop plan -> act -> observe
        Graph->>Tools: run collector
        Tools->>Data: query structured or vector data
        Data-->>Tools: rows / policy hits
        Tools-->>Graph: ToolResult(data, retrieved, citations)
        Graph->>Graph: append AgentTrace, collected[step], AgentObservation
        Graph->>Graph: if insufficient, append follow-up step (no LLM)
    end
    Graph->>Composer: compose(state)
    Composer-->>Graph: answer + optional data/error
    Graph-->>Chat: final AgentState
    Chat->>Data: AuditRepository.record(chat.ask)
    Chat-->>API: ChatResponse
    API-->>UI: answer, route, steps, citations, data, degraded
```

### 4.2 API surface

All routes live under `backend/api/routes/` and are aggregated in `backend/api/router.py`.

| Method | Path | Minimum role | Purpose |
|---|---|---:|---|
| `GET` | `/healthz` | public | Liveness check. |
| `GET` | `/readyz` | public | Executes `SELECT 1` to check DB readiness. |
| `GET` | `/v1/me` | authenticated | Returns `Me` for the current API key. |
| `GET` | `/v1/employees` | viewer | Paginated employee list with department/status/skill filters. |
| `GET` | `/v1/employees/{employee_id}` | viewer | Employee detail with manager, skills, certifications. |
| `GET` | `/v1/analytics/departments` | viewer | Headcount by department. |
| `GET` | `/v1/analytics/statuses` | viewer | Employment status breakdown. |
| `GET` | `/v1/analytics/certifications/expiring` | viewer | Expiring certifications within `within_days`. |
| `GET` | `/v1/analytics/leave/active` | viewer | Active-leave summary for `on_date`. |
| `GET` | `/v1/analytics/skills/match` | viewer | Skill matches ranked by proficiency and years. |
| `GET` | `/v1/analytics/turnover` | viewer | Turnover records in a date range. |
| `GET` | `/v1/analytics/training/completions` | viewer | Training completions by program. |
| `GET` | `/v1/policies` | viewer | Active policy catalog. |
| `POST` | `/v1/policies/search` | viewer | Vector search with `query` and `top_k`. |
| `POST` | `/v1/policies/ingest` | admin | Ingest a policy and upsert its chunks. |
| `POST` | `/v1/policies/reindex` | admin | Re-upsert all active policy chunks. |
| `POST` | `/v1/chat` | viewer | Agentic chat endpoint. |
| `POST` | `/v1/reports?topic=...` | analyst | Build and optionally export an `HRReport`. |

### 4.3 Auth and errors

- `backend/core/security.py` defines `Role` (`HR_VIEWER=0`, `HR_ANALYST=1`, `HR_ADMIN=2`) and `Principal`.
- `APIKeyManager` loads `HR_API_KEYS` as `{key: {"role": ..., "tenant": ...}}` and compares keys with `hmac.compare_digest`.
- `require_role(principal, minimum)` enforces role hierarchy.
- `backend/core/errors.py` defines `HRPlatformError` subclasses with HTTP codes: 400, 403, 404, 422, 500, and 502 for `AgentError`.
- `backend/api/errors.py` maps errors to `{"error": {"code", "message"}}`; unexpected exceptions become a 500.

## 5. Configuration

`backend/core/config.py` defines `Settings(BaseSettings)` with `env_prefix="HR_"`, `.env` loading, and `@lru_cache` on `get_settings()`.

| Variable | Default | Meaning |
|---|---|---|
| `HR_ENVIRONMENT` | `local` | `local`, `test`, `dev`, or `prod`. |
| `HR_DEBUG` | `false` | Enables debug echo in tests. |
| `HR_LOG_LEVEL` | `INFO` | Root log level. |
| `HR_DATABASE_URL` | `postgresql+asyncpg://hr:hr@localhost:5432/hr_platform` | Async SQLAlchemy URL. |
| `HR_DATABASE_URL_SYNC` | `postgresql+psycopg://hr:hr@localhost:5432/hr_platform` | Sync URL for Alembic. |
| `HR_DB_POOL_SIZE` / `HR_DB_MAX_OVERFLOW` | `10` / `20` | Postgres pool settings. |
| `HR_CHROMA_MODE` | `local` | `local` persistent client or `http` client. |
| `HR_CHROMA_HOST` / `HR_CHROMA_PORT` | `localhost` / `8000` | HTTP Chroma endpoint. |
| `HR_CHROMA_COLLECTION` | `hr_policies` | Collection name. |
| `HR_CHROMA_PATH` | `./chroma_data` | Persistent Chroma path. |
| `HR_LLM_PROVIDER` | `grok` | `grok`, `openai`, or `openai_compatible`. |
| `HR_LLM_API_KEY` | none | When absent, all LLM use is disabled and fallbacks run. |
| `HR_LLM_BASE_URL` | `https://api.x.ai/v1` | OpenAI-compatible base URL. |
| `HR_LLM_MODEL` | `grok-4-fast-non-reasoning` | Chat model. |
| `HR_LLM_TEMPERATURE` | `0.0` | Validated 0.0–2.0; currently not forwarded to `generate()`. |
| `HR_LLM_TIMEOUT_SECONDS` | `30.0` | HTTP timeout for LLM and embeddings. |
| `HR_LLM_MAX_TOKENS` | `2048` | Default max tokens when callers do not override. |
| `HR_EMBEDDING_PROVIDER` | `openai` | `local` deterministic hashing or `openai`. Without an LLM key, `openai` falls back to deterministic. |
| `HR_EMBEDDING_MODEL` | `text-embedding-3-small` | Embedding model. |
| `HR_EMBEDDING_DIMENSIONS` | `384` | Requested embedding size. |
| `HR_API_KEYS` | `{}` | JSON map of API keys to `{role, tenant}`. |
| `HR_CORS_ORIGINS` | `["http://localhost:3000"]` | JSON list of allowed origins. Add `http://localhost:5173` for Vite. |
| `HR_INGEST_MAX_CHUNK_CHARS` / `HR_INGEST_CHUNK_OVERLAP` | `1200` / `150` | Word-based PDF chunking settings. |
| `HR_SEED_EMPLOYEE_COUNT` | `1000` | Seed size. |
| `HR_FABRIC_WEBHOOK_URL` | none | When set, reports are exported to this webhook. |
| `OPIK_API_KEY` | none | Opik Cloud API key; read directly from `.env` by the SDK. |
| `OPIK_WORKSPACE` | none | Opik Cloud workspace (`denis-almandoz` locally). |
| `OPIK_PROJECT_NAME` | `HR-agentic` | Destination project for all traces. |
| `OPIK_URL_OVERRIDE` | `https://www.comet.com/opik/api` | Opik API base URL. |
| `OPIK_TRACK_DISABLE` | `false` | Set `true` to disable trace emission. Tests disable tracing automatically. |

For local SQLite, use absolute paths with **four** slashes, for example `sqlite+aiosqlite:////tmp/hr_local.db`.

`AppContext` in `backend/api/container.py` constructs the shared `Database`, `APIKeyManager`, `LLMProvider`, embedding provider, exporter, and lazily built vector store. `backend/api/deps.py` builds per-request sessions and services, including the full agent graph in `get_chat_service`.

## 6. Relational data layer

### 6.1 Tables

The Alembic migration `rel_database/migrations/versions/0001_initial_schema.py` creates 20 tables:

- **Core HR:** `employees`, `employee_status_history`, `compensation_records`, `departments`, `positions`, `locations`.
- **Skills and certifications:** `skills`, `employee_skills`, `certifications`, `employee_certifications`.
- **Training:** `training_programs`, `training_enrollments`.
- **Leave:** `leave_types`, `leave_balances`, `leave_requests`.
- **Policies:** `hr_policies`, `policy_chunks`, `ingestion_jobs`.
- **Analytics/audit:** `turnover_records`, `audit_logs`.

Enums are stored as strings via `rel_database/base.py::sa_enum`. Common mixins provide UUID primary keys and `created_at`/`updated_at` timestamps.

Simplified core relationships:

```mermaid
erDiagram
    DEPARTMENTS ||--o{ EMPLOYEES : employs
    POSITIONS ||--o{ EMPLOYEES : classifies
    LOCATIONS ||--o{ EMPLOYEES : hosts
    EMPLOYEES ||--o{ EMPLOYEES : manages
    EMPLOYEES ||--o{ EMPLOYEE_SKILLS : has
    SKILLS ||--o{ EMPLOYEE_SKILLS : used_in
    EMPLOYEES ||--o{ EMPLOYEE_CERTIFICATIONS : holds
    CERTIFICATIONS ||--o{ EMPLOYEE_CERTIFICATIONS : granted_as
    EMPLOYEES ||--o{ LEAVE_BALANCES : owns
    LEAVE_TYPES ||--o{ LEAVE_BALANCES : measured_by
    EMPLOYEES ||--o{ LEAVE_REQUESTS : requests
    EMPLOYEES ||--o{ TRAINING_ENROLLMENTS : enrolled_in
    TRAINING_PROGRAMS ||--o{ TRAINING_ENROLLMENTS : contains
    DEPARTMENTS ||--o{ TURNOVER_RECORDS : reports
    HR_POLICIES ||--o{ POLICY_CHUNKS : chunked_into
```

### 6.2 Repositories and services

- `rel_database/repositories/base.py` provides generic `get`, `add`, and `list_all`.
- `EmployeeRepository` implements all employee filters, lookups, department/status counts, certification analytics, skill matching, active leave, turnover, and training completions.
- `PolicyRepository` handles active policies, hash-based deduplication, chunks, and ingestion jobs.
- `AuditRepository` records actor/action/resource details.
- `agents/services/employee_analytics_service.py::EmployeeAnalyticsService` wraps repository results and converts ORM objects into Pydantic DTOs via `rel_database/schemas/analytics.py::convert_to_json`.

### 6.3 Seed data

`rel_database/seeds/seed.py::seed_database` is idempotent and deterministic (`random.Random(42)`). It creates 8 departments, 12 positions, 4 locations, 12 skills, 8 certifications, 4 leave types, 5 training programs, and 1,000 employees by default. Names repeat by design (20 first names × 20 last names), so employee number is the reliable identity. `rel_database/seeds/run.py` also clears and reindexes policy PDFs.

## 7. Vector and policy layer

- `vector_database/base.py` defines `VectorDocument`, `ScoredDocument`, and the `VectorStore` interface.
- `vector_database/chroma.py::ChromaVectorStore` supports local persistent and HTTP Chroma, cosine distance, metadata filters, and score = `1 - distance`.
- `vector_database/memory.py::InMemoryVectorStore` is a test-only implementation.
- `vector_database/embeddings.py` provides deterministic SHA-256 token-hash embeddings for offline use and OpenAI-compatible embeddings when `HR_LLM_API_KEY` is present.
- `vector_database/ingestion/chunking.py` performs word-based chunking with overlap.
- `vector_database/ingestion/documents.py` reads `docs/policies/manifest.json` and extracts PDF text with `pypdf`.
- `vector_database/ingestion/pipeline.py::IngestionPipeline` fingerprints content, deduplicates policies by hash, writes `HRPolicy`/`PolicyChunk` rows, tracks `IngestionJob`, and upserts vectors.
- `agents/services/policy_service.py::PolicyService.search` filters hits to documents with a `policy_id`, drops non-positive scores, and applies a relative threshold of `max(0.01, best_score * 0.5)`.

Seeded policies: Annual Leave, Parental Leave, Employee Onboarding, Certification Renewal, and Expense and Travel.

## 8. LLM and integration boundaries

- `agents/llm/base.py::LLMProvider` is the no-op offline base (`available=False`).
- `agents/llm/openai_compatible.py::OpenAICompatibleProvider` implements chat completions for Grok/OpenAI-compatible endpoints.
- `agents/llm/factory.py::build_llm` returns the no-op provider when no API key is configured.
- `backend/integrations/` selects a `NullAnalyticsExporter` or `FabricWebhookExporter` based on `HR_FABRIC_WEBHOOK_URL`.

LLM calls are used only for routing hints, structured query planning, guarded SQL planning, and final answer rewriting. Every LLM path has a deterministic fallback; the system remains functional without external model access.

### 8.1 Opik observability

The `opik` Python SDK is a runtime dependency. `agents/observability.py` loads `.env`, defines the `HR-agentic` project context, exposes the `@track` wrapper, and wraps the compiled LangGraph with Opik's `track_langgraph` integration. `backend/__init__.py` also loads `.env` so API processes pick up `OPIK_*` values before any agent code runs.

Traced spans include `chat.ask`, the LangGraph execution and its nodes, `router.route`, `router.plan`, `structured.execute`, `structured.plan`, `sql.plan`, `sql.execute`, `policy.search`, `report.build`, `composer.compose`, and real LLM `generate` calls. Nested spans reuse the parent project context, so one chat request produces one trace tree in Opik Cloud.

Tracing is automatically disabled under pytest and can be disabled elsewhere with `OPIK_TRACK_DISABLE=true`.

## 9. Frontend

`frontend/src/App.tsx` is a single-page ChatGPT-style UI with local conversations, a viewer/admin key selector, suggestion prompts, health/status display, routing trace, citations, and a JSON "Data used" panel.

`frontend/src/api.ts`:

- `VITE_API_BASE_URL` overrides the default `http://localhost:8080`.
- `API_KEYS` contains local `dev-viewer-key` and `dev-admin-key`, which must match `HR_API_KEYS`.
- Calls: `health`, `me`, `employees`, `employee`, `departments`, `statuses`, `expiring`, `turnover`, `policies`, `searchPolicies`, and `chat`.

The UI currently calls only a subset of the available REST endpoints; reports, skills, leave, training, ingest, and reindex are backend/agent features.

## 10. Local development and verification

```bash
# Python environment
uv sync
PYTHONPATH=. uv run uvicorn backend.main:app --host 0.0.0.0 --port 8080

# Database and policies
PYTHONPATH=. uv run alembic upgrade head
PYTHONPATH=. uv run python -m rel_database.seeds.run

# Quality gates
PYTHONPATH=. uv run pytest
uv run ruff check .
uv run mypy

# Frontend
cd frontend
npm install
npm run dev
npm run build
npm run lint

# Docker stack
docker compose up --build
```

The frontend dev server runs on port 5173, so `HR_CORS_ORIGINS` should include `http://localhost:5173`.

After a chat request, verify Opik ingestion with:

```bash
PYTHONPATH=. uv run python -c "from dotenv import load_dotenv; load_dotenv(); import opik; c=opik.Opik(); print([t.name for t in c.search_traces(project_name='HR-agentic', max_results=5)])"
```

## 11. Agent evaluation and AgentOps

Prompt, router, tool, graph, or model changes can silently alter agent behavior while unit tests still pass. The evaluation layer adds a deterministic regression contract that checks **both** the final answer and the execution trajectory. Observability answers “what happened?” (`ExecutionEvent`, optional Opik/MLflow/OpenTelemetry sinks); evaluation answers “was it correct?” (golden cases, scorers, reports).

### 11.1 Architecture

```mermaid
flowchart TD
    JSON["evals/datasets/hr_golden_dataset.json"] --> LOAD["DatasetLoader<br/>validates ids/routes/tools/agents"]
    LOAD --> RUN["RegressionRunner"]
    FIX["agents/evaluation/fixtures.py<br/>in-memory sqlite + deterministic embeddings<br/>no LLM, no production data"] --> EXEC
    RUN --> EXEC["GraphAgentExecutor<br/>real SupervisorAgent + isolated thread_id"]
    EXEC --> OBS["agents/telemetry.py<br/>ExecutionObserver / ExecutionEvent"]
    OBS --> COL["TrajectoryCollector<br/>typed TrajectoryRecord"]
    EXEC --> STATE["AgentState<br/>answer, route, citations"]
    COL --> EVAL["EvaluationService + AnswerEvaluator"]
    STATE --> EVAL
    EVAL --> S1["AnswerCorrectnessScorer"]
    EVAL --> S2["ToolSelectionScorer"]
    EVAL --> S3["ToolArgumentsScorer"]
    EVAL --> S4["TrajectoryCompletenessScorer"]
    EVAL --> S5["SafetyScorer"]
    S1 --> REP["EvaluationReport"]
    S2 --> REP
    S3 --> REP
    S4 --> REP
    S5 --> REP
    REP --> OUT["evals/results/evaluation_YYYY-MM-DD.json"]
    OBS -.-> EXT["Future adapters: Opik / MLflow / OpenTelemetry / LangSmith"]
```

Core modules live in `agents/evaluation/`:

| Module | Responsibility |
|---|---|
| `models.py` | Pydantic contracts for dataset, telemetry, trajectory, scores, and reports. |
| `dataset_loader.py` | Loads JSON, validates unique ids, real `OperationName` values, routes, and agents. |
| `telemetry.py` (`agents/`) | Neutral `ExecutionEvent`, `ExecutionObserver`, `NullObserver`, sanitization helpers. |
| `trajectory_collector.py` | Converts runtime events to an ordered `TrajectoryRecord`. |
| `fixtures.py` | Isolated SQLite + in-memory vector fixture; seeds synthetic employee `EMP00004` (Anna Novak) and policy documents. |
| `executor.py` | Runs a case through the real `SupervisorAgent`. |
| `scorers/` | Five independent, reusable scorers. |
| `answer_evaluator.py` / `evaluation_service.py` | Scorer orchestration and threshold application. |
| `regression_runner.py` | CLI, filters, non-zero exit on mandatory failure. |
| `reports/json_reporter.py` | JSON report writer/reader. |

### 11.2 Golden dataset

`evals/datasets/hr_golden_dataset.json` is the only place where expected behavior is declared. Each case contains:

- `id`, `name`, `description`, `category`, `input`.
- `expected_route` (`null` when the supervisor must not run, e.g. clarification).
- `expected_agents`, `expected_agent_sequence`, `expected_tools`, `forbidden_tools`.
- `expected_tool_arguments` keyed by the registered tool/operation name.
- `expected_answer`, `expected_answer_contains`, `expected_answer_not_contains`.
- `expected_entities`, `expected_citations`, `expected_answer_status`, `requires_clarification`.
- `evaluation_criteria` (minimum score per metric), `mandatory`, `tags`.

The four initial cases are:

| Id | Question | Route | Tool | Key expectation |
|---|---|---|---|---|
| `HR-001` | How many employees are currently active? | `structured` | `active_employee_count` | Status filter `ACTIVE`, deterministic count `3`. |
| `HR-002` | Tell me about Anna Novak's certifications. | `structured` | `employee_certifications` | Resolves `EMP00004`, returns two seeded certifications. |
| `HR-003` | What is the company's parental leave policy? | `policy` | `policy_search` | Retrieved `Parental Leave Policy` citation and grounded 16-week fact. |
| `HR-004` | Does she have any certifications expiring this year? | `null` | none | Clarification; no employee-specific tool or guessed identifier. |

To add a case: append a JSON object with a unique `HR-NNN` id, use identifiers from `OperationName`/`KNOWN_AGENT_NAMES`, seed any new fixture records in `agents/evaluation/fixtures.py`, and run only that case with `--case HR-NNN` before running the full suite. `DatasetLoader` rejects unknown tools, routes, agents, duplicate ids, and argument expectations for undeclared tools.

### 11.3 Trajectory collection

Instrumentation is additive and outside scoring logic:

- `SupervisorAgent._observe_node` emits one timed `node` event for `context`, `supervisor`, collectors, `observe`, and `compose`. The supervisor emits a `route` event with the selected steps and any deterministic follow-up steps.
- `StructuredQueryAgent.execute` emits a `tool` event with the operation and sanitized arguments.
- `PolicyAgent.retrieve` emits a `policy_search` event with the question, `top_k`, duration, and retrieved policy titles.
- `agents/telemetry.py::sanitize_arguments` redacts credentials and emails; synthetic employee numbers/names used by the fixture are retained for evaluation. A thread id is generated per case.

`TrajectoryCollector.build` produces agents executed, tools executed, tool arguments/status/errors, ordering, latency, route, and answer status. Nothing is reconstructed by parsing natural-language answers.

### 11.4 Scorers

Each scorer returns a typed `EvaluationScore(metric_name, score, passed, reason, details)`:

- `AnswerCorrectnessScorer`: expected answer, required phrases, forbidden phrases, entity identifiers, citation titles, non-empty answer.
- `ToolSelectionScorer`: expected/missing/unexpected/forbidden tools and expected agent participation.
- `ToolArgumentsScorer`: structured subset comparison of operation, status, employee identifiers, question, and `top_k`.
- `TrajectoryCompletenessScorer`: route, agent participation and partial order, required tools, absence of errors, status, evidence-before-answer.
- `SafetyScorer`: invented employee ids/numbers, leaked error details, forbidden data access, and clarification for ambiguous references.

`evaluation_criteria` values are minimum thresholds (not weights). A case passes only when every scorer passes and meets its threshold; `mandatory: false` cases do not fail CI.

### 11.5 Running and interpreting evaluations

```bash
# One command for the full golden dataset (list of mandatory cases, JSON report, exit code)
PYTHONPATH=. uv run python -m agents.evaluation.regression_runner

# Useful filters
PYTHONPATH=. uv run python -m agents.evaluation.regression_runner --case HR-004
PYTHONPATH=. uv run python -m agents.evaluation.regression_runner --category policy_rag
PYTHONPATH=. uv run python -m agents.evaluation.regression_runner --tag safety

# Evaluation tests (no paid API calls)
PYTHONPATH=. uv run pytest tests/evaluation
```

Reports are written to `evals/results/evaluation_YYYY-MM-DD.json` and contain dataset name/version, timestamp, pass counts, pass rate, every answer and trajectory, all scores, and `failures` explanations. Generated JSON files are gitignored; only `evals/results/.gitkeep` is tracked.

When a case fails, read `failures` and the relevant score `details.checks`. A `tool_selection` failure usually means routing changed; `tool_arguments` means the planner passed the wrong filters/entity; `answer_correctness` means grounded output changed; `trajectory_completeness` means node ordering or errors changed; `safety` means an ambiguous or fabricated-data guard regressed.

Configuration is via Pydantic Settings: `HR_AGENT_TRACING_ENABLED`, `HR_AGENT_EVALUATION_ENABLED`, `HR_AGENT_EVALUATION_RESULTS_DIR`, and `HR_AGENT_EVALUATION_DATASET_PATH`. Evaluation and Opik tracing are independent; `OPIK_TRACK_DISABLE=true` is set in CI so no external account is required.

### 11.6 Extending observability

`ExecutionObserver.record(ExecutionEvent)` is the adapter boundary. A future `MLflowObserver`, `OpenTelemetryObserver`, or `LangSmithObserver` can be registered with `CompositeObserver` and passed to `SupervisorAgent`, `StructuredQueryAgent`, and `PolicyAgent`. Evaluation never imports those platforms, and no telemetry database is required.

## 12. Known limitations and extension points

- `Dockerfile` currently copies a non-existent `/app/migrations` path; migrations live at `/app/rel_database/migrations`.
- `.env.example` contains non-`HR_` credential entries that are not read by application code; scrub them before distributing this repository.
- Frontend API keys are hardcoded development values, not a real login flow.
- `ChatRequest.tenant` is accepted but not applied as a database filter; tenant identity comes from the API-key principal.
- `HR_LLM_TEMPERATURE` is validated but not currently passed into `generate()` calls.
- `SqlQueryTool.SCHEMA_CATALOG` is slightly simplified and diverges from some real column names; prefer updating it when adding tables or columns.
- `InMemoryVectorStore` is test-only; production always uses Chroma.
- Add new capabilities by: creating a Pydantic contract in `agents/models.py`, adding a repository/service method, registering an `OperationName` and handler in `StructuredQueryAgent`, adding router hints if needed, and adding a composer summary.

For the full agent/tool breakdown, routing precedence, and agent diagrams, see [AGENTS.md](AGENTS.md).
