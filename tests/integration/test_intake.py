from fastapi.testclient import TestClient

from app.common.store import store
from app.main import create_app


def _payload(event_id: str = "11111111-1111-1111-1111-111111111111") -> dict:
    return {
        "event_id": event_id,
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


def setup_function() -> None:
    store._events_by_id.clear()
    store._idempotency_index.clear()


def test_intake_accepts_valid_event() -> None:
    client = TestClient(create_app())
    r = client.post(
        "/api/v1/intake/events",
        json=_payload(),
        headers={"X-Idempotency-Key": "key-1"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "accepted"
    assert body["duplicate"] is False


def test_intake_duplicate_returns_same_event() -> None:
    client = TestClient(create_app())
    headers = {"X-Idempotency-Key": "key-dup"}
    r1 = client.post("/api/v1/intake/events", json=_payload(), headers=headers)
    r2 = client.post("/api/v1/intake/events", json=_payload(), headers=headers)
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True
    assert r1.json()["event_id"] == r2.json()["event_id"]


def test_intake_rejects_invalid_unit() -> None:
    client = TestClient(create_app())
    payload = _payload()
    payload["measurements"][0]["unit"] = "celsius"
    r = client.post(
        "/api/v1/intake/events",
        json=payload,
        headers={"X-Idempotency-Key": "key-bad"},
    )
    assert r.status_code == 422
    assert r.json()["reason_code"] == "schema_invalid"


def test_intake_requires_idempotency_header() -> None:
    client = TestClient(create_app())
    r = client.post("/api/v1/intake/events", json=_payload())
    assert r.status_code == 422
