# Dellivery NDR Rescue

An operations console and conversation service for recovering non-delivery shipments. The MVP polls the documented Dellivery TMS API, opens customer workflows, validates every write deterministically, and records shipment events and operator actions.

## Architecture

```text
TMS /v1/ndr (poller) -> FastAPI services -> SQLAlchemy/PostgreSQL
                                  |-> policy-driven conversation workflows -> TMS writes
React/Vite operations dashboard -> FastAPI API
```

TMS routes and payloads are based on the live sandbox root documentation: `GET /v1/ndr?status=open&page=1&per_page=50`, `GET /v1/shipments/{awb}`, `GET /v1/pincodes/{pincode}`, and the documented shipment write routes. TMS writes use persisted operation records and stable `Idempotency-Key` headers. The local development default is SQLite; PostgreSQL is supported through `DATABASE_URL`.

## Live demo

- Operations console: https://accio-ndr-rescue-1.onrender.com
- Backend health: https://accio-ndr-rescue.onrender.com/health
- Public source: https://github.com/venkateswarlu2005/Accio-ndr-rescue

Live smoke check on 27 Dec 2026: frontend and backend responded, database and TMS configuration were available, and one sandbox reattempt write completed with a succeeded operation. This is a single workflow check, not the full 300-sample evaluation. Latest source changes are in GitHub; deploy that commit to Render before relying on the updated console and brand settings.

## Features

- Paginated NDR polling, duplicate-event protection, and shipment detail retrieval.
- Stateful English, Hindi, Hinglish, and Tamil chat with deterministic action validation.
- Address completeness and pincode serviceability checks; reattempt date, Sunday, and slot checks.
- Idempotent reattempt, address, prepaid, RTO, and opt-out writes.
- Exactly one reminder for a non-response before escalation to operations.
- Per-brand tone, enabled actions, supported languages, and optional localized greetings.
- Dashboard with NDR counts, outcomes, search/filtering, timeline, chat, and human takeover controls.
- Evaluation endpoints at the required paths, enabled by `ENABLE_EVAL_ENDPOINTS=true`.
- Evaluation runner using all supplied sample records and producing JSON and Markdown reports.

## Local setup

Requirements: Python 3.11+, Node.js 20+, npm, and PostgreSQL for production. SQLite is sufficient for a local demo.

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload
```

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. FastAPI docs are at `http://localhost:8000/docs`.

## Configuration

See `.env.example`. Set `TMS_BASE_URL` and `TMS_API_KEY` for live polling. `GROQ_API_KEY` and `GROQ_MODEL` are optional: critical workflows are policy driven and do not depend on an LLM. No raw customer phone number or address is sent to a model. `ENABLE_EVAL_ENDPOINTS` gates the required evaluator endpoints.

## Database

Tables are created on startup for this MVP. For PostgreSQL, set `DATABASE_URL=postgresql+psycopg://...`. A formal initial Alembic migration is provided under `backend/alembic`; initialize/upgrade with `alembic -c backend/alembic.ini upgrade head` after installing dependencies.

## Polling and operation

Start a poll with `POST /api/admin/poll` or set `POLL_INTERVAL_SECONDS` to enable the background poller. The poller honors pagination and per-key request throttling. Do not create a sandbox tenant automatically; create a key using the documented `POST /v1/sandbox/tenants` route in an authorized environment.

## Evaluation

The pilot conversation sample is included at `data/sample_conversations.jsonl`. With the backend running and an authorized TMS tenant key configured, run:

```powershell
python backend/evaluate.py --base-url http://localhost:8000 --report-dir reports
```

The runner uses live evaluation endpoints and therefore needs a sandbox key and seeded events. It waits for the background poll to finish, pairs each sample with a unique unused NDR of the same brand and reason, and reports outcome accuracy by brand, language, and NDR reason. A run can write TMS outcomes for seeded sandbox shipments; use an authorized evaluation tenant.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the system design and [the requirement checklist](docs/requirements-checklist.md) for implementation status and verification coverage.

## Deployment

### Render deployment

This project deploys as three Render resources: a PostgreSQL database, a Docker web service for FastAPI, and a static site for Vite. Keep the backend and database in the same Render region.

1. Connect the public GitHub repository above. Create a PostgreSQL database and note its **Internal Database URL**.
2. Create a **Web Service** from the repository with runtime **Docker**, Dockerfile path `backend/Dockerfile`, and Docker build context `.`. Set health check path to `/health`.
3. Add backend environment variables in Render: `DATABASE_URL` (Internal Database URL, with the scheme changed to `postgresql+psycopg://` if needed), `TMS_BASE_URL`, `TMS_API_KEY`, `ENABLE_EVAL_ENDPOINTS=true`, `FRONTEND_URL` (the static site's `https://...onrender.com` origin), and `POLL_INTERVAL_SECONDS=60`. Set `GROQ_API_KEY` only if you have a key; the current app does not call Groq.
4. Create a **Static Site** from the same repository with root directory `frontend`, build command `npm ci && npm run build`, and publish directory `dist`. Set `VITE_API_URL` to the backend's full `https://...onrender.com` URL, then deploy. Since the frontend embeds this value at build time, redeploy after changing it.
5. Copy the static site's exact HTTPS origin into the backend's `FRONTEND_URL` and redeploy the backend. Confirm `https://<backend-host>/health` responds with `{"status":"ok"}`, then open the static site in a private browser window.
6. Configure a working TMS tenant key and keep the services and database available through 31 January. The live sandbox smoke check above verified one reattempt write.

Render's free web services can spin down when idle, which can make the first visit slow; choose an instance that meets the challenge's availability requirement. Keep all keys in Render environment settings, never in this repository. See Render's [Docker service guide](https://render.com/docs/docker), [environment variable guide](https://render.com/docs/configure-environment-variables), and [multi-service architecture guide](https://render.com/docs/multi-service-architecture).

For local Docker Compose, run `docker compose up --build -d` after configuring `.env`. Compose defaults are for local development; the production frontend must use the public backend URL as `VITE_API_URL` at build time.

## Demo access

The MVP has no username/password login. The operations dashboard is open to anyone with the URL; do not put real customer data or production TMS credentials behind this unauthenticated demo. The customer chat opens from a conversation's **Customer view** button. A working TMS API key is required for live polling and write-back.

Brand policies are available under **Brand settings** in the operations console and through `GET /api/admin/brands` and `PUT /api/admin/brands/{brand_name}`. STOP opt-out remains enabled for every brand.

## AI usage

- **Runtime:** deterministic Python rules and localized templates drive customer workflows. Although Groq configuration and a dependency are present, this build does not send prompts to Groq and has no model inference cost.
- **Development tools:** see [the AI usage log](docs/ai-usage.md). Add any earlier development tools you used before submitting; do not claim tools or review steps that did not happen.

## Limitations

- The app is deployed on Render and the health endpoint and one sandbox write-back were verified on 27 Dec 2026. Availability through 31 January depends on the Render service and database remaining active.
- The full 300-sample evaluation has not been run. No TMS key is committed or generated by startup.
- Tamil/Hindi response strings are supported by the deterministic workflow templates; sophisticated free-form understanding may be enhanced by an optional model after privacy review.
- The included application schema is initialized at startup; use the Alembic migration for controlled database upgrades.
