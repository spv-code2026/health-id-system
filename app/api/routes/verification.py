import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse

from app.api.schemas.verification import (
    ReviewDecisionRequest,
    SessionCreated,
    SessionCreateRequest,
    SessionResult,
    VerificationStatus,
)
from app.adapters.ukz14 import adapter as ukz14_adapter
from app.contours.identity.router import DecisionRouter, RouterInput
from app.contours.identity.session_store import store
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["verification"])


@router.post("/verification/sessions", status_code=status.HTTP_201_CREATED)
async def create_session(
    payload: SessionCreateRequest,
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key"),
    actor: Actor = Depends(get_actor),
):
    if actor.role not in {"intake", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s, duplicate = store.create(
        reference_image_ref=payload.reference_image_ref,
        consent_or_legal_basis_ref=payload.consent_or_legal_basis_ref,
        correlation_ref=payload.correlation_ref,
        client_context=payload.client_context.model_dump() if payload.client_context else None,
        idempotency_key=x_idempotency_key,
    )

    audit.record(AuditEvent(
        actor=actor.actor_id,
        action="verification.create",
        resource=f"session:{s.verification_session_id}",
        result="duplicate" if duplicate else "created",
    ))

    body = SessionCreated(
        verification_session_id=UUID(s.verification_session_id),
        duplicate=duplicate,
    )
    return JSONResponse(
        status_code=200 if duplicate else 201,
        content=body.model_dump(mode="json"),
    )


@router.post("/verification/sessions/{sid}/complete")
async def complete_session(
    sid: str,
    actor: Actor = Depends(get_actor),
):
    """Завершение приёма media. В MVP — без реального видео (нет approved storage).
    Возвращает результат роутера на основе stub-метрик."""
    if actor.role not in {"intake", "admin"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s = store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")

    # MVP: real video intake не реализован — возвращаем not_evaluable
    result = SessionResult(
        verification_session_id=UUID(sid),
        status=VerificationStatus.NOT_EVALUABLE,
        decision_reason_codes=["media_invalid"],
        algorithm_version="ukz17_v0.1.0",
        model_versions={"matcher": "buffalo_l_v1", "pad": "not_connected"},
        config_snapshot_hash="sha256:mvp_stub",
        review_required=False,
        trace_id=s.trace_id,
    )

    store.complete(sid, result.model_dump(mode="json"))
    audit.record(AuditEvent(
        actor=actor.actor_id,
        action="verification.complete",
        resource=f"session:{sid}",
        result=result.status.value,
    ))
    return result


@router.get("/verification/sessions/{sid}")
async def get_session(sid: str, actor: Actor = Depends(get_actor)):
    if actor.role not in {"intake", "admin", "researcher", "identity_reviewer", "auditor"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s = store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")

    return {
        "verification_session_id": s.verification_session_id,
        "status": s.status,
        "result": s.result,
        "review_id": s.review_id,
        "created_at": s.created_at,
        "completed_at": s.completed_at,
        "trace_id": s.trace_id,
    }


@router.post("/identity-reviews/{sid}/decision")
async def review_decision(
    sid: str,
    payload: ReviewDecisionRequest,
    actor: Actor = Depends(get_actor),
):
    if actor.role != "identity_reviewer":
        raise HTTPException(status_code=403, detail="identity_reviewer role required")

    s = store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")

    # Map reviewer decision -> final status
    mapping = {
        "confirmed_same": "verified",
        "confirmed_different": "not_verified",
        "retry_required": "not_evaluable",
        "unable_to_decide": "not_evaluable",
    }
    final_status = mapping[payload.decision]

    if s.result:
        s.result["status"] = final_status
        s.result["review"] = {
            "decision": payload.decision,
            "reviewer": actor.actor_id,
            "comment": payload.comment,
        }
    s.status = final_status

    audit.record(AuditEvent(
        actor=actor.actor_id,
        action="identity_review.decision",
        resource=f"session:{sid}",
        result=final_status,
        detail={"decision": payload.decision},
    ))

    return {
        "verification_session_id": sid,
        "decision": payload.decision,
        "final_status": final_status,
    }


# --- UKZ-14 integration (whitelist output) ---

@router.get("/integrations/ukz14/{sid}")
async def ukz14_payload(sid: str, actor: Actor = Depends(get_actor)):
    """Возвращает whitelist payload для UKZ-14.

    Передаются только разрешённые поля. Raw media, embeddings и
    medical data не попадают наружу (ТЗ УКЗ-17 раздел 2.3).
    """
    if actor.role not in {"intake", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s = store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")
    if s.result is None:
        raise HTTPException(status_code=409, detail="session not completed yet")

    result = dict(s.result)
    result["correlation_ref"] = s.correlation_ref
    result["created_at"] = s.created_at
    result["completed_at"] = s.completed_at

    try:
        payload = ukz14_adapter.build_payload(result)
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))

    audit.record(AuditEvent(
        actor=actor.actor_id,
        action="ukz14.build_payload",
        resource=f"session:{sid}",
        result="ok",
    ))
    return payload
