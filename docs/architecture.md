# Architecture

The service is a modular monolith. FastAPI exposes operations and evaluation APIs. SQLAlchemy persists shipments, conversations, messages, timeline events, operations, and opt-outs. A background task polls the TMS feed; an operator can also trigger a poll. The React dashboard consumes read APIs and takeover/manual-reply actions.

All TMS actions pass through deterministic business rules. The LLM settings are configurable, but no LLM is required to execute critical actions and no raw customer address or phone is sent to a model. TMS writes are persisted before transmission, carry a stable shipment/workflow idempotency key, and are reconciled through shipment state after ambiguous errors. If reconciliation cannot prove success, the operation is held as uncertain and handed to operations.

```text
TMS poll -> event validation/dedup -> SQL database -> conversation service
                                             |             |
Operations dashboard <-> FastAPI ------------+             +-> TMS client
Customer web chat -> eval/conversation API -----------------+
```
