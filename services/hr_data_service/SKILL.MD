# HR data service skill

Use this file when editing `services/hr_data_service/`.

## Owns

Relational HR data and authorized data APIs:

- employees, departments, certifications, skills, leave, turnover, training
- analytics summaries
- guarded SQL execution

It does not own policies, vector search, conversations, or reports.

## Endpoints

Routes are mounted at both `/api/v1` and `/v1`:

- `GET /employees`, `GET /employees/{employee_id}`
- `POST /employees/lookup`, `POST /employees/certifications`
- `GET /departments`
- `GET /analytics/departments`, `GET /analytics/statuses`
- `GET /analytics/certifications/expiring`, `GET /analytics/certifications/counts`
- `GET /analytics/headcount`, `GET /analytics/status-count`
- `GET /analytics/leave/active`, `GET /analytics/skills/match`
- `GET /analytics/turnover`, `GET /analytics/training/completions`
- `POST /analytics/sql`
- health: `/api/v1/health`, `/healthz`, `/api/v1/ready`, `/readyz`

## Important files

| File | Role |
|---|---|
| `app/main.py` | App factory, CORS, router mounting, readiness |
| `app/api/routes.py` | All HR data routes |
| `app/api/deps.py` | API-key principal, DB session, analytics service, SQL executor |
| `app/core/container.py` | Owns `Database` and `APIKeyManager` |
| `app/services/sql.py` | Revalidates SQL and wraps it with a row limit |
| `migrations/versions/` | HR schema and analytics tables |
| `../../rel_database/seeds/seed.py` | Idempotent employee seed |

## Environment

- `HR_DATABASE_URL` asyncpg URL for `hr_data`
- `HR_DATABASE_URL_SYNC` psycopg URL for `hr_data`
- `HR_DB_POOL_SIZE=10`, `HR_DB_MAX_OVERFLOW=20`
- `HR_API_KEYS`
- `HR_SERVICE_NAME=hr-data-service`

## Local commands

```bash
docker compose up -d --build
docker compose logs -f hr-data-service

curl -fsS -H 'X-API-Key: dev-viewer-key' \
  http://localhost:8001/api/v1/analytics/headcount
```

Seed employees:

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

## Azure notes

- Internal Container Apps ingress, target port `8000`.
- Use Azure Database for PostgreSQL Flexible Server database `hr_data`.
- Use `sslmode=require` in both connection strings.
- Image command should run `alembic upgrade head` before uvicorn.
- Horizontally scalable; stateless apart from Postgres.

## Gotchas

- SQL is validated twice: once in `agents/tools/sql_query_tool.py`, once in `app/services/sql.py`.
- Only allow `SELECT`/`WITH`, no semicolons, comments, write keywords, or unknown tables.
- Add new data shapes as an `OperationName` in the agent layer before adding a new endpoint.
- See `../../SKILL.MD`, `../../DEPLOYMENT.md`, and `../../AGENTS.md`.
