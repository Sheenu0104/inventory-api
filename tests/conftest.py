import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.main import app

# Every test run gets its own throwaway SQLite file, separate from the
# development database - this means running the test suite can never
# corrupt real (or even locally-seeded) data, and each test starts from a
# guaranteed-empty schema.
TEST_DATABASE_URL = "sqlite:///./test_inventory.db"

engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(scope="function", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def admin_token(client):
    client.post(
        "/auth/signup",
        json={"email": "admin@example.com", "password": "adminpass123", "role": "admin"},
    )
    resp = client.post(
        "/auth/login",
        data={"username": "admin@example.com", "password": "adminpass123"},
    )
    return resp.json()["access_token"]


@pytest.fixture
def staff_token(client):
    client.post(
        "/auth/signup",
        json={"email": "staff@example.com", "password": "staffpass123", "role": "staff"},
    )
    resp = client.post(
        "/auth/login",
        data={"username": "staff@example.com", "password": "staffpass123"},
    )
    return resp.json()["access_token"]
