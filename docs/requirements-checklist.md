# Requirements and evaluation checklist

## Challenge criteria

| ID | Criterion | Status |
|---|---|---|
| M1 | Discovery note with users, current process, measurable RTO/reattempt targets, scope, and risks | Implemented in `docs/discovery.md` |
| M2 | TMS retries/backoff, limits, pagination, and safe idempotent writes | Implemented; live sandbox read and one reattempt write verified on 27 Dec 2026; full contract coverage remains incomplete |
| M3 | Correct multilingual workflows, structured outcome, confirmation, reminder, refusal/abuse handling | Core English, Hindi, Hinglish, and Tamil workflows include action gates, brand language policy, refusal confirmation, and safe handoff; free-form understanding remains rule based |
| M4 | TMS write-back and per-shipment event timeline | Implemented; one live sandbox reattempt returned succeeded and was visible in the per-shipment operation record on 27 Dec 2026 |
| M5 | Live ops list, filters, chat view, human takeover, and contacted/resolved/rescued/time metrics | Source now has working section navigation, dashboard refresh, background TMS sync feedback, and a start-conversation action; latest commit still needs a Render deploy and browser review |
| M6 | PII safety, no false discount/refund promises, STOP opt-out | Partial: no customer message reaches Groq and logs omit message/PII; API lacks authentication and no external messaging provider is connected |
| G1 | 300-sample evaluation and cost per rescue | Included 300-sample harness pairs unique unused shipments by brand and reason and reports accuracy by brand/language/reason; full live run not executed because it writes sandbox outcomes. Inference cost is ₹0 in this deterministic build |
| G2 | Per-brand tone, allowed actions, languages | Implemented in persisted brand policy API and operations console; latest source requires Render deploy; STOP remains enabled for every brand |
| Bonus | Pincode serviceability, Tamil/Hindi script, voice | Pincode check and Tamil/Hindi script handling implemented; voice not implemented |

| Requirement | Implementation | Verification | Status |
|---|---|---|---|
| Follow documented TMS routes and payloads | `backend/app/tms.py` | Mocked pagination and retry tests | Implemented from root docs |
| Bearer auth, timeout, 30/min per key, pagination, 429 `Retry-After`, transient retries | `backend/app/tms.py` | `test_tms.py` | Implemented |
| Deduplicate NDR event ingestion | `store_event` in `backend/app/main.py` | `test_duplicate_event_is_ignored` | Implemented |
| Persist operations and stable idempotency keys | `execute_operation`, `TMSOperation` | `test_duplicate_reschedule_uses_one_write` | Implemented |
| Reconcile uncertain successful writes | `execute_operation` shipment-state verification | `test_lost_success_response_reconciles_without_second_write` | Implemented; full TMS timeline shape coverage remains to verify |
| Validate reattempt date/slot, no Sunday, max three days | `backend/app/logic.py` | `test_reattempt_validation`, `test_extract_slot_and_address` | Implemented |
| Require complete addresses and check serviceability | `/api/eval/.../messages` | parser tests | Implemented; pincode response field is inferred as `serviceable` / `is_serviceable` because root docs omit schema |
| Prepaid and confirmed refusal/RTO actions | Conversation handler in `backend/app/main.py` | Workflow path is present; no end-to-end sandbox write test | Partial |
| English, Hindi, Roman Hinglish, Tamil handling | `backend/app/logic.py`, `localized` templates | `test_detect_supported_languages`, parser tests | Partial; templates/rules are finite and not a Groq conversation agent |
| Refusal to promise discounts/refunds; redirect irrelevant messages; polite abuse response | Conversation handler and language templates | Not yet covered with focused API tests | Partial |
| One reminder then escalation, block after STOP | reminder endpoint, due scheduler, `CustomerOptOut` | STOP unit test; no reminder/opt-out TMS integration test | Partial |
| Exact evaluation start and message routes gated by `ENABLE_EVAL_ENDPOINTS` | `/api/eval/conversations` and `/{id}/messages` | `test_api.py` plus live sandbox conversation and reattempt on 27 Dec 2026 | Implemented; one live workflow exercised |
| Stateful timeline, conversation, messages, operation, opt-out tables | `backend/app/models.py`, Alembic migration | migration generated and applied locally | Implemented |
| Operations metrics, search, reason/status/language/date filters, details, timelines, and start-conversation action | `frontend/src/App.tsx`, dashboard APIs | Vite production build | Implemented in source; deploy and browser review pending |
| Human takeover, pause automation, manual reply, resume | conversation action APIs and dashboard drawer | No focused automated takeover test | Partial; manual replies are persisted, not delivered through an external messaging provider |
| Customer chat and typing/loading states | `frontend/src/CustomerChat.tsx` | Vite production build | Implemented as web demo; no WhatsApp provider |
| Load all 300 sample conversations and report outcomes by brand/language/reason | `backend/evaluate.py`, `data/sample_conversations.jsonl` | Runner waits for poll completion and selects unique shipments per brand/reason; live 300-case run not executed | Implemented; full runtime score unavailable |
| AI cost per rescued shipment | Dashboard returns inference cost | No Groq calls are currently made, so displayed inference cost is ₹0 after a rescue | Partial; hosting cost excluded |
| Groq structured response/tool calling | Not used; deterministic workflows avoid sending customer text to a third-party model | No model invocation | Not in this build; backend policy code enforces structured actions |
| Discovery document and business targets | `docs/discovery.md` | Reviewed against supplied brief/transcript | Implemented |
| Docker deployment and 31 January availability | Render backend, static frontend, PostgreSQL, health endpoint | Live URLs and one sandbox write checked on 27 Dec 2026 | Previous source deployed; latest source changes require Render deploy; uptime through 31 January depends on hosting plan/configuration |
| PII controls | No customer messages are sent to Groq; log messages avoid body/PII | No dedicated redaction test | Partial; API access control and at-rest encryption must be supplied by deployment |

## Automated checks run

- Backend: 13 tests passed, including pagination, 500 retry, 429 handling, duplicate event, duplicate reschedule, uncertain write reconciliation, language detection, STOP, and address/slot parsing.
- Frontend: TypeScript/Vite production build passed; `npm audit` found zero vulnerabilities.
- Alembic initial migration: generated and applied against local SQLite.
- Docker Compose validation and the full 300-sample live sandbox evaluation were not run.
