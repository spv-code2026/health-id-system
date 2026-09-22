"""Проверка, что sensitive значения не попадают в логи."""
from __future__ import annotations

import logging

SENSITIVE_KEYS = {
    "reference_image_ref",
    "consent_or_legal_basis_ref",
    "raw_video",
    "video",
    "embedding",
    "face_embedding",
    "source_video_url",
    "page_url",
    "password",
    "token",
    "secret",
}


def redact(payload: dict) -> dict:
    """Возвращает копию dict с заменой sensitive-значений на '***'."""
    out = {}
    for k, v in payload.items():
        if k.lower() in SENSITIVE_KEYS:
            out[k] = "***"
        elif isinstance(v, dict):
            out[k] = redact(v)
        else:
            out[k] = v
    return out


class RedactionFilter(logging.Filter):
    """Простой фильтр: не пропускает сообщения, содержащие raw media."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = str(record.getMessage()).lower()
        for needle in ("raw_video", "face_embedding", "source_video_url"):
            if needle in msg:
                return False
        return True
