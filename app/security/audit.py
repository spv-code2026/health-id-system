"""Append-only audit log с hash-chain (PostgreSQL + in-memory для тестов)."""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import Integer, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import AsyncSessionLocal, Base

logger = logging.getLogger("audit")


class AuditEventModel(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    resource: Mapped[str] = mapped_column(String(256), nullable=False)
    result: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    detail_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)


@dataclass
class AuditEvent:
    actor: str
    action: str
    resource: str
    result: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AuditLog:
    def __init__(self) -> None:
        self._force_memory: bool = False
        self._events: list[dict[str, Any]] = []
        self._hashes: list[str] = []

    @property
    def _use_memory(self) -> bool:
        return self._force_memory or AsyncSessionLocal is None

    def set_memory_mode(self, enabled: bool) -> None:
        self._force_memory = enabled

    def clear(self) -> None:
        self._events.clear()
        self._hashes.clear()

    def record(self, event: AuditEvent) -> None:
        d = event.to_dict()
        prev = self._hashes[-1] if self._hashes else "GENESIS"
        payload = json.dumps(d, sort_keys=True, default=str)
        h = hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest()
        self._events.append(d)
        self._hashes.append(h)
        logger.info("audit_event %s", payload)

    async def arecord(self, event: AuditEvent) -> None:
        if self._use_memory:
            self.record(event)
            return
        d = event.to_dict()
        payload = json.dumps(d, sort_keys=True, default=str)
        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            last = (await db.execute(select(AuditEventModel.event_hash).order_by(AuditEventModel.id.desc()).limit(1))).first()
            prev = last[0] if last else "GENESIS"
            h = hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest()
            db.add(AuditEventModel(
                actor=d["actor"], action=d["action"], resource=d["resource"], result=d["result"],
                timestamp=d["timestamp"], trace_id=d["trace_id"],
                detail_json=json.dumps(d.get("detail", {}), sort_keys=True, default=str),
                prev_hash=prev, event_hash=h,
            ))
            await db.commit()
        logger.info("audit_event %s", payload)

    def all(self) -> list[dict[str, Any]]:
        return list(self._events)

    async def aall(self, limit: int = 200) -> list[dict[str, Any]]:
        if self._use_memory:
            return list(self._events)[-limit:][::-1]
        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(AuditEventModel).order_by(AuditEventModel.id.desc()).limit(limit))
            return [
                {"actor": r.actor, "action": r.action, "resource": r.resource, "result": r.result,
                 "timestamp": r.timestamp, "trace_id": r.trace_id,
                 "detail": json.loads(r.detail_json) if r.detail_json else {}}
                for r in res.scalars().all()
            ]

    def verify_chain(self) -> bool:
        prev = "GENESIS"
        for d, h in zip(self._events, self._hashes):
            payload = json.dumps(d, sort_keys=True, default=str)
            if hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest() != h:
                return False
            prev = h
        return True

    async def averify_chain(self) -> bool:
        if self._use_memory:
            return self.verify_chain()
        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(AuditEventModel).order_by(AuditEventModel.id.asc()))).scalars().all()
            prev = "GENESIS"
            for r in rows:
                if r.prev_hash != prev:
                    return False
                d = {"actor": r.actor, "action": r.action, "resource": r.resource, "result": r.result,
                     "timestamp": r.timestamp, "trace_id": r.trace_id,
                     "detail": json.loads(r.detail_json) if r.detail_json else {}}
                payload = json.dumps(d, sort_keys=True, default=str)
                if hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest() != r.event_hash:
                    return False
                prev = r.event_hash
            return True


audit = AuditLog()
