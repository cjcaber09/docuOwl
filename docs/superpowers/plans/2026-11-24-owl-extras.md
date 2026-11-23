# Owl Extras Implementation Plan (build step 8)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two optional features. Users can download their original files from a private Supabase Storage bucket, and "Forgot password" emails a single-use reset link through Resend. Each feature turns on only when its settings are present.

**Architecture:**
- `backend/app/documents/storage.py` hides the bucket behind a small `FileStore` interface (boto3 against Supabase's S3-compatible API in the app, a dict-based fake in tests).
- Processing saves the original, delete removes it, and a new download route streams it back.
- `backend/app/auth/email.py` hides Resend behind an `EmailSender` interface (httpx in the app, a fake in tests).
- `backend/app/auth/reset.py` creates and checks reset tokens.
- The frontend connects the existing Download button and the two reset pages.

**Tech Stack:** boto3 (S3 API), httpx (Resend HTTP API), FastAPI `StreamingResponse` and `BackgroundTasks`, SQLAlchemy 2, pytest with `botocore.stub.Stubber` and `httpx.MockTransport`, React, TanStack Query, React Hook Form and Vitest.

**Spec:** `docs/superpowers/specs/2026-11-24-owl-extras-design.md`

## Global Constraints

- **Learner mode:** before each task, explain the files and the new ideas in plain words. The owner checks each task before the next one starts.
- **Settings are all or none:**
  - Storage: `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY`.
  - Email: `RESEND_API_KEY`, `EMAIL_FROM`.
  - None set means off; all set means on. A partial set stops the backend with a message naming what's missing. An unreachable bucket also stops it at startup.
- `GET /api/config` returns the real `storageEnabled` and `emailEnabled`.
- **Bucket key:** `users/{user_id}/{document_id}`.
- **Storage failures:**
  - A save failure is logged, and the document can still become `ready` with no `storage_key`.
  - A failed or deleted document's copy is removed.
  - Delete removes the row first, then the file; a storage error is only logged.
- **Download:** `GET /api/documents/{id}/download` streams the file with `Content-Disposition: attachment`. It answers 404 "Document not found." when storage is off, for another user's or a missing document, when there's no `storage_key`, or when the stored file is gone.
- **Forgot password:**
  - `POST /api/auth/forgot-password` always answers 202 `{"message": "If that email has an account, we sent a link. It expires in 30 minutes."}`.
  - Rate limits: 5 per hour per IP, 3 per hour per email.
  - A send failure is only logged.
  - Answers 404 when email is off.
- **Reset link:**
  - The token is `secrets.token_urlsafe(32)`; only its SHA-256 hash is stored, and it expires after 30 minutes.
  - The link is `{FRONTEND_URL}/reset-password?token=…`, built from the setting, never from the request.
- **Reset password:**
  - `POST /api/auth/reset-password` answers 204.
  - On success it marks this link and every other unused link of that user as used, and adds 1 to `token_version` (logout everywhere).
  - Otherwise it answers 400 "This reset link is invalid or has expired."
  - The password rule is the same as sign-up (10–128 characters, 422 otherwise).
  - Answers 404 when email is off.
- **Tests and secrets:**
  - Tests never touch a real bucket, never send email and never use the real `owl` database. `conftest.py` forces both features off, and the fakes stand in.
  - Never print or paste `backend/.env`; the owner adds keys there.
- **No migration:** `password_resets` and `documents.storage_key` already exist (build step 4). RLS is unchanged.
- **Expected test counts:**
  - Backend: 131 → 135 (T1) → 140 (T2) → 148 (T3) → 151 (T4) → 153 (T5) → 164 (T6).
  - Frontend: 20 → 23 (T7).
  - End-to-end: still 1.

## File map

| File | New? | Responsibility |
|---|---|---|
| `backend/app/config.py` | change | Storage and email settings, the all-or-none rule, `storage_enabled`, `email_enabled` |
| `backend/app/main.py` | change | Real `/api/config`; the bucket check at startup |
| `backend/app/documents/storage.py` | new | `FileStore`, `S3FileStore`, `get_file_store()`, `storage_key()`, `save_original()`, `remove_original()` |
| `backend/app/startup.py` | change | `check_storage()` |
| `backend/app/documents/processing.py`, `routes.py` | change | Save and remove the copy; the download route |
| `backend/app/documents/cleanup.py`, `backend/scripts/cleanup_storage.py` | new | Find and remove orphaned bucket files |
| `backend/app/auth/email.py` | new | `EmailSender`, `ResendEmailSender`, `get_email_sender()` |
| `backend/app/auth/reset.py` | new | Reset tokens: create, email text, complete |
| `backend/app/auth/admin.py` | change | `set_new_password()`, shared with the reset flow |
| `backend/app/auth/routes.py`, `schemas.py`, `rate_limit.py` | change | Two reset endpoints and their rate limits |
| `backend/tests/fakes.py`, `conftest.py` | change | `FakeFileStore`, `FakeEmailSender`, fixtures; features forced off |
| `frontend/src/hooks/useAuth.ts` | change | `useForgotPassword`, `useResetPassword`, the shared `useLeaveApp` |
| `frontend/src/pages/ForgotPasswordPage.tsx`, `ResetPasswordPage.tsx`, `DocumentsPage.tsx` | change | Connected to the backend |
| `frontend/src/test/renderRoutes.tsx` | new | One shared "render these routes" helper for page tests |
| `frontend/src/lib/notConnected.ts` | delete | Nothing uses it any more |

## Before Task 1: branch

The branch `feature/extras` already exists (the spec was committed there). Make sure it's checked out:

```bash
git checkout feature/extras
```

---

### Task 1: Settings and `/api/config`

**What you'll learn:** a settings rule that checks several fields together, and keeping tests isolated from your real `.env`.

**Files:**
- Modify: `backend/app/config.py`, `backend/app/main.py`, `backend/tests/conftest.py`, `backend/tests/test_config.py`, `backend/.env.example`, `backend/README.md`, `frontend/playwright.config.ts`

**Interfaces:**
- Produces:
  - `Settings.storage_bucket`, `storage_endpoint`, `storage_region`, `storage_access_key`, `storage_secret_key`, `resend_api_key`, `email_from` (all `str`, default `""`)
  - properties `Settings.storage_enabled: bool` and `Settings.email_enabled: bool`

- [ ] **Step 1: Keep the features off in tests**

In `backend/tests/conftest.py`, below the `ANTHROPIC_API_KEY` line, add:

```python
# The optional features stay off in tests even if backend/.env turns them on; tests use fakes instead.
for optional_setting in (
    "STORAGE_BUCKET",
    "STORAGE_ENDPOINT",
    "STORAGE_REGION",
    "STORAGE_ACCESS_KEY",
    "STORAGE_SECRET_KEY",
    "RESEND_API_KEY",
    "EMAIL_FROM",
):
    os.environ[optional_setting] = ""
```

- [ ] **Step 2: Write the failing tests**

Add to the end of `backend/tests/test_config.py`:

```python
STORAGE = {
    "storage_bucket": "owl-documents",
    "storage_endpoint": "https://project.storage.supabase.co/storage/v1/s3",
    "storage_region": "eu-central-1",
    "storage_access_key": "access",
    "storage_secret_key": "secret",
}


def test_optional_features_are_off_without_settings():
    settings = Settings(_env_file=None, database_url="postgresql://u:p@h/db")

    assert settings.storage_enabled is False
    assert settings.email_enabled is False


def test_optional_features_are_on_with_every_setting():
    settings = Settings(
        _env_file=None,
        database_url="postgresql://u:p@h/db",
        resend_api_key="re_test",
        email_from="Owl <onboarding@resend.dev>",
        **STORAGE,
    )

    assert settings.storage_enabled is True
    assert settings.email_enabled is True


def test_some_storage_settings_are_an_error():
    with pytest.raises(ValidationError, match="STORAGE_SECRET_KEY"):
        Settings(_env_file=None, database_url="postgresql://u:p@h/db", **{**STORAGE, "storage_secret_key": ""})


def test_some_email_settings_are_an_error():
    with pytest.raises(ValidationError, match="EMAIL_FROM"):
        Settings(_env_file=None, database_url="postgresql://u:p@h/db", resend_api_key="re_test")
```

- [ ] **Step 3: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_config.py -q
```

Expected: 4 failed (`storage_enabled` doesn't exist, and the partial settings are accepted).

- [ ] **Step 4: Add the settings**

In `backend/app/config.py`, add these two constants above `class Settings`:

```python
STORAGE_SETTINGS = ("storage_bucket", "storage_endpoint", "storage_region", "storage_access_key", "storage_secret_key")
EMAIL_SETTINGS = ("resend_api_key", "email_from")
```

Add these fields below `max_questions_per_day`:

```python
    # Optional: keep original files in an S3-compatible bucket (Supabase Storage) for downloads. All five, or none.
    storage_bucket: str = ""
    storage_endpoint: str = ""
    storage_region: str = ""
    storage_access_key: str = ""
    storage_secret_key: str = ""
    # Optional: password reset emails through Resend (https://resend.com). Both, or neither.
    resend_api_key: str = ""
    email_from: str = ""
```

Add below `claude_needs_a_key`:

```python
    @model_validator(mode="after")
    def optional_features_are_complete(self) -> "Settings":
        # Half a feature is almost always a typo in .env, so say exactly what's missing.
        for feature, names in (("storage", STORAGE_SETTINGS), ("email", EMAIL_SETTINGS)):
            missing = [name.upper() for name in names if not getattr(self, name)]
            if 0 < len(missing) < len(names):
                raise ValueError(f"Set all {feature} settings or none. Missing: {', '.join(missing)}.")
        return self

    @property
    def storage_enabled(self) -> bool:
        return all(getattr(self, name) for name in STORAGE_SETTINGS)

    @property
    def email_enabled(self) -> bool:
        return all(getattr(self, name) for name in EMAIL_SETTINGS)
```

- [ ] **Step 5: Report the real values in `/api/config`**

In `backend/app/main.py`, add `from app.config import get_settings` to the imports, and replace the whole `public_config` function with:

```python
@app.get("/api/config")
def public_config() -> dict[str, bool]:
    """Which optional features are on, so the frontend can hide Download and Forgot password."""
    settings = get_settings()
    return {"storageEnabled": settings.storage_enabled, "emailEnabled": settings.email_enabled}
```

(`test_health.py::test_config_reports_optional_features_off` still expects both off, which is what the tests now have.)

- [ ] **Step 6: Keep the end-to-end test free of real services**

In `frontend/playwright.config.ts`, in the backend `webServer` entry's `env`, add below `CHAT_MODEL`:

```ts
        // Empty values win over backend/.env: no real bucket or emails from the test run.
        STORAGE_BUCKET: "",
        STORAGE_ENDPOINT: "",
        STORAGE_REGION: "",
        STORAGE_ACCESS_KEY: "",
        STORAGE_SECRET_KEY: "",
        RESEND_API_KEY: "",
        EMAIL_FROM: "",
```

- [ ] **Step 7: Document the settings**

Append to `backend/.env.example`:

```
# Optional: downloads of original files (Supabase Storage, S3-compatible). Set all five, or none.
# Supabase: Storage → create a private bucket "owl-documents"; Storage settings → S3 connection.
STORAGE_BUCKET=
STORAGE_ENDPOINT=
STORAGE_REGION=
STORAGE_ACCESS_KEY=
STORAGE_SECRET_KEY=

# Optional: "Forgot password" emails through Resend. Set both, or neither.
# Without your own verified domain, Resend only delivers to your own Resend account address.
# EMAIL_FROM example: Owl <onboarding@resend.dev>
RESEND_API_KEY=
EMAIL_FROM=
```

(`EMAIL_FROM` is left empty in the example on purpose. A value there without `RESEND_API_KEY` would be half a feature and stop the backend.)

Append to `backend/README.md`:

````markdown
## Optional features

Both are off until their settings are in `backend/.env`. Set all of a feature's settings or none: half a feature stops the backend with a message naming what's missing.

### Downloads (Supabase Storage)

1. In Supabase: **Storage → New bucket**, name it `owl-documents`, and keep it **private**.
2. **Storage → Settings → S3 connection**: copy the endpoint and region, then create an access key.
3. In `backend/.env`, set `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY` and `STORAGE_SECRET_KEY`.

To remove bucket files that no document points to:

```bash
uv run python -m scripts.cleanup_storage --dry-run   # only lists how many
uv run python -m scripts.cleanup_storage
```

### Password reset by email (Resend)

1. Sign up at https://resend.com with the email address you'll test with, then create an API key.
2. In `backend/.env`, set `RESEND_API_KEY` and `EMAIL_FROM=Owl <onboarding@resend.dev>`.

Until you verify your own domain in Resend, emails only reach your own Resend account address. With a domain, change `EMAIL_FROM` only.
````

- [ ] **Step 8: Run all backend tests**

```bash
uv run pytest -q
```

Expected: `135 passed`.

- [ ] **Step 9: Commit**

```bash
cd ..
git add backend frontend/playwright.config.ts
git commit -m "feat(backend): add optional storage and email settings"
```

---

### Task 2: The file store

**What you'll learn:** talking to a bucket with boto3, testing it offline with botocore's `Stubber`, and checking a service at startup.

**Files:**
- Create: `backend/app/documents/storage.py`, `backend/tests/test_storage.py`
- Modify: `backend/pyproject.toml` (via uv), `backend/tests/fakes.py`, `backend/tests/conftest.py`, `backend/app/startup.py`, `backend/app/main.py`, `backend/tests/test_startup.py`

**Interfaces:**
- Consumes: `Settings.storage_*`, `Settings.storage_enabled` (Task 1).
- Produces (`app.documents.storage`):
  - `StoredFileMissing(LookupError)`
  - protocol `FileStore` with `check() -> None`, `save(key: str, path: Path) -> None`, `open(key: str) -> Iterator[bytes]`, `delete(key: str) -> None`, `list_keys(prefix: str) -> list[str]`
  - `S3FileStore(client, bucket)` and `S3FileStore.from_settings(settings)`
  - `get_file_store() -> FileStore | None`
  - `storage_key(user_id, document_id) -> str`
  - `save_original(file_store, key, path) -> str | None`
  - `remove_original(file_store, key) -> None`
- Also produces: `tests.fakes.FakeFileStore` (`files: dict[str, bytes]`, `fail_saves: bool`, `reachable: bool`); conftest fixture `fake_file_store`; `app.startup.check_storage(store)`.

- [ ] **Step 1: Add boto3**

```bash
cd backend
uv add boto3
```

- [ ] **Step 2: Write the failing tests**

Create `backend/tests/test_storage.py`:

```python
import io

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from app.documents.storage import S3FileStore, StoredFileMissing, storage_key


def make_store():
    """A real boto3 client whose network calls are answered by a Stubber instead of Supabase."""
    client = boto3.client(
        "s3",
        endpoint_url="https://example.test/storage/v1/s3",
        region_name="eu-central-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    return S3FileStore(client, "owl-documents"), Stubber(client)


def test_keys_are_per_user_and_document():
    assert storage_key("u1", "d1") == "users/u1/d1"


def test_save_puts_the_file_under_its_key(tmp_path):
    store, stub = make_store()
    path = tmp_path / "upload"
    path.write_bytes(b"hello")
    stub.add_response("put_object", {}, {"Bucket": "owl-documents", "Key": "users/u1/d1", "Body": ANY})

    with stub:
        store.save("users/u1/d1", path)

    stub.assert_no_pending_responses()


def test_open_streams_the_file():
    store, stub = make_store()
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(b"hello"), 5)},
        {"Bucket": "owl-documents", "Key": "users/u1/d1"},
    )

    with stub:
        assert b"".join(store.open("users/u1/d1")) == b"hello"


def test_a_missing_file_is_reported():
    store, stub = make_store()
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)

    with stub, pytest.raises(StoredFileMissing):
        store.open("users/u1/d1")
```

Add to the end of `backend/tests/test_startup.py`:

```python
def test_storage_check_passes_when_off_or_reachable():
    from app.startup import check_storage
    from tests.fakes import FakeFileStore

    check_storage(None)
    check_storage(FakeFileStore())


def test_unreachable_bucket_stops_startup():
    import pytest

    from app.startup import StartupCheckError, check_storage
    from tests.fakes import FakeFileStore

    store = FakeFileStore()
    store.reachable = False

    with pytest.raises(StartupCheckError, match="storage bucket"):
        check_storage(store)
```

- [ ] **Step 3: Run them and watch them fail**

```bash
uv run pytest tests/test_storage.py tests/test_startup.py -q
```

Expected: errors with `No module named 'app.documents.storage'` and `cannot import name 'check_storage'`.

- [ ] **Step 4: Write the file store**

Create `backend/app/documents/storage.py`:

```python
"""Keeps each uploaded original in an S3-compatible bucket (Supabase Storage), so its owner can download it.

Optional: get_file_store() returns None unless all STORAGE_* settings are set.
"""

import logging
import uuid
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings, get_settings

logger = logging.getLogger("owl.documents")

CHUNK_SIZE = 64 * 1024  # how much of a file is sent to the browser at a time


class StoredFileMissing(LookupError):
    """The bucket has no file under that key."""


class FileStore(Protocol):
    """Anything that can keep files by key. The bucket in the app, a dict in tests."""

    def check(self) -> None: ...

    def save(self, key: str, path: Path) -> None: ...

    def open(self, key: str) -> Iterator[bytes]: ...

    def delete(self, key: str) -> None: ...

    def list_keys(self, prefix: str) -> list[str]: ...


def storage_key(user_id: uuid.UUID | str, document_id: uuid.UUID | str) -> str:
    return f"users/{user_id}/{document_id}"


class S3FileStore:
    def __init__(self, client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> "S3FileStore":
        client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint,
            region_name=settings.storage_region,
            aws_access_key_id=settings.storage_access_key,
            aws_secret_access_key=settings.storage_secret_key,
            # Supabase wants the bucket in the path (…/s3/owl-documents/key), not in the host name.
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3, "mode": "standard"}),
        )
        return cls(client, settings.storage_bucket)

    def check(self) -> None:
        self._client.head_bucket(Bucket=self._bucket)

    def save(self, key: str, path: Path) -> None:
        with path.open("rb") as file:
            self._client.put_object(Bucket=self._bucket, Key=key, Body=file)

    def open(self, key: str) -> Iterator[bytes]:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            if error.response["Error"]["Code"] in {"NoSuchKey", "404"}:
                raise StoredFileMissing(key) from error
            raise
        return response["Body"].iter_chunks(CHUNK_SIZE)

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        for page in self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket, Prefix=prefix):
            keys.extend(item["Key"] for item in page.get("Contents", []))
        return keys


@lru_cache
def get_file_store() -> FileStore | None:
    """One shared store for the whole app, or None when storage is off. Tests replace it with a fake."""
    settings = get_settings()
    return S3FileStore.from_settings(settings) if settings.storage_enabled else None


def save_original(file_store: FileStore | None, key: str, path: Path) -> str | None:
    """Keeps a copy for downloads and returns its key. A storage problem never stops processing."""
    if file_store is None:
        return None
    try:
        file_store.save(key, path)
    except Exception:
        logger.exception("Saving the original file %s failed", key)
        return None
    return key


def remove_original(file_store: FileStore | None, key: str | None) -> None:
    """Deletes a stored copy. A failure is only logged: the cleanup script removes leftovers later."""
    if file_store is None or key is None:
        return
    try:
        file_store.delete(key)
    except Exception:
        logger.exception("Deleting the stored file %s failed", key)
```

- [ ] **Step 5: The fake, the fixture and the startup check**

Add to `backend/tests/fakes.py`, with `from app.documents.storage import StoredFileMissing` among the imports:

```python
class FakeFileStore:
    """Stands in for the bucket: files kept in a dict."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.fail_saves = False
        self.reachable = True

    def check(self) -> None:
        if not self.reachable:
            raise ConnectionError("bucket unreachable")

    def save(self, key, path) -> None:
        if self.fail_saves:
            raise ConnectionError("bucket unreachable")
        self.files[key] = path.read_bytes()

    def open(self, key):
        if key not in self.files:
            raise StoredFileMissing(key)
        return iter([self.files[key]])

    def delete(self, key) -> None:
        self.files.pop(key, None)

    def list_keys(self, prefix) -> list[str]:
        return sorted(key for key in self.files if key.startswith(prefix))
```

Add to the end of `backend/tests/conftest.py`:

```python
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
```

In `backend/app/startup.py`, add `from app.documents.storage import FileStore` to the imports and this function below `check_database`:

```python
def check_storage(store: FileStore | None) -> None:
    """With storage on, the bucket must answer before Owl starts."""
    if store is None:
        return
    try:
        store.check()
    except Exception as error:
        raise StartupCheckError("Can't reach the storage bucket. Check the STORAGE_* settings in backend/.env.") from error
```

In `backend/app/main.py`:
- add `from app.documents.storage import get_file_store`
- add `check_storage` to the `from app.startup import ...` line
- in `lifespan`, add this line below the `with SessionLocal() ...` block:

```python
    check_storage(get_file_store())
```

- [ ] **Step 6: Run the tests**

```bash
uv run pytest -q
```

Expected: `140 passed`.

If `test_save_puts_the_file_under_its_key` fails with a Stubber parameter mismatch (newer botocore versions add checksum parameters), print the mismatch, add the extra parameter it names to the expected dict with the value `ANY`, and run again.

- [ ] **Step 7: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add the file store for Supabase Storage with a startup check"
```

---

### Task 3: Keep, remove and download originals

**What you'll learn:** passing an optional service into a background task, `DELETE ... RETURNING`, and streaming a file download with a safe filename header.

**Files:**
- Create: `backend/tests/test_document_storage.py`
- Modify: `backend/app/documents/processing.py`, `backend/app/documents/routes.py`

**Interfaces:**
- Consumes: `FileStore`, `get_file_store`, `storage_key`, `save_original`, `remove_original`, `StoredFileMissing` (Task 2); fixtures `fake_file_store`, `fake_embedder`, `client`, `db`.
- Produces:
  - `process_document(document_id, path, embedder, file_store: FileStore | None = None)`
  - `GET /api/documents/{document_id}/download`
  - `Document.downloadable` (a property: has a stored copy) and `DocumentOut.downloadable: bool` (JSON `downloadable`)

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_document_storage.py`:

```python
from sqlalchemy import select

from app.models import Document
from tests.helpers import sign_up, upload

NOTES = b"# Refunds\nWithin 30 days."


def only_document(db) -> Document:
    db.expire_all()  # read what the request saved, not an old copy
    return db.scalar(select(Document))


def test_upload_keeps_a_copy_of_the_original(client, fake_embedder, fake_file_store, db):
    sign_up(client)

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "ready"
    assert document.storage_key == f"users/{document.user_id}/{document.id}"
    assert fake_file_store.files == {document.storage_key: NOTES}
    assert client.get("/api/documents").json()[0]["downloadable"] is True


def test_failed_processing_removes_the_copy(client, fake_embedder, fake_file_store, db):
    sign_up(client)
    fake_embedder.fail = True

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "failed"
    assert document.storage_key is None
    assert fake_file_store.files == {}


def test_storage_trouble_still_makes_the_document_ready(client, fake_embedder, fake_file_store, db):
    sign_up(client)
    fake_file_store.fail_saves = True

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "ready"
    assert document.storage_key is None
    assert client.get("/api/documents").json()[0]["downloadable"] is False


def test_delete_removes_the_copy(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    assert client.delete(f"/api/documents/{document_id}").status_code == 204

    assert fake_file_store.files == {}


def test_owner_can_download_the_original(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    response = client.get(f"/api/documents/{document_id}/download")

    assert response.status_code == 200
    assert response.content == NOTES
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''notes.md"


def test_other_users_cannot_download(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]
    client.cookies.clear()
    sign_up(client, "b@example.com")

    assert client.get(f"/api/documents/{document_id}/download").status_code == 404


def test_document_without_a_copy_cannot_be_downloaded(client, fake_embedder, fake_file_store):
    sign_up(client)
    fake_file_store.fail_saves = True
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    response = client.get(f"/api/documents/{document_id}/download")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found."}


def test_download_is_off_without_storage(client, fake_embedder):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    assert client.get(f"/api/documents/{document_id}/download").status_code == 404
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_document_storage.py -q
```

Expected: 8 failed. Nothing is saved yet, and `/download` answers 405 Method Not Allowed.

- [ ] **Step 3: Save and remove the copy during processing**

In `backend/app/documents/processing.py`:
- add `from app.documents.storage import FileStore, remove_original, save_original, storage_key`
- replace `process_document` and `_process` with:

```python
def process_document(
    document_id: uuid.UUID, path: Path, embedder: Embedder, file_store: FileStore | None = None
) -> None:
    """Runs after the upload response is sent. Always deletes the temporary file."""
    try:
        _process(document_id, path, embedder, file_store)
    finally:
        path.unlink(missing_ok=True)


def _process(document_id: uuid.UUID, path: Path, embedder: Embedder, file_store: FileStore | None) -> None:
    # 1. A quick read, then the database connection goes back to the pool during the slow work.
    with SessionLocal() as session:
        document = session.get(Document, document_id)
        if document is None:
            return  # deleted before we started
        file_type, user_id = document.file_type, document.user_id

    # 2. The slow part, outside any database transaction. First keep the original for downloads (if on).
    stored_key = save_original(file_store, storage_key(user_id, document_id), path)
    failure_reason: str | None = None
    try:
        extracted = extract_text(path, file_type, get_settings().max_pdf_pages)
        drafts = split_into_chunks(extracted.sections)
        embeddings = embedder.embed([draft.text for draft in drafts], input_type="document")
        if len(embeddings) != len(drafts):
            raise EmbeddingError(f"expected {len(drafts)} embeddings, got {len(embeddings)}")
    except ExtractionError as error:
        failure_reason = str(error)
    except EmbeddingError:
        logger.exception("Embedding failed for document %s", document_id)
        failure_reason = EMBEDDING_FAILED
    except Exception:
        logger.exception("Processing failed for document %s", document_id)
        failure_reason = UNEXPECTED_FAILURE

    # 3. Save. The row lock means a delete waits until we finish (or we see that it already happened).
    with SessionLocal() as session:
        document = session.get(Document, document_id, with_for_update=True)
        if document is not None:
            if failure_reason is None:
                session.add_all(
                    Chunk(
                        user_id=user_id,
                        document_id=document_id,
                        text=draft.text,
                        page_number=draft.page_number,
                        heading=draft.heading,
                        position=draft.position,
                        embedding=embedding,
                        embedding_model=embedder.model,
                    )
                    for draft, embedding in zip(drafts, embeddings)
                )
                document.page_count = extracted.page_count
                document.storage_key = stored_key
                document.status = "ready"
            else:
                document.status = "failed"
                document.failure_reason = failure_reason
            session.commit()

    # 4. A copy is only worth keeping for a document that still exists and is ready.
    if document is None or failure_reason is not None:
        remove_original(file_store, stored_key)
```

- [ ] **Step 4: Pass the store in, remove on delete, add the download route**

In `backend/app/documents/routes.py`:

Add these imports:

```python
from urllib.parse import quote

from fastapi.responses import StreamingResponse

from app.documents.storage import FileStore, StoredFileMissing, get_file_store, remove_original
```

(Change the existing `from fastapi.responses import JSONResponse` line to `from fastapi.responses import JSONResponse, StreamingResponse` instead of adding a second line.)

Below `MULTIPART_OVERHEAD_BYTES`, add:

```python
NOT_FOUND = "Document not found."
MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

FileStoreDep = Annotated[FileStore | None, Depends(get_file_store)]
```

In `upload_document`:
- add the parameter `file_store: FileStoreDep,` after `embedder`
- change the background line to:

```python
    background.add_task(process_document, document.id, saved.path, embedder, file_store)
```

Replace `delete_document` with:

```python
@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: uuid.UUID, user: CurrentUser, db: DbSession, file_store: FileStoreDep) -> None:
    # Filtering by user_id too means another user's document looks exactly like a missing one.
    deleted = db.execute(
        delete(Document)
        .where(Document.id == document_id, Document.user_id == user.id)
        .returning(Document.storage_key)
    ).first()
    db.commit()
    if deleted is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    # The row (and its chunks) are gone first; then the stored file.
    remove_original(file_store, deleted.storage_key)


@router.get("/{document_id}/download")
def download_document(
    document_id: uuid.UUID, user: CurrentUser, db: DbSession, file_store: FileStoreDep
) -> StreamingResponse:
    document = db.scalar(select(Document).where(Document.id == document_id, Document.user_id == user.id))
    if file_store is None or document is None or document.storage_key is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    try:
        chunks = file_store.open(document.storage_key)
    except StoredFileMissing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    # filename* with percent-encoding keeps any filename (spaces, accents, quotes) safe in the header.
    disposition = f"attachment; filename*=UTF-8''{quote(document.filename)}"
    return StreamingResponse(
        chunks, media_type=MEDIA_TYPES[document.file_type], headers={"Content-Disposition": disposition}
    )
```

- [ ] **Step 5: Tell the frontend which files have a copy**

Files uploaded before storage was on (or whose save failed) have no copy, so the Download button must not appear for them.

In `backend/app/models.py`, add this property at the end of `class Document`:

```python
    @property
    def downloadable(self) -> bool:
        """Has a copy in the bucket (set only once processing succeeded)."""
        return self.storage_key is not None
```

In `backend/app/documents/schemas.py`, add the field `downloadable: bool` to `DocumentOut`, below `page_count`.

In `backend/tests/test_document_routes.py`, `test_upload_is_processed_and_listed` lists the exact JSON keys; add `"downloadable"` to that set.

- [ ] **Step 6: Run the tests**

```bash
uv run pytest -q
```

Expected: `148 passed`. The existing `test_processing.py` tests still pass, because `file_store` defaults to `None`.

- [ ] **Step 7: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): keep originals in the bucket and stream downloads to their owner"
```

---

### Task 4: The cleanup script

**What you'll learn:** a command-line script with a `--dry-run` option, and testing a script's `main()`.

**Files:**
- Create: `backend/app/documents/cleanup.py`, `backend/scripts/cleanup_storage.py`, `backend/tests/test_cleanup_storage.py`

**Interfaces:**
- Consumes: `FileStore`, `get_file_store`, `storage_key` (Task 2); `FakeFileStore`; `tests.helpers.make_user`.
- Produces: `find_orphans(session, file_store) -> list[str]`; `scripts.cleanup_storage.main(argv: list[str] | None = None) -> int`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_cleanup_storage.py`:

```python
from app.documents.storage import storage_key
from app.models import Document
from scripts import cleanup_storage
from tests.fakes import FakeFileStore
from tests.helpers import make_user


def store_with_one_orphan(db, monkeypatch):
    """A ready document with its file, a processing one with its file, and one file nobody points to."""
    user = make_user(db)
    ready = Document(user_id=user.id, filename="a.md", file_type="md", content_hash="a" * 64, status="ready")
    processing = Document(user_id=user.id, filename="b.md", file_type="md", content_hash="b" * 64, status="processing")
    db.add_all([ready, processing])
    db.commit()
    ready.storage_key = storage_key(user.id, ready.id)
    db.commit()
    store = FakeFileStore()
    store.files = {ready.storage_key: b"a", storage_key(user.id, processing.id): b"b", "users/gone/file": b"c"}
    monkeypatch.setattr(cleanup_storage, "get_file_store", lambda: store)
    return store


def test_orphans_are_removed_and_other_files_kept(db, monkeypatch, capsys):
    store = store_with_one_orphan(db, monkeypatch)

    assert cleanup_storage.main([]) == 0

    assert "users/gone/file" not in store.files
    assert len(store.files) == 2
    assert "Removed 1 file(s)" in capsys.readouterr().out


def test_dry_run_removes_nothing(db, monkeypatch, capsys):
    store = store_with_one_orphan(db, monkeypatch)

    assert cleanup_storage.main(["--dry-run"]) == 0

    assert len(store.files) == 3
    assert "Would remove 1 file(s)" in capsys.readouterr().out


def test_cleanup_needs_storage(monkeypatch, capsys):
    monkeypatch.setattr(cleanup_storage, "get_file_store", lambda: None)

    assert cleanup_storage.main([]) == 1
    assert "Storage is off" in capsys.readouterr().out
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_cleanup_storage.py -q
```

Expected: error `cannot import name 'cleanup_storage' from 'scripts'`.

- [ ] **Step 3: Write the cleanup**

Create `backend/app/documents/cleanup.py`:

```python
"""Finds stored files that no document points to (left behind when a delete's storage call failed)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents.storage import FileStore, storage_key
from app.models import Document


def find_orphans(session: Session, file_store: FileStore) -> list[str]:
    known = set(session.scalars(select(Document.storage_key).where(Document.storage_key.is_not(None))))
    # A document still processing has its file saved but its storage_key not recorded yet: keep it.
    processing = {
        storage_key(user_id, document_id)
        for user_id, document_id in session.execute(
            select(Document.user_id, Document.id).where(Document.status == "processing")
        )
    }
    return [key for key in file_store.list_keys("users/") if key not in known and key not in processing]
```

Create `backend/scripts/cleanup_storage.py`:

```python
"""Remove stored files that no document points to.

    uv run python -m scripts.cleanup_storage --dry-run
    uv run python -m scripts.cleanup_storage
"""

import sys

from app.database import SessionLocal
from app.documents.cleanup import find_orphans
from app.documents.storage import get_file_store


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    dry_run = args == ["--dry-run"]
    if args and not dry_run:
        print("Usage: uv run python -m scripts.cleanup_storage [--dry-run]")
        return 2
    store = get_file_store()
    if store is None:
        print("Storage is off. Set the STORAGE_* settings in backend/.env first.")
        return 1
    with SessionLocal() as session:
        orphans = find_orphans(session, store)
    if not dry_run:
        for key in orphans:
            store.delete(key)
    print(f"{'Would remove' if dry_run else 'Removed'} {len(orphans)} file(s) that no document points to.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests**

```bash
uv run pytest -q
```

Expected: `151 passed`.

- [ ] **Step 5: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add a script that removes orphaned bucket files"
```

---

### Task 5: The email sender

**What you'll learn:** calling an HTTP API with httpx, and testing it with `MockTransport` (the same way the Voyage client is tested).

**Files:**
- Create: `backend/app/auth/email.py`, `backend/tests/test_email.py`
- Modify: `backend/tests/fakes.py`, `backend/tests/conftest.py`

**Interfaces:**
- Consumes: `Settings.resend_api_key`, `email_from`, `email_enabled` (Task 1).
- Produces (`app.auth.email`):
  - `EmailError(Exception)`
  - protocol `EmailSender` with `send(to: str, subject: str, text: str) -> None`
  - `ResendEmailSender(api_key, sender, transport=None)`
  - `get_email_sender() -> EmailSender | None`
- Also produces: `tests.fakes.FakeEmailSender` (`sent: list[dict[str, str]]`, `fail: bool`); conftest fixture `fake_email`.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_email.py`:

```python
import json

import httpx
import pytest

from app.auth.email import EmailError, ResendEmailSender


def sender_answering(status_code: int, seen: list[httpx.Request]) -> ResendEmailSender:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status_code, json={"id": "email-1"})

    return ResendEmailSender("re_test", "Owl <onboarding@resend.dev>", transport=httpx.MockTransport(handler))


def test_resend_receives_the_message():
    seen: list[httpx.Request] = []

    sender_answering(200, seen).send("reader@example.com", "Reset your Owl password", "The link")

    [request] = seen
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_test"
    assert json.loads(request.content) == {
        "from": "Owl <onboarding@resend.dev>",
        "to": ["reader@example.com"],
        "subject": "Reset your Owl password",
        "text": "The link",
    }


def test_a_refused_email_is_an_error():
    with pytest.raises(EmailError, match="HTTP 422"):
        sender_answering(422, []).send("reader@example.com", "Subject", "Text")
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_email.py -q
```

Expected: error `No module named 'app.auth.email'`.

- [ ] **Step 3: Write the sender**

Create `backend/app/auth/email.py`:

```python
"""Sends email through Resend's HTTP API (https://resend.com/docs/api-reference/emails/send-email).

HTTPS instead of SMTP: hosting providers often block outgoing SMTP, never HTTPS.
Optional: get_email_sender() returns None unless RESEND_API_KEY and EMAIL_FROM are set.
"""

from functools import lru_cache
from typing import Protocol

import httpx

from app.config import get_settings

RESEND_URL = "https://api.resend.com/emails"


class EmailError(Exception):
    """The email couldn't be sent. Details are for the server log only."""


class EmailSender(Protocol):
    def send(self, to: str, subject: str, text: str) -> None: ...


class ResendEmailSender:
    def __init__(self, api_key: str, sender: str, transport: httpx.BaseTransport | None = None) -> None:
        self._sender = sender
        self._client = httpx.Client(headers={"Authorization": f"Bearer {api_key}"}, timeout=15, transport=transport)

    def send(self, to: str, subject: str, text: str) -> None:
        body = {"from": self._sender, "to": [to], "subject": subject, "text": text}
        try:
            response = self._client.post(RESEND_URL, json=body)
        except httpx.TransportError as error:
            raise EmailError(f"Resend network error: {error}") from error
        if response.status_code != 200:
            raise EmailError(f"Resend answered HTTP {response.status_code}: {response.text[:200]}")


@lru_cache
def get_email_sender() -> EmailSender | None:
    """One shared sender for the whole app, or None when email is off. Tests replace it with a fake."""
    settings = get_settings()
    return ResendEmailSender(settings.resend_api_key, settings.email_from) if settings.email_enabled else None
```

- [ ] **Step 4: The fake and its fixture**

Add to `backend/tests/fakes.py`, with `from app.auth.email import EmailError` among the imports:

```python
class FakeEmailSender:
    """Stands in for Resend: remembers every email instead of sending it."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []
        self.fail = False

    def send(self, to: str, subject: str, text: str) -> None:
        if self.fail:
            raise EmailError("Resend answered HTTP 500")
        self.sent.append({"to": to, "subject": subject, "text": text})
```

Add to the end of `backend/tests/conftest.py`:

```python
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
```

- [ ] **Step 5: Run the tests**

```bash
uv run pytest -q
```

Expected: `153 passed`.

- [ ] **Step 6: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add the Resend email sender"
```

---

### Task 6: Password reset endpoints

**What you'll learn:** single-use, expiring tokens where only a hash is stored; answering the same way whether or not an account exists; and sending email in a background task so both cases take the same time.

**Files:**
- Create: `backend/app/auth/reset.py`, `backend/tests/test_password_reset.py`
- Modify: `backend/app/auth/admin.py`, `backend/app/auth/routes.py`, `backend/app/auth/schemas.py`, `backend/app/auth/rate_limit.py`

**Interfaces:**
- Consumes: `EmailSender`, `EmailError`, `get_email_sender` (Task 5); fixture `fake_email`; `Settings.frontend_url`.
- Produces:
  - `app.auth.admin.set_new_password(user, new_password) -> None`
  - `app.auth.reset`: `SENT_MESSAGE`, `INVALID_LINK`, `RESET_LIFETIME`, `ResetEmail(to, subject, text)`, `create_reset_email(db, email, frontend_url) -> ResetEmail | None`, `send_reset_email(sender, email) -> None`, `complete_reset(db, token, new_password) -> bool`
  - routes `POST /api/auth/forgot-password` and `POST /api/auth/reset-password`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_password_reset.py`:

```python
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.auth.reset import INVALID_LINK, SENT_MESSAGE
from app.models import PasswordReset
from tests.helpers import sign_up

NEW_PASSWORD = "a brand new password"


def forgot(client, email="reader@example.com"):
    return client.post("/api/auth/forgot-password", json={"email": email})


def reset(client, token, password=NEW_PASSWORD):
    return client.post("/api/auth/reset-password", json={"token": token, "password": password})


def token_from(sent_email: dict[str, str]) -> str:
    return re.search(r"reset-password\?token=(\S+)", sent_email["text"]).group(1)


def test_known_email_gets_a_link(client, fake_email):
    sign_up(client)

    response = forgot(client, " Reader@Example.com ")

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}
    [sent] = fake_email.sent
    assert sent["to"] == "reader@example.com"
    assert "http://localhost:5173/reset-password?token=" in sent["text"]


def test_unknown_email_gets_the_same_answer_and_no_email(client, fake_email):
    response = forgot(client, "nobody@example.com")

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}
    assert fake_email.sent == []


def test_link_works_once(client, fake_email):
    sign_up(client)
    forgot(client)
    token = token_from(fake_email.sent[0])

    assert reset(client, token).status_code == 204

    login = client.post("/api/auth/login", json={"email": "reader@example.com", "password": NEW_PASSWORD})
    assert login.status_code == 200
    again = reset(client, token, "another new password")
    assert again.status_code == 400
    assert again.json() == {"detail": INVALID_LINK}


def test_expired_link_is_refused(client, fake_email, db):
    sign_up(client)
    forgot(client)
    db.execute(update(PasswordReset).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()

    assert reset(client, token_from(fake_email.sent[0])).status_code == 400


def test_unknown_token_is_refused(client, fake_email):
    assert reset(client, "not-a-real-token").status_code == 400


def test_using_one_link_cancels_the_others(client, fake_email):
    sign_up(client)
    forgot(client)
    forgot(client)
    first, second = (token_from(sent) for sent in fake_email.sent)

    assert reset(client, second).status_code == 204

    assert reset(client, first, "another new password").status_code == 400


def test_reset_logs_out_every_device(client, fake_email):
    sign_up(client)  # this browser is now logged in
    forgot(client)

    reset(client, token_from(fake_email.sent[0]))

    assert client.get("/api/auth/me").status_code == 401


def test_short_new_password_is_refused(client, fake_email):
    sign_up(client)
    forgot(client)

    assert reset(client, token_from(fake_email.sent[0]), "short").status_code == 422


def test_too_many_requests_for_one_email(client, fake_email):
    for _ in range(3):
        assert forgot(client).status_code == 202

    assert forgot(client).status_code == 429


def test_email_trouble_still_gives_the_same_answer(client, fake_email):
    sign_up(client)
    fake_email.fail = True

    response = forgot(client)

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}


def test_reset_is_off_without_email(client):
    assert forgot(client).status_code == 404
    assert reset(client, "anything").status_code == 404
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_password_reset.py -q
```

Expected: error `No module named 'app.auth.reset'`.

- [ ] **Step 3: Share the password change with the admin script**

In `backend/app/auth/admin.py`, add this function above `reset_password`:

```python
def set_new_password(user: User, new_password: str) -> None:
    """Changes the password and logs the user out on every device. The caller commits."""
    user.password_hash = hash_password(new_password)
    user.token_version += 1
```

In `reset_password`, replace these two lines

```python
    user.password_hash = hash_password(new_password)
    user.token_version += 1
```

with

```python
    set_new_password(user, new_password)
```

- [ ] **Step 4: The reset logic**

Create `backend/app/auth/reset.py`:

```python
"""Password reset by email: a single-use link that expires after 30 minutes. Only a hash of the token is stored."""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.admin import set_new_password
from app.auth.email import EmailError, EmailSender
from app.models import PasswordReset, User

logger = logging.getLogger("owl.auth")

RESET_LIFETIME = timedelta(minutes=30)
SENT_MESSAGE = "If that email has an account, we sent a link. It expires in 30 minutes."
INVALID_LINK = "This reset link is invalid or has expired."
SUBJECT = "Reset your Owl password"


@dataclass
class ResetEmail:
    to: str
    subject: str
    text: str


def hash_token(token: str) -> str:
    # The database only ever sees this hash, so a leaked table can't be used to reset passwords.
    return hashlib.sha256(token.encode()).hexdigest()


def reset_email_text(link: str) -> str:
    return (
        "Someone asked to reset the password for your Owl account.\n\n"
        "Set a new password here (the link works once and expires in 30 minutes):\n"
        f"{link}\n\n"
        "If this wasn't you, ignore this email. Your password stays the same.\n"
    )


def create_reset_email(db: Session, email: str, frontend_url: str) -> ResetEmail | None:
    """Saves a new reset token and returns the email to send, or None when no account has that email."""
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return None
    token = secrets.token_urlsafe(32)
    db.add(PasswordReset(user_id=user.id, token_hash=hash_token(token), expires_at=datetime.now(UTC) + RESET_LIFETIME))
    db.commit()
    # Built from the FRONTEND_URL setting, never from the request, so nobody can point the link elsewhere.
    return ResetEmail(to=user.email, subject=SUBJECT, text=reset_email_text(f"{frontend_url}/reset-password?token={token}"))


def send_reset_email(sender: EmailSender, email: ResetEmail) -> None:
    """Runs after the response is sent. A failure is only logged: the answer must not reveal anything."""
    try:
        sender.send(email.to, email.subject, email.text)
    except EmailError:
        logger.exception("Sending a password reset email failed")


def complete_reset(db: Session, token: str, new_password: str) -> bool:
    """Sets the new password if the link is valid. Every unused link of that user stops working."""
    now = datetime.now(UTC)
    reset = db.scalar(
        select(PasswordReset)
        .where(
            PasswordReset.token_hash == hash_token(token),
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .with_for_update()  # two clicks at the same moment can't both use the link
    )
    if reset is None:
        return False
    user = db.get(User, reset.user_id)
    set_new_password(user, new_password)
    db.execute(
        update(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)).values(used_at=now)
    )
    db.commit()
    return True
```

- [ ] **Step 5: Request shapes and rate limits**

Add to the end of `backend/app/auth/schemas.py`:

```python
class ForgotPasswordRequest(Credentials):
    pass


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
```

In `backend/app/auth/rate_limit.py`, add below `signup_by_ip`:

```python
forgot_by_ip = RateLimiter(max_attempts=5, window_seconds=60 * 60)
forgot_by_email = RateLimiter(max_attempts=3, window_seconds=60 * 60)
```

and change the tuple in `reset_all_limiters` to:

```python
    for limiter in (login_by_ip, login_by_email, signup_by_ip, forgot_by_ip, forgot_by_email):
```

- [ ] **Step 6: The two routes**

In `backend/app/auth/routes.py`, replace the imports at the top with:

```python
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import SESSION_COOKIE, CurrentUser, DbSession
from app.auth.email import EmailSender, get_email_sender
from app.auth.passwords import DUMMY_HASH, hash_password, verify_password
from app.auth.rate_limit import forgot_by_email, forgot_by_ip, login_by_email, login_by_ip, signup_by_ip
from app.auth.reset import INVALID_LINK, SENT_MESSAGE, complete_reset, create_reset_email, send_reset_email
from app.auth.schemas import ForgotPasswordRequest, LoginRequest, ResetPasswordRequest, SignupRequest, UserOut
from app.auth.tokens import SESSION_LIFETIME, create_session_token
from app.config import get_settings
from app.models import User
```

Below `router = APIRouter(...)`, add:

```python
EmailSenderDep = Annotated[EmailSender | None, Depends(get_email_sender)]


def email_must_be_on(sender: EmailSender | None) -> EmailSender:
    # With email off, the reset endpoints don't exist, just like any unknown address.
    if sender is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return sender
```

Add at the end of the file:

```python
@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    body: ForgotPasswordRequest, request: Request, db: DbSession, sender: EmailSenderDep, background: BackgroundTasks
) -> dict[str, str]:
    sender = email_must_be_on(sender)
    if not (forgot_by_ip.allow(client_ip(request)) and forgot_by_email.allow(body.email)):
        raise too_many_attempts()
    email = create_reset_email(db, body.email, get_settings().frontend_url)
    if email is not None:
        # Sent after the response, so known and unknown emails answer equally fast.
        background.add_task(send_reset_email, sender, email)
    return {"message": SENT_MESSAGE}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password_with_link(body: ResetPasswordRequest, db: DbSession, sender: EmailSenderDep) -> None:
    email_must_be_on(sender)
    if not complete_reset(db, body.token, body.password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, INVALID_LINK)
```

- [ ] **Step 7: Run the tests**

```bash
uv run pytest -q
```

Expected: `164 passed`, including the 3 existing `test_admin.py` tests, which now go through `set_new_password`.

- [ ] **Step 8: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add password reset by email with single-use links"
```

---

### Task 7: Connect the frontend

**What you'll learn:** showing a server's confirmation in place of a form, one shared "leave the app" step for logout and reset, and a shared test helper instead of copies.

**Files:**
- Create: `frontend/src/test/renderRoutes.tsx`, `frontend/src/pages/ForgotPasswordPage.test.tsx`, `frontend/src/pages/ResetPasswordPage.test.tsx`
- Modify: `frontend/src/lib/apiTypes.ts`, `frontend/src/hooks/useAuth.ts`, `frontend/src/pages/ForgotPasswordPage.tsx`, `frontend/src/pages/ResetPasswordPage.tsx`, `frontend/src/pages/DocumentsPage.tsx`, `frontend/src/pages/ChatPage.test.tsx`, `frontend/src/layouts/RequireAuth.test.tsx`
- Delete: `frontend/src/lib/notConnected.ts`

**Interfaces:**
- Consumes: the Task 6 endpoints; the Task 3 download route.
- Produces:
  - `renderRoutes(routes: RouteObject[], path: string)` (`@/test/renderRoutes`)
  - `useForgotPassword()` and `useResetPassword()` (`@/hooks/useAuth`)

- [ ] **Step 1: The shared test helper**

Create `frontend/src/test/renderRoutes.tsx`:

```tsx
import { QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import { createMemoryRouter, RouterProvider, type RouteObject } from "react-router"
import { createQueryClient } from "@/lib/queryClient"

/** Renders these routes at a starting address with a fresh query client, the way the real app runs pages. */
export function renderRoutes(routes: RouteObject[], path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}
```

Use it in the two existing page tests:

In `frontend/src/pages/ChatPage.test.tsx`:
- replace the imports of `QueryClientProvider`, `createMemoryRouter`/`RouterProvider` and `createQueryClient` with `import { renderRoutes } from "@/test/renderRoutes"`
- replace the `const router = ...` and `render(...)` block with:

```tsx
    renderRoutes([{ path: "/chat/:conversationId", element: <ChatPage /> }], "/chat/c1")
```

- change `import { fireEvent, render, screen, waitFor }` to `import { fireEvent, screen, waitFor }`.

In `frontend/src/layouts/RequireAuth.test.tsx`, replace the imports of `QueryClientProvider`, `render`, `createMemoryRouter`/`RouterProvider` and `createQueryClient` with `import { renderRoutes } from "@/test/renderRoutes"` (keep `screen` from `@testing-library/react`), and replace the body of `renderAt` with:

```tsx
  renderRoutes(
    [
      { element: <RequireAuth />, children: [{ path: "/chat", element: <p>Private chat</p> }] },
      { path: "/login", element: <p>Login page</p> },
    ],
    path,
  )
```

Run `npm test`. Expected: `20 passed` (same tests, shared helper).

- [ ] **Step 2: Write the failing tests**

Create `frontend/src/pages/ForgotPasswordPage.test.tsx`:

```tsx
import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage"
import { renderRoutes } from "@/test/renderRoutes"

const SENT = "If that email has an account, we sent a link. It expires in 30 minutes."

describe("ForgotPasswordPage", () => {
  it("shows the confirmation after sending", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ message: SENT }), { status: 202 })))
    renderRoutes([{ path: "/forgot-password", element: <ForgotPasswordPage /> }], "/forgot-password")

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "reader@example.com" } })
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }))

    expect(await screen.findByText(SENT)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Send reset link" })).not.toBeInTheDocument()
  })
})
```

Create `frontend/src/pages/ResetPasswordPage.test.tsx`:

```tsx
import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ResetPasswordPage } from "@/pages/ResetPasswordPage"
import { renderRoutes } from "@/test/renderRoutes"

function renderWithToken() {
  renderRoutes(
    [
      { path: "/reset-password", element: <ResetPasswordPage /> },
      { path: "/login", element: <p>Login page</p> },
    ],
    "/reset-password?token=abc",
  )
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a brand new password" } })
  fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "a brand new password" } })
  fireEvent.click(screen.getByRole("button", { name: "Save new password" }))
}

describe("ResetPasswordPage", () => {
  it("sends the token and goes to the login page", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })))

    renderWithToken()

    expect(await screen.findByText("Login page")).toBeInTheDocument()
    const [, init] = vi.mocked(fetch).mock.calls[0]
    expect(JSON.parse(String(init?.body))).toEqual({ token: "abc", password: "a brand new password" })
  })

  it("explains an invalid or expired link", async () => {
    const detail = "This reset link is invalid or has expired."
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 400 })))

    renderWithToken()

    expect(await screen.findByText(detail)).toBeInTheDocument()
  })
})
```

- [ ] **Step 3: Run them and watch them fail**

```bash
cd frontend
npm test
```

Expected: 3 failed. The pages still call `notConnected`, so no confirmation appears and nothing navigates.

- [ ] **Step 4: The hooks**

In `frontend/src/hooks/useAuth.ts`:
- add `import { toast } from "sonner"`
- add `ForgotPasswordValues` to the `@/lib/validation` type import
- replace `useLogout` with:

```ts
/** Forgets every piece of the user's data so the next person on this browser sees none of it, then shows login. */
function useLeaveApp() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return () => {
    queryClient.clear()
    useAnswerStore.getState().clear()
    queryClient.setQueryData(CURRENT_USER_KEY, null)
    navigate("/login", { replace: true })
  }
}

export function useLogout() {
  const leaveApp = useLeaveApp()
  return useMutation({
    mutationFn: () => apiFetch<null>("/auth/logout", { method: "POST" }),
    onSettled: leaveApp,
  })
}

export function useForgotPassword() {
  return useMutation({
    mutationFn: (values: ForgotPasswordValues) =>
      apiFetch<{ message: string }>("/auth/forgot-password", { method: "POST", body: values }),
  })
}

export function useResetPassword() {
  const leaveApp = useLeaveApp()
  return useMutation({
    mutationFn: (values: { token: string; password: string }) =>
      apiFetch<null>("/auth/reset-password", { method: "POST", body: values }),
    // The reset logged this account out everywhere, including any session in this browser.
    onSuccess: () => {
      leaveApp()
      toast.success("Password changed. Please log in.")
    },
  })
}
```

- [ ] **Step 5: The pages**

Replace `frontend/src/pages/ForgotPasswordPage.tsx` with:

```tsx
import { zodResolver } from "@hookform/resolvers/zod"
import { useForm } from "react-hook-form"
import { Link } from "react-router"
import { FormError } from "@/components/FormError"
import { FormField } from "@/components/FormField"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"
import { useForgotPassword } from "@/hooks/useAuth"
import { forgotPasswordSchema, type ForgotPasswordValues } from "@/lib/validation"

export function ForgotPasswordPage() {
  const forgot = useForgotPassword()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ForgotPasswordValues>({ resolver: zodResolver(forgotPasswordSchema) })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Forgot your password?</CardTitle>
        <CardDescription>Enter your email and we'll send you a link to set a new one.</CardDescription>
      </CardHeader>
      <CardContent>
        {forgot.data ? (
          <p role="status" className="text-sm">
            {forgot.data.message}
          </p>
        ) : (
          <form onSubmit={handleSubmit((values) => forgot.mutate(values))} className="grid gap-4" noValidate>
            <FormField id="email" label="Email" type="email" autoComplete="email" error={errors.email?.message} {...register("email")} />
            <FormError message={forgot.error?.message} />
            <Button type="submit" disabled={forgot.isPending}>
              {forgot.isPending ? "Sending…" : "Send reset link"}
            </Button>
          </form>
        )}
      </CardContent>
      <CardFooter className="justify-center text-sm">
        <Link to="/login" className="text-primary underline-offset-4 hover:underline">
          Back to log in
        </Link>
      </CardFooter>
    </Card>
  )
}
```

In `frontend/src/pages/ResetPasswordPage.tsx`:
- replace `import { notConnected } from "@/lib/notConnected"` with these two lines:

```tsx
import { FormError } from "@/components/FormError"
import { useResetPassword } from "@/hooks/useAuth"
```

- add `const resetPassword = useResetPassword()` as the first line inside `ResetPasswordPage`
- replace the `<form ...>` opening tag with:

```tsx
          <form
            onSubmit={handleSubmit((values) => resetPassword.mutate({ token, password: values.password }))}
            className="grid gap-4"
            noValidate
          >
```

- replace `<Button type="submit">Save new password</Button>` with:

```tsx
            <FormError message={resetPassword.error?.message} />
            <Button type="submit" disabled={resetPassword.isPending}>
              {resetPassword.isPending ? "Saving…" : "Save new password"}
            </Button>
```

In `frontend/src/lib/apiTypes.ts`, add `downloadable: boolean` to `OwlDocument`, below `pageCount`.

In `frontend/src/pages/DocumentsPage.tsx`:
- remove `import { notConnected } from "@/lib/notConnected"`
- change `{storageEnabled && document.status === "ready" && (` to `{storageEnabled && document.downloadable && (`
- replace the Download `<Button ...>…</Button>` with:

```tsx
                      <Button asChild variant="ghost" size="icon">
                        <a href={`/api/documents/${document.id}/download`} download aria-label={`Download ${document.filename}`}>
                          <Download />
                        </a>
                      </Button>
```

- [ ] **Step 6: Remove the placeholder**

```bash
git rm src/lib/notConnected.ts
grep -rn "notConnected" src
```

Expected: no output.

- [ ] **Step 7: Run tests, build and lint**

```bash
npm test
npm run build
npm run lint
```

Expected: `23 passed`; the build succeeds; lint shows no errors (the same 4 warnings in shadcn's generated files are fine).

- [ ] **Step 8: Commit**

```bash
cd ..
git add frontend
git commit -m "feat(frontend): connect downloads and password reset by email"
```

---

### Task 8: Set up the services, try everything, then open the PR

**Files:** none (fixes only if a check fails).

- [ ] **Step 1: Owner setup** (the owner does this; never paste keys into chat)
  - In Supabase, create a **private** bucket `owl-documents`, then copy the S3 endpoint and region and create an access key (Storage → Settings → S3 connection).
  - In Resend, sign up with your own email and create an API key.
  - In `backend/.env`, add the five `STORAGE_*` settings, `RESEND_API_KEY`, and `EMAIL_FROM=Owl <onboarding@resend.dev>`.

- [ ] **Step 2: Start both servers.** The backend must start without errors; a wrong key or bucket name stops it with "Can't reach the storage bucket…". Log in as `owner-test-2@example.com`.

- [ ] **Step 3: Walk through it at http://localhost:5173.** These steps use the real bucket and send one real email to the owner's own address.
  - [ ] Documents: upload a small `.md` file → it becomes Ready and a **Download** button appears. Click it → the same file downloads. In the Supabase dashboard, the bucket shows `users/<id>/<id>`.
  - [ ] Documents uploaded before step 8 have no copy, so they show **no** Download button.
  - [ ] Delete the uploaded file → it disappears from the bucket in the Supabase dashboard.
  - [ ] Run `uv run python -m scripts.cleanup_storage --dry-run` in `backend/` → "Would remove 0 file(s)…".
  - [ ] Log out → "Forgot password?" appears on the login page → enter **your own Resend account email** (it must have an Owl account; sign up with it first if needed) → the page says "If that email has an account, we sent a link…".
  - [ ] The email arrives. Open the link → set a new password → you land on Log in with "Password changed. Please log in." → log in with the new password.
  - [ ] Open the same link again → "This reset link is invalid or has expired."

- [ ] **Step 4: Run every test one last time**

```bash
cd backend && uv run pytest -q && cd ..
cd frontend && npm test && npm run build && npm run lint && npm run e2e && cd ..
```

Expected: backend `164 passed`; frontend `23 passed`; build and lint clean; e2e `1 passed` (it runs with both features off).

- [ ] **Step 5: Push and open the PR** (when the owner says so)

```bash
git push -u origin feature/extras
gh pr create --base main --head feature/extras --title "Build step 8: downloads and password reset by email"
```
