import logging
from uuid import UUID

from fastapi import APIRouter, Header, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.api.schemas.event import HealthEvent, IntakeAccepted
from app.common.store import store
from app.security.audit import AuditEvent, audit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/intake", tags=["intake"])


@router.post("/events", status_code=status.HTTP_201_CREATED)
async def intake_event(
    payload: dict,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key"),
    x_actor_id: str = Header(default="anonymous"),
):
    try:
        event = HealthEvent.model_validate(payload)
    except ValidationError as exc:
        logger.warning("intake_rejected reason=schema_invalid")
        await audit.arecord(AuditEvent(
            actor=x_actor_id,
            action="intake.reject",
            resource="health_event",
            result="schema_invalid",
        ))
        return JSONResponse(
            status_code=422,
            content={
                "status": "rejected",
                "reason_code": "schema_invalid",
                "detail": exc.errors(include_url=False, include_context=False),
            },
        )

    event_id = str(event.event_id)
    existing_id = store.get_by_idempotency(x_idempotency_key)
    if existing_id is not None:
        logger.info("intake_duplicate event_id=%s", existing_id)
        await audit.arecord(AuditEvent(
            actor=x_actor_id,
            action="intake.duplicate",
            resource=f"health_event:{existing_id}",
            result="duplicate",
        ))
        return JSONResponse(
            status_code=200,
            content=IntakeAccepted(
                event_id=UUID(existing_id), duplicate=True
            ).model_dump(mode="json"),
        )

    store.save_event(
        event_id=event_id,
        payload=event.model_dump(mode="json"),
        idempotency_key=x_idempotency_key,
    )
    logger.info("intake_accepted event_id=%s", event_id)
    await audit.arecord(AuditEvent(
        actor=x_actor_id,
        action="intake.accept",
        resource=f"health_event:{event_id}",
        result="accepted",
    ))
    return IntakeAccepted(event_id=event.event_id).model_dump(mode="json")
