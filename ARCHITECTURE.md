# Dellivery NDR Rescue architecture

## Request and event flow

```text
TMS paginated NDR feed
        │
        ▼
FastAPI poller ── validate + deduplicate ──► SQL database
        │                                      │
        │                                      ├── shipment timeline
        │                                      └── conversation + messages
        ▼
Deterministic conversation workflows ◄── Customer web chat / eval hooks
        │
        ├── collect and validate date, slot, address, pincode, and intent
        ▼
Persist TMS operation ── stable Idempotency-Key ──► TMS write API
        │                                             │
        └── reconcile uncertain result ◄── shipment detail/timeline

React operations console ◄── FastAPI read, takeover, and manual-message APIs
```

## Backend modules

- `backend/app/tms.py`: authenticated HTTP client, per-key request limiter, pagination, retry/backoff, and write helpers.
- `backend/app/logic.py`: language/script detection, address and delivery-slot parsing, STOP and abuse checks, and response templates.
- `backend/app/main.py`: evaluation routes, polling, validated workflows, persisted operations, reconciliation, dashboard APIs, takeover, and reminder escalation.
- `backend/app/models.py`: shipments, conversations, messages, timeline, TMS operations, and opt-outs.
- `backend/alembic`: initial schema migration.

Critical TMS actions do not come from model tool calls. The backend validates each action and persists an idempotency key before sending it. If the response is lost, it fetches shipment state and only marks success when that state matches; an unverified result is held for operations.

## Frontend

The React/Vite app provides the operations queue and a separate customer chat screen at `/chat/:conversationId`. It reads persisted conversations and outcomes from FastAPI. Manual messages are persisted in this MVP; an external WhatsApp delivery provider is not configured.

## Data and safety

The database stores the timeline and outcomes independently of conversation wording. The service does not send customer messages to Groq in the current build, and application logs omit message content and customer address/phone fields. Put the API behind an authenticated gateway and use managed database encryption before handling real customer traffic.

## Known boundaries

Language handling and action selection are deterministic rules/templates; Groq is configured as a dependency but is not invoked. Sandbox pincode and shipment response field names beyond those printed in the root docs require a successful tenant contract check. Deployment and live evaluation require a working sandbox key and a host.
