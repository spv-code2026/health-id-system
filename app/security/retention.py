"""Retention и deletion для временных media/evidence (A17-12).

По ТЗ УКЗ-17:
- Raw video/frames: 0 часов (сразу удаляются)
- Temporary review buffer: 24 часа (approved policy, шифруется at rest)
- Face embeddings: 0 часов (не хранятся в MVP)
- Audit log: append-only (не удаляется автоматически)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from sqlalchemy import DateTime, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import AsyncSessionLocal, Base
from app.security.hardening import decrypt_sensitive, encrypt_sensitive

logger = logging.getLogger(__name__)


class RetentionClass(str, Enum):
    RAW_MEDIA = "raw_media"
    REVIEW_BUFFER = "review_buffer"
    EMBEDDING = "embedding"
    AUDIT_LOG = "audit_log"


RETENTION_HOURS: dict[RetentionClass, int] = {
    RetentionClass.RAW_MEDIA: 0,
    RetentionClass.REVIEW_BUFFER: 24,
    RetentionClass.EMBEDDING: 0,
    RetentionClass.AUDIT_LOG: -1,  # -1 = никогда
}


class RetentionItemModel(Base):
    __tablename__ = "retention_items"

    item_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    retention_class: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReviewEvidenceModel(Base):
    __tablename__ = "review_evidence"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    reference_preview_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    video_preview_b64: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


@dataclass
class RetentionItem:
    item_id: str
    retention_class: RetentionClass
    created_at: str
    deleted_at: str | None = None
    session_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "retention_class": self.retention_class.value,
            "session_id": self.session_id,
            "created_at": self.created_at,
            "deleted_at": self.deleted_at,
        }


@dataclass
class DeletionReport:
    deleted_count: int
    checked_count: int
    run_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    deleted_items: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "deleted_count": self.deleted_count,
            "checked_count": self.checked_count,
            "run_at": self.run_at,
            "deleted_items": self.deleted_items,
        }


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(val)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class RetentionStore:
    def __init__(self) -> None:
        self._items: dict[str, RetentionItem] = {}
        self._evidence: dict[str, dict[str, Any]] = {}
        self._memory_mode: bool = False

    def set_memory_mode(self, enabled: bool) -> None:
        self._memory_mode = enabled

    @property
    def use_memory(self) -> bool:
        return self._memory_mode or AsyncSessionLocal is None

    def register(
        self,
        retention_class: RetentionClass,
        created_at: str | None = None,
        session_id: str | None = None,
        immediate_deleted: bool = False,
    ) -> RetentionItem:
        item_id = str(uuid4())
        created_str = created_at or datetime.now(timezone.utc).isoformat()
        item = RetentionItem(
            item_id=item_id,
            retention_class=retention_class,
            created_at=created_str,
            deleted_at=created_str if immediate_deleted else None,
            session_id=session_id,
        )
        self._items[item_id] = item
        return item

    async def aregister(
        self,
        retention_class: RetentionClass,
        created_at: str | None = None,
        session_id: str | None = None,
        immediate_deleted: bool = False,
    ) -> RetentionItem:
        if self.use_memory:
            return self.register(
                retention_class,
                created_at=created_at,
                session_id=session_id,
                immediate_deleted=immediate_deleted,
            )
        item_id = str(uuid4())
        created_dt = _parse_dt(created_at)
        deleted_dt = created_dt if immediate_deleted else None
        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            db.add(
                RetentionItemModel(
                    item_id=item_id,
                    retention_class=retention_class.value,
                    session_id=session_id,
                    created_at=created_dt,
                    deleted_at=deleted_dt,
                )
            )
            await db.commit()
        return RetentionItem(
            item_id=item_id,
            retention_class=retention_class,
            created_at=created_dt.isoformat(),
            deleted_at=deleted_dt.isoformat() if deleted_dt else None,
            session_id=session_id,
        )

    def all(self) -> list[RetentionItem]:
        return list(self._items.values())

    async def aall(self) -> list[RetentionItem]:
        if self.use_memory:
            return self.all()
        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            res = await db.execute(
                select(RetentionItemModel).order_by(RetentionItemModel.created_at.desc())
            )
            rows = res.scalars().all()
            return [
                RetentionItem(
                    item_id=r.item_id,
                    retention_class=RetentionClass(r.retention_class),
                    created_at=_as_utc(r.created_at).isoformat(),
                    deleted_at=_as_utc(r.deleted_at).isoformat() if r.deleted_at else None,
                    session_id=r.session_id,
                )
                for r in rows
            ]

    def count(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        self._items.clear()
        self._evidence.clear()

    def delete_expired(self, now: datetime | None = None) -> DeletionReport:
        now = _as_utc(now or datetime.now(timezone.utc))
        deleted: list[dict[str, Any]] = []
        checked = 0

        for item in self._items.values():
            checked += 1
            if item.deleted_at is not None:
                continue
            hours = RETENTION_HOURS[item.retention_class]
            if hours < 0:
                continue
            try:
                created = _parse_dt(item.created_at)
            except Exception:
                continue
            if hours == 0 or (now - created) >= timedelta(hours=hours):
                item.deleted_at = now.isoformat()
                deleted.append(item.to_dict())
                logger.info("retention_deleted item_id=%s class=%s", item.item_id, item.retention_class.value)

        for ev in self._evidence.values():
            if ev["deleted_at"] is None and _as_utc(ev["expires_at"]) <= now:
                ev["deleted_at"] = now
                ev["reference_preview"] = None
                ev["video_preview"] = None

        return DeletionReport(
            deleted_count=len(deleted),
            checked_count=checked,
            deleted_items=deleted,
        )

    async def adelete_expired(self, now: datetime | None = None) -> DeletionReport:
        now = _as_utc(now or datetime.now(timezone.utc))
        if self.use_memory:
            return self.delete_expired(now=now)
        assert AsyncSessionLocal is not None
        deleted: list[dict[str, Any]] = []
        checked = 0
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(select(RetentionItemModel))).scalars().all()
            for r in rows:
                checked += 1
                if r.deleted_at is not None:
                    continue
                rc = RetentionClass(r.retention_class)
                hours = RETENTION_HOURS[rc]
                if hours < 0:
                    continue
                created = _as_utc(r.created_at)
                if hours == 0 or (now - created) >= timedelta(hours=hours):
                    r.deleted_at = now
                    item = RetentionItem(
                        item_id=r.item_id,
                        retention_class=rc,
                        created_at=created.isoformat(),
                        deleted_at=now.isoformat(),
                        session_id=r.session_id,
                    )
                    deleted.append(item.to_dict())
                    logger.info("retention_deleted item_id=%s class=%s", r.item_id, rc.value)

            ev_rows = (
                await db.execute(
                    select(ReviewEvidenceModel).where(ReviewEvidenceModel.deleted_at.is_(None))
                )
            ).scalars().all()
            for ev in ev_rows:
                if _as_utc(ev.expires_at) <= now:
                    ev.deleted_at = now
                    ev.reference_preview_b64 = None
                    ev.video_preview_b64 = None

            await db.commit()

        return DeletionReport(
            deleted_count=len(deleted),
            checked_count=checked,
            deleted_items=deleted,
        )

    async def asave_evidence(
        self,
        session_id: str,
        reference_preview: str | None,
        video_preview: str | None,
        ttl_hours: int = 24,
    ) -> None:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(hours=ttl_hours)
        enc_ref = encrypt_sensitive(reference_preview)
        enc_vid = encrypt_sensitive(video_preview)
        if self.use_memory:
            self._evidence[session_id] = {
                "reference_preview": enc_ref,
                "video_preview": enc_vid,
                "created_at": now,
                "expires_at": expires,
                "deleted_at": None,
            }
            self.register(RetentionClass.REVIEW_BUFFER, created_at=now.isoformat(), session_id=session_id)
            return

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            existing = await db.get(ReviewEvidenceModel, session_id)
            if existing is None:
                db.add(
                    ReviewEvidenceModel(
                        session_id=session_id,
                        reference_preview_b64=enc_ref,
                        video_preview_b64=enc_vid,
                        created_at=now,
                        expires_at=expires,
                        deleted_at=None,
                    )
                )
            else:
                existing.reference_preview_b64 = enc_ref
                existing.video_preview_b64 = enc_vid
                existing.created_at = now
                existing.expires_at = expires
                existing.deleted_at = None
            db.add(
                RetentionItemModel(
                    item_id=str(uuid4()),
                    retention_class=RetentionClass.REVIEW_BUFFER.value,
                    session_id=session_id,
                    created_at=now,
                    deleted_at=None,
                )
            )
            await db.commit()

    async def aget_evidence(
        self,
        session_id: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        now = _as_utc(now or datetime.now(timezone.utc))
        if self.use_memory:
            ev = self._evidence.get(session_id)
            if ev is None:
                return {
                    "session_id": session_id,
                    "available": False,
                    "expired": False,
                    "reference_preview": None,
                    "video_preview": None,
                    "expires_at": None,
                }
            exp = _as_utc(ev["expires_at"])
            if ev["deleted_at"] is not None or exp <= now:
                return {
                    "session_id": session_id,
                    "available": False,
                    "expired": True,
                    "reference_preview": None,
                    "video_preview": None,
                    "expires_at": exp.isoformat(),
                }
            return {
                "session_id": session_id,
                "available": True,
                "expired": False,
                "reference_preview": decrypt_sensitive(ev["reference_preview"]),
                "video_preview": decrypt_sensitive(ev["video_preview"]),
                "expires_at": exp.isoformat(),
            }

        assert AsyncSessionLocal is not None
        async with AsyncSessionLocal() as db:
            ev = await db.get(ReviewEvidenceModel, session_id)
            if ev is None:
                return {
                    "session_id": session_id,
                    "available": False,
                    "expired": False,
                    "reference_preview": None,
                    "video_preview": None,
                    "expires_at": None,
                }
            exp = _as_utc(ev.expires_at)
            if ev.deleted_at is not None or exp <= now:
                return {
                    "session_id": session_id,
                    "available": False,
                    "expired": True,
                    "reference_preview": None,
                    "video_preview": None,
                    "expires_at": exp.isoformat(),
                }
            return {
                "session_id": session_id,
                "available": True,
                "expired": False,
                "reference_preview": decrypt_sensitive(ev.reference_preview_b64),
                "video_preview": decrypt_sensitive(ev.video_preview_b64),
                "expires_at": exp.isoformat(),
            }


retention_store = RetentionStore()
