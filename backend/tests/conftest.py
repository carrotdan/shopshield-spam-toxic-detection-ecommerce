"""Test fixtures: a real Postgres test database, migrated with Alembic, truncated per test."""

import os
import secrets
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
ADMIN_DATABASE_URL = "postgresql://shopshield:shopshield@localhost:5432/shopshield"
TEST_DATABASE_URL = "postgresql+psycopg://shopshield:shopshield@localhost:5432/shopshield_test"

os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["JWT_SECRET"] = "test-jwt-secret-0123456789abcdefghij"
os.environ["SECRETS_KEY"] = Fernet.generate_key().decode()
os.environ["MODEL_BACKEND"] = "dummy"

# Import order matters: app modules read the environment above at import time.
from app.core import security  # noqa: E402
from app.db.models import ApiKey, Base, Channel, Tenant, User  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

DEFAULT_PASSWORD = "password-123"


def _create_database_if_missing() -> None:
    with psycopg.connect(ADMIN_DATABASE_URL, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = 'shopshield_test'"
        ).fetchone()
        if not exists:
            conn.execute("CREATE DATABASE shopshield_test")


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    _create_database_if_missing()
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "app" / "db" / "migrations"))
    command.upgrade(config, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_database(migrated_database):
    tables = ", ".join(Base.metadata.tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    yield


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create_user(tenant_id, email: str, password: str, role: str) -> User:
    with SessionLocal() as db:
        user = User(
            tenant_id=tenant_id,
            email=email,
            password_hash=security.hash_password(password),
            role=role,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


class TenantFixture:
    def __init__(self, tenant, owner: User, moderator: User, channel: Channel, api_key: str):
        self.tenant = tenant
        self.tenant_id = tenant.id
        self.owner = owner
        self.moderator = moderator
        self.channel = channel
        self.api_key = api_key


@pytest.fixture
def make_tenant():
    def _make(slug: str = "a", password: str = DEFAULT_PASSWORD) -> TenantFixture:
        with SessionLocal() as db:
            tenant = Tenant(name=f"Shop {slug}", slug=slug, tenant_salt=secrets.token_hex(32))
            db.add(tenant)
            db.flush()
            channel = Channel(tenant_id=tenant.id, type="generic_api", name="default")
            db.add(channel)
            full_key, prefix, digest = security.generate_api_key()
            db.add(ApiKey(tenant_id=tenant.id, name="test", key_prefix=prefix, key_hash=digest))
            db.commit()
            db.refresh(tenant)
            db.refresh(channel)

        owner = create_user(tenant.id, f"owner@{slug}.test", password, "owner")
        moderator = create_user(tenant.id, f"mod@{slug}.test", password, "moderator")
        return TenantFixture(tenant, owner, moderator, channel, full_key)

    return _make


@pytest.fixture
def tenant(make_tenant) -> TenantFixture:
    return make_tenant("a")


@pytest.fixture
def other_tenant(make_tenant) -> TenantFixture:
    return make_tenant("b")


@pytest.fixture
def admin():
    email = "admin@shopshield.test"
    create_user(None, email, "admin-password-123", "admin")
    return email, "admin-password-123"


@pytest.fixture
def login(client):
    def _login(email: str, password: str = DEFAULT_PASSWORD) -> str:
        response = client.post("/v1/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    return _login


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}
