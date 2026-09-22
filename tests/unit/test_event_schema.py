import pytest
from pydantic import ValidationError

from app.api.schemas.event import HealthEvent


def _valid_event() -> dict:
    return {
        "event_id": "11111111-1111-1111-1111-111111111111",
        "event_type": "periodic_medical_examination",
        "subject_ref": "subject-token-1",
        "event_timestamp": "2026-01-15T10:00:00Z",
        "source": {
            "system": "ECOZ",
            "transmission_id": "22222222-2222-2222-2222-222222222222",
            "schema_version": "1.0",
        },
        "measurements": [
            {
                "name": "heart_rate",
                "value": 72,
                "unit": "bpm",
                "protocol_version": "standard_v2",
                "measured_at": "2026-01-15T10:00:00Z",
                "quality": {"confidence": 0.95, "artifact_ratio": 0.02},
            }
        ],
    }


def test_valid_event_parses() -> None:
    event = HealthEvent.model_validate(_valid_event())
    assert event.measurements[0].name == "heart_rate"


def test_unknown_field_rejected() -> None:
    payload = _valid_event()
    payload["unexpected"] = 1
    with pytest.raises(ValidationError):
        HealthEvent.model_validate(payload)


def test_missing_measurements_rejected() -> None:
    payload = _valid_event()
    payload["measurements"] = []
    with pytest.raises(ValidationError):
        HealthEvent.model_validate(payload)


def test_wrong_unit_for_heart_rate_rejected() -> None:
    payload = _valid_event()
    payload["measurements"][0]["unit"] = "celsius"
    with pytest.raises(ValidationError):
        HealthEvent.model_validate(payload)


def test_confidence_out_of_range_rejected() -> None:
    payload = _valid_event()
    payload["measurements"][0]["quality"]["confidence"] = 1.5
    with pytest.raises(ValidationError):
        HealthEvent.model_validate(payload)
