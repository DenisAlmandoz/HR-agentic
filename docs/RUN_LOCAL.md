# Run locally

This runbook starts the split FastAPI stack, Chroma, Postgres, and the React UI on your machine.

## Prerequisites

- Docker Desktop with the daemon running
- Node.js and npm (for the UI)
- `uv` (only for tests/quality gates)
- Free ports: `5173`, `5432`, `8000`, `8001`, `8002`, `8080`

## 1. Configure the environment

If you do not already have a `.env` file, create one from the example:

```bash
[ -f .env ] || cp .env.example .env
```

The default local API keys are `dev-admin-key` (`hr_admin`) and `dev-viewer-key` (`hr_viewer`). They must match `HR_API_KEYS`.

## 2. Start the backend stack

```bash
docker compose up -d --build
docker compose ps
```

Wait until `postgres`, `chroma`, `hr-data-service`, `knowledge-service`, and `conversation-service` are all `healthy`. The `document-worker` has no healthcheck but should be `Up`.

Service URLs:

| Service | URL |
|---|---|
| Chat/API gateway | http://localhost:8080 |
| HR data service | http://localhost:8001 |
| Knowledge service | http://localhost:8002 |
| Chroma | http://localhost:8000 |
| Postgres | localhost:5432 |

If a previous run left stale containers attached to an old Docker network, recreate them (named volumes are kept):

```bash
docker compose down
docker compose up -d
```

## 3. Seed data on a fresh volume

Compose runs `alembic upgrade head` automatically, but it does **not** seed employees or policies. The commands below are idempotent and safe to rerun.

### Employees and HR analytics data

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

Expected output: `1000`.

### Policy PDFs

The document worker reads PDFs from `/app/docs/policies` inside its container, so the `file:///docs/policies/...` URI below is intentional.

```bash
python3 - <<'PY'
import json
import time
import urllib.request
from pathlib import Path

base = "http://localhost:8080"
headers = {"X-API-Key": "dev-admin-key", "Content-Type": "application/json"}
manifest = json.loads(Path("docs/policies/manifest.json").read_text())

for item in manifest:
    document_id = Path(item["file"]).stem
    payload = {
        "title": item["title"],
        "category": item["category"],
        "version": item["version"],
        "effective_date": item["effective_date"],
        "source_uri": f"file:///docs/policies/{item['file']}",
        "content": "",
        "document_id": document_id,
    }
    request = urllib.request.Request(
        f"{base}/api/v1/policies/ingest",
        data=json.dumps(payload).encode(),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        print(response.read().decode())

for item in manifest:
    document_id = Path(item["file"]).stem
    for _ in range(60):
        request = urllib.request.Request(
            f"{base}/v1/knowledge/ingestions/{document_id}",
            headers={"X-API-Key": "dev-admin-key"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            status = json.loads(response.read())
        if status["status"] in {"completed", "failed"}:
            print(document_id, status)
            break
        time.sleep(1)
    else:
        print(document_id, "timed out", status)
PY
```

All five documents should report `completed` with `chunks: 1`.

## 4. Start the UI

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The UI defaults to `http://localhost:8080`; override with `VITE_API_BASE_URL` if needed.

## 5. Smoke tests

```bash
curl -fsS http://localhost:8080/api/v1/health
curl -fsS http://localhost:8080/api/v1/ready
curl -fsS -H 'X-API-Key: dev-admin-key' http://localhost:8080/api/v1/me
curl -fsS -H 'X-API-Key: dev-admin-key' http://localhost:8080/api/v1/analytics/headcount
curl -fsS -H 'X-API-Key: dev-admin-key' http://localhost:8080/api/v1/policies

curl -fsS -X POST http://localhost:8080/api/v1/chat \
  -H 'X-API-Key: dev-admin-key' \
  -H 'Content-Type: application/json' \
  -d '{"question": "How many employees are active?"}'
```

A healthy response includes `"degraded": false`, a route, an answer, and a non-empty `steps` list.

## 6. Useful commands

```bash
docker compose logs -f conversation-service
docker compose logs -f document-worker
docker compose restart conversation-service
docker compose down
docker compose down -v   # deletes database and Chroma volumes
```

Quality gates:

```bash
uv sync --frozen --group dev
OPIK_TRACK_DISABLE=true uv run python -m pytest tests/evaluation
OPIK_TRACK_DISABLE=true uv run python -m agents.evaluation.regression_runner
uv run ruff check .
uv run mypy
```
