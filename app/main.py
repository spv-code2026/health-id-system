import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pythonjsonlogger import json as jsonlogger

from app.config import settings
from app.api.routes.health import router as health_router
from app.api.routes.intake import router as intake_router
from app.api.routes.research import router as research_router
from app.api.routes.governance import router as governance_router
from app.api.routes.verification import router as verification_router
from app.api.routes.retention import router as retention_router
from app.api.routes.ui import router as ui_router
from app.api.routes.ui_verify import router as ui_verify_router
from app.api.routes.ui_real import router as ui_real_router


def _setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(
        jsonlogger.JsonFormatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


_setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "app_started",
        extra={
            "env": settings.environment,
            "version": settings.app_version,
            "allow_real_data": settings.allow_real_data,
        },
    )
    if settings.allow_real_data and settings.environment == "synthetic":
        raise RuntimeError(
            "FATAL: real data flag cannot be enabled in synthetic environment"
        )
    yield
    logger.info("app_stopped")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
        docs_url="/docs" if settings.environment != "production" else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://localhost:3001"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_router)
    app.include_router(intake_router)
    app.include_router(research_router)
    app.include_router(governance_router)
    app.include_router(verification_router)
    app.include_router(retention_router)
    app.include_router(ui_router)
    app.include_router(ui_verify_router)
    app.include_router(ui_real_router)
    return app


app = create_app()
