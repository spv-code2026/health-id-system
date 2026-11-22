"""Единый неблокирующий 1:1 CV-пайплайн (ТЗ УКЗ-17)."""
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
            faces = matcher._app.get(frame)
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


def execute_1to1_pipeline(video_path: Path, ref_path: Path) -> dict[str, Any]:
    """Синхронный инференс 1:1 (вызывается через run_in_threadpool)."""
    t0 = time.perf_counter()
    m = get_shared_matcher()
    config_hash = compute_config_snapshot_hash()
    ref_preview = read_image_b64(ref_path)
    require_pad = settings.environment == "production"

    ref_res = m.analyze_image(ref_path)
    if ref_res.embedding is None:
        routed = DecisionRouter().route(RouterInput(reference_available=False, require_pad=require_pad))
        return {
            "status": routed.status,
            "reason_codes": routed.reason_codes,
            "match_score": None,
            "threshold": MATCH_THRESHOLD,
            "decision": "not_evaluable",
            "quality_checks": [],
            "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
            "liveness": {"score": None, "status": "not_evaluable", "method": "passive_pad_v0"},
            "reference_preview": ref_preview,
            "video_preview": None,
            "review_required": routed.review_required,
            "algorithm_version": f"face_{m.model_name}_v1",
            "model_versions": {"matcher": f"{m.model_name}_v1", "pad": "not_connected"},
            "config_snapshot_hash": config_hash,
            "latency_s": round(time.perf_counter() - t0, 3),
        }

    vid_res = m.analyze_video(video_path)
    pad_res = PadAdapter().analyze(video_path)
    video_preview = vid_res.best_preview_b64 or extract_preview_with_bbox(m, video_path)
    vid_checks = [c.to_dict() for c in vid_res.quality_checks]

    if vid_res.embedding is None:
        media_invalid = "media_invalid" in vid_res.reason_codes
        routed = DecisionRouter().route(RouterInput(
            quality_checks=vid_checks,
            match_score=None,
            pad_status=pad_res.status,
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
            "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
            "liveness": {"score": None, "status": pad_res.status, "method": "passive_pad_v0"},
            "reference_preview": ref_preview,
            "video_preview": video_preview,
            "review_required": routed.review_required,
            "algorithm_version": f"face_{m.model_name}_v1",
            "model_versions": {"matcher": f"{m.model_name}_v1", "pad": "not_connected"},
            "config_snapshot_hash": config_hash,
            "latency_s": round(time.perf_counter() - t0, 3),
        }

    score = m.match_video_to_reference(vid_res, ref_res.embedding)
    routed = DecisionRouter().route(RouterInput(
        quality_checks=vid_checks,
        match_score=score,
        pad_status=pad_res.status,
        require_pad=require_pad,
    ))
    return {
        "status": routed.status,
        "reason_codes": routed.reason_codes,
        "match_score": round(score, 4),
        "threshold": MATCH_THRESHOLD,
        "decision": "verification_pass" if score >= MATCH_THRESHOLD else ("manual_review" if score >= 0.20 else "fail"),
        "quality_checks": vid_checks,
        "reference_quality": [c.to_dict() for c in ref_res.quality_checks],
        "liveness": {"score": None, "status": pad_res.status, "method": "passive_pad_v0"},
        "reference_preview": ref_preview,
        "video_preview": video_preview,
        "review_required": routed.review_required,
        "algorithm_version": f"face_{m.model_name}_v1",
        "model_versions": {"matcher": f"{m.model_name}_v1", "pad": "not_connected"},
        "config_snapshot_hash": config_hash,
        "latency_s": round(time.perf_counter() - t0, 3),
    }
