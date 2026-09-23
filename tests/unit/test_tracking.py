"""Unit-тесты логики tracking (без реальной модели)."""
from app.contours.identity.face_matcher import (
    FACE_PRESENCE_FAIL,
    MULTIPLE_FACES_RATE_FAIL,
    LOST_TRACK_RATE_FAIL,
    _iou,
)


def test_iou_identical() -> None:
    a = (0, 0, 100, 100)
    assert _iou(a, a) == 1.0


def test_iou_disjoint() -> None:
    a = (0, 0, 10, 10)
    b = (100, 100, 110, 110)
    assert _iou(a, b) == 0.0


def test_iou_half_overlap() -> None:
    a = (0, 0, 10, 10)
    b = (5, 5, 15, 15)
    assert 0.10 < _iou(a, b) < 0.20


def test_thresholds_sane() -> None:
    assert 0.0 < FACE_PRESENCE_FAIL < 1.0
    assert 0.0 < MULTIPLE_FACES_RATE_FAIL < 0.5
    assert 0.0 < LOST_TRACK_RATE_FAIL < 0.5
