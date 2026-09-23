"""In-memory хранилище verification sessions (MVP).

В production — PostgreSQL + Alembic. Не хранит raw media и embeddings.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4


@dataclass
class VerificationSession:
    verification_session_id: str
    reference_image_ref: str
    consent_or_legal_basis_ref: str
    correlation_ref: str | None
    client_context: dict[str, Any] | None
    status: str = "created"
    result: dict[str, Any] | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed_at: str | None = None
    trace_id: str = field(default_factory=lambda: str(uuid4()))
    review_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "verification_session_id": self.verification_session_id,
            "status": self.status,
            "reference_image_ref": self.reference_image_ref,
            "correlation_ref": self.correlation_ref,
            "client_context": self.client_context,
            "result": self.result,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
            "trace_id": self.trace_id,
            "review_id": self.review_id,
        }


class SessionStore:
    def __init__(self) -> None:
        self._by_id: dict[str, VerificationSession] = {}
        self._idempotency: dict[str, str] = {}

    def create(
        self,
        reference_image_ref: str,
        consent_or_legal_basis_ref: str,
        correlation_ref: str | None,
        client_context: dict[str, Any] | None,
        idempotency_key: str,
    ) -> tuple[VerificationSession, bool]:
        """Возвращает (session, duplicate)."""
        existing_id = self._idempotency.get(idempotency_key)
        if existing_id is not None:
            return self._by_id[existing_id], True

        sid = str(uuid4())
        s = VerificationSession(
            verification_session_id=sid,
            reference_image_ref=reference_image_ref,
            consent_or_legal_basis_ref=consent_or_legal_basis_ref,
            correlation_ref=correlation_ref,
            client_context=client_context,
        )
        self._by_id[sid] = s
        self._idempotency[idempotency_key] = sid
        return s, False

    def get(self, sid: str) -> VerificationSession | None:
        return self._by_id.get(sid)

    def complete(self, sid: str, result: dict[str, Any]) -> VerificationSession | None:
        s = self._by_id.get(sid)
        if s is None:
            return None
        s.status = result.get("status", "completed")
        s.result = result
        s.completed_at = datetime.now(timezone.utc).isoformat()
        return s

    def set_review(self, sid: str, review_id: str) -> None:
        s = self._by_id.get(sid)
        if s:
            s.review_id = review_id

    def count(self) -> int:
        return len(self._by_id)

    def clear(self) -> None:
        self._by_id.clear()
        self._idempotency.clear()


store = SessionStore()
