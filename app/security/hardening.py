"""Модуль прикладной безопасности: шифрование evidence, rate limiting, path guard и headers."""
from __future__ import annotations

import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import hmac
import time
from collections import defaultdict, deque
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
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


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else "unknown"


class SlidingWindowRateLimiter:
    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: int = 60,
        detail: str = "Слишком много попыток входа, повторите позже",
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.detail = detail
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        q = self._hits[key]
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - q[0])) + 1)
            raise HTTPException(
                status_code=429,
                detail=self.detail,
                headers={"Retry-After": str(retry_after)},
            )
        q.append(now)

    def reset(self) -> None:
        self._hits.clear()


login_rate_limiter = SlidingWindowRateLimiter(
    max_requests=30,
    window_seconds=60,
    detail="Слишком много попыток входа, повторите позже",
)
api_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.api_rate_limit_per_min,
    window_seconds=60,
    detail="Превышен лимит запросов к API, повторите позже",
)
verify_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.verify_rate_limit_per_min,
    window_seconds=60,
    detail="Слишком много запросов на верификацию, повторите позже",
)


class GlobalApiRateLimitMiddleware(BaseHTTPMiddleware):
    EXEMPT_PATHS = {"/api/v1/health", "/api/v1/ready"}

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path not in self.EXEMPT_PATHS:
            try:
                api_rate_limiter.check(f"api:{get_client_ip(request)}")
            except HTTPException as exc:
                return JSONResponse(
                    status_code=exc.status_code,
                    content={"detail": exc.detail},
                    headers=exc.headers,
                )
        return await call_next(request)


class MLConcurrencyGuard:
    """Ограничивает число параллельных тяжёлых ML-инференсов (защита от DoS/OOM)."""

    def __init__(self, max_concurrency: int = 2, queue_timeout_s: float = 10.0) -> None:
        self.max_concurrency = max(1, int(max_concurrency))
        self.queue_timeout_s = max(0.05, float(queue_timeout_s))
        self._sem = asyncio.Semaphore(self.max_concurrency)
        self._active = 0

    @property
    def active(self) -> int:
        return self._active

    @asynccontextmanager
    async def acquire(self):
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=self.queue_timeout_s)
        except TimeoutError as exc:
            raise HTTPException(
                status_code=503,
                detail="Сервер биометрической проверки перегружен, повторите через несколько секунд",
                headers={"Retry-After": "5"},
            ) from exc
        self._active += 1
        try:
            yield
        finally:
            self._active = max(0, self._active - 1)
            self._sem.release()


ml_guard = MLConcurrencyGuard(
    max_concurrency=settings.ml_max_concurrency,
    queue_timeout_s=settings.ml_queue_timeout_s,
)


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
