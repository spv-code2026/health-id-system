from fastapi.testclient import TestClient

from app.common.store import store
from app.main import create_app
from app.security.audit import audit


def setup_function() -> None:
    store._events_by_id.clear()
    store._idempotency_index.clear()
    audit._events.clear()
    audit._hashes.clear()


def test_audit_requires_role() -> None:
    client = TestClient(create_app())
    r = client.get(
        "/api/v1/audit-events",
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 403


def test_audit_accessible_for_auditor() -> None:
    client = TestClient(create_app())
    r = client.get(
        "/api/v1/audit-events",
        headers={"X-Actor-Role": "auditor", "X-Actor-Id": "aud-1"},
    )
    assert r.status_code == 200
    assert r.json()["chain_ok"] is True


def test_unknown_role_rejected() -> None:
    client = TestClient(create_app())
    r = client.get(
        "/api/v1/audit-events",
        headers={"X-Actor-Role": "hacker"},
    )
    assert r.status_code == 403


def test_intake_records_audit_event() -> None:
    client = TestClient(create_app())
    payload = {
        "event_id": "11111111-1111-1111-1111-111111111111",
        "event_type": "periodic_medical_examination",
        "subject_ref": "s1",
        "event_timestamp": "2026-01-15T10:00:00Z",
        "source": {
            "system": "ECOZ",
            "transmission_id": "22222222-2222-2222-2222-222222222222",
            "schema_version": "1.0",
        },
        "measurements": [{
            "name": "heart_rate", "value": 72, "unit": "bpm",
            "protocol_version": "standard_v2",
            "measured_at": "2026-01-15T10:00:00Z",
            "quality": {"confidence": 0.95, "artifact_ratio": 0.02},
        }],
    }
    r = client.post(
        "/api/v1/intake/events",
        json=payload,
        headers={"X-Idempotency-Key": "k1", "X-Actor-Id": "u1"},
    )
    assert r.status_code == 201
    actions = [e["action"] for e in audit.all()]
    assert "intake.accept" in actions
