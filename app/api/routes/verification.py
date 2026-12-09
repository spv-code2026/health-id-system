import logging
import tempfile
from datetime import datetime
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile, status
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.adapters.ukz14 import adapter as ukz14_adapter
from app.api.schemas.verification import (
    LivenessResult,
    MatchResult,
    QualityCheckOut,
    ReviewDecisionRequest,
    SessionCreated,
    SessionCreateRequest,
    SessionResult,
    VerificationStatus,
)
from app.config import settings
from app.contours.identity.face_matcher import (
    BLUR_THRESHOLD,
    FACE_PRESENCE_FAIL,
    FACE_PRESENCE_WARN,
    HEAD_POSE_PITCH_MAX,
    HEAD_POSE_ROLL_MAX,
    HEAD_POSE_YAW_MAX,
    LIGHTING_BRIGHTNESS_MAX,
    LIGHTING_BRIGHTNESS_MIN,
    MULTIPLE_FACES_RATE_FAIL,
    MULTIPLE_FACES_RATE_WARN,
    OCCLUSION_MAX,
)
from app.contours.identity.pipeline import execute_1to1_pipeline
from app.contours.identity.router import MATCH_BORDERLINE_LOW, MATCH_THRESHOLD
from app.contours.identity.session_store import compute_config_snapshot_hash, store
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor
from app.security.retention import RetentionClass, retention_store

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

    s, duplicate = await store.create(
        reference_image_ref=payload.reference_image_ref,
        consent_or_legal_basis_ref=payload.consent_or_legal_basis_ref,
        correlation_ref=payload.correlation_ref,
        client_context=payload.client_context.model_dump() if payload.client_context else None,
        idempotency_key=x_idempotency_key,
    )

    await audit.arecord(AuditEvent(
        actor=actor.actor_id,
        action="verification.create",
        resource=f"session:{s.verification_session_id}",
        result="duplicate" if duplicate else "created",
        trace_id=s.trace_id,
    ))

    body = SessionCreated(verification_session_id=UUID(s.verification_session_id), duplicate=duplicate)
    return JSONResponse(status_code=200 if duplicate else 201, content=body.model_dump(mode="json"))


@router.post("/verification/sessions/{sid}/complete")
async def complete_session(
    sid: str,
    video: UploadFile | None = File(default=None),
    reference: UploadFile | None = File(default=None),
    actor: Actor = Depends(get_actor),
):
    """Завершение сессии: реальный 1:1 анализ при передаче media или безопасный отказ not_evaluable."""
    if actor.role not in {"intake", "admin"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s = await store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")

    config_hash = compute_config_snapshot_hash()
    if video is None:
        result = SessionResult(
            verification_session_id=UUID(sid),
            status=VerificationStatus.NOT_EVALUABLE,
            decision_reason_codes=["media_invalid"],
            algorithm_version="ukz17_v0.1.0",
            model_versions={"matcher": "yunet_sface_v1", "pad": "passive_temporal_pad_v1"},
            config_snapshot_hash=config_hash,
            review_required=False,
            trace_id=s.trace_id,
            audit_ref=s.trace_id,
        )
        updated = await store.complete(sid, result.model_dump(mode="json"))
        if updated:
            if updated.created_at:
                result.created_at = datetime.fromisoformat(updated.created_at)
            if updated.completed_at:
                result.completed_at = datetime.fromisoformat(updated.completed_at)
        await audit.arecord(AuditEvent(actor=actor.actor_id, action="verification.complete", resource=f"session:{sid}", result=result.status.value, trace_id=s.trace_id))
        return result

    vid_tmp: str | None = None
    ref_tmp: str | None = None
    try:
        with tempfile.NamedTemporaryFile(suffix=Path(video.filename or "v.mp4").suffix or ".mp4", delete=False) as fv:
            fv.write(await video.read())
            vid_tmp = fv.name
        if reference is not None:
            with tempfile.NamedTemporaryFile(suffix=Path(reference.filename or "r.jpg").suffix or ".jpg", delete=False) as fr:
                fr.write(await reference.read())
                ref_tmp = fr.name
            ref_path = Path(ref_tmp)
        else:
            ref_path = settings.datasets_dir / "references" / f"{s.reference_image_ref}.jpg"

        if not ref_path.exists():
            result = SessionResult(
                verification_session_id=UUID(sid),
                status=VerificationStatus.NOT_EVALUABLE,
                decision_reason_codes=["reference_unavailable"],
                algorithm_version="ukz17_v0.1.0",
                model_versions={"matcher": "yunet_sface_v1", "pad": "passive_temporal_pad_v1"},
                config_snapshot_hash=config_hash,
                review_required=False,
                trace_id=s.trace_id,
                audit_ref=s.trace_id,
            )
        else:
            out = await run_in_threadpool(execute_1to1_pipeline, Path(vid_tmp), ref_path)
            await retention_store.asave_evidence(sid, out.get("reference_preview"), out.get("video_preview"))
            result = SessionResult(
                verification_session_id=UUID(sid),
                status=VerificationStatus(out["status"]),
                decision_reason_codes=out["reason_codes"],
                match=MatchResult(score=out["match_score"], status="pass" if out["match_score"] is not None and out["match_score"] >= MATCH_THRESHOLD else "not_evaluable" if out["match_score"] is None else "fail"),
                liveness=LivenessResult(**out["liveness"]),
                quality_checks=[QualityCheckOut(**c) for c in out["quality_checks"]],
                algorithm_version=out["algorithm_version"],
                model_versions=out["model_versions"],
                config_snapshot_hash=out["config_snapshot_hash"],
                review_required=out["review_required"],
                trace_id=s.trace_id,
                audit_ref=s.trace_id,
            )
    finally:
        if vid_tmp:
            Path(vid_tmp).unlink(missing_ok=True)
        if ref_tmp:
            Path(ref_tmp).unlink(missing_ok=True)
        await retention_store.aregister(RetentionClass.RAW_MEDIA, session_id=sid, immediate_deleted=True)

    payload_dict = result.model_dump(mode="json")
    updated = await store.complete(sid, payload_dict)
    if updated:
        if updated.created_at:
            result.created_at = datetime.fromisoformat(updated.created_at)
        if updated.completed_at:
            result.completed_at = datetime.fromisoformat(updated.completed_at)
        result.review_id = updated.review_id
    await audit.arecord(AuditEvent(actor=actor.actor_id, action="verification.complete", resource=f"session:{sid}", result=result.status.value, trace_id=s.trace_id))
    return result


@router.get("/verification/sessions/{sid}")
async def get_session(sid: str, actor: Actor = Depends(get_actor)):
    if actor.role not in {"intake", "admin", "researcher", "identity_reviewer", "auditor"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    s = await store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")

    return {
        "verification_session_id": s.verification_session_id,
        "reference_image_ref": s.reference_image_ref,
        "status": s.status,
        "result": s.result,
        "review_id": s.review_id,
        "created_at": s.created_at,
        "completed_at": s.completed_at,
        "trace_id": s.trace_id,
    }


@router.post("/identity-reviews/{sid}/decision")
async def review_decision(sid: str, payload: ReviewDecisionRequest, actor: Actor = Depends(get_actor)):
    if actor.role != "identity_reviewer":
        raise HTTPException(status_code=403, detail="identity_reviewer role required")

    saved = await store.save_review(sid=sid, decision=payload.decision, reviewer=actor.actor_id, comment=payload.comment)
    if saved is None:
        raise HTTPException(status_code=404, detail="session not found")

    session, prev_status, final_status = saved
    await audit.arecord(AuditEvent(
        actor=actor.actor_id,
        action="identity_review.decision",
        resource=f"session:{sid}",
        result=final_status,
        trace_id=session.trace_id,
        detail={"decision": payload.decision, "previous_status": prev_status, "review_id": session.review_id},
    ))
    return {"verification_session_id": sid, "review_id": session.review_id, "previous_status": prev_status, "decision": payload.decision, "final_status": final_status}


@router.get("/algorithm-versions")
async def get_algorithm_versions(actor: Actor = Depends(get_actor)):
    if actor.role not in {"auditor", "admin", "researcher", "intake"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    return {
        "algorithm_version": "face_yunet_sface_v1",
        "quality_profile": "identity_v1",
        "config_snapshot_hash": compute_config_snapshot_hash(),
        "models": {"detector_matcher": "opencv_yunet_mit_sface_apache2", "pad": "passive_temporal_pad_v1"},
        "thresholds": {
            "match_threshold": MATCH_THRESHOLD,
            "match_borderline_low": MATCH_BORDERLINE_LOW,
            "face_presence_warn": FACE_PRESENCE_WARN,
            "face_presence_fail": FACE_PRESENCE_FAIL,
            "multiple_faces_warn": MULTIPLE_FACES_RATE_WARN,
            "multiple_faces_fail": MULTIPLE_FACES_RATE_FAIL,
            "head_pose_yaw_max": HEAD_POSE_YAW_MAX,
            "head_pose_pitch_max": HEAD_POSE_PITCH_MAX,
            "head_pose_roll_max": HEAD_POSE_ROLL_MAX,
            "blur_threshold": BLUR_THRESHOLD,
            "lighting_min": LIGHTING_BRIGHTNESS_MIN,
            "lighting_max": LIGHTING_BRIGHTNESS_MAX,
            "occlusion_max": OCCLUSION_MAX,
        },
    }


@router.get("/validation/reports")
async def get_validation_reports(actor: Actor = Depends(get_actor)):
    if actor.role not in {"auditor", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    reports_dir = Path("validation")
    reports = []
    if reports_dir.exists():
        for p in sorted(reports_dir.rglob("*.md")):
            reports.append({"path": str(p), "name": p.stem, "group": p.parent.name, "content": p.read_text(encoding="utf-8")})
    return {"reports": reports, "total": len(reports)}


@router.get("/integrations/ukz14/{sid}")
async def ukz14_payload(sid: str, actor: Actor = Depends(get_actor)):
    if actor.role not in {"intake", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    s = await store.get(sid)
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
    await audit.arecord(AuditEvent(actor=actor.actor_id, action="ukz14.build_payload", resource=f"session:{sid}", result="ok", trace_id=s.trace_id))
    return payload
