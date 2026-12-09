"""Асинхронное хранилище verification sessions (PostgreSQL + in-memory режим для тестов)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import DateTime, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import AsyncSessionLocal, Base
from app.contours.identity.face_matcher import (
    BLUR_THRESHOLD,
    FACE_PRESENCE_FAIL,
    FACE_PRESENCE_WARN,
    HEAD_POSE_PITCH_MAX,
    HEAD_POSE_ROLL_MAX,
    HEAD_POSE_YAW_MAX,
    LIGHTING_BRIGHTNESS_MAX,
    LIGHTING_BRIGHTNESS_MIN,
    MULTIPLE_FACES_RATE_FAIL,
    MULTIPLE_FACES_RATE_WARN,
    OCCLUSION_MAX,
)
from app.contours.identity.router import MATCH_BORDERLINE_LOW, MATCH_THRESHOLD

REVIEW_STATUS_MAPPING = {
    "confirmed_same": "verified",
    "confirmed_different": "not_verified",
    "retry_required": "not_evaluable",
    "unable_to_decide": "not_evaluable",
}


def compute_config_snapshot_hash() -> str:
    snapshot = {
        "algorithm_version": "face_yunet_sface_v1",
        "quality_profile": "identity_v1",
        "match_threshold": MATCH_THRESHOLD,
        "match_borderline_low": MATCH_BORDERLINE_LOW,
        "face_presence_warn": FACE_PRESENCE_WARN,
        "face_presence_fail": FACE_PRESENCE_FAIL,
        "multiple_faces_warn": MULTIPLE_FACES_RATE_WARN,
        "multiple_faces_fail": MULTIPLE_FACES_RATE_FAIL,
        "head_pose_yaw_max": HEAD_POSE_YAW_MAX,
        "head_pose_pitch_max": HEAD_POSE_PITCH_MAX,
        "head_pose_roll_max": HEAD_POSE_ROLL_MAX,
        "blur_threshold": BLUR_THRESHOLD,
        "lighting_min": LIGHTING_BRIGHTNESS_MIN,
        "lighting_max": LIGHTING_BRIGHTNESS_MAX,
        "occlusion_max": OCCLUSION_MAX,
    }
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()


class VerificationSessionModel(Base):
    __tablename__ = "verification_sessions"
    verification_session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    reference_image_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    consent_or_legal_basis_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    correlation_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    client_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="created")
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    trace_id: Mapped[str] = mapped_column(String(36), nullable=False, default=lambda: str(uuid4()))
    review_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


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

    @classmethod
    def from_orm(cls, m: VerificationSessionModel) -> VerificationSession:
        return cls(
            verification_session_id=m.verification_session_id,
            reference_image_ref=m.reference_image_ref,
            consent_or_legal_basis_ref=m.consent_or_legal_basis_ref,
            correlation_ref=m.correlation_ref,
            client_context=json.loads(m.client_context) if m.client_context else None,
            status=m.status,
            result=json.loads(m.result) if m.result else None,
            created_at=m.created_at.isoformat() if m.created_at else "",
            completed_at=m.completed_at.isoformat() if m.completed_at else None,
            trace_id=m.trace_id,
            review_id=m.review_id,
        )


class SessionStore:
    def __init__(self) -> None:
        self._force_memory: bool = False
        self._sessions: dict[str, VerificationSession] = {}
        self._idempotency: dict[str, str] = {}

    @property
    def _use_memory(self) -> bool:
        return self._force_memory or AsyncSessionLocal is None

    def set_memory_mode(self, enabled: bool) -> None:
        self._force_memory = enabled

    def clear(self) -> None:
        self._sessions.clear()
        self._idempotency.clear()

    async def create(
        self,
        reference_image_ref: str,
        consent_or_legal_basis_ref: str,
        correlation_ref: str | None,
        client_context: dict[str, Any] | None,
        idempotency_key: str,
    ) -> tuple[VerificationSession, bool]:
        if self._use_memory:
            if idempotency_key in self._idempotency:
                sid = self._idempotency[idempotency_key]
                return self._sessions[sid], True
            sid = str(uuid4())
            session = VerificationSession(
                verification_session_id=sid,
                reference_image_ref=reference_image_ref,
                consent_or_legal_basis_ref=consent_or_legal_basis_ref,
                correlation_ref=correlation_ref,
                client_context=client_context,
            )
            self._sessions[sid] = session
            self._idempotency[idempotency_key] = sid
            return session, False

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            stmt = select(VerificationSessionModel).filter(
                VerificationSessionModel.idempotency_key == idempotency_key
            )
            result = await db.execute(stmt)
            existing = result.scalars().first()
            if existing:
                return VerificationSession.from_orm(existing), True

            sid = str(uuid4())
            model = VerificationSessionModel(
                verification_session_id=sid,
                idempotency_key=idempotency_key,
                reference_image_ref=reference_image_ref,
                consent_or_legal_basis_ref=consent_or_legal_basis_ref,
                correlation_ref=correlation_ref,
                client_context=json.dumps(client_context) if client_context else None,
                status="created",
            )
            db.add(model)
            await db.commit()
            await db.refresh(model)
            return VerificationSession.from_orm(model), False

    async def get(self, sid: str) -> VerificationSession | None:
        if self._use_memory:
            return self._sessions.get(sid)

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            model = await db.get(VerificationSessionModel, sid)
            return VerificationSession.from_orm(model) if model else None

    async def complete(self, sid: str, result: dict[str, Any]) -> VerificationSession | None:
        status_val = result.get("status", "not_evaluable")
        review_id = result.get("review_id")
        if status_val == "manual_review" and not review_id:
            review_id = str(uuid4())
            result = {**result, "review_id": review_id, "review_required": True}

        if self._use_memory:
            s = self._sessions.get(sid)
            if not s:
                return None
            s.status = status_val
            s.result = result
            s.completed_at = datetime.now(timezone.utc).isoformat()
            if review_id:
                s.review_id = review_id
            return s

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            model = await db.get(VerificationSessionModel, sid)
            if not model:
                return None
            model.status = status_val
            model.result = json.dumps(result)
            model.completed_at = datetime.now(timezone.utc)
            if review_id:
                model.review_id = review_id
            await db.commit()
            await db.refresh(model)
            return VerificationSession.from_orm(model)

    async def save_review(
        self,
        sid: str,
        decision: str,
        reviewer: str,
        comment: str | None = None,
    ) -> tuple[VerificationSession, str, str] | None:
        """Сохраняет решение manual review без перезаписи исходных scores (ТЗ §7.3)."""
        final_status = REVIEW_STATUS_MAPPING[decision]
        reviewed_at = datetime.now(timezone.utc).isoformat()

        if self._use_memory:
            s = self._sessions.get(sid)
            if not s:
                return None
            prev_status = s.status
            if not s.review_id:
                s.review_id = str(uuid4())
            if s.result is None:
                s.result = {"verification_session_id": sid}
            s.result["status"] = final_status
            s.result["review_id"] = s.review_id
            s.result["review"] = {
                "review_id": s.review_id,
                "decision": decision,
                "previous_status": prev_status,
                "reviewer": reviewer,
                "comment": comment,
                "reviewed_at": reviewed_at,
            }
            s.status = final_status
            return s, prev_status, final_status

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            model = await db.get(VerificationSessionModel, sid)
            if not model:
                return None
            prev_status = model.status
            if not model.review_id:
                model.review_id = str(uuid4())
            res_dict = json.loads(model.result) if model.result else {"verification_session_id": sid}
            res_dict["status"] = final_status
            res_dict["review_id"] = model.review_id
            res_dict["review"] = {
                "review_id": model.review_id,
                "decision": decision,
                "previous_status": prev_status,
                "reviewer": reviewer,
                "comment": comment,
                "reviewed_at": reviewed_at,
            }
            model.result = json.dumps(res_dict)
            model.status = final_status
            await db.commit()
            await db.refresh(model)
            return VerificationSession.from_orm(model), prev_status, final_status

    async def list_all(
        self,
        status: str | None = None,
        limit: int | None = None,
    ) -> list[VerificationSession]:
        if self._use_memory:
            items = list(self._sessions.values())
            if status:
                items = [s for s in items if s.status == status]
            items.sort(key=lambda x: x.created_at, reverse=True)
            return items[:limit] if limit else items

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            stmt = select(VerificationSessionModel).order_by(
                VerificationSessionModel.created_at.desc()
            )
            if status:
                stmt = stmt.filter(VerificationSessionModel.status == status)
            if limit:
                stmt = stmt.limit(limit)
            res = await db.execute(stmt)
            return [VerificationSession.from_orm(m) for m in res.scalars().all()]


store = SessionStore()
