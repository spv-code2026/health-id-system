"""Регрессионные тесты УКЗ-17: единый JWT, persistence review, ТЗ-эндпоинты и safe fail."""
from fastapi.testclient import TestClient

from app.contours.identity.face_matcher import FaceMatcher
from app.main import create_app


def test_ui_login_token_works_across_ui_and_api() -> None:
    client = TestClient(create_app())
    login_res = client.post(
        "/api/v1/ui/login",
        json={"username": "reviewer", "password": "demo123"},
    )
    assert login_res.status_code == 200
    body = login_res.json()
    assert body["role"] == "identity_reviewer"
    token = body["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Тот же токен должен работать и на /api/v1/ui/*, и на /api/v1/verification/*
    assert client.get("/api/v1/ui/dashboard", headers=headers).status_code == 200
    assert client.get("/api/v1/ui/review-queue", headers=headers).status_code == 200

    # Создаём сессию от intake через /api/v1/auth/token
    tok_intake = client.post(
        "/api/v1/auth/token",
        data={"username": "operator", "password": "demo123"},
    )
    assert tok_intake.status_code == 200
    intake_headers = {
        "Authorization": f"Bearer {tok_intake.json()['access_token']}",
        "X-Idempotency-Key": "reg-jwt-1",
    }
    created = client.post(
        "/api/v1/verification/sessions",
        json={
            "schema_version": "1.0",
            "reference_image_ref": "ref-reg-1",
            "consent_or_legal_basis_ref": "consent-reg-1",
        },
        headers=intake_headers,
    )
    assert created.status_code == 201
    sid = created.json()["verification_session_id"]

    # Reviewer с токеном от /ui/login читает сессию и выносит решение
    assert client.get(f"/api/v1/verification/sessions/{sid}", headers=headers).status_code == 200
    rev = client.post(
        f"/api/v1/identity-reviews/{sid}/decision",
        json={"decision": "confirmed_same", "comment": "ok"},
        headers=headers,
    )
    assert rev.status_code == 200
    assert rev.json()["final_status"] == "verified"

    # Проверка сохранения в store
    after = client.get(f"/api/v1/verification/sessions/{sid}", headers=headers).json()
    assert after["status"] == "verified"
    assert after["result"]["review"]["decision"] == "confirmed_same"
    assert after["result"]["review"]["reviewer"] == "u-reviewer"


def test_algorithm_versions_and_validation_reports() -> None:
    client = TestClient(create_app())
    headers = {"X-Actor-Role": "auditor"}

    v = client.get("/api/v1/algorithm-versions", headers=headers)
    assert v.status_code == 200
    v_body = v.json()
    assert v_body["config_snapshot_hash"].startswith("sha256:")
    assert v_body["thresholds"]["match_threshold"] == 0.31

    rep = client.get("/api/v1/validation/reports", headers=headers)
    assert rep.status_code == 200
    assert rep.json()["total"] >= 1


def test_corrupt_video_returns_not_evaluable_without_model() -> None:
    # Проверяем только метод analyze_video на несуществующем пути, без загрузки insightface
    fm = FaceMatcher.__new__(FaceMatcher)
    res = fm.analyze_video("/tmp/non_existent_ukz17_video.mp4")
    assert res.overall_quality == "not_evaluable"
    assert "media_invalid" in res.reason_codes
