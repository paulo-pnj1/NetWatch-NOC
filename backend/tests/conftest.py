import os

# Set before the application is imported: settings are read from the environment.
os.environ.setdefault("DB_PASSWORD", "ci-only")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-123")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.db.session import get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.models.enums import Role  # noqa: E402
from app.services.thresholds import DEFAULTS  # noqa: E402

TEST_DB = os.getenv("TEST_DB_NAME")
PASSWORD = "correct horse battery staple"
requires_db = pytest.mark.skipif(not TEST_DB, reason="set TEST_DB_NAME to a disposable database")


@pytest.fixture(scope="session")
def migrations():
    """Integration tests DROP and recreate the schema of TEST_DB_NAME."""
    if not TEST_DB:
        pytest.skip("set TEST_DB_NAME to a disposable database")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DB_NAME", TEST_DB)
        get_settings.cache_clear()
        get_engine.cache_clear()
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        yield config
        command.downgrade(config, "base")
        get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()


@pytest.fixture
def db(migrations):
    with get_engine().begin() as connection:
        connection.execute(text(
            "TRUNCATE devices, users, audit_logs, settings RESTART IDENTITY CASCADE"
        ))
        for key, value in DEFAULTS.items():
            connection.execute(text("INSERT INTO settings VALUES (:k, :v)"), {"k": key, "v": value})
    with Session(get_engine()) as session:
        yield session


def make_user(session: Session, username: str, role: Role, password: str = PASSWORD) -> User:
    user = User(username=username, password_hash=hash_password(password), role=role)
    session.add(user)
    session.commit()
    return user


def login(client: TestClient, username: str, password: str = PASSWORD):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


@pytest.fixture
def anonymous(db):
    return TestClient(app)


@pytest.fixture
def admin(db):
    make_user(db, "alice", Role.ADMINISTRATOR)
    client = TestClient(app, headers={"X-NetWatch-CSRF": "1"})
    assert login(client, "alice").status_code == 200
    return client


@pytest.fixture
def operator(db):
    make_user(db, "oscar", Role.OPERATOR)
    client = TestClient(app, headers={"X-NetWatch-CSRF": "1"})
    assert login(client, "oscar").status_code == 200
    return client
