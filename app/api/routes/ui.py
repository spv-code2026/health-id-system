"""UI-specific endpoints: login, dashboard, list, config."""
from __future__ import annotations

from collections import Counter
from statistics import mean, median
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from app.api.schemas.ui import (
    AuditEventOut,
    ConfigSnapshot,
    DashboardStats,
    LoginRequest,
    LoginResponse,
    SessionListItem,
    SessionListResponse,
)
from app.contours.identity.session_store import store
from app.security.audit import audit
from app.security.jwt_auth import authenticate, create_token, verify_token

router = APIRouter(prefix="/api/v1/ui", tags=["ui"])


def _require_auth(authorization: str | None = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing token")
    token = authorization.removeprefix("Bearer ").strip()
    payload = verify_token(token)
    if payload is None:
        raise HTTPException(status_code=401, detail="invalid token")
    return payload


# --- auth ---

@router.post("/login", response_model=LoginResponse)
async def login(req: LoginRequest) -> LoginResponse:
    user = authenticate(req.username, req.password)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = create_token(user["actor_id"], user["role"])
    return LoginResponse(
        access_token=token,
        role=user["role"],
        actor_id=user["actor_id"],
    )


# --- sessions list ---

@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    _: dict = Depends(_require_auth),
) -> SessionListResponse:
    sessions = list(store._by_id.values())
    sessions.sort(key=lambda s: s.created_at, reverse=True)

    items = []
    for s in sessions:
        r = s.result or {}
        match = (r.get("match") or {})
        reasons = r.get("decision_reason_codes") or []
        if status_filter and s.status != status_filter:
            continue
        if q and q.lower() not in s.verification_session_id.lower():
            continue
        items.append(SessionListItem(
            verification_session_id=s.verification_session_id,
            status=s.status,
            reason_codes=reasons,
            match_score=match.get("score"),
            algorithm_version=r.get("algorithm_version", "ukz17_v0.1.0"),
            created_at=s.created_at,
            completed_at=s.completed_at,
        ))

    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    return SessionListResponse(
        total=total, items=items[start:end],
        page=page, page_size=page_size,
    )


# --- dashboard ---

@router.get("/dashboard", response_model=DashboardStats)
async def dashboard(_: dict = Depends(_require_auth)) -> DashboardStats:
    sessions = list(store._by_id.values())
    n = len(sessions)
    if n == 0:
        return DashboardStats(
            total_sessions=0, by_status={},
            pass_rate=0.0, manual_review_rate=0.0, not_evaluable_rate=0.0,
        )

    by_status = Counter(s.status for s in sessions)
    pass_rate = by_status.get("verified", 0) / n
    mr_rate = by_status.get("manual_review", 0) / n
    ne_rate = by_status.get("not_evaluable", 0) / n

    # reason codes
    reasons_all: list[str] = []
    scores: list[float] = []
    for s in sessions:
        r = s.result or {}
        reasons_all.extend(r.get("decision_reason_codes") or [])
        m = (r.get("match") or {}).get("score")
        if m is not None:
            scores.append(m)

    top_reasons = [
        {"code": c, "count": n_}
        for c, n_ in Counter(reasons_all).most_common(5)
    ]

    return DashboardStats(
        total_sessions=n,
        by_status=dict(by_status),
        pass_rate=round(pass_rate, 4),
        manual_review_rate=round(mr_rate, 4),
        not_evaluable_rate=round(ne_rate, 4),
        avg_latency_s=round(mean(scores), 4) if scores else None,
        top_reason_codes=top_reasons,
    )


# --- audit ---

@router.get("/audit", response_model=list[AuditEventOut])
async def audit_list(
    limit: int = Query(default=100, ge=1, le=500),
    _: dict = Depends(_require_auth),
) -> list[AuditEventOut]:
    events = audit.all()[-limit:]
    return [
        AuditEventOut(
            actor=e["actor"], action=e["action"], resource=e["resource"],
            result=e["result"], timestamp=e["timestamp"], trace_id=e["trace_id"],
        )
        for e in events
    ]


# --- config snapshot ---

@router.get("/config", response_model=ConfigSnapshot)
async def config_snapshot(_: dict = Depends(_require_auth)) -> ConfigSnapshot:
    from app.contours.identity import face_matcher as fm
    return ConfigSnapshot(
        algorithm_version="ukz17_v0.1.0",
        quality_profile="identity_v1",
        match_threshold=0.31,
        face_presence_warn=fm.FACE_PRESENCE_WARN,
        face_presence_fail=fm.FACE_PRESENCE_FAIL,
        multiple_faces_warn=fm.MULTIPLE_FACES_RATE_WARN,
        multiple_faces_fail=fm.MULTIPLE_FACES_RATE_FAIL,
        head_pose_yaw_max=fm.HEAD_POSE_YAW_MAX,
        head_pose_pitch_max=fm.HEAD_POSE_PITCH_MAX,
        head_pose_roll_max=fm.HEAD_POSE_ROLL_MAX,
        blur_threshold=fm.BLUR_THRESHOLD,
        lighting_min=fm.LIGHTING_BRIGHTNESS_MIN,
        lighting_max=fm.LIGHTING_BRIGHTNESS_MAX,
        occlusion_max=fm.OCCLUSION_MAX,
    )


# --- seed demo ---

@router.post("/seed-demo")
async def seed_demo(_: dict = Depends(_require_auth)):
    """Заполняет store демо-сессиями для UI."""
    from app.contours.identity.router import DecisionRouter, RouterInput
    router_ = DecisionRouter()
    store.clear()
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
    for i, sc in enumerate(scenarios):
        s, _ = store.create(
            reference_image_ref=sc["ref"],
            consent_or_legal_basis_ref=f"consent-{i}",
            correlation_ref=f"ukz14-{i}",
            client_context={"device_class": "pak-terminal"},
            idempotency_key=f"demo-{i}",
        )
        routed = router_.route(RouterInput(
            quality_checks=sc["quality"],
            match_score=sc["match"],
            pad_status=sc["pad"],
        ))
        store.complete(s.verification_session_id, {
            "verification_session_id": s.verification_session_id,
            "status": routed.status,
            "decision_reason_codes": routed.reason_codes,
            "algorithm_version": "ukz17_v0.1.0",
            "config_snapshot_hash": "sha256:demo",
            "match": {"score": sc["match"], "status": "evaluated",
                      "threshold_profile": "identity_v1_0_31"},
            "liveness": {"status": sc["pad"], "method": "passive_pad_v0"},
            "review_required": routed.review_required,
        })
    return {"seeded": len(scenarios)}


# --- review decision ---

@router.post("/sessions/{sid}/review")
async def review_via_ui(
    sid: str,
    body: dict,
    _: dict = Depends(_require_auth),
):
    s = store.get(sid)
    if s is None:
        raise HTTPException(404, "not found")
    decision = body.get("decision")
    mapping = {
        "confirmed_same": "verified",
        "confirmed_different": "not_verified",
        "retry_required": "not_evaluable",
        "unable_to_decide": "not_evaluable",
    }
    if decision not in mapping:
        raise HTTPException(422, "invalid decision")
    new_status = mapping[decision]
    s.status = new_status
    if s.result:
        s.result["status"] = new_status
        s.result["review"] = {"decision": decision, "comment": body.get("comment", "")}
    return {"verification_session_id": sid, "final_status": new_status}
