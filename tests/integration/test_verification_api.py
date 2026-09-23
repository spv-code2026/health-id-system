"""Интеграционные тесты Verification Session API (УКЗ-17)."""
from fastapi.testclient import TestClient

from app.contours.identity.session_store import store
from app.main import create_app
from app.security.audit import audit


def setup_function() -> None:
    store.clear()
    audit._events.clear()
    audit._hashes.clear()


def _create_payload(ref: str = "ref-001") -> dict:
    return {
        "schema_version": "1.0",
        "reference_image_ref": ref,
        "consent_or_legal_basis_ref": "consent-001",
        "correlation_ref": "ukz14-corr-1",
        "client_context": {
            "device_class": "pak-terminal",
            "client_version": "1.0.0",
        },
    }


def _post_create(client, idempotency_key: str = "idem-1", actor: str = "u1"):
    return client.post(
        "/api/v1/verification/sessions",
        json=_create_payload(),
        headers={
            "X-Idempotency-Key": idempotency_key,
            "X-Actor-Id": actor,
            "X-Actor-Role": "intake",
        },
    )


# --- create ---

def test_create_session_201() -> None:
    client = TestClient(create_app())
    r = _post_create(client)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "created"
    assert body["duplicate"] is False
    assert "verification_session_id" in body


def test_create_idempotent_returns_same() -> None:
    client = TestClient(create_app())
    r1 = _post_create(client, "same-key")
    r2 = _post_create(client, "same-key")
    assert r1.status_code == 201
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True
    assert r1.json()["verification_session_id"] == r2.json()["verification_session_id"]


def test_create_requires_idempotency_header() -> None:
    client = TestClient(create_app())
    r = client.post(
        "/api/v1/verification/sessions",
        json=_create_payload(),
        headers={"X-Actor-Role": "intake"},
    )
    assert r.status_code == 422  # missing header


def test_create_forbidden_role() -> None:
    client = TestClient(create_app())
    r = client.post(
        "/api/v1/verification/sessions",
        json=_create_payload(),
        headers={
            "X-Idempotency-Key": "k1",
            "X-Actor-Role": "auditor",
        },
    )
    assert r.status_code == 403


def test_create_rejects_empty_reference() -> None:
    client = TestClient(create_app())
    payload = _create_payload()
    payload["reference_image_ref"] = ""
    r = client.post(
        "/api/v1/verification/sessions",
        json=payload,
        headers={"X-Idempotency-Key": "k-bad", "X-Actor-Role": "intake"},
    )
    assert r.status_code == 422


# --- get ---

def test_get_session() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]

    r = client.get(
        f"/api/v1/verification/sessions/{sid}",
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 200
    assert r.json()["verification_session_id"] == sid


def test_get_unknown_session_404() -> None:
    client = TestClient(create_app())
    r = client.get(
        "/api/v1/verification/sessions/00000000-0000-0000-0000-000000000000",
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 404


# --- complete ---

def test_complete_session_returns_not_evaluable_in_mvp() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]

    r = client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "not_evaluable"
    assert "media_invalid" in body["decision_reason_codes"]


def test_complete_unknown_session_404() -> None:
    client = TestClient(create_app())
    r = client.post(
        "/api/v1/verification/sessions/00000000-0000-0000-0000-000000000000/complete",
        headers={"X-Actor-Role": "intake"},
    )
    assert r.status_code == 404


# --- review decision ---

def test_review_decision_requires_reviewer_role() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]

    r = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "confirmed_same"},
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 403


def test_review_decision_confirmed_same() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]

    # сначала complete — чтобы был result
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )

    r = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "confirmed_same", "comment": "визуально совпадает"},
        headers={"X-Actor-Role": "identity_reviewer"},
    )
    assert r.status_code == 200
    assert r.json()["final_status"] == "verified"
    assert r.json()["decision"] == "confirmed_same"


def test_review_decision_confirmed_different() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    r = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "confirmed_different"},
        headers={"X-Actor-Role": "identity_reviewer"},
    )
    assert r.status_code == 200
    assert r.json()["final_status"] == "not_verified"


def test_review_decision_retry_required() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    r = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "retry_required"},
        headers={"X-Actor-Role": "identity_reviewer"},
    )
    assert r.status_code == 200
    assert r.json()["final_status"] == "not_evaluable"


def test_review_decision_invalid_value() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    r = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "totally_wrong"},
        headers={"X-Actor-Role": "identity_reviewer"},
    )
    assert r.status_code == 422


# --- audit & security ---

def test_create_writes_audit_event() -> None:
    client = TestClient(create_app())
    _post_create(client)
    actions = [e["action"] for e in audit.all()]
    assert "verification.create" in actions


def test_complete_writes_audit_event() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    actions = [e["action"] for e in audit.all()]
    assert "verification.complete" in actions


def test_no_raw_media_in_response() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    r = client.get(
        f"/api/v1/verification/sessions/{sid}",
        headers={"X-Actor-Role": "researcher"},
    )
    # в response не должно быть raw values
    body_str = r.text
    for needle in ("raw_video", "embedding", "reference_image\"", "face_embedding"):
        assert needle not in body_str


def test_no_reference_image_in_audit() -> None:
    client = TestClient(create_app())
    _post_create(client, "audit-test-key")
    for e in audit.all():
        # reference_image_ref — opaque ref, но не значение картинки
        detail = str(e.get("detail", ""))
        assert "data:image" not in detail
        assert "base64" not in detail


# --- UKZ-14 integration ---

def test_ukz14_payload_only_whitelist() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    r = client.get(
        f"/api/v1/integrations/ukz14/{sid}",
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 200
    body = r.json()
    from app.adapters.ukz14 import UKZ14_WHITELIST
    for k in body.keys():
        assert k in UKZ14_WHITELIST, f"non-whitelist field: {k}"


def test_ukz14_payload_has_no_media() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    r = client.get(
        f"/api/v1/integrations/ukz14/{sid}",
        headers={"X-Actor-Role": "researcher"},
    )
    body = r.json()
    text = r.text
    for needle in ("video", "embedding", "reference_image", "heart_rate"):
        assert needle not in text.lower(), f"forbidden '{needle}' in ukz14 payload"


def test_ukz14_requires_completed_session() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    # без complete
    r = client.get(
        f"/api/v1/integrations/ukz14/{sid}",
        headers={"X-Actor-Role": "researcher"},
    )
    assert r.status_code == 409


def test_ukz14_forbidden_for_auditor() -> None:
    client = TestClient(create_app())
    created = _post_create(client)
    sid = created.json()["verification_session_id"]
    client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        headers={"X-Actor-Role": "intake"},
    )
    r = client.get(
        f"/api/v1/integrations/ukz14/{sid}",
        headers={"X-Actor-Role": "auditor"},
    )
    assert r.status_code == 403
