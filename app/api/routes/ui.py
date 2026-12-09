"""UI backend endpoints для Next.js frontend (PostgreSQL + SessionStore)."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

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
from app.contours.identity.router import MATCH_THRESHOLD, DecisionRouter, RouterInput
from app.contours.identity.session_store import compute_config_snapshot_hash, store
from app.security.audit import AuditEvent, audit
from app.security.auth import Actor, get_actor

router = APIRouter(prefix="/api/v1/ui", tags=["ui"])


@router.get("/dashboard")
async def dashboard(_: Actor = Depends(get_actor)):
    sessions = await store.list_all()
    by_status: dict[str, int] = {}
    reason_counts: dict[str, int] = {}
    latencies: list[float] = []

    for s in sessions:
        by_status[s.status] = by_status.get(s.status, 0) + 1
        if s.result:
            for r in s.result.get("decision_reason_codes", []):
                reason_counts[r] = reason_counts.get(r, 0) + 1
            if "latency_s" in s.result and s.result["latency_s"] is not None:
                latencies.append(float(s.result["latency_s"]))

    total = len(sessions)
    verified = by_status.get("verified", 0)
    manual = by_status.get("manual_review", 0)
    not_eval = by_status.get("not_evaluable", 0)
    not_ver = by_status.get("not_verified", 0)
    created = by_status.get("created", 0)

    top_reasons = sorted(
        [{"code": k, "count": v} for k, v in reason_counts.items()],
        key=lambda x: -x["count"],
    )[:5]

    return {
        "total_sessions": total,
        "verified_count": verified,
        "manual_review_count": manual,
        "not_evaluable_count": not_eval,
        "not_verified_count": not_ver,
        "created_count": created,
        "verified_pct": round(verified / total * 100, 1) if total else 0.0,
        "manual_review_pct": round(manual / total * 100, 1) if total else 0.0,
        "not_evaluable_pct": round(not_eval / total * 100, 1) if total else 0.0,
        "by_status": by_status,
        "pass_rate": round(verified / total, 4) if total else 0.0,
        "manual_review_rate": round(manual / total, 4) if total else 0.0,
        "not_evaluable_rate": round(not_eval / total, 4) if total else 0.0,
        "avg_latency_s": round(sum(latencies) / len(latencies), 3) if latencies else None,
        "top_reason_codes": top_reasons,
        "sessions": [
            {
                "id": s.verification_session_id,
                "status": s.status,
                "created_at": s.created_at,
            }
            for s in sessions[:20]
        ],
    }


@router.get("/sessions")
async def list_sessions(
    status: str | None = None,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _: Actor = Depends(get_actor),
):
    sessions = await store.list_all(status=status)
    items = []
    for s in sessions:
        if q and q.lower() not in s.verification_session_id.lower():
            continue
        match_score = None
        reasons: list[str] = []
        algo = "face_yunet_sface_v1"
        if s.result:
            if s.result.get("match"):
                match_score = s.result["match"].get("score")
            reasons = s.result.get("decision_reason_codes", [])
            algo = s.result.get("algorithm_version", algo)
        items.append({
            "verification_session_id": s.verification_session_id,
            "status": s.status,
            "reason_codes": reasons,
            "match_score": match_score,
            "algorithm_version": algo,
            "created_at": s.created_at,
            "completed_at": s.completed_at,
        })
    total = len(items)
    start = (page - 1) * page_size
    return {
        "total": total,
        "items": items[start : start + page_size],
        "page": page,
        "page_size": page_size,
    }


@router.get("/review-queue")
async def review_queue(_: Actor = Depends(get_actor)):
    sessions = await store.list_all(status="manual_review")
    items = []
    for s in sessions:
        match_score = None
        reasons: list[str] = []
        quality_checks = []
        if s.result:
            if s.result.get("match"):
                match_score = s.result["match"].get("score")
            reasons = s.result.get("decision_reason_codes", [])
            quality_checks = s.result.get("quality_checks", [])
        items.append({
            "verification_session_id": s.verification_session_id,
            "status": s.status,
            "reason_codes": reasons,
            "match_score": match_score,
            "quality_checks": quality_checks,
            "created_at": s.created_at,
            "trace_id": s.trace_id,
        })
    return {"items": items, "total": len(items)}


async def _handle_ui_review(sid: str, body: dict, actor: Actor) -> dict:
    if actor.role not in {"identity_reviewer", "admin"}:
        raise HTTPException(status_code=403, detail="identity_reviewer role required")

    decision = body.get("decision")
    comment = body.get("comment")
    if decision not in {"confirmed_same", "confirmed_different", "retry_required", "unable_to_decide"}:
        raise HTTPException(status_code=422, detail="invalid decision")

    saved = await store.save_review(
        sid=sid,
        decision=decision,
        reviewer=actor.actor_id,
        comment=comment,
    )
    if saved is None:
        raise HTTPException(status_code=404, detail="session not found")

    session, prev_status, final_status = saved
    await audit.arecord(AuditEvent(
        actor=actor.actor_id,
        action="identity_review.decision",
        resource=f"session:{sid}",
        result=final_status,
        trace_id=session.trace_id,
        detail={
            "decision": decision,
            "previous_status": prev_status,
            "review_id": session.review_id,
        },
    ))
    return {
        "verification_session_id": sid,
        "review_id": session.review_id,
        "previous_status": prev_status,
        "decision": decision,
        "final_status": final_status,
    }


@router.post("/review-queue/{sid}/decision")
async def ui_review_decision(
    sid: str,
    body: dict,
    actor: Actor = Depends(get_actor),
):
    return await _handle_ui_review(sid, body, actor)


@router.post("/sessions/{sid}/review")
async def review_via_ui(
    sid: str,
    body: dict,
    actor: Actor = Depends(get_actor),
):
    return await _handle_ui_review(sid, body, actor)


@router.get("/audit")
async def audit_list(
    limit: int = Query(default=100, ge=1, le=500),
    actor: Actor = Depends(get_actor),
):
    if actor.role not in {"auditor", "admin", "identity_reviewer"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    events = await audit.aall(limit=limit)
    return [
        {
            "actor": e["actor"],
            "action": e["action"],
            "resource": e["resource"],
            "result": e["result"],
            "timestamp": e["timestamp"],
            "trace_id": e["trace_id"],
        }
        for e in events
    ]


@router.post("/seed-demo")
async def seed_demo(actor: Actor = Depends(get_actor)):
    """Заполняет store демо-сессиями для UI (идемпотентно)."""
    if actor.role not in {"admin", "intake", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")

    router_ = DecisionRouter()
    config_hash = compute_config_snapshot_hash()
    scenarios = [
        {"match": 0.85, "pad": "pass", "ref": "ref-A",
         "quality": [{"name": "face_presence", "value": 0.92, "threshold": 0.7,
                      "unit": "ratio", "status": "pass", "calibration_ref": "v1"}]},
        {"match": 0.25, "pad": "pass", "ref": "ref-B",
         "quality": [{"name": "face_presence", "value": 0.85, "threshold": 0.7,
                      "unit": "ratio", "status": "pass", "calibration_ref": "v1"}]},
        {"match": 0.85, "pad": "not_evaluable", "ref": "ref-C",
         "quality": [{"name": "face_presence", "value": 0.88, "threshold": 0.7,
                      "unit": "ratio", "status": "pass", "calibration_ref": "v1"}]},
        {"match": 0.85, "pad": "pass", "ref": "ref-D",
         "quality": [{"name": "face_presence", "value": 0.30, "threshold": 0.7,
                      "unit": "ratio", "status": "fail", "calibration_ref": "v1"}]},
        {"match": 0.08, "pad": "pass", "ref": "ref-E",
         "quality": [{"name": "face_presence", "value": 0.90, "threshold": 0.7,
                      "unit": "ratio", "status": "pass", "calibration_ref": "v1"}]},
    ]
    seeded = 0
    for i, sc in enumerate(scenarios):
        s, duplicate = await store.create(
            reference_image_ref=sc["ref"],
            consent_or_legal_basis_ref=f"consent-{i}",
            correlation_ref=f"ukz14-{i}",
            client_context={"device_class": "pak-terminal"},
            idempotency_key=f"demo-seed-{i}",
        )
        if duplicate and s.result is not None:
            continue
        routed = router_.route(RouterInput(
            quality_checks=sc["quality"],
            match_score=sc["match"],
            pad_status=sc["pad"],
        ))
        await store.complete(s.verification_session_id, {
            "verification_session_id": s.verification_session_id,
            "status": routed.status,
            "decision_reason_codes": routed.reason_codes,
            "algorithm_version": "ukz17_v0.1.0",
            "config_snapshot_hash": config_hash,
            "match": {"score": sc["match"], "status": "evaluated",
                      "threshold_profile": "identity_v1_0_31"},
            "liveness": {"status": sc["pad"], "method": "passive_pad_v0"},
            "quality_checks": sc["quality"],
            "review_required": routed.review_required,
        })
        seeded += 1
    return {"seeded": seeded, "total_scenarios": len(scenarios)}


@router.get("/config")
async def get_config(_: Actor = Depends(get_actor)):
    return {
        "algorithm_version": "face_yunet_sface_v1",
        "quality_profile": "identity_v1",
        "config_snapshot_hash": compute_config_snapshot_hash(),
        "match_threshold": MATCH_THRESHOLD,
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
    }


@router.get("/reports")
async def list_reports(_: Actor = Depends(get_actor)):
    reports_dir = Path("validation")
    out = []
    if reports_dir.exists():
        for p in sorted(reports_dir.rglob("*.md")):
            out.append({
                "path": str(p),
                "name": p.stem,
                "group": p.parent.name,
                "content": p.read_text(encoding="utf-8"),
            })
    return {"reports": out}


@router.get("/sessions/{sid}/evidence")
async def get_session_evidence(sid: str, actor: Actor = Depends(get_actor)):
    if actor.role not in {"identity_reviewer", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    from app.security.retention import retention_store
    return await retention_store.aget_evidence(sid)


@router.get("/sessions/{sid}/ukz14")
async def preview_ukz14_payload(sid: str, actor: Actor = Depends(get_actor)):
    if actor.role not in {"intake", "admin", "researcher", "auditor", "identity_reviewer"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    from app.adapters.ukz14 import adapter as ukz14_adapter
    s = await store.get(sid)
    if s is None:
        raise HTTPException(status_code=404, detail="session not found")
    if s.result is None:
        raise HTTPException(status_code=409, detail="session not completed yet")
    result = dict(s.result)
    result["correlation_ref"] = s.correlation_ref
    result["created_at"] = s.created_at
    result["completed_at"] = s.completed_at
    return ukz14_adapter.build_payload(result)


@router.get("/retention")
async def ui_retention_status(actor: Actor = Depends(get_actor)):
    if actor.role not in {"auditor", "admin", "researcher"}:
        raise HTTPException(status_code=403, detail="role not allowed")
    from app.security.retention import retention_store
    items = await retention_store.aall()
    by_class: dict[str, int] = {}
    for i in items:
        k = i.retention_class.value
        by_class[k] = by_class.get(k, 0) + 1
    return {
        "total": len(items),
        "by_class": by_class,
        "deleted": sum(1 for i in items if i.deleted_at is not None),
    }


@router.post("/retention/cleanup")
async def ui_retention_cleanup(actor: Actor = Depends(get_actor)):
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="admin role required")
    from app.security.retention import retention_store
    report = await retention_store.adelete_expired()
    await audit.arecord(AuditEvent(
        actor=actor.actor_id,
        action="retention.run_deletion",
        resource="retention_store",
        result="ok",
        detail={"deleted_count": report.deleted_count},
    ))
    return report.to_dict()
