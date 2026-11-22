import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.api.schemas.event import HealthEvent
from app.common.store import store
from app.contours.research.engine import HealthIdEngine
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/research", tags=["research"])


class CalculationRequest(BaseModel):
    event_id: str
    algorithm_version: str = "descriptive_v0.1.0"


@router.post("/calculations", status_code=status.HTTP_200_OK)
async def calculate(
    req: CalculationRequest,
    actor: Actor = Depends(get_actor),
):
    if actor.role not in {"researcher", "admin"}:
        raise HTTPException(status_code=403, detail="researcher role required")

    raw = store.get_event(req.event_id)
    if raw is None:
        await audit.arecord(AuditEvent(
            actor=actor.actor_id, action="research.calculate",
            resource=f"event:{req.event_id}", result="not_found",
        ))
        raise HTTPException(status_code=404, detail="event not found")

    event = HealthEvent.model_validate(raw)
    engine = HealthIdEngine()
    if req.algorithm_version != engine.algorithm_version:
        raise HTTPException(
            status_code=400,
            detail=f"unknown algorithm_version: {req.algorithm_version}",
        )

    result = engine.calculate(event, history=[])
    await audit.arecord(AuditEvent(
        actor=actor.actor_id, action="research.calculate",
        resource=f"event:{req.event_id}", result=result.status,
        detail={"algorithm_version": engine.algorithm_version},
    ))
    logger.info("calculation_done event_id=%s status=%s",
                req.event_id, result.status)
    return result.to_dict()
