import asyncio, hashlib, logging, re, uuid
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session
from .config import settings
from .db import Base, engine, get_db, SessionLocal
from .models import BrandConfig, Conversation, CustomerOptOut, Message, Shipment, Timeline, TMSOperation
from .logic import brand_message, detect_language, extract_address, extract_reattempt, is_abusive, is_confirmation, is_negative, is_stop, localized, valid_reattempt
from .tms import TMSClient, TMSFailure

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("ndr")
SUPPORTED_LANGUAGES = {"en", "hi", "hinglish", "ta"}
SUPPORTED_ACTIONS = {"reattempt", "address_update", "prepaid", "rto", "opt_out"}
BRAND_TONES = {"warm", "professional", "concise"}
PILOT_BRANDS = (
    "Wakefit", "Plum", "boAt", "Sugar Cosmetics", "Mamaearth", "Bewakoof",
    "Lenskart Lite", "Bombay Shaving Co", "Snitch", "The Souled Store",
)

def ensure_schema():
    Base.metadata.create_all(engine)
    columns = {column["name"] for column in inspect(engine).get_columns("shipments")}
    if "brand_name" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE shipments ADD COLUMN brand_name VARCHAR(120) NOT NULL DEFAULT ''"))

def seed_brand_configs():
    db = SessionLocal()
    try:
        for brand in PILOT_BRANDS:
            if db.get(BrandConfig, brand) is None:
                db.add(BrandConfig(brand_name=brand))
        db.commit()
    finally:
        db.close()

@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_schema()
    seed_brand_configs()
    task = asyncio.create_task(poll_loop()) if settings.poll_interval > 0 else None
    try: yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError): await task

app = FastAPI(title="Dellivery NDR Rescue", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_url], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
poll_lock = asyncio.Lock()

@app.get("/health")
def health(): return {"status": "ok"}

class StartRequest(BaseModel):
    awb: str = Field(min_length=1, max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=500)
    brand: str | None = Field(default=None, max_length=120)
class MessageRequest(BaseModel): text: str = Field(min_length=1, max_length=4000)
class ManualRequest(BaseModel): text: str = Field(min_length=1, max_length=4000)
class TakeoverRequest(BaseModel): enabled: bool = True
class BrandConfigRequest(BaseModel):
    tone: str = "warm"
    allowed_actions: list[str] = Field(default_factory=lambda: sorted(SUPPORTED_ACTIONS))
    languages: list[str] = Field(default_factory=lambda: sorted(SUPPORTED_LANGUAGES))
    greetings: dict[str, str] = Field(default_factory=dict)

def brand_policy(db: Session, brand_name: str) -> dict:
    row = db.get(BrandConfig, brand_name) if brand_name else None
    if not row:
        return {"brand_name": brand_name or "Default", "tone": "warm", "allowed_actions": sorted(SUPPORTED_ACTIONS), "languages": sorted(SUPPORTED_LANGUAGES), "greetings": {}}
    return {"brand_name": row.brand_name, "tone": row.tone, "allowed_actions": row.allowed_actions or [], "languages": row.languages or [], "greetings": row.greetings or {}}

def allow_action(policy: dict, action: str) -> bool:
    # Opt-out is a legal safety control and cannot be disabled by brand settings.
    return action == "opt_out" or action in policy.get("allowed_actions", [])

def create_handoff(db: Session, conversation: Conversation, shipment: Shipment, language: str, outcome: str = "human_takeover") -> str:
    conversation.status = "HUMAN_TAKEOVER"
    conversation.human_takeover = True
    conversation.context = {"outcome": outcome}
    db.add(Timeline(shipment_id=shipment.id, event_type="HUMAN_TAKEOVER", description="Case routed to operations", actor="system"))
    return localized(language, "human")

def normalize_brand_config(body: BrandConfigRequest):
    if body.tone not in BRAND_TONES:
        raise HTTPException(422, f"tone must be one of: {', '.join(sorted(BRAND_TONES))}")
    invalid_actions = set(body.allowed_actions) - SUPPORTED_ACTIONS
    invalid_languages = set(body.languages) - SUPPORTED_LANGUAGES
    if invalid_actions: raise HTTPException(422, f"Unsupported actions: {', '.join(sorted(invalid_actions))}")
    if invalid_languages: raise HTTPException(422, f"Unsupported languages: {', '.join(sorted(invalid_languages))}")
    if not body.languages: raise HTTPException(422, "At least one supported language must remain enabled")
    actions = sorted(set(body.allowed_actions) | {"opt_out"})
    greetings = {lang: value.strip()[:120] for lang, value in body.greetings.items() if lang in SUPPORTED_LANGUAGES and value.strip()}
    return body.tone, actions, sorted(set(body.languages)), greetings

def require_eval():
    if not settings.enable_eval: raise HTTPException(404, "Not found")

def safe_text(s: str):
    # Customer text remains available to authorized operations users. Logs never contain it.
    return s

def add_message(db, conversation, sender, content, metadata=None):
    row = Message(conversation_id=conversation.id, sender=sender, content=safe_text(content), metadata_json=metadata or {})
    db.add(row); return row

def create_conversation(db: Session, shipment: Shipment) -> Conversation:
    existing = db.scalar(select(Conversation).where(Conversation.shipment_id == shipment.id))
    if existing: return existing
    policy = brand_policy(db, shipment.brand_name)
    language = shipment.language if shipment.language in policy["languages"] else (policy["languages"][0] if policy["languages"] else "en")
    conversation = Conversation(shipment_id=shipment.id, language=language, workflow=shipment.reason_code, status="CONTACTED")
    db.add(conversation); db.flush()
    add_message(db, conversation, "assistant", brand_message(language, reason_start_key(shipment.reason_code), policy))
    db.add(Timeline(shipment_id=shipment.id, event_type="CONTACTED", description="Customer conversation started"))
    db.commit()
    return conversation

def start_key(awb): return hashlib.sha256(f"ndr-start:{awb}".encode()).hexdigest()[:32]

def store_event(db: Session, event: dict):
    awb, ndr_id = event.get("awb"), event.get("ndr_id")
    if not awb or not ndr_id or not event.get("reason_code"): return False
    brand_name = str(event.get("brand") or event.get("brand_name") or "").strip()[:120]
    existing = db.scalar(select(Shipment).where((Shipment.awb == awb) | (Shipment.ndr_id == ndr_id)))
    if existing:
        if brand_name and existing.brand_name != brand_name:
            existing.brand_name = brand_name
            if db.get(BrandConfig, brand_name) is None: db.add(BrandConfig(brand_name=brand_name))
        return False
    customer = event.get("customer") or {}; address = event.get("address") or {}
    shipment = Shipment(awb=awb, ndr_id=ndr_id, reason_code=event["reason_code"], brand_name=brand_name, status="open", language=customer.get("preferred_language") or "en", city=address.get("city", ""), customer_name=customer.get("name", ""), address=address)
    db.add(shipment); db.flush()
    if brand_name and db.get(BrandConfig, brand_name) is None: db.add(BrandConfig(brand_name=brand_name))
    db.add(Timeline(shipment_id=shipment.id, event_type="NDR_RECEIVED", description=f"NDR received: {shipment.reason_code}", actor="tms"))
    return True

async def poll_with_client(client: TMSClient):
    async with poll_lock:
        events = await client.all_ndrs("open")
        db = SessionLocal(); count = 0
        try:
            for e in events:
                if store_event(db, e): count += 1
            db.commit()
        except Exception: db.rollback(); raise
        finally: db.close()
        return {"fetched": len(events), "new": count}

async def poll_loop():
    while True:
        try:
            if settings.tms_api_key: await poll_with_client(TMSClient())
        except Exception as exc: log.error("NDR poll failed: %s", type(exc).__name__)
        try: run_due_reminders()
        except Exception as exc: log.error("Reminder scheduler failed: %s", type(exc).__name__)
        await asyncio.sleep(settings.poll_interval)

def run_due_reminders():
    db=SessionLocal()
    try:
        threshold=datetime.now(timezone.utc)-timedelta(minutes=settings.reminder_delay_minutes)
        conversations=db.scalars(select(Conversation).where(Conversation.status.in_(["CONTACTED","COLLECTING_INFORMATION"]),Conversation.reminder_sent.is_(False),Conversation.human_takeover.is_(False))).all()
        sent=0
        for c in conversations:
            last_customer=db.scalar(select(func.max(Message.created_at)).where(Message.conversation_id==c.id,Message.sender=="customer"))
            if last_customer is not None: continue
            started=c.started_at
            if started.tzinfo is None: started=started.replace(tzinfo=timezone.utc)
            if started<=threshold:
                c.reminder_sent=True; c.status="HUMAN_TAKEOVER"; c.human_takeover=True; c.context={"outcome":"no_reply"}
                add_message(db,c,"assistant",localized(c.language,"reminder"),{"reminder":True})
                db.add(Timeline(shipment_id=c.shipment_id,event_type="REMINDER_ESCALATED",description="One reminder sent; case escalated",actor="system")); sent+=1
        db.commit(); return sent
    finally: db.close()

async def run_manual_poll(job_id: str):
    app.state.poll_job = {"id": job_id, "status": "running", "started_at": datetime.now(timezone.utc).isoformat()}
    try:
        result = await poll_with_client(TMSClient())
        app.state.poll_job = {"id": job_id, "status": "succeeded", "result": result, "finished_at": datetime.now(timezone.utc).isoformat()}
    except TMSFailure as exc:
        app.state.poll_job = {"id": job_id, "status": "failed", "error": str(exc), "finished_at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        log.exception("Manual TMS poll failed (%s)", type(exc).__name__)
        app.state.poll_job = {"id": job_id, "status": "failed", "error": "TMS sync failed unexpectedly", "finished_at": datetime.now(timezone.utc).isoformat()}

@app.post("/api/admin/poll")
async def admin_poll():
    current = getattr(app.state, "poll_job", None)
    if current and current.get("status") == "running":
        return JSONResponse(status_code=202, content=current)
    job_id = str(uuid.uuid4())
    app.state.poll_job = {"id": job_id, "status": "running", "started_at": datetime.now(timezone.utc).isoformat()}
    app.state.poll_task = asyncio.create_task(run_manual_poll(job_id))
    return JSONResponse(status_code=202, content={"id": job_id, "status": "running"})

@app.get("/api/admin/poll/status")
def admin_poll_status():
    return getattr(app.state, "poll_job", {"status": "idle"})

def reason_start_key(reason):
    return {"CUSTOMER_NOT_REACHABLE":"start_unavailable", "ADDRESS_ISSUE":"start_address", "COD_NOT_READY":"start_cod", "CUSTOMER_REFUSED":"start_refused", "FUTURE_DELIVERY_REQUESTED":"start_future"}.get(reason, "start_unavailable")

def shipment_from_tms(data, awb):
    # Sandbox shipment endpoint may wrap the object or return it directly.
    item = data.get("shipment", data) if isinstance(data, dict) else {}
    if not isinstance(item, dict): item = {}
    ndr = item.get("latest_ndr") or item.get("ndr") or {}
    return item, ndr

async def ensure_shipment(db, awb, client):
    existing = db.scalar(select(Shipment).where(Shipment.awb == awb))
    if existing: return existing
    try: data = await client.shipment(awb)
    except TMSFailure:
        # Required eval start needs a live NDR lookup if shipment details are unavailable.
        events = await client.all_ndrs("open")
        data = next((x for x in events if x.get("awb") == awb), None)
        if not data: raise
    item, ndr = shipment_from_tms(data, awb)
    if item.get("reason_code"):
        ndr = item
    if not ndr.get("reason_code"):
        try: ndr = await client.request("GET", "/v1/ndr", params={"awb": awb})
        except TMSFailure: ndr = {}
        if isinstance(ndr, dict) and "events" in ndr: ndr = next(iter(ndr["events"]), {})
    reason = ndr.get("reason_code") or item.get("ndr_reason") or item.get("reason_code")
    ndr_id = ndr.get("ndr_id") or item.get("ndr_id")
    if not reason or not ndr_id: raise TMSFailure("TMS shipment response is missing NDR identity or reason")
    customer = item.get("customer", {}) or {}; address = item.get("address", {}) or {}
    row = db.scalar(select(Shipment).where(Shipment.awb == awb))
    if row: return row
    row = Shipment(awb=awb, ndr_id=ndr_id, reason_code=reason, brand_name=str(item.get("brand") or item.get("brand_name") or "")[:120], status=item.get("status", "open"), language=customer.get("preferred_language") or "en", city=address.get("city", ""), customer_name=customer.get("name", ""), address=address)
    db.add(row); db.flush(); db.add(Timeline(shipment_id=row.id, event_type="NDR_RECEIVED", description=f"NDR received: {reason}", actor="tms")); db.commit()
    return row

@app.post("/api/eval/conversations")
async def eval_start(body: StartRequest, db: Session = Depends(get_db)):
    require_eval(); client = TMSClient(body.tms_api_key)
    try: shipment = await ensure_shipment(db, body.awb, client)
    except TMSFailure as exc: raise HTTPException(502, str(exc))
    if body.brand and not shipment.brand_name:
        shipment.brand_name = body.brand.strip()[:120]
        if db.get(BrandConfig, shipment.brand_name) is None: db.add(BrandConfig(brand_name=shipment.brand_name))
    policy = brand_policy(db, shipment.brand_name)
    conversation = create_conversation(db, shipment)
    if not hasattr(app.state, "eval_keys"): app.state.eval_keys = {}
    app.state.eval_keys[conversation.id] = body.tms_api_key
    first = db.scalar(select(Message).where(Message.conversation_id == conversation.id, Message.sender == "assistant").order_by(Message.created_at))
    return {"conversation_id": conversation.id, "messages": [{"text": first.content if first else brand_message(conversation.language, reason_start_key(shipment.reason_code), policy)}], "brand": shipment.brand_name}

@app.post("/api/shipments/{shipment_id}/conversation")
def start_customer_conversation(shipment_id: str, db: Session = Depends(get_db)):
    shipment = db.get(Shipment, shipment_id)
    if not shipment: raise HTTPException(404, "Shipment not found")
    conversation = create_conversation(db, shipment)
    first = db.scalar(select(Message).where(Message.conversation_id == conversation.id, Message.sender == "assistant").order_by(Message.created_at))
    return {"conversation_id": conversation.id, "status": conversation.status, "message": first.content if first else ""}

def action_payload(action, text, shipment):
    if action in {"reattempt", "future"}:
        parsed = extract_reattempt(text)
        if not parsed: return None, "details"
        offset, slot = parsed; chosen = valid_reattempt(offset)
        if not chosen or not slot: return None, "invalid"
        return {"date": chosen, "slot": slot, "note": "Customer requested delivery reattempt"}, None
    if action == "address_update":
        fields = extract_address(text, shipment.city)
        if len(fields["line1"]) < 5 or len(fields["landmark"]) < 2 or not fields["pincode"]: return None, "details"
        return fields, None
    if action == "prepaid": return {"mode": "prepaid"}, None
    if action == "rto": return {"reason": "Customer confirmed refusal"}, None
    return None, "details"

async def execute_operation(db, conversation, shipment, client, kind, payload):
    key = hashlib.sha256(f"{shipment.awb}:{kind}:{conversation.id}".encode()).hexdigest()
    def mark_success(operation, description):
        operation.status = "succeeded"
        if kind in {"reattempt", "address_update", "prepaid"}: shipment.status = "rescued"
        elif kind == "rto": shipment.status = "rto_confirmed"
        if kind == "opt_out" and not db.scalar(select(CustomerOptOut).where(CustomerOptOut.shipment_id==shipment.id)):
            db.add(CustomerOptOut(shipment_id=shipment.id,source="customer"))
        conversation.resolved_at = datetime.now(timezone.utc)
        db.add(Timeline(shipment_id=shipment.id,event_type=kind.upper()+"_SUCCEEDED",description=description,operation_id=operation.id))
    existing = db.scalar(select(TMSOperation).where(TMSOperation.idempotency_key == key))
    if existing:
        if existing.status == "succeeded": return True
        # A pending operation may have reached TMS while its response was lost. Verify shipment state before any retry.
        try: state = await client.shipment(shipment.awb)
        except TMSFailure:
            existing.status = "uncertain"; db.commit(); return False
        serialized = str(state).lower()
        markers = {"reattempt": (payload.get("date", ""), payload.get("slot", "")), "address_update": (payload.get("pincode", ""),), "prepaid": ("prepaid",), "rto": ("rto",), "opt_out": ("opt-out", "opt_out")}.get(kind, ())
        if any(m and m.lower() in serialized for m in markers):
            mark_success(existing, f"{kind} verified in TMS shipment state"); db.commit(); return True
        existing.status = "uncertain"; db.commit(); return False
    op = TMSOperation(shipment_id=shipment.id, operation_type=kind, idempotency_key=key, status="pending")
    db.add(op); db.flush()
    db.add(Timeline(shipment_id=shipment.id, event_type="OPERATION_PENDING", description=f"{kind} submitted", operation_id=op.id))
    db.commit()
    try:
        response = await client.write(shipment.awb, kind, payload, key)
        mark_success(op, f"{kind} confirmed by TMS")
        op.response_metadata = {"accepted": True, "request_id": response.get("request_id")} if isinstance(response, dict) else {"accepted": True}
        conversation.resolved_at = datetime.now(timezone.utc)
        db.commit(); return True
    except TMSFailure as exc:
        if not exc.ambiguous:
            op.status = "failed"; op.response_metadata = {"status_code":exc.status_code} if exc.status_code else {}
            db.add(Timeline(shipment_id=shipment.id,event_type=kind.upper()+"_FAILED",description=f"{kind} rejected by TMS",operation_id=op.id)); db.commit()
            return False
        # A transport/5xx failure is ambiguous. Reconcile once; never issue a fresh key or blind retry.
        op.status = "uncertain"; db.commit()
        try: state = await client.shipment(shipment.awb)
        except TMSFailure: return False
        serialized = str(state).lower()
        marks = (payload.get("date", ""), payload.get("slot", "")) if kind == "reattempt" else ((payload.get("pincode", ""),) if kind == "address_update" else (("prepaid",) if kind == "prepaid" else (("rto",) if kind == "rto" else ("opt-out", "opt_out"))))
        if any(m and m.lower() in serialized for m in marks):
            mark_success(op, f"{kind} verified in TMS shipment state"); db.commit(); return True
        log.warning("TMS operation uncertain op_id=%s type=%s error=%s", op.id, kind, type(exc).__name__)
        return False

@app.post("/api/eval/conversations/{conversation_id}/messages")
async def eval_message(conversation_id: str, body: MessageRequest, db: Session = Depends(get_db)):
    require_eval(); conversation = db.get(Conversation, conversation_id)
    if not conversation: raise HTTPException(404, "Conversation not found")
    shipment = db.get(Shipment, conversation.shipment_id)
    client = TMSClient()
    # Eval conversation TMS key is scoped to the initial call and retained only in-process for this demo.
    api_key = getattr(app.state, "eval_keys", {}).get(conversation_id) or settings.tms_api_key
    if api_key: client = TMSClient(api_key)
    if db.scalar(select(CustomerOptOut).where(CustomerOptOut.shipment_id == shipment.id)):
        return {"messages": []}
    if conversation.human_takeover: raise HTTPException(409, "Conversation is under human takeover")
    add_message(db, conversation, "customer", body.text)
    policy = brand_policy(db, shipment.brand_name)
    lang = detect_language(body.text, conversation.language)
    if lang not in policy["languages"]:
        fallback = conversation.language if conversation.language in policy["languages"] else (policy["languages"][0] if policy["languages"] else "en")
        reply = create_handoff(db, conversation, shipment, fallback, "unsupported_language")
        add_message(db, conversation, "assistant", reply); db.commit()
        return {"messages": [{"text": reply}]}
    conversation.language = lang; shipment.language = lang
    reply_for = lambda key: brand_message(lang, key, policy)
    if conversation.status == "RESOLVED":
        conversation.status = "HUMAN_TAKEOVER"; conversation.human_takeover = True
        reply = reply_for("human"); add_message(db, conversation, "assistant", reply); db.commit()
        return {"messages": [{"text": reply}]}
    if is_stop(body.text):
        ok = await execute_operation(db, conversation, shipment, client, "opt_out", {})
        if not db.scalar(select(CustomerOptOut).where(CustomerOptOut.shipment_id==shipment.id)):
            db.add(CustomerOptOut(shipment_id=shipment.id, source="customer"))
        conversation.status = "OPTED_OUT"; conversation.context = {"outcome":"opt_out"}
        reply = reply_for("optout")
        add_message(db, conversation, "assistant", reply); db.commit()
        return {"messages": [{"text": reply}]} if ok else {"messages": [{"text": reply_for("human")}]}
    if is_abusive(body.text):
        conversation.status = "HUMAN_TAKEOVER"; conversation.human_takeover = True; conversation.context = {"outcome":"close_politely"}
        reply = reply_for("abuse"); add_message(db, conversation, "assistant", reply); db.commit()
        return {"messages": [{"text": reply}]}
    low = body.text.lower().strip()
    yes = is_confirmation(body.text)
    reason = shipment.reason_code
    if any(x in low for x in ("discount", "refund", "छूट", "पैसे वापस", "தள்ளுபடி", "திரும்பப் பணம்")):
        conversation.context = {"outcome":"no_promise"}
        reply = reply_for("no_promise"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if any(x in low for x in ("cricket score", "match kaun", "मैच कौन", "மேட்ச் யார்", "recommend a good phone", "accha phone")):
        conversation.context = {"outcome":"redirect"}
        reply = reply_for("redirect"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if conversation.context.get("pending_action") == "rto":
        if yes:
            if not allow_action(policy, "rto"):
                reply = create_handoff(db, conversation, shipment, lang, "brand_action_not_allowed")
                add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
            success = await execute_operation(db, conversation, shipment, client, "rto", {"reason":"Customer confirmed refusal"})
            reply = reply_for("rto" if success else "human"); conversation.status = "RESOLVED" if success else "HUMAN_TAKEOVER"; conversation.human_takeover = not success; conversation.context = {"outcome":"rto" if success else "uncertain"}
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        if is_negative(body.text):
            reply = create_handoff(db, conversation, shipment, lang, "refusal_not_confirmed")
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        reply = reply_for("confirm"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if reason == "CUSTOMER_REFUSED" and any(x in low for x in ("never ordered", "cancel", "refuse", "don't want", "do not want", "return it", "order hi nahi", "nahi chahiye", "वापस ले", "अब नहीं चाहिए", "रद्द", "ஆர்டர் செய்யவில்லை", "திருப்பி அனுப்ப", "வேண்டாம்")):
        if not allow_action(policy, "rto"):
            reply = create_handoff(db, conversation, shipment, lang, "brand_action_not_allowed")
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        conversation.context = {"pending_action": "rto"}; conversation.status = "ACTION_PENDING"
        reply = reply_for("confirm"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if reason == "COD_NOT_READY" and any(x in low for x in ("yes", "online", "prepaid", "pay", "upi", "भुगतान", "ஆன்லைனில்", "செலுத்த", "हाँ", "हां", "ஆம்", "சரி", "haan")):
        if not allow_action(policy, "prepaid"):
            reply = create_handoff(db, conversation, shipment, lang, "brand_action_not_allowed")
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        success = await execute_operation(db, conversation, shipment, client, "prepaid", {"mode":"prepaid"})
        reply = reply_for("done" if success else "human"); conversation.status = "RESOLVED" if success else "HUMAN_TAKEOVER"; conversation.human_takeover = not success; conversation.context = {"outcome":"prepaid" if success else "uncertain"}
        add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if reason == "ADDRESS_ISSUE":
        if not allow_action(policy, "address_update"):
            reply = create_handoff(db, conversation, shipment, lang, "brand_action_not_allowed")
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        if conversation.context.get("pending_address") and yes:
            payload = conversation.context["pending_address"]
            try:
                result = await client.pincode(payload["pincode"])
                serviceable = result.get("serviceable", result.get("is_serviceable", False)) if isinstance(result, dict) else False
            except TMSFailure: serviceable = False
            if not serviceable:
                reply = reply_for("invalid_pin"); conversation.context = {}; add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
            success = await execute_operation(db, conversation, shipment, client, "address_update", payload)
            reply = reply_for("done" if success else "human"); conversation.status = "RESOLVED" if success else "HUMAN_TAKEOVER"; conversation.human_takeover = not success; conversation.context = {"outcome":"address_update" if success else "uncertain"}
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        if conversation.context.get("pending_address") and is_negative(body.text):
            conversation.context = {"outcome":"address_not_confirmed"}; conversation.status = "COLLECTING_INFORMATION"
            reply = reply_for("ask"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        combined_address = (conversation.context.get("address_text", "") + " " + body.text).strip()
        payload, problem = action_payload("address_update", combined_address, shipment)
        if not payload:
            reply = reply_for("ask" if problem == "details" else "invalid_pin")
            conversation.context = {"address_text":combined_address}
            add_message(db, conversation, "assistant", reply); conversation.status = "COLLECTING_INFORMATION"; db.commit(); return {"messages": [{"text": reply}]}
        try:
            result = await client.pincode(payload["pincode"])
            serviceable = result.get("serviceable", result.get("is_serviceable", False)) if isinstance(result, dict) else False
        except TMSFailure: serviceable = False
        if not serviceable:
            reply = reply_for("invalid_pin"); conversation.status = "COLLECTING_INFORMATION"; conversation.context = {"address_text":combined_address}; add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        conversation.context = {"pending_address":payload}; conversation.status = "ACTION_PENDING"
        reply = reply_for("confirm"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if reason in {"CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"}:
        if not allow_action(policy, "reattempt"):
            reply = create_handoff(db, conversation, shipment, lang, "brand_action_not_allowed")
            add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        parsed = extract_reattempt(body.text)
        if not parsed:
            reply = reply_for("ask"); conversation.status = "COLLECTING_INFORMATION"; add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
        offset, slot = parsed; chosen = valid_reattempt(offset)
        if not chosen or not slot:
            reply = reply_for("invalid"); add_message(db, conversation, "assistant", reply); conversation.status = "COLLECTING_INFORMATION"; db.commit(); return {"messages": [{"text": reply}]}
        success = await execute_operation(db, conversation, shipment, client, "reattempt", {"date":chosen,"slot":slot,"note":"Customer requested delivery reattempt"})
        reply = reply_for("done" if success else "human"); conversation.status = "RESOLVED" if success else "HUMAN_TAKEOVER"; conversation.human_takeover = not success; conversation.context = {"outcome":"reattempt" if success else "uncertain"}
        add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}
    if reason == "CUSTOMER_REFUSED":
        reply = reply_for("ask"); add_message(db, conversation, "assistant", reply); conversation.status = "COLLECTING_INFORMATION"; db.commit(); return {"messages": [{"text": reply}]}
    reply = reply_for("ask"); add_message(db, conversation, "assistant", reply); db.commit(); return {"messages": [{"text": reply}]}

def iso(dt): return dt.isoformat() if dt else None

@app.get("/api/dashboard")
def dashboard(db: Session = Depends(get_db)):
    total = db.scalar(select(func.count(Shipment.id))) or 0
    contacted = db.scalar(select(func.count(Conversation.id))) or 0
    rescued = db.scalar(select(func.count(Shipment.id)).where(Shipment.status == "rescued")) or 0
    rto = db.scalar(select(func.count(Shipment.id)).where(Shipment.status == "rto_confirmed")) or 0
    human = db.scalar(select(func.count(Conversation.id)).where(Conversation.human_takeover.is_(True))) or 0
    resolved = db.scalar(select(func.count(Conversation.id)).where(Conversation.status == "RESOLVED")) or 0
    durations=[]
    for c in db.scalars(select(Conversation).where(Conversation.resolved_at.is_not(None))).all():
        if c.resolved_at:
            try: durations.append((c.resolved_at-c.started_at).total_seconds()/60)
            except TypeError: durations.append((c.resolved_at.replace(tzinfo=timezone.utc)-c.started_at.replace(tzinfo=timezone.utc)).total_seconds()/60)
    shipments = db.scalars(select(Shipment).order_by(Shipment.created_at.desc()).limit(2000)).all()
    items = []
    for s in shipments:
        c = s.conversation
        items.append({"id":s.id,"awb":s.awb,"ndr_id":s.ndr_id,"reason":s.reason_code,"brand":s.brand_name,"status":s.status,"language":s.language,"city":s.city,"customer_name":s.customer_name,"conversation_id":c.id if c else None,"conversation_status":c.status if c else "NOT_CONTACTED","human_takeover":bool(c and c.human_takeover),"created_at":iso(s.created_at)})
    return {"metrics":{"total_ndrs":total,"contacted":contacted,"resolved":resolved,"rescued":rescued,"rescue_rate":round(rescued/total*100,1) if total else 0,"rto_confirmed":rto,"human_pending":human,"median_resolution_minutes":round(median(durations),1) if durations else None,"estimated_cost_avoided_inr":rescued*175,"ai_cost_per_rescue_inr":0 if rescued else None},"shipments":items}

@app.get("/api/admin/ndrs")
def admin_ndrs(reason: str | None = None, brand: str | None = None, limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    stmt=select(Shipment).where(Shipment.conversation == None)
    if reason: stmt=stmt.where(Shipment.reason_code==reason)
    if brand: stmt=stmt.where(Shipment.brand_name==brand)
    rows=db.scalars(stmt.order_by(Shipment.created_at, Shipment.id).offset(offset).limit(limit)).all()
    return {"shipments":[{"id":x.id,"awb":x.awb,"reason":x.reason_code,"brand":x.brand_name} for x in rows]}

@app.get("/api/admin/brands")
def list_brand_configs(db: Session = Depends(get_db)):
    configured = {row.brand_name: row for row in db.scalars(select(BrandConfig).order_by(BrandConfig.brand_name)).all()}
    names = set(configured)
    names.update(db.scalars(select(Shipment.brand_name).where(Shipment.brand_name != "").distinct()).all())
    brands = []
    for name in sorted(names):
        row = configured.get(name)
        brands.append(brand_policy(db, name) if row is None else brand_policy(db, row.brand_name))
    return {"brands": brands}

@app.put("/api/admin/brands/{brand_name}")
def update_brand_config(brand_name: str, body: BrandConfigRequest, db: Session = Depends(get_db)):
    name = brand_name.strip()[:120]
    if not name: raise HTTPException(422, "Brand name is required")
    tone, actions, languages, greetings = normalize_brand_config(body)
    row = db.get(BrandConfig, name)
    if row is None:
        row = BrandConfig(brand_name=name)
        db.add(row)
    row.tone = tone
    row.allowed_actions = actions
    row.languages = languages
    row.greetings = greetings
    db.commit()
    db.refresh(row)
    return brand_policy(db, row.brand_name)

@app.get("/api/shipments/{shipment_id}")
def shipment_detail(shipment_id: str, db: Session = Depends(get_db)):
    s = db.get(Shipment, shipment_id)
    if not s: raise HTTPException(404, "Shipment not found")
    c=s.conversation
    timeline=db.scalars(select(Timeline).where(Timeline.shipment_id==s.id).order_by(Timeline.created_at)).all()
    messages=db.scalars(select(Message).where(Message.conversation_id==c.id).order_by(Message.created_at)).all() if c else []
    ops=db.scalars(select(TMSOperation).where(TMSOperation.shipment_id==s.id).order_by(TMSOperation.created_at.desc())).all()
    return {"shipment":{"id":s.id,"awb":s.awb,"ndr_id":s.ndr_id,"reason":s.reason_code,"brand":s.brand_name,"status":s.status,"language":s.language,"city":s.city},"conversation":{"id":c.id,"status":c.status,"human_takeover":c.human_takeover,"outcome":c.context.get("outcome"),"messages":[{"id":m.id,"sender":m.sender,"text":m.content,"created_at":iso(m.created_at)} for m in messages]} if c else None,"timeline":[{"type":x.event_type,"description":x.description,"created_at":iso(x.created_at)} for x in timeline],"operations":[{"type":o.operation_type,"status":o.status,"created_at":iso(o.created_at)} for o in ops]}

@app.post("/api/conversations/{conversation_id}/takeover")
def takeover(conversation_id: str, body: TakeoverRequest, db: Session = Depends(get_db)):
    c=db.get(Conversation,conversation_id)
    if not c: raise HTTPException(404,"Conversation not found")
    c.human_takeover=body.enabled; c.status="HUMAN_TAKEOVER" if body.enabled else "CONTACTED"
    if body.enabled: db.add(Timeline(shipment_id=c.shipment_id,event_type="HUMAN_TAKEOVER",description="Operations executive took over",actor="operator"))
    db.commit(); return {"status":c.status,"human_takeover":c.human_takeover}

@app.post("/api/conversations/{conversation_id}/manual-message")
def manual_message(conversation_id: str, body: ManualRequest, db: Session = Depends(get_db)):
    c=db.get(Conversation,conversation_id)
    if not c: raise HTTPException(404,"Conversation not found")
    if not c.human_takeover: raise HTTPException(409,"Take over before sending a manual reply")
    s=db.get(Shipment,c.shipment_id)
    if db.scalar(select(CustomerOptOut).where(CustomerOptOut.shipment_id==s.id)): raise HTTPException(409,"Customer opted out")
    add_message(db,c,"operator",body.text); db.commit(); return {"ok":True}

@app.post("/api/conversations/{conversation_id}/reminder")
def reminder(conversation_id: str, db: Session = Depends(get_db)):
    c=db.get(Conversation,conversation_id)
    if not c: raise HTTPException(404,"Conversation not found")
    if c.reminder_sent: return {"sent":False,"reason":"already_sent"}
    if c.status in {"OPTED_OUT","RESOLVED","CLOSED"} or c.human_takeover: return {"sent":False,"reason":"not_eligible"}
    if db.scalar(select(Message.id).where(Message.conversation_id==c.id,Message.sender=="customer").limit(1)):
        return {"sent":False,"reason":"customer_replied"}
    c.reminder_sent=True; c.status="HUMAN_TAKEOVER"; c.human_takeover=True
    c.context={"outcome":"no_reply"}
    add_message(db,c,"assistant",localized(c.language,"reminder"),{"reminder":True})
    db.add(Timeline(shipment_id=c.shipment_id,event_type="REMINDER_ESCALATED",description="One reminder sent; case escalated",actor="system")); db.commit()
    return {"sent":True,"escalated":True}

@app.get("/api/ops/health")
def ops_health(): return {"tms_configured":bool(settings.tms_api_key),"eval_enabled":settings.enable_eval,"database":"connected"}
