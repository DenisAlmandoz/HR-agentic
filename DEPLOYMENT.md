# Deployment - very simple step-by-step

This file is the easiest copy/paste guide. Run **one command at a time**, in order.

For more detail, read `docs/RUN_LOCAL.md` and `docs/RUN_AZURE.md`.

---

# Part 1 - Run locally with Docker

## Step 1 - Open a terminal in the project folder

The folder must contain `docker-compose.yml`.

Check the tools:

```bash
docker --version
docker compose version
node --version
npm --version
```

## Step 2 - Create your local environment file

```bash
[ -f .env ] || cp .env.example .env
```

## Step 3 - Start all backend containers

```bash
docker compose up -d --build
```

## Step 4 - Check that everything started

```bash
docker compose ps
```

You should see these services:

- `chroma` healthy
- `conversation-service` healthy
- `document-worker` Up
- `hr-data-service` healthy
- `knowledge-service` healthy
- `postgres` healthy

## Step 5 - Seed 1000 employees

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

## Step 6 - Seed the five policy PDFs

Set local variables:

```bash
export LOCAL_GATEWAY=http://localhost:8080
export ADMIN_KEY=dev-admin-key
```

Run the seeding script:

```bash
python3 - <<'PY'
import json
import os
import time
import urllib.request
from pathlib import Path

base = os.environ["LOCAL_GATEWAY"]
headers = {
    "X-API-Key": os.environ["ADMIN_KEY"],
    "Content-Type": "application/json",
}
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
            headers={"X-API-Key": os.environ["ADMIN_KEY"]},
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

All five documents should report `completed`.

## Step 7 - Start the UI

Open a **second terminal** in the same project folder:

```bash
cd frontend
npm install
npm run dev -- --host ::
```

## Step 8 - Open the app

Open this URL in your browser:

```text
http://localhost:5173
```

Use `dev-viewer-key` for normal use and `dev-admin-key` for admin actions.

## Step 9 - Smoke test the API

```bash
curl -fsS http://localhost:8080/api/v1/health
curl -fsS http://localhost:8080/api/v1/ready
curl -fsS -H 'X-API-Key: dev-admin-key' http://localhost:8080/api/v1/analytics/headcount
curl -fsS -X POST http://localhost:8080/v1/chat \
  -H 'X-API-Key: dev-viewer-key' \
  -H 'Content-Type: application/json' \
  -d '{"question": "How many employees are active?"}'
```

## Step 10 - Useful local commands

```bash
docker compose logs -f conversation-service
docker compose logs -f document-worker
docker compose restart conversation-service
docker compose down
```

To delete local database and Chroma data too:

```bash
docker compose down -v
```

---

# Part 2 - Deploy to Azure, very simple

This uses:

- Azure Container Registry for images
- Azure Container Apps for backend services and Chroma
- Azure Database for PostgreSQL Flexible Server
- Azure Service Bus for document ingestion
- Azure Files for Chroma data
- Azure Static Web Apps for the UI

## Step 1 - Install/check tools

```bash
az --version
docker --version
node --version
npm --version
```

Log in:

```bash
az login
```

## Step 2 - Set your names and keys

Replace only the values in `<...>`.

Use a registry name with lowercase letters and numbers only, no hyphens.

```bash
export SUBSCRIPTION_ID="<paste-your-subscription-id>"
export RG=hr-agentic-rg
export LOCATION=westeurope
export ACR="<unique-lowercase-registry-name>"
export ENV=hr-agentic-env
export PG=hr-agentic-pg
export SB=hr-agentic-bus
export STORAGE=hragenticst$(date +%s)
export UI_NAME="<unique-lowercase-static-app-name>"
export ADMIN_KEY="<choose-a-long-admin-key>"
export VIEWER_KEY="<choose-a-long-viewer-key>"
export PG_PASSWORD="ChangeMe123456789"
```

Use letters and numbers for `PG_PASSWORD` in this walkthrough so connection strings do not need URL encoding. Use a stronger password in real projects.

Select the subscription:

```bash
az account set --subscription "$SUBSCRIPTION_ID"
```

## Step 3 - Create the resource group and registry

```bash
az group create -n "$RG" -l "$LOCATION"
az acr create -n "$ACR" -g "$RG" --sku Basic
az acr login -n "$ACR"
```

Get registry credentials for Container Apps:

```bash
export ACR_USER=$(az acr credential show -n "$ACR" --query username -o tsv)
export ACR_PASS=$(az acr credential show -n "$ACR" --query 'passwords[0].value' -o tsv)
```

## Step 4 - Add the Azure Service Bus package

This is required before building images:

```bash
uv add azure-servicebus
uv lock
```

## Step 5 - Build and push the four backend images

```bash
export TAG=$(date +%Y%m%d%H%M%S)
```

```bash
for SERVICE in hr_data_service knowledge_service conversation_service document_worker; do
  IMAGE="$ACR.azurecr.io/$SERVICE:$TAG"
  docker build -f "services/$SERVICE/Dockerfile" -t "$IMAGE" .
  docker push "$IMAGE"
done
```

## Step 6 - Create PostgreSQL

```bash
az postgres flexible-server create \
  -g "$RG" -l "$LOCATION" -n "$PG" \
  -u hradmin -p "$PG_PASSWORD" \
  --sku-name Standard_B2s --storage-size 32 --version 16
```

Create the three databases:

```bash
for DB in hr_data hr_knowledge hr_conversations; do
  az postgres flexible-server db create -g "$RG" -s "$PG" -d "$DB"
done
```

Allow Azure services:

```bash
az postgres flexible-server firewall-rule create \
  -g "$RG" -n "$PG" -r AllowAzureServices \
  --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0
```

Get the host:

```bash
export PG_HOST=$(az postgres flexible-server show -g "$RG" -n "$PG" \
  --query fullyQualifiedDomainName -o tsv)
```

Create connection strings:

```bash
export DATA_DB_URL="postgresql+asyncpg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_data?sslmode=require"
export DATA_DB_URL_SYNC="postgresql+psycopg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_data?sslmode=require"
export KNOWLEDGE_DB_URL="postgresql+asyncpg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_knowledge?sslmode=require"
export KNOWLEDGE_DB_URL_SYNC="postgresql+psycopg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_knowledge?sslmode=require"
export CONVERSATION_DB_URL="postgresql+asyncpg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_conversations?sslmode=require"
export CONVERSATION_DB_URL_SYNC="postgresql+psycopg://hradmin:$PG_PASSWORD@$PG_HOST:5432/hr_conversations?sslmode=require"
```

Create the API key map:

```bash
export API_KEYS_JSON="{\"$ADMIN_KEY\":{\"role\":\"hr_admin\",\"tenant\":\"default\"},\"$VIEWER_KEY\":{\"role\":\"hr_viewer\",\"tenant\":\"default\"}}"
```

## Step 7 - Create Service Bus

```bash
az servicebus namespace create -g "$RG" -n "$SB" --sku Standard
az servicebus queue create -g "$RG" --namespace-name "$SB" -n document-ingestion
```

Get the connection string:

```bash
export SB_CONNECTION=$(az servicebus namespace authorization-rule keys list \
  -g "$RG" --namespace-name "$SB" -n RootManageSharedAccessKey \
  --query primaryConnectionString -o tsv)
```

## Step 8 - Create storage for Chroma

```bash
az storage account create -g "$RG" -n "$STORAGE" -l "$LOCATION" --sku Standard_LRS
export STORAGE_KEY=$(az storage account keys list -g "$RG" -n "$STORAGE" \
  --query '[0].value' -o tsv)
az storage share create --name chroma-data --account-name "$STORAGE" --account-key "$STORAGE_KEY"
```

## Step 9 - Create the Container Apps environment

```bash
az containerapp env create -g "$RG" -n "$ENV" -l "$LOCATION"
```

Attach Azure Files:

```bash
az containerapp env storage set \
  -g "$RG" -n "$ENV" \
  --storage-name chromadata \
  --azure-file-account-name "$STORAGE" \
  --azure-file-account-key "$STORAGE_KEY" \
  --azure-file-share-name chroma-data \
  --access-mode ReadWrite
```

## Step 10 - Start Chroma

```bash
az containerapp create -n chroma -g "$RG" --environment "$ENV" \
  --image chromadb/chroma:latest \
  --target-port 8000 --ingress internal \
  --cpu 0.5 --memory 1Gi \
  --env-vars IS_PERSISTENT=TRUE \
  --volumes '[{"name":"chroma-data","storageType":"AzureFile","storageName":"chromadata"}]' \
  --volume-mounts '[{"volumeName":"chroma-data","mountPath":"/data"}]'
```

Get the internal Chroma host:

```bash
export CHROMA_HOST=$(az containerapp show -g "$RG" -n chroma \
  --query properties.configuration.ingress.fqdn -o tsv)
```

## Step 11 - Start hr-data-service

```bash
az containerapp create -n hr-data-service -g "$RG" --environment "$ENV" \
  --image "$ACR.azurecr.io/hr_data_service:$TAG" \
  --registry-server "$ACR.azurecr.io" \
  --registry-username "$ACR_USER" \
  --registry-password "$ACR_PASS" \
  --target-port 8000 --ingress internal \
  --cpu 0.5 --memory 1Gi \
  --secrets data-db-url="$DATA_DB_URL" data-db-url-sync="$DATA_DB_URL_SYNC" api-keys="$API_KEYS_JSON" \
  --env-vars HR_ENVIRONMENT=prod \
             HR_DATABASE_URL=secretref:data-db-url \
             HR_DATABASE_URL_SYNC=secretref:data-db-url-sync \
             HR_API_KEYS=secretref:api-keys \
             HR_SERVICE_NAME=hr-data-service \
  --command /bin/sh \
  --args '["-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]'
```

## Step 12 - Start knowledge-service

```bash
az containerapp create -n knowledge-service -g "$RG" --environment "$ENV" \
  --image "$ACR.azurecr.io/knowledge_service:$TAG" \
  --registry-server "$ACR.azurecr.io" \
  --registry-username "$ACR_USER" \
  --registry-password "$ACR_PASS" \
  --target-port 8000 --ingress internal \
  --cpu 0.5 --memory 1Gi \
  --secrets knowledge-db-url="$KNOWLEDGE_DB_URL" knowledge-db-url-sync="$KNOWLEDGE_DB_URL_SYNC" api-keys="$API_KEYS_JSON" \
  --env-vars HR_ENVIRONMENT=prod \
             HR_DATABASE_URL=secretref:knowledge-db-url \
             HR_DATABASE_URL_SYNC=secretref:knowledge-db-url-sync \
             HR_API_KEYS=secretref:api-keys \
             HR_CHROMA_MODE=http \
             HR_CHROMA_HOST="$CHROMA_HOST" \
             HR_CHROMA_PORT=8000 \
             HR_CHROMA_COLLECTION=hr_policies \
             HR_EMBEDDING_PROVIDER=openai \
             HR_EMBEDDING_MODEL=text-embedding-3-small \
             HR_EMBEDDING_DIMENSIONS=384 \
  --command /bin/sh \
  --args '["-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]'
```

## Step 13 - Start conversation-service

```bash
az containerapp create -n conversation-service -g "$RG" --environment "$ENV" \
  --image "$ACR.azurecr.io/conversation_service:$TAG" \
  --registry-server "$ACR.azurecr.io" \
  --registry-username "$ACR_USER" \
  --registry-password "$ACR_PASS" \
  --target-port 8000 --ingress external \
  --cpu 0.5 --memory 1Gi \
  --secrets conversation-db-url="$CONVERSATION_DB_URL" conversation-db-url-sync="$CONVERSATION_DB_URL_SYNC" api-keys="$API_KEYS_JSON" service-bus-connection="$SB_CONNECTION" \
  --env-vars HR_ENVIRONMENT=prod \
             HR_DATABASE_URL=secretref:conversation-db-url \
             HR_DATABASE_URL_SYNC=secretref:conversation-db-url-sync \
             HR_CONVERSATION_DATABASE_URL=secretref:conversation-db-url \
             HR_CHECKPOINT_DATABASE_URL=secretref:conversation-db-url \
             HR_HR_DATA_SERVICE_URL=http://hr-data-service:8000 \
             HR_KNOWLEDGE_SERVICE_URL=http://knowledge-service:8000 \
             HR_DOCUMENT_BROKER=service_bus \
             HR_DOCUMENT_SERVICE_BUS_CONNECTION_STRING=secretref:service-bus-connection \
             HR_DOCUMENT_SERVICE_BUS_QUEUE=document-ingestion \
             HR_API_KEYS=secretref:api-keys \
             HR_CORS_ORIGINS=http://localhost:5173 \
             OPIK_TRACK_DISABLE=true \
  --command /bin/sh \
  --args '["-c","alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]'
```

This walkthrough leaves `HR_LLM_API_KEY` unset, so the app uses deterministic offline fallbacks. It still answers from HR data and policy evidence.

## Step 14 - Start document-worker

```bash
az containerapp create -n document-worker -g "$RG" --environment "$ENV" \
  --image "$ACR.azurecr.io/document_worker:$TAG" \
  --registry-server "$ACR.azurecr.io" \
  --registry-username "$ACR_USER" \
  --registry-password "$ACR_PASS" \
  --cpu 0.5 --memory 1Gi \
  --secrets worker-api-key="$ADMIN_KEY" worker-sb-connection="$SB_CONNECTION" \
  --env-vars HR_WORKER_BROKER=service_bus \
             HR_WORKER_SERVICE_BUS_CONNECTION_STRING=secretref:worker-sb-connection \
             HR_WORKER_SERVICE_BUS_QUEUE=document-ingestion \
             HR_WORKER_KNOWLEDGE_SERVICE_URL=http://knowledge-service:8000 \
             HR_WORKER_API_KEY=secretref:worker-api-key \
             HR_WORKER_ALLOWED_SOURCE_ROOT=/app
```

This app has no ingress. It only consumes the Service Bus queue.

## Step 15 - Get the public API URL

```bash
export GATEWAY_FQDN=$(az containerapp show -g "$RG" -n conversation-service \
  --query properties.configuration.ingress.fqdn -o tsv)
export GATEWAY="https://$GATEWAY_FQDN"
```

## Step 16 - Seed employees in Azure

Create a temporary env file:

```bash
cat > azure-hr-data.env <<EOF
HR_DATABASE_URL=$DATA_DB_URL
HR_DATABASE_URL_SYNC=$DATA_DB_URL_SYNC
HR_API_KEYS=$API_KEYS_JSON
EOF
```

Run the seed:

```bash
docker run --rm -i --env-file ./azure-hr-data.env \
  "$ACR.azurecr.io/hr_data_service:$TAG" python - <<'PY'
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

Delete the temporary file:

```bash
rm -f azure-hr-data.env
```

## Step 17 - Seed policies in Azure

Export the values used by the script:

```bash
export ADMIN_KEY="$ADMIN_KEY"
export GATEWAY="$GATEWAY"
```

Run:

```bash
python3 - <<'PY'
import json
import os
import time
import urllib.request
from pathlib import Path

base = os.environ["GATEWAY"]
headers = {
    "X-API-Key": os.environ["ADMIN_KEY"],
    "Content-Type": "application/json",
}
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
            headers={"X-API-Key": os.environ["ADMIN_KEY"]},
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

All five documents should report `completed`.

## Step 18 - Create the Static Web App

```bash
az staticwebapp create -n "$UI_NAME" -g "$RG" -l "$LOCATION"
```

Get its deployment token:

```bash
export SWA_TOKEN=$(az staticwebapp secrets list -n "$UI_NAME" -g "$RG" \
  --query properties.apiKey -o tsv)
```

## Step 19 - Build and deploy the UI

Create the SPA fallback config:

```bash
python3 - <<'PY'
from pathlib import Path
Path("frontend/staticwebapp.config.json").write_text(
    '{\n  "navigationFallback": { "rewrite": "/index.html" }\n}\n'
)
PY
```

Install the Static Web Apps CLI:

```bash
npm install -g @azure/static-web-apps-cli
```

Build with the Azure API URL baked in:

```bash
cd frontend
npm install
VITE_API_BASE_URL="$GATEWAY" npm run build
cd ..
```

Deploy:

```bash
swa deploy ./frontend/dist --env production --deployment-token "$SWA_TOKEN"
```

Get the UI URL:

```bash
export UI_HOST=$(az staticwebapp show -n "$UI_NAME" -g "$RG" \
  --query defaultHostname -o tsv)
```

## Step 20 - Allow the UI origin in CORS

```bash
az containerapp update -g "$RG" -n conversation-service \
  --set-env-vars HR_CORS_ORIGINS="https://$UI_HOST"
```

## Step 21 - Verify Azure

```bash
curl -fsS "$GATEWAY/api/v1/health"
curl -fsS "$GATEWAY/api/v1/ready"
curl -fsS -X POST "$GATEWAY/v1/chat" \
  -H "X-API-Key: $VIEWER_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"question": "How many employees are in each location and what is the travel policy?"}'
```

Open the UI:

```bash
open "https://$UI_HOST"
```

## Step 22 - Check logs

```bash
az containerapp logs show -g "$RG" -n conversation-service --follow
az containerapp logs show -g "$RG" -n knowledge-service --follow
az containerapp logs show -g "$RG" -n document-worker --follow
```

## Step 23 - Delete everything when finished

This deletes the whole resource group and cannot be undone:

```bash
az group delete -n "$RG" --yes --no-wait
```

---

# Common problems

| Problem | Fix |
|---|---|
| `localhost:5173` does not load | Use `npm run dev -- --host ::` in `frontend/` |
| API health works but UI shows network error | Check `VITE_API_BASE_URL` and `HR_CORS_ORIGINS` |
| Policy answer is empty | Re-run the policy seeding script and check `document-worker` logs |
| Worker does nothing | Confirm `HR_WORKER_BROKER=service_bus` and the queue name is `document-ingestion` |
| Service Bus import error | Run `uv add azure-servicebus && uv lock`, rebuild, and push images |
| Chroma data disappears | Check the Azure Files mount at `/data` and keep `IS_PERSISTENT=TRUE` |
| Container App cannot pull image | Check ACR name, `ACR_USER`, `ACR_PASS`, and `--registry-server` |

See `docs/RUN_LOCAL.md` and `docs/RUN_AZURE.md` for the detailed runbooks.
