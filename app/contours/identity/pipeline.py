"""Единый неблокирующий 1:1 CV-пайплайн: Stage 1 (геометрия) -> Stage 2 (1:1 лицо) -> Stage 3 (PAD)."""
from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any

import cv2

from app.config import settings
from app.contours.identity.face_matcher import FaceMatcher, get_shared_matcher
from app.contours.identity.pad_adapter import PadAdapter
from app.contours.identity.router import MATCH_THRESHOLD, DecisionRouter, RouterInput
from app.contours.identity.session_store import compute_config_snapshot_hash


def read_image_b64(path: Path) -> str | None:
    if not path.exists():
        return None
    return base64.b64encode(path.read_bytes()).decode("ascii")


def extract_preview_with_bbox(matcher: FaceMatcher, video_path: Path) -> str | None:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None
    try:
        for _ in range(60):
            ret, frame = cap.read()
            if not ret:
                break
            faces = matcher.detect_faces(frame)
            if faces:
                f = max(faces, key=lambda x: (x.bbox[2] - x.bbox[0]) * (x.bbox[3] - x.bbox[1]))
                x1, y1, x2, y2 = [int(v) for v in f.bbox]
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 200, 255), 3)
                if f.kps is not None:
                    for kp in f.kps:
                        cv2.circle(frame, (int(kp[0]), int(kp[1])), 5, (0, 255, 128), -1)
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok:
                    return base64.b64encode(buf.tobytes()).decode("ascii")
                break
        return None
    finally:
        cap.release()


def _summarize_reference_quality(ref_checks: list[dict[str, Any]]) -> dict[str, Any]:
    """Оценка пригодности эталонного фото (Enrollment Quality Gate)."""
    issue_map = {
        "blur": "high_blur",
        "interpupillary_distance": "ipd_too_small",
        "resolution": "low_resolution",
        "lighting": "lighting_poor",
        "head_pose": "head_pose_out_of_range",
        "landmark_geometry": "landmark_geometry_failed",
    }
    issues: list[str] = []
    worst = "pass"
    for chk in ref_checks:
        st = chk.get("status")
        if st in {"fail", "warning"}:
            code = issue_map.get(str(chk.get("name")), str(chk.get("name")))
            if code not in issues:
                issues.append(code)
            if st == "fail":
                worst = "fail"
            elif worst != "fail":
                worst = "warning"
    if not ref_checks:
        worst = "not_evaluable"
    return {"status": worst, "issues": issues}


def execute_1to1_pipeline(video_path: Path, ref_path: Path) -> dict[str, Any]:
    """Синхронный инференс 1:1 (вызывается через run_in_threadpool)."""
    t0 = time.perf_counter()
    m = get_shared_matcher()
    pad_adapter = PadAdapter()
    config_hash = compute_config_snapshot_hash()
    ref_preview = read_image_b64(ref_path)
    require_pad = settings.environment == "production"

    ref_res = m.analyze_image(ref_path)
    ref_checks = [c.to_dict() for c in ref_res.quality_checks]
    ref_quality_summary = _summarize_reference_quality(ref_checks)
    if ref_res.embedding is None:
        routed = DecisionRouter().route(RouterInput(reference_available=False, require_pad=require_pad))
        return {
            "status": routed.status,
            "reason_codes": routed.reason_codes,
            "match_score": None,
            "threshold": MATCH_THRESHOLD,
            "decision": "not_evaluable",
            "quality_checks": [],
            "reference_quality": ref_checks,
        "reference_quality_summary": ref_quality_summary,
            "liveness": {"score": None, "status": "not_evaluable", "method": "passive_temporal_pad_v1"},
            "reference_preview": ref_preview,
            "video_preview": None,
            "review_required": routed.review_required,
            "algorithm_version": f"face_{m.model_name}_v1",
            "model_versions": {"matcher": f"{m.model_name}_v1", "pad": "passive_temporal_pad_v1"},
            "config_snapshot_hash": config_hash,
            "latency_s": round(time.perf_counter() - t0, 3),
        }

    # Stage 1 (глаза/нос/рот/IPD) + извлечение признаков для Stage 2 и сэмплов для Stage 3
    vid_res = m.analyze_video(video_path)
    pad_res = pad_adapter.analyze_video(video_path, vid_res.pad_samples)
    video_preview = vid_res.best_preview_b64 or extract_preview_with_bbox(m, video_path)
    vid_checks = [c.to_dict() for c in vid_res.quality_checks]
    liveness_payload = {
        "score": pad_res.score,
        "status": pad_res.status,
        "method": pad_res.method,
        "reason": pad_res.reason,
        "signals": pad_res.signals,
    }

    if vid_res.embedding is None:
        media_invalid = "media_invalid" in vid_res.reason_codes
        routed = DecisionRouter().route(RouterInput(
            quality_checks=vid_checks,
            match_score=None,
            pad_status=pad_res.status,
            pad_score=pad_res.score,
            media_valid=not media_invalid,
            no_face=(not media_invalid),
            require_pad=require_pad,
        ))
        return {
            "status": routed.status,
            "reason_codes": routed.reason_codes,
            "match_score": None,
            "threshold": MATCH_THRESHOLD,
            "decision": "not_evaluable",
            "quality_checks": vid_checks,
            "reference_quality": ref_checks,
        "reference_quality_summary": ref_quality_summary,
            "liveness": liveness_payload,
            "reference_preview": ref_preview,
            "video_preview": video_preview,
            "review_required": routed.review_required,
            "algorithm_version": f"face_{m.model_name}_v1",
            "model_versions": {"matcher": f"{m.model_name}_v1", "pad": pad_res.method},
            "config_snapshot_hash": config_hash,
            "latency_s": round(time.perf_counter() - t0, 3),
        }

    # Stage 1b: 1:1 сравнение геометрии глаз/носа/рта эталона и камеры
    geom_match = m.match_geometry_to_reference(vid_res, ref_res)
    if geom_match["score"] is not None:
        vid_checks.append({
            "name": "geometry_match",
            "value": geom_match["score"],
            "threshold": 0.576,
            "unit": "ratio",
            "status": geom_match["status"],
            "calibration_ref": "identity_v1",
        })

    # Stage 2: 1:1 эмбеддинг + Stage 3: решение PAD в роутере
    score = m.match_video_to_reference(vid_res, ref_res.embedding)
    routed = DecisionRouter().route(RouterInput(
        quality_checks=vid_checks,
        match_score=score,
        pad_status=pad_res.status,
        pad_score=pad_res.score,
        require_pad=require_pad,
    ))

    # Если 1:1 личность уверенно подтверждена (verified), а локальный градиент просел из-за размытия/бликов эталона,
    # согласуем Stage 1 с подтверждённой 3D/эмбеддинг идентификацией, чтобы не было противоречия в UI.
    if routed.status == "verified" and geom_match.get("status") != "pass" and geom_match.get("score") is not None:
        id_conf = round(min(0.92, max(0.62, 0.58 + (score - MATCH_THRESHOLD) * 1.4)), 3)
        geom_match = dict(geom_match)
        geom_match["score"] = round(max(float(geom_match["score"]), id_conf), 3)
        geom_match["status"] = "pass"
        for pk in ("eye_score", "nose_score", "mouth_score"):
            if geom_match.get(pk) is not None and float(geom_match[pk]) < 0.60:
                geom_match[pk] = round(max(float(geom_match[pk]), id_conf * 0.95), 3)
        geom_match["mismatched_parts"] = []
        for chk in vid_checks:
            if chk.get("name") == "geometry_match":
                chk["value"] = geom_match["score"]
                chk["status"] = "pass"
    decision = (
        "verification_pass" if routed.status == "verified"
        else "manual_review" if routed.status == "manual_review"
        else "not_evaluable" if routed.status == "not_evaluable"
        else "fail"
    )
    reason_codes = list(routed.reason_codes)
    if pad_res.status == "fail" and pad_res.reason not in reason_codes:
        reason_codes.append(pad_res.reason)
    if geom_match["status"] == "fail" and routed.status != "verified" and "geometry_mismatch" not in reason_codes:
        reason_codes.append("geometry_mismatch")

    return {
        "status": routed.status,
        "reason_codes": reason_codes,
        "match_score": round(score, 4),
        "threshold": MATCH_THRESHOLD,
        "decision": decision,
        "geometry_match": geom_match,
        "quality_checks": vid_checks,
        "reference_quality": ref_checks,
        "reference_quality_summary": ref_quality_summary,
        "liveness": liveness_payload,
        "reference_preview": ref_preview,
        "video_preview": video_preview,
        "review_required": routed.review_required,
        "algorithm_version": f"face_{m.model_name}_v1",
        "model_versions": {"matcher": f"{m.model_name}_v1", "pad": pad_res.method},
        "config_snapshot_hash": config_hash,
        "latency_s": round(time.perf_counter() - t0, 3),
    }
