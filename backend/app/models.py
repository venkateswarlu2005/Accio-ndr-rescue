import uuid
from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

def now(): return datetime.now(timezone.utc)

class Shipment(Base):
    __tablename__ = "shipments"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    awb: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    ndr_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    reason_code: Mapped[str] = mapped_column(String(80), index=True)
    brand_name: Mapped[str] = mapped_column(String(120), default="", index=True)
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    language: Mapped[str] = mapped_column(String(20), default="en")
    city: Mapped[str] = mapped_column(String(120), default="")
    customer_name: Mapped[str] = mapped_column(String(160), default="")
    address: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    conversation: Mapped["Conversation"] = relationship(back_populates="shipment", uselist=False)
    timeline: Mapped[list["Timeline"]] = relationship(back_populates="shipment")

class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(40), default="INITIATED", index=True)
    language: Mapped[str] = mapped_column(String(20), default="en")
    workflow: Mapped[str] = mapped_column(String(80), default="")
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    human_takeover: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shipment: Mapped[Shipment] = relationship(back_populates="conversation")
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", cascade="all, delete-orphan")

class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    sender: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    conversation: Mapped[Conversation] = relationship(back_populates="messages")

class Timeline(Base):
    __tablename__ = "shipment_timeline"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(40), default="system")
    operation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    shipment: Mapped[Shipment] = relationship(back_populates="timeline")

class TMSOperation(Base):
    __tablename__ = "tms_operations"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_operation_idempotency"), Index("ix_ops_shipment_status", "shipment_id", "status"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), index=True)
    operation_type: Mapped[str] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(40), default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    response_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

class CustomerOptOut(Base):
    __tablename__ = "customer_opt_outs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    shipment_id: Mapped[str] = mapped_column(ForeignKey("shipments.id"), unique=True, index=True)
    source: Mapped[str] = mapped_column(String(40), default="customer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class BrandConfig(Base):
    __tablename__ = "brand_configs"
    brand_name: Mapped[str] = mapped_column(String(120), primary_key=True)
    tone: Mapped[str] = mapped_column(String(30), default="warm")
    allowed_actions: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["reattempt", "address_update", "prepaid", "rto", "opt_out"])
    languages: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["en", "hi", "hinglish", "ta"])
    greetings: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
