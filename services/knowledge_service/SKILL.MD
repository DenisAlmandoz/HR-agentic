# Knowledge service skill

Use this file when editing `services/knowledge_service/`.

## Owns

Policy metadata, ingestion jobs, Chroma vector writes, and semantic policy search.

It does not own HR data, conversations, or document processing itself.

## Endpoints

Routes are mounted at both `/api/v1` and `/v1`:

- `POST /knowledge/search`
- `POST /knowledge/chunks`
- `POST /knowledge/index`
- `DELETE /knowledge/{document_id}`
- `GET /knowledge`
- `GET /knowledge/ingestions/{document_id}`
- `PUT /knowledge/ingestions/{document_id}`
- `POST /knowledge/reindex`
- `POST /policies/search`
- health: `/api/v1/health`, `/healthz`, `/api/v1/ready`, `/readyz`

## Important files

| File | Role |
|---|---|
| `app/main.py` | App factory, health/readiness |
| `app/api/routes.py` | Knowledge and policy routes |
| `app/core/container.py` | DB, API keys, embeddings, lazy vector store |
| `app/services/knowledge.py` | Search, index, delete, reindex, ingestion status |
| `migrations/versions/` | `hr_policies`, `policy_chunks`, `ingestion_jobs` |
| `../../vector_database/` | Chroma/local vector-store adapters |

## Environment

- `HR_DATABASE_URL`, `HR_DATABASE_URL_SYNC` for `hr_knowledge`
- `HR_CHROMA_MODE=local|http`
- `HR_CHROMA_HOST`, `HR_CHROMA_PORT=8000`
- `HR_CHROMA_COLLECTION=hr_policies`, `HR_CHROMA_PATH=./chroma_data`
- `HR_LLM_API_KEY`, `HR_EMBEDDING_PROVIDER`, `HR_EMBEDDING_MODEL`, `HR_EMBEDDING_DIMENSIONS=384`
- `HR_INGEST_MAX_CHUNK_CHARS=1200`, `HR_INGEST_CHUNK_OVERLAP=150`
- `HR_API_KEYS`

## Local commands

```bash
docker compose up -d --build
docker compose logs -f knowledge-service

curl -fsS -H 'X-API-Key: dev-viewer-key' \
  'http://localhost:8080/v1/policies/search?query=annual%20leave&top_k=2'
```

Seed policies through the conversation gateway as shown in `../../docs/RUN_LOCAL.md`.

## Azure notes

- Internal Container Apps ingress, target port `8000`.
- Use Azure Database for PostgreSQL Flexible Server database `hr_knowledge`.
- Chroma runs as an internal container app with `IS_PERSISTENT=TRUE` and Azure Files mounted at `/data`.
- Set `HR_CHROMA_MODE=http`, `HR_CHROMA_HOST=<chroma-app-host>`, `HR_CHROMA_PORT=8000`.
- Keep Chroma at one replica unless moving to a shared multi-node vector store.
- Image command should run `alembic upgrade head` before uvicorn.

## Gotchas

- Keep deterministic embeddings as fallback when no LLM key is configured.
- Ingestion status is the source of truth for the worker; do not mark `completed` before indexing succeeds.
- Never bake `.env` or PDF content into an image.
- See `../../SKILL.MD`, `../../DEPLOYMENT.md`, and `../../ARCHITECTURE.md`.
