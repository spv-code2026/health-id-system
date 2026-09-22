"""Append-only audit log для MVP.

В production заменить на неизменяемый журнал (hash chain / WORM storage).
Каждая запись: actor, action, resource, result, timestamp, trace_id.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


logger = logging.getLogger("audit")


@dataclass
class AuditEvent:
    actor: str
    action: str
    resource: str
    result: str
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AuditLog:
    """In-memory audit log. Append-only (нет API для изменения/удаления)."""

    def __init__(self) -> None:
        self._events: list[dict[str, Any]] = []
        self._hashes: list[str] = []

    def record(self, event: AuditEvent) -> None:
        d = event.to_dict()
        prev = self._hashes[-1] if self._hashes else "GENESIS"
        payload = json.dumps(d, sort_keys=True, default=str)
        h = hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest()
        self._events.append(d)
        self._hashes.append(h)
        logger.info("audit_event %s", payload)

    def all(self) -> list[dict[str, Any]]:
        return list(self._events)

    def verify_chain(self) -> bool:
        prev = "GENESIS"
        for d, h in zip(self._events, self._hashes):
            payload = json.dumps(d, sort_keys=True, default=str)
            expected = hashlib.sha256(f"{prev}|{payload}".encode()).hexdigest()
            if expected != h:
                return False
            prev = h
        return True


audit = AuditLog()
