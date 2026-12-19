import pytest
from fastapi.testclient import TestClient

from app.api import health
from app.core.config import Settings
from app.main import app

client = TestClient(app)


def test_live() -> None:
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}


@pytest.mark.parametrize(("reachable", "code", "database"), [(True, 200, "up"), (False, 503, "down")])
def test_ready(monkeypatch, reachable: bool, code: int, database: str) -> None:
    monkeypatch.setattr(health, "database_is_reachable", lambda: reachable)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == code
    assert response.json()["database"] == database


def test_secrets_are_hidden() -> None:
    settings = Settings(db_password="p@ss:/word", jwt_secret="s" * 40)
    assert settings.database_url.password == "p@ss:/word"
    assert "p@ss" not in repr(settings) and "s" * 40 not in repr(settings)
    assert "p@ss" not in str(settings.database_url)


def test_short_jwt_secret_is_rejected() -> None:
    with pytest.raises(ValueError):
        Settings(db_password="x", jwt_secret="short")
