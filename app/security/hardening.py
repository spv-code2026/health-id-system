"""Модуль прикладной безопасности: шифрование evidence, rate limiting, path guard и headers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, UploadFile
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

ENC_PREFIX = "enc:v1:"


@lru_cache(maxsize=4)
def _build_fernet(secret_seed: str) -> Fernet:
    digest = hashlib.sha256(secret_seed.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _get_fernet() -> Fernet:
    seed = settings.evidence_encryption_key or f"{settings.jwt_secret}|ukz17-evidence-at-rest"
    return _build_fernet(seed)


def encrypt_sensitive(value: str | None) -> str | None:
    if value is None or value == "":
        return value
    if value.startswith(ENC_PREFIX):
        return value
    token = _get_fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_sensitive(value: str | None) -> str | None:
    if value is None or not value.startswith(ENC_PREFIX):
        return value
    raw = value[len(ENC_PREFIX):].encode("ascii")
    try:
        return _get_fernet().decrypt(raw).decode("utf-8")
    except InvalidToken:
        return None


def safe_resolve_under(base_dir: Path, unsafe_name: str) -> Path:
    """Защита от Path Traversal при обращении к файлам эталонов и архивных видео."""
    cleaned = (unsafe_name or "").strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or "\x00" in cleaned:
        raise HTTPException(status_code=400, detail="Некорректный идентификатор файла")
    base_resolved = base_dir.resolve()
    target = (base_resolved / cleaned).resolve()
    if not target.is_relative_to(base_resolved):
        raise HTTPException(status_code=400, detail="Доступ за пределы каталога запрещён")
    return target


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


async def read_upload_limited(upload: UploadFile, max_bytes: int | None = None) -> bytes:
    limit = max_bytes if max_bytes is not None else settings.max_upload_mb * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail=f"Размер файла превышает лимит ({settings.max_upload_mb} МБ)")
        chunks.append(chunk)
    return b"".join(chunks)


def validate_media_magic(data: bytes, kind: str) -> None:
    """Проверка magic bytes для загружаемых видео и фото."""
    if len(data) < 12:
        raise HTTPException(status_code=422, detail="Пустой или повреждённый медиафайл")
    if kind == "image":
        ok = (
            data.startswith(b"\xff\xd8\xff")
            or data.startswith(b"\x89PNG\r\n\x1a\n")
            or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
            or data.startswith(b"BM")
        )
        if not ok:
            raise HTTPException(status_code=422, detail="Неподдерживаемый формат изображения (ожидается JPG/PNG/WEBP)")
    elif kind == "video":
        ok = (
            data[4:8] == b"ftyp"
            or (data[:4] == b"RIFF" and data[8:12] == b"AVI ")
            or data.startswith(b"\x1aE\xdf\xa3")
            or data.startswith(b"OggS")
        )
        if not ok:
            raise HTTPException(status_code=422, detail="Неподдерживаемый формат видео (ожидается MP4/MOV/AVI/MKV/WEBM)")


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        q = self._hits[key]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            raise HTTPException(status_code=429, detail="Слишком много попыток входа, повторите позже")
        q.append(now)

    def reset(self) -> None:
        self._hits.clear()


login_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=()")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
