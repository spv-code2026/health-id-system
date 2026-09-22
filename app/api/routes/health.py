from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.config import settings

router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict:
    return {"status": "ok", "version": settings.app_version}


@router.get("/ready")
async def ready() -> JSONResponse:
    checks = {
        "config_dir": settings.config_dir.exists(),
        "data_dir": settings.data_dir.exists(),
    }
    is_ready = all(checks.values())
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={
            "status": "ready" if is_ready else "not_ready",
            "checks": checks,
        },
    )
