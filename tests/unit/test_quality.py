from pathlib import Path

import pytest

from app.api.schemas.event import HealthEvent
from app.contours.research.quality import QualityEngine


def _event(measurements: list[dict]) -> HealthEvent:
    return HealthEvent.model_validate({
        "event_id": "11111111-1111-1111-1111-111111111111",
        "event_type": "periodic_medical_examination",
        "subject_ref": "subject-token-1",
        "event_timestamp": "2026-01-15T10:00:00Z",
        "source": {
            "system": "ECOZ",
            "transmission_id": "22222222-2222-2222-2222-222222222222",
            "schema_version": "1.0",
        },
        "measurements": measurements,
    })


def _m(name: str, value: float, unit: str, conf: float = 0.95,
       artifact: float = 0.02, measured_at: str = "2026-01-15T09:59:00Z") -> dict:
    return {
        "name": name,
        "value": value,
        "unit": unit,
        "protocol_version": "standard_v2",
        "measured_at": measured_at,
        "quality": {"confidence": conf, "artifact_ratio": artifact},
    }


def setup_module() -> None:
    # убеждаемся, что профиль есть
    assert Path("configs/quality_profiles/v1.yaml").exists()


def test_full_event_passes() -> None:
    engine = QualityEngine()
    ev = _event([
        _m("heart_rate", 72, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 36.6, "celsius"),
        _m("spo2", 98, "percent"),
    ])
    report = engine.evaluate(ev)
    assert report.overall == "pass"
    assert not report.exclusion_flags


def test_low_completeness_is_warning() -> None:
    engine = QualityEngine()
    ev = _event([_m("heart_rate", 72, "bpm")])
    report = engine.evaluate(ev)
    assert report.overall == "pass_with_warnings"
    assert "completeness_warning" in report.actionable_flags


def test_out_of_range_is_fail() -> None:
    engine = QualityEngine()
    ev = _event([_m("heart_rate", 999, "bpm")])
    report = engine.evaluate(ev)
    assert report.overall == "fail"
    assert "value_range_fail" in report.exclusion_flags


def test_timestamp_order_is_fail() -> None:
    engine = QualityEngine()
    ev = _event([
        _m("heart_rate", 72, "bpm", measured_at="2026-01-15T11:00:00Z"),
    ])
    report = engine.evaluate(ev)
    assert report.overall == "fail"
    assert "timestamp_order_fail" in report.exclusion_flags


def test_low_confidence_is_warning() -> None:
    engine = QualityEngine()
    ev = _event([_m("heart_rate", 72, "bpm", conf=0.5)])
    report = engine.evaluate(ev)
    conf_check = next(c for c in report.checks if c.name == "confidence")
    assert conf_check.status == "warning"


def test_report_serializes_to_dict() -> None:
    engine = QualityEngine()
    ev = _event([_m("heart_rate", 72, "bpm")])
    report = engine.evaluate(ev)
    d = report.to_dict()
    assert "overall" in d
    assert "checks" in d
    assert "profile_version" in d
    assert d["profile_version"].startswith("quality_v")
