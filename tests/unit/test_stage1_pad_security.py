"""Unit-тесты Stage 1 геометрии, Stage 3 антиспуфинга (фото/экран) и hardening."""
from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi import HTTPException

from app.contours.identity.face_matcher import evaluate_stage1_geometry
from app.contours.identity.pad_adapter import PadAdapter
from app.contours.identity.router import DecisionRouter, RouterInput
from app.security.hardening import (
    ENC_PREFIX,
    decrypt_sensitive,
    encrypt_sensitive,
    safe_resolve_under,
    validate_media_magic,
)


def _synthetic_face_frame(w: int = 320, h: int = 320, shift_x: int = 0) -> tuple[np.ndarray, np.ndarray]:
    frame = np.full((h, w, 3), 140, dtype=np.uint8)
    cx, cy = w // 2 + shift_x, h // 2
    cv2.ellipse(frame, (cx, cy), (65, 85), 0, 0, 360, (190, 170, 155), -1)
    cv2.circle(frame, (cx - 24, cy - 20), 6, (40, 40, 40), -1)
    cv2.circle(frame, (cx + 24, cy - 20), 6, (40, 40, 40), -1)
    cv2.ellipse(frame, (cx, cy + 8), (7, 12), 0, 0, 360, (130, 110, 100), -1)
    cv2.ellipse(frame, (cx, cy + 38), (22, 7), 0, 0, 360, (110, 75, 75), -1)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    kps = np.array([
        [cx - 24, cy - 20],
        [cx + 24, cy - 20],
        [cx, cy + 8],
        [cx - 18, cy + 38],
        [cx + 18, cy + 38],
    ], dtype=np.float32)
    return frame, gray, kps


def test_stage1_geometry_valid_vs_occluded() -> None:
    _, gray, kps = _synthetic_face_frame()
    face_ok = SimpleNamespace(bbox=[90, 70, 230, 250], kps=kps, det_score=0.92)
    res_ok = evaluate_stage1_geometry(face_ok, gray)
    assert res_ok["landmarks_valid"] is True
    assert res_ok["ipd_px"] == pytest.approx(48.0, abs=0.5)
    assert res_ok["stage1_strict"] is True

    # Перепутаны глаза/нос (некорректная геометрия) -> fail
    bad_kps = kps.copy()
    bad_kps[0], bad_kps[1] = kps[1], kps[0]
    res_bad = evaluate_stage1_geometry(SimpleNamespace(bbox=[90, 70, 230, 250], kps=bad_kps), gray)
    assert res_bad["landmarks_valid"] is False
    assert res_bad["stage1_pass"] is False


def test_pad_catches_static_photo_attack() -> None:
    frame, _, kps = _synthetic_face_frame()
    crop = cv2.resize(frame[70:250, 90:230], (128, 128))
    ctx = cv2.resize(frame, (160, 160))
    samples = [
        {
            "frame_idx": i * 10,
            "timestamp_s": i * 0.4,
            "face_crop": crop.copy(),
            "ctx_crop": ctx.copy(),
            "inner_box_in_ctx": [45, 35, 115, 125],
            "kps": kps.copy(),
            "ipd_px": 48.0,
            "yaw": 1.0,
            "pitch": 0.5,
            "eye_luma_ratio": 0.65,
        }
        for i in range(8)
    ]
    res = PadAdapter().analyze_video("fake_photo.mp4", samples)
    assert res.status == "fail"
    assert res.reason == "static_photo_detected"

    # Даже если лицо совпало 0.98, роутер обязан отклонить подмену!
    routed = DecisionRouter().route(RouterInput(
        quality_checks=[
            {"name": "face_presence", "value": 1.0, "status": "pass"},
            {"name": "landmark_geometry", "value": 1.0, "status": "pass"},
        ],
        match_score=0.98,
        pad_status=res.status,
    ))
    assert routed.status == "not_verified"
    assert "liveness_failed" in routed.reason_codes


def test_pad_passes_live_blinking_moving_face() -> None:
    samples = []
    for i in range(8):
        frame, _, kps = _synthetic_face_frame()
        mod_kps = kps.copy()
        # Естественные микродвижения носа, рта и моргание век
        mod_kps[2, 0] += (-1.5 if i % 2 == 0 else 2.0)
        mod_kps[2, 1] += (-1.2 if i % 3 == 0 else 1.5)
        mod_kps[3, 0] -= (1.5 if i % 2 == 0 else 0.0)
        mod_kps[4, 0] += (1.5 if i % 2 == 0 else 0.0)
        crop = cv2.resize(frame[70:250, 90:230], (128, 128))
        ctx = cv2.resize(frame, (160, 160))
        samples.append({
            "frame_idx": i * 10,
            "timestamp_s": i * 0.4,
            "face_crop": crop,
            "ctx_crop": ctx,
            "inner_box_in_ctx": [45, 35, 115, 125],
            "kps": mod_kps,
            "ipd_px": 48.0,
            "yaw": -4.0 + i * 1.3,
            "pitch": -2.0 + i * 0.6,
            "eye_luma_ratio": 0.48 if i == 3 else 0.72,
        })
    res = PadAdapter().analyze_video("live.mp4", samples)
    assert res.status == "pass"
    assert res.score is not None and res.score >= 0.50


def test_evidence_encryption_and_path_traversal_guard(tmp_path) -> None:
    secret_b64 = "data-face-preview-123"
    enc = encrypt_sensitive(secret_b64)
    assert enc is not None and enc.startswith(ENC_PREFIX)
    assert secret_b64 not in enc
    assert decrypt_sensitive(enc) == secret_b64

    with pytest.raises(HTTPException) as exc:
        safe_resolve_under(tmp_path, "../../etc/passwd")
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException) as exc_magic:
        validate_media_magic(b"#!/bin/bash\nrm -rf /", "video")
    assert exc_magic.value.status_code == 422


def test_bezel_detector_catches_device_frame() -> None:
    from app.contours.identity.pad_adapter import _bezel_score

    ctx = np.full((160, 160, 3), 180, dtype=np.uint8)
    # Имитация прямоугольной рамки смартфона/планшета вокруг лица
    cv2.rectangle(ctx, (14, 14), (146, 146), (15, 15, 15), 4)
    score, hits = _bezel_score(ctx, [45, 35, 115, 125])
    assert hits >= 3
    assert score < 0.70


def test_geometry_match_distinguishes_faces() -> None:
    from app.contours.identity.face_matcher import FaceMatcher, VideoAnalysis, extract_geometry_signature

    rng = np.random.default_rng(42)
    base3d = rng.normal(size=(68, 3)).astype(np.float32)
    other3d = rng.normal(size=(68, 3)).astype(np.float32)
    kps_same = np.array([[100, 100], [160, 100], [130, 130], [110, 160], [150, 160]], dtype=np.float32)
    kps_diff = np.array([[100, 100], [160, 100], [130, 148], [98, 178], [162, 178]], dtype=np.float32)

    s_ref = extract_geometry_signature(SimpleNamespace(kps=kps_same, landmark_3d_68=base3d, landmark_2d_106=None))
    s_same = extract_geometry_signature(SimpleNamespace(kps=kps_same, landmark_3d_68=base3d * 1.02, landmark_2d_106=None))
    s_diff = extract_geometry_signature(SimpleNamespace(kps=kps_diff, landmark_3d_68=other3d, landmark_2d_106=None))

    fm = FaceMatcher.__new__(FaceMatcher)
    ref_va = VideoAnalysis(video_path="r.jpg", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[s_ref])
    same_va = VideoAnalysis(video_path="s.mp4", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[s_same])
    diff_va = VideoAnalysis(video_path="d.mp4", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[s_diff])

    r_same = fm.match_geometry_to_reference(same_va, ref_va)
    r_diff = fm.match_geometry_to_reference(diff_va, ref_va)
    assert r_same["status"] == "pass" and r_same["score"] >= 0.85
    assert r_diff["status"] == "fail" and r_diff["score"] < 0.40


def test_geometry_part_sg_and_fallback():
    import numpy as np
    from app.contours.identity.face_matcher import FaceMatcher, VideoAnalysis, extract_geometry_signature

    class _MinFace:
        def __init__(self, kps):
            self.kps = kps
            self.landmark_2d_106 = None
            self.landmark_3d_68 = None
            self.pose = [0.0, 0.0, 0.0]

    kps = np.array([[40, 40], [72, 40], [56, 60], [44, 82], [68, 82]], dtype=np.float32)
    rng = np.random.default_rng(42)
    g1 = np.zeros((112, 112), dtype=np.uint8)
    g1[25:45, 25:87] = 180
    g1[50:72, 46:66] = 120
    g1[80:95, 36:76] = 210

    g2 = rng.integers(0, 255, size=(112, 112), dtype=np.uint8)
    sig_same = extract_geometry_signature(_MinFace(kps), aligned_gray=g1)
    sig_diff = extract_geometry_signature(_MinFace(kps), aligned_gray=g2)
    assert sig_same is not None and sig_same["part_sg"] is not None

    matcher = FaceMatcher()
    res_same = matcher.match_geometry_to_reference(
        VideoAnalysis(video_path="a", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[sig_same]), VideoAnalysis(video_path="b", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[sig_same])
    )
    res_diff = matcher.match_geometry_to_reference(
        VideoAnalysis(video_path="a", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[sig_diff]), VideoAnalysis(video_path="b", total_frames=1, sampled_frames=1, faces_detected=1, geom_signatures=[sig_same])
    )
    assert res_same["status"] == "pass" and res_same["score"] >= 0.95
    assert res_diff["status"] == "fail" and res_diff["score"] < 0.40
    assert len(res_diff["mismatched_parts"]) >= 2
