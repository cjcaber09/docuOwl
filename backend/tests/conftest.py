"""Test setup. pytest runs this file before any test file."""

import os
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent

test_env = dotenv_values(BACKEND_DIR / ".env.test")
real_env = dotenv_values(BACKEND_DIR / ".env")

if not test_env.get("DATABASE_URL"):
    raise RuntimeError("Create backend/.env.test with DATABASE_URL pointing at your owl-test Supabase project.")
if test_env["DATABASE_URL"] == real_env.get("DATABASE_URL"):
    raise RuntimeError(
        "Refusing to run: .env.test and .env point at the same database. Tests would wipe your real data."
    )

# Environment variables win over the .env file, so the app now uses the test database.
os.environ["DATABASE_URL"] = test_env["DATABASE_URL"]

# A throwaway signing secret for tests only, and the frontend address the CSRF check expects.
os.environ["JWT_SECRET"] = test_env.get("JWT_SECRET") or "test-only-secret-never-used-outside-tests-0123456789"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
# Tests never call Voyage (a fake embedder stands in), but the setting must exist.
os.environ["VOYAGE_API_KEY"] = "test-key-never-sent-to-voyage"
# Tests never call Claude (a fake chat model stands in), but the setting must exist.
os.environ["ANTHROPIC_API_KEY"] = "test-key-never-sent-to-anthropic"
# The optional features stay off in tests even if backend/.env turns them on; tests use fakes instead.
for optional_setting in (
    "STORAGE_BUCKET",
    "STORAGE_ENDPOINT",
    "STORAGE_REGION",
    "STORAGE_ACCESS_KEY",
    "STORAGE_SECRET_KEY",
    "RESEND_API_KEY",
    "EMAIL_FROM",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "FACEBOOK_APP_ID",
    "FACEBOOK_APP_SECRET",
):
    os.environ[optional_setting] = ""


@pytest.fixture(scope="session", autouse=True)
def migrated_test_database():
    """Bring the test database up to the latest migration once, before any test runs."""
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")


@pytest.fixture
def db():
    """A database session for one test. Every table is emptied afterwards."""
    from app.database import SessionLocal, engine
    from app.models import Base

    with SessionLocal() as session:
        yield session

    table_names = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE {table_names} CASCADE"))


@pytest.fixture
def client(db):
    """A pretend browser on Owl's own page. Uses `db` so every table is emptied afterwards."""
    from fastapi.testclient import TestClient

    from app.auth.rate_limit import reset_all_limiters
    from app.config import get_settings
    from app.main import app

    reset_all_limiters()
    return TestClient(app, headers={"Origin": get_settings().frontend_url})


@pytest.fixture
def fake_embedder():
    """Routes get a FakeEmbedder instead of Voyage for the length of one test."""
    from app.documents.embeddings import get_embedder
    from app.main import app
    from tests.fakes import FakeEmbedder

    embedder = FakeEmbedder()
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield embedder
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture
def fake_chat():
    """Routes get a FakeChatModel instead of Claude for the length of one test."""
    from app.chat.claude import get_chat_model
    from app.main import app
    from tests.fakes import FakeChatModel

    model = FakeChatModel()
    app.dependency_overrides[get_chat_model] = lambda: model
    yield model
    app.dependency_overrides.pop(get_chat_model, None)


@pytest.fixture
def fake_file_store():
    """Routes get a FakeFileStore instead of the bucket for the length of one test."""
    from app.documents.storage import get_file_store
    from app.main import app
    from tests.fakes import FakeFileStore

    store = FakeFileStore()
    app.dependency_overrides[get_file_store] = lambda: store
    yield store
    app.dependency_overrides.pop(get_file_store, None)


@pytest.fixture
def fake_email():
    """Routes get a FakeEmailSender instead of Resend for the length of one test."""
    from app.auth.email import get_email_sender
    from app.main import app
    from tests.fakes import FakeEmailSender

    sender = FakeEmailSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_email_sender, None)


@pytest.fixture
def fake_google():
    """Google login is on for one test, answered by a FakeOAuthProvider."""
    from app.auth.oauth import get_oauth_providers
    from app.main import app
    from tests.fakes import FakeOAuthProvider

    provider = FakeOAuthProvider("google")
    app.dependency_overrides[get_oauth_providers] = lambda: {"google": provider}
    yield provider
    app.dependency_overrides.pop(get_oauth_providers, None)
