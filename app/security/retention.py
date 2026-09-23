"""Retention и deletion для временных media/evidence (A17-12).

По ТЗ УКЗ-17:
- Raw video/frames: 0 часов (сразу удаляются)
- Temporary review buffer: 24 часа (approved policy)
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


@dataclass
class RetentionItem:
    item_id: str
    retention_class: RetentionClass
    created_at: str
    deleted_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "retention_class": self.retention_class.value,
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


class RetentionStore:
    def __init__(self) -> None:
        self._items: dict[str, RetentionItem] = {}

    def register(
        self,
        retention_class: RetentionClass,
        created_at: str | None = None,
    ) -> RetentionItem:
        item_id = str(uuid4())
        item = RetentionItem(
            item_id=item_id,
            retention_class=retention_class,
            created_at=created_at or datetime.now(timezone.utc).isoformat(),
        )
        self._items[item_id] = item
        return item

    def all(self) -> list[RetentionItem]:
        return list(self._items.values())

    def count(self) -> int:
        return len(self._items)

    def clear(self) -> None:
        self._items.clear()

    def delete_expired(self, now: datetime | None = None) -> DeletionReport:
        now = now or datetime.now(timezone.utc)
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
                created = datetime.fromisoformat(item.created_at)
            except Exception:
                continue
            if hours == 0 or (now - created) >= timedelta(hours=hours):
                item.deleted_at = now.isoformat()
                deleted.append(item.to_dict())
                logger.info("retention_deleted item_id=%s class=%s",
                            item.item_id, item.retention_class.value)

        return DeletionReport(
            deleted_count=len(deleted),
            checked_count=checked,
            deleted_items=deleted,
        )


retention_store = RetentionStore()
