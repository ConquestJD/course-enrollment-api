import os

# Settings are read once, so the test environment is set before the app is imported.
os.environ["ENVIRONMENT"] = "test"
os.environ["PAYMENT_PROVIDER"] = "fake"
os.environ["FAKE_PAYMENT_SECRET"] = "test-fake-secret"
os.environ["JWT_SECRET"] = "test-jwt-secret-that-is-long-enough-123456"
os.environ["DATABASE_URL"] = "sqlite://"

from collections.abc import Callable, Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.engine import Engine  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Course, Role, User  # noqa: E402

FAKE_SECRET = "test-fake-secret"
PASSWORD = "s3cure-pass!"


@pytest.fixture(scope="session")
def engine() -> Engine:
    url = os.environ.get("TEST_DATABASE_URL", "sqlite://")
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    # The test session and the API sessions run side by side; with MySQL's default
    # REPEATABLE READ the test session would keep reading an old snapshot.
    return create_engine(url, pool_pre_ping=True, isolation_level="READ COMMITTED")


@pytest.fixture
def session_factory(engine: Engine) -> Iterator[sessionmaker]:
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)


@pytest.fixture
def db(session_factory: sessionmaker) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def client(session_factory: sessionmaker) -> Iterator[TestClient]:
    def _get_db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def auth_headers(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def make_user(db: Session) -> Callable[..., User]:
    def _make(email: str = "student@example.com", role: Role = Role.STUDENT) -> User:
        user = User(
            email=email, full_name="Test User", password_hash=hash_password(PASSWORD), role=role
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user

    return _make


@pytest.fixture
def student_headers(client: TestClient, make_user) -> dict[str, str]:
    make_user("student@example.com")
    return auth_headers(client, "student@example.com")


@pytest.fixture
def admin_headers(client: TestClient, make_user) -> dict[str, str]:
    make_user("admin@example.com", Role.ADMIN)
    return auth_headers(client, "admin@example.com")


@pytest.fixture
def make_course(db: Session) -> Callable[..., Course]:
    counter = {"n": 0}

    def _make(**overrides) -> Course:
        counter["n"] += 1
        data = {
            "slug": f"course-{counter['n']}",
            "title": f"Course {counter['n']}",
            "description": "A test course",
            "price_cents": 25000,
            "currency": "PEN",
            "seats": 10,
            "is_published": True,
        }
        data.update(overrides)
        course = Course(**data)
        db.add(course)
        db.commit()
        db.refresh(course)
        return course

    return _make
