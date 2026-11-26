# HR Agentic - repository skill

Use this file before making changes anywhere in this repository.

## What this project is

A local-first HR assistant with:

- one `SupervisorAgent` LangGraph loop: plan, collect, observe, replan, compose
- three collector agents: `StructuredQueryAgent`, `PolicyAgent`, `ReportAgent`
- one read-only SQL tool: `SqlQueryTool`
- four deployable FastAPI services and one React UI
- Azure Database for PostgreSQL, Chroma, Service Bus, Container Apps, and Static Web Apps in production

## Read these first

| File | Use it for |
|---|---|
| `AGENTS.md` | Agent ownership rules and capability checklist |
| `ARCHITECTURE.md` | Full system and data architecture |
| `SKILL.MD` | This quick start |
| `DEPLOYMENT.md` | Simple local and Azure deployment commands |
| `docs/RUN_LOCAL.md` | Detailed local runbook |
| `docs/RUN_AZURE.md` | Detailed Azure runbook |

## Service map

| Area | Skill |
|---|---|
| Chat gateway and supervisor | `services/conversation_service/SKILL.MD` |
| Employees, analytics, guarded SQL | `services/hr_data_service/SKILL.MD` |
| Policies, Chroma, ingestion state | `services/knowledge_service/SKILL.MD` |
| Document processing worker | `services/document_worker/SKILL.MD` |
| Shared contracts, brokers, health | `services/common/SKILL.MD` |
| React UI | `frontend/SKILL.MD` |

Read the relevant service skill before editing that service.

## Golden rules

1. One supervisor owns the loop. Do not add a second agent or tool for an existing operation.
2. Structured questions belong to `StructuredQueryAgent`; policies belong to `PolicyAgent`; reports belong to `ReportAgent`.
3. Certification counts are an `OperationName`, not a separate agent.
4. Deterministic templates and rules run before LLM calls. Replanning never calls an LLM.
5. `SqlQueryTool` is read-only: `SELECT`/`WITH` only, no writes, no unknown tables.
6. The composer uses only collected observations; every LLM call has a deterministic fallback.
7. Never put API keys, passwords, or `.env` into images, docs, or commits.

## Quick local run

```bash
[ -f .env ] || cp .env.example .env
docker compose up -d --build
docker compose ps
```

Seed employees on a fresh volume:

```bash
docker compose exec -T hr-data-service python - <<'PY'
import asyncio
from backend.core.config import get_settings
from rel_database.seeds.seed import seed_database
from rel_database.session import Database

async def main() -> None:
    settings = get_settings()
    database = Database(settings)
    async with database.session() as session:
        print(await seed_database(session, settings.seed_employee_count))
    await database.dispose()

asyncio.run(main())
PY
```

Start the UI in a second terminal:

```bash
cd frontend
npm install
npm run dev -- --host ::
```

Open <http://localhost:5173>.

## Quality gates

```bash
PYTHONPATH=. .venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/mypy
PYTHONPATH=. OPIK_TRACK_DISABLE=true .venv/bin/python -m agents.evaluation.regression_runner
```

Frontend:

```bash
cd frontend
npm run lint
npm run build
```

## Common change checklist

1. Add an `OperationName` in `agents/models.py`.
2. Add a result contract if needed.
3. Add repository/service logic if the data is not exposed.
4. Register a handler in `StructuredQueryAgent._handlers`.
5. Add keyword rules in `_rule_plan` and router hints if needed.
6. Add an operation summary in `agents/answer_composer_agent.py`.
7. Add tests in `tests/test_agents.py`, `tests/test_repositories.py`, `tests/test_api.py`, and `tests/test_supervisor_loop.py`.
8. Update `AGENTS.md`, this file, `DEPLOYMENT.md`, and the detailed runbook when behavior or deployment changes.
