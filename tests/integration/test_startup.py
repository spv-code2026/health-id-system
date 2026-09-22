from fastapi.testclient import TestClient

from app.main import create_app


def test_app_creates_without_error() -> None:
    app = create_app()
    assert app.title == "health-id-system"


def test_health_endpoints_are_reachable() -> None:
    client = TestClient(create_app())
    assert client.get("/healthz").status_code == 200
    assert client.get("/ready").status_code == 200
