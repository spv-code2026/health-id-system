from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.common.db import AsyncSessionLocal
from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict:
    """Liveness сервиса (быстрый отклик без блокирующих зависимостей)."""
    return {"status": "ok", "version": settings.app_version}


@router.get("/ready")
async def ready(request: Request) -> JSONResponse:
    """Readiness зависимостей сервиса (ТЗ УКЗ-17 §8.3)."""
    db_ok = True
    if AsyncSessionLocal is not None:
        db_ok = False
        try:
            async with AsyncSessionLocal() as db:
                await db.execute(text("SELECT 1"))
                db_ok = True
        except Exception:
            db_ok = False

    checks = {
        "config_dir": settings.config_dir.exists(),
        "data_dir": settings.data_dir.exists(),
        "database": db_ok,
    }
    model_loaded = hasattr(request.app.state, "matcher") and request.app.state.matcher is not None
    is_ready = all(checks.values())

    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "version": settings.app_version,
            "checks": checks,
            "components": {
                "database": "up" if db_ok else "down",
                "ml_model": "loaded" if model_loaded else "lazy_or_unloaded",
            },
        },
    )
