"""Unit-тесты FaceMatcher."""
import pytest
from app.contours.identity.face_matcher import (
    FaceMatcher, QualityCheck, VideoAnalysis,
    FACE_PRESENCE_FAIL, FACE_PRESENCE_WARN, MIN_SHORT_SIDE,
)


def test_cosine_similarity_identical() -> None:
    v = [1.0, 0.0, 0.0]
    assert FaceMatcher.cosine_similarity(v, v) == pytest.approx(1.0)


def test_cosine_similarity_orthogonal() -> None:
    assert FaceMatcher.cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_cosine_similarity_zero_vector() -> None:
    assert FaceMatcher.cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0


def test_quality_check_to_dict() -> None:
    c = QualityCheck(name="face_presence", value=0.85, threshold=0.70,
                     unit="ratio", status="pass")
    d = c.to_dict()
    assert d["name"] == "face_presence"
    assert d["status"] == "pass"
    assert d["calibration_ref"] == "identity_v1"


def test_video_analysis_to_dict() -> None:
    a = VideoAnalysis(video_path="/tmp/x.mp4", total_frames=100,
                      sampled_frames=10, faces_detected=8,
                      overall_quality="pass")
    d = a.to_dict()
    assert d["overall_quality"] == "pass"
    assert d["has_embedding"] is False


def test_thresholds_sane() -> None:
    assert 0.0 < FACE_PRESENCE_FAIL < FACE_PRESENCE_WARN < 1.0
    assert MIN_SHORT_SIDE > 0
