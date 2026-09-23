from fastapi.testclient import TestClient

from app.main import create_app
from app.security.retention import retention_store, RetentionClass


def setup_function():
    retention_store.clear()


def test_run_deletion_requires_admin():
    client = TestClient(create_app())
    r = client.post("/api/v1/retention/run-deletion",
                    headers={"X-Actor-Role": "researcher"})
    assert r.status_code == 403


def test_run_deletion_as_admin():
    client = TestClient(create_app())
    retention_store.register(RetentionClass.RAW_MEDIA)
    r = client.post("/api/v1/retention/run-deletion",
                    headers={"X-Actor-Role": "admin"})
    assert r.status_code == 200
    assert r.json()["deleted_count"] == 1


def test_retention_status_auditor():
    client = TestClient(create_app())
    retention_store.register(RetentionClass.RAW_MEDIA)
    retention_store.register(RetentionClass.REVIEW_BUFFER)
    r = client.get("/api/v1/retention/status",
                   headers={"X-Actor-Role": "auditor"})
    assert r.status_code == 200
    assert r.json()["total"] == 2


def test_retention_status_forbidden():
    client = TestClient(create_app())
    r = client.get("/api/v1/retention/status",
                   headers={"X-Actor-Role": "researcher"})
    assert r.status_code == 403
