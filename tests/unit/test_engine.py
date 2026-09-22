from app.api.schemas.event import HealthEvent
from app.contours.research.engine import HealthIdEngine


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


def _m(name, value, unit):
    return {
        "name": name, "value": value, "unit": unit,
        "protocol_version": "standard_v2",
        "measured_at": "2026-01-15T09:59:00Z",
        "quality": {"confidence": 0.95, "artifact_ratio": 0.02},
    }


def test_full_event_calculated() -> None:
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 72, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 36.6, "celsius"),
        _m("spo2", 98, "percent"),
    ])
    r = engine.calculate(ev)
    assert r.status == "calculated"
    assert r.health_id == 1.0


def test_incomplete_event_not_evaluable() -> None:
    engine = HealthIdEngine()
    ev = _event([_m("heart_rate", 72, "bpm")])
    r = engine.calculate(ev)
    assert r.status == "not_evaluable"
    assert r.health_id is None


def test_critical_temperature_override() -> None:
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 72, "bpm"),
        _m("temperature", 99.0, "celsius"),
    ])
    r = engine.calculate(ev)
    assert r.safety["status"] == "critical"
    assert r.safety["operational_status"] == "not_allowed_for_automation"
    assert "temperature_above_38_5" in r.safety["flags"]


def test_acute_deviation_flag() -> None:
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 200, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 36.6, "celsius"),
        _m("spo2", 98, "percent"),
    ])
    history = [
        {
            "event_id": f"h{i}",
            "measured_at": __import__("datetime").datetime(
                2026, 1, 10, tzinfo=__import__("datetime").timezone.utc
            ),
            "value": v,
            "quality": "pass",
        }
        for i, v in enumerate([70, 71, 72, 73, 74])
    ]
    r = engine.calculate(ev, history=history)
    codes = {f.code for f in r.research_flags if f.active}
    assert "acute_deviation" in codes


def test_safety_override_high_temperature() -> None:
    """41°C + SpO2 80% должны триггерить critical."""
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 100, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 41.0, "celsius"),
        _m("spo2", 80, "percent"),
    ])
    r = engine.calculate(ev)
    assert r.safety["status"] == "critical"
    assert r.safety["operational_status"] == "not_allowed_for_automation"
    assert "temperature_above_38_5" in r.safety["flags"]
    assert "spo2_below_90" in r.safety["flags"]


def test_safety_override_high_heart_rate() -> None:
    """Пульс 200 — критический."""
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 200, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 36.6, "celsius"),
        _m("spo2", 98, "percent"),
    ])
    r = engine.calculate(ev)
    assert r.safety["status"] == "critical"
    assert "heart_rate_above_150" in r.safety["flags"]


def test_safety_no_flag_for_normal() -> None:
    """Нормальные значения — не критично."""
    engine = HealthIdEngine()
    ev = _event([
        _m("heart_rate", 72, "bpm"),
        _m("blood_pressure_systolic", 120, "mmHg"),
        _m("blood_pressure_diastolic", 80, "mmHg"),
        _m("temperature", 36.6, "celsius"),
        _m("spo2", 98, "percent"),
    ])
    r = engine.calculate(ev)
    assert r.safety["status"] == "no_critical_signal"
    assert r.safety["flags"] == []
