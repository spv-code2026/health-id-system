"""Регрессионные тесты улучшений УКЗ-17 (1:1 режим, 24h evidence, UKZ-14 preview, audit)."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.adapters.ukz14 import UKZ14_WHITELIST
from app.main import create_app
from app.security.jwt_auth import create_token
from app.security.retention import retention_store


def _auth_headers(role: str = "admin", actor: str = "u-test") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token(actor, role)}"}


def test_identify_1ton_disabled_by_tz() -> None:
    client = TestClient(create_app())
    r = client.post(
        "/api/v1/ui/real/identify",
        json={"video_id": "any.mp4"},
        headers=_auth_headers("admin"),
    )
    assert r.status_code == 410


def test_complete_with_invalid_upload_returns_not_evaluable() -> None:
    client = TestClient(create_app())
    c = client.post(
        "/api/v1/verification/sessions",
        json={
            "schema_version": "1.0",
            "reference_image_ref": "nonexistent_ref",
            "consent_or_legal_basis_ref": "consent-1",
        },
        headers={**_auth_headers("intake"), "X-Idempotency-Key": "up-1"},
    )
    assert c.status_code == 201
    sid = c.json()["verification_session_id"]

    r = client.post(
        f"/api/v1/verification/sessions/{sid}/complete",
        files={"video": ("bad.mp4", b"not-a-video", "video/mp4")},
        headers=_auth_headers("intake"),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "not_evaluable"
    assert "reference_unavailable" in r.json()["decision_reason_codes"]


async def test_evidence_24h_ttl_and_ukz14_preview() -> None:
    client = TestClient(create_app())
    c = client.post(
        "/api/v1/verification/sessions",
        json={
            "schema_version": "1.0",
            "reference_image_ref": "ref-ttl",
            "consent_or_legal_basis_ref": "consent-ttl",
        },
        headers={**_auth_headers("intake"), "X-Idempotency-Key": "ttl-1"},
    )
    sid = c.json()["verification_session_id"]
    client.post(f"/api/v1/verification/sessions/{sid}/complete", headers=_auth_headers("intake"))

    await retention_store.asave_evidence(sid, "ref-b64", "vid-b64", ttl_hours=24)

    ev1 = client.get(f"/api/v1/ui/sessions/{sid}/evidence", headers=_auth_headers("identity_reviewer"))
    assert ev1.status_code == 200
    assert ev1.json()["available"] is True
    assert ev1.json()["video_preview"] == "vid-b64"

    # Симулируем истечение 24 часов через deletion job
    await retention_store.adelete_expired(now=datetime.now(timezone.utc) + timedelta(hours=25))
    ev2 = client.get(f"/api/v1/ui/sessions/{sid}/evidence", headers=_auth_headers("identity_reviewer"))
    assert ev2.status_code == 200
    assert ev2.json()["available"] is False
    assert ev2.json()["expired"] is True
    assert ev2.json()["video_preview"] is None

    u14 = client.get(f"/api/v1/ui/sessions/{sid}/ukz14", headers=_auth_headers("admin"))
    assert u14.status_code == 200
    assert set(u14.json().keys()).issubset(UKZ14_WHITELIST)
