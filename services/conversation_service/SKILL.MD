# Conversation service skill

Use this file when editing `services/conversation_service/`.

## Owns

The public chat/orchestration API:

- `SupervisorAgent` graph: context, supervisor, collectors, observe, compose
- chat and streaming chat
- conversation sessions, messages, checkpoints, and audit records
- legacy REST proxy routes to HR data and knowledge services
- document-ingestion event publishing
- report creation and export

It does not own HR tables, policy chunks, or the vector store.

## Endpoints

Routes are mounted at both `/api/v1` and `/v1`:

- `POST /chat`, `POST /chat/stream`
- `GET /me`
- `POST|GET /conversations`, `GET|DELETE /conversations/{session_id}`
- `GET /conversations/{session_id}/messages`
- `POST /reports`
- proxy: `GET /departments`, `GET /employees`, `GET /employees/{employee_id}`, `GET /analytics/{path:path}`
- proxy: `GET /policies`, `POST /policies/search`, `POST /policies/ingest`, `POST /policies/reindex`
- `GET /v1/knowledge/ingestions/{document_id}` only, no `/api/v1` alias
- health: `/api/v1/health`, `/healthz`, `/api/v1/ready`, `/readyz`

Readiness checks the conversation database plus HR data and knowledge health.

## Important files

| File | Role |
|---|---|
| `app/main.py` | App factory, CORS, router mounting, health/readiness |
| `app/api/routes.py` | All HTTP routes |
| `app/core/container.py` | DB split, API keys, LLM/exporter, HTTP clients, broker |
| `app/services/chat.py` | `ChatService` and `SupervisorAgent` graph |
| `app/services/ingestion.py` | Publishes `DocumentProcessingEvent` |
| `app/clients/hr_data.py` | HR data HTTP adapter |
| `app/clients/knowledge.py` | Knowledge HTTP adapter |
| `migrations/versions/` | Conversation, audit, and checkpoint schema |

## Environment

Key variables from `backend/core/config.py`:

- `HR_DATABASE_URL`, `HR_DATABASE_URL_SYNC`
- `HR_CONVERSATION_DATABASE_URL`, `HR_CHECKPOINT_DATABASE_URL`
- `HR_HR_DATA_SERVICE_URL`, `HR_KNOWLEDGE_SERVICE_URL`
- `HR_DOCUMENT_BROKER=local|service_bus`
- `HR_DOCUMENT_SERVICE_BUS_CONNECTION_STRING`, `HR_DOCUMENT_SERVICE_BUS_QUEUE=document-ingestion`
- `HR_API_KEYS`, `HR_CORS_ORIGINS`
- `HR_LLM_PROVIDER`, `HR_LLM_BASE_URL`, `HR_LLM_MODEL`, `HR_LLM_API_KEY`
- `OPIK_TRACK_DISABLE`, `OPIK_API_KEY`, `OPIK_WORKSPACE`, `OPIK_PROJECT_NAME`

## Local commands

```bash
docker compose up -d --build
docker compose logs -f conversation-service
docker compose restart conversation-service

curl -fsS http://localhost:8080/api/v1/health
curl -fsS http://localhost:8080/api/v1/ready
curl -fsS -X POST http://localhost:8080/v1/chat \
  -H 'X-API-Key: dev-viewer-key' \
  -H 'Content-Type: application/json' \
  -d '{"question": "How many employees are active?"}'
```

## Azure notes

- External Container Apps ingress, target port `8000`.
- Use database `hr_conversations`.
- Set `HR_DOCUMENT_BROKER=service_bus`.
- The Service Bus prefix here is `HR_DOCUMENT_SERVICE_BUS_*`; the worker uses `HR_WORKER_SERVICE_BUS_*`.
- Add `HR_CORS_ORIGINS=https://<static-web-app-host>` after the UI is deployed.
- The image starts with uvicorn only; run `alembic upgrade head` as part of the container command.

## Gotchas

- The composer must stay grounded in collector observations. Do not bypass the supervisor in a route.
- Replanning is deterministic and capped at `MAX_REPLANS=2`, `MAX_STEPS=6`.
- If the LLM rewrite fails, keep the deterministic answer and report `degraded=true`.
- See `../../SKILL.MD`, `../../DEPLOYMENT.md`, and `../../ARCHITECTURE.md`.
