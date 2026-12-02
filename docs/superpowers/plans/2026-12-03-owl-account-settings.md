# Owl Account Menu and Settings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The sidebar footer becomes one account menu (Profile & settings, Light/Dark mode, Log out with a confirmation). A new `/settings` page lets people see their account, set a display name, change or set a password, and log out everywhere.

**Architecture:**
- **Backend:**
  - `app/auth/account.py` builds the fuller user answer (`user_out`), and decides whether a password-less account may set a first password (`can_set_password`: only within 10 minutes of logging in, read from the login token's `iat`).
  - `app/auth/dependencies.py` exposes the login time through a new `CurrentLogin` dependency.
  - New routes: `PATCH /api/auth/me`, `POST /api/auth/change-password`, `POST /api/auth/logout-everywhere`.
  - The shared `set_new_password()` gets a required `remove_unverified_links` switch.
- **Frontend:**
  - an `AccountMenu` (shadcn dropdown menu, opening the `ConfirmDialog` from outside the menu);
  - a `SettingsPage` with Profile and Security cards.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PyJWT, pytest; React, React Router, TanStack Query, React Hook Form and Zod, shadcn on `radix-ui`, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-03-owl-account-settings-design.md`

## Global Constraints

- **Learner mode, confirm first:** before each task, explain the files and ideas in plain words and wait for the owner's OK. "Start Task N" is the OK for that task's explained changes; anything beyond it (extra fixes, the real database, branches) needs its own OK.
- **Display name:** `users.display_name` is `String(60)`, nullable. Input is trimmed, `""`/`null` clears it, and more than 60 characters → 422.
- **`/api/auth/me`** (and the signup and login answers) return camelCase: `id`, `email`, `displayName`, `hasPassword`, `canSetPassword`, `providers` (sorted), `createdAt`.
- **`canSetPassword`** is true only when the account has no password and the login token's `iat` is within the last 10 minutes.
- **`POST /api/auth/change-password`** with `{currentPassword, newPassword}`:
  - `newPassword` is 10–128 characters (422 otherwise);
  - an account with a password needs the right `currentPassword`, otherwise 400 "Your current password is wrong.";
  - a password-less account needs `canSetPassword`, otherwise 403 "For your safety, log in again with Google or Facebook, then set your password.";
  - counts against the per-IP login rate limit (429);
  - on success: other devices are logged out, **no** identities are removed, this response sets a fresh session cookie, and it answers with the user.
- **`POST /api/auth/logout-everywhere`:** adds 1 to `token_version`, clears the cookie, answers 204.
- **`set_new_password(db, user, new_password, *, remove_unverified_links: bool)`:** the reset link and the admin script pass `True`; change-password passes `False`.
- **Messages and toasts:**

  | When | Text |
  |---|---|
  | Profile saved | "Profile saved." |
  | Password changed | "Password changed. Other devices are logged out." |
  | Password set | "Password set. You can now also log in with your email and password." |
  | Logged out everywhere | "You've been logged out on every device." |
  | Log out dialog | "Log out?" / "You'll need your email and password to log back in. An answer that's still being written will be lost." |
  | Log out everywhere dialog | "Log out everywhere?" / "This ends your session on every device, including this one." |
  | Display name too long | "Names can be up to 60 characters." |

- **How you log in:**
  - Password: "Set" or "Not set";
  - Google and Facebook: "Connected" or "Not connected", shown when the provider is on or the account uses it.
- **Menu → dialog:** the menu item only sets a "show" state; the dialog is rendered outside the menu; the menu uses `modal={false}`.
- **No new npm library:** the dropdown menu comes from shadcn's CLI (already a dev dependency) on the installed `radix-ui`.
- **Code style:** formatted with Ruff and Prettier before every commit.
- **Database:** tests apply the migration to the test database. The real `owl` database is upgraded only with the owner's OK (Task 7).
- **Expected test counts:**
  - Backend: 196 → 199 (T1) → 203 (T2) → 209 (T3) → 211 (T4).
  - Frontend: 26 → 29 (T5) → 33 (T6).
  - End-to-end: still 1.

## File map

| File | New? | Responsibility |
|---|---|---|
| `backend/alembic/versions/7a1c4e2b9d05_add_display_name.py`, `backend/app/models.py` | new / change | `users.display_name` |
| `backend/app/auth/tokens.py` | change | `SessionClaims.issued_at` |
| `backend/app/auth/dependencies.py` | change | `LoggedIn`, `CurrentLogin`; `CurrentUser` built on it |
| `backend/app/auth/account.py` | new | `RECENT_LOGIN`, `can_set_password()`, `user_out()` |
| `backend/app/auth/schemas.py` | change | `UserOut` (fuller, camelCase), `ProfileUpdate`, `ChangePasswordRequest` |
| `backend/app/auth/routes.py` | change | `/me` answers, `PATCH /me`, `change-password`, `logout-everywhere` |
| `backend/app/auth/admin.py`, `backend/app/auth/reset.py` | change | The `remove_unverified_links` switch |
| `frontend/src/components/ui/dropdown-menu.tsx` | new (shadcn CLI) | The menu building blocks |
| `frontend/src/components/ConfirmDialog.tsx` | from `feature/logout-confirm`, then extended | "Are you sure?" with a trigger, or controlled with `open` |
| `frontend/src/components/ConfirmDeleteDialog.tsx` | change | Uses `ConfirmDialog` |
| `frontend/src/components/AccountMenu.tsx` | new | Footer row and menu |
| `frontend/src/components/ThemeToggle.tsx` | delete | Moved into the menu |
| `frontend/src/pages/SettingsPage.tsx` | new | Profile and Security cards |
| `frontend/src/hooks/useAuth.ts`, `lib/apiTypes.ts`, `lib/validation.ts`, `router.tsx`, `layouts/AppLayout.tsx` | change | Hooks, types, forms, route, footer |

## Before Task 1: branch

`feature/account-settings` already exists (the spec is committed there). It starts from `feature/social-login`, whose PR is merged first.

```bash
git checkout feature/account-settings
```

---

### Task 1: Display name column, login time, and the fuller `/me`

**What you'll learn:** reading the login token's issue time into a dependency, and building an API answer from more than one table.

**Files:**
- Create: `backend/alembic/versions/7a1c4e2b9d05_add_display_name.py`, `backend/app/auth/account.py`, `backend/tests/test_account.py`
- Modify: `backend/app/models.py`, `backend/app/auth/tokens.py`, `backend/app/auth/dependencies.py`, `backend/app/auth/schemas.py`, `backend/app/auth/routes.py`

**Interfaces:**
- Produces:
  - `User.display_name: str | None`
  - `SessionClaims.issued_at: datetime`
  - `LoggedIn(user, issued_at)` and `CurrentLogin` (`app.auth.dependencies`)
  - `RECENT_LOGIN = timedelta(minutes=10)`, `can_set_password(user, issued_at, now=None) -> bool`, `user_out(db, user, issued_at=None) -> UserOut` (`app.auth.account`)
  - `UserOut` fields `id, email, display_name, has_password, can_set_password, providers, created_at` (JSON camelCase)

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_account.py`:

```python
from datetime import UTC, datetime, timedelta

from app.auth.tokens import create_session_token
from app.models import User, UserIdentity
from tests.helpers import sign_up


def google_user(db, provider="google", email_verified=True):
    """An account made by "Continue with Google" (or Facebook): no password."""
    user = User(email="reader@example.com")
    db.add(user)
    db.commit()
    db.add(UserIdentity(user_id=user.id, provider=provider, provider_user_id="p-1", email_verified=email_verified))
    db.commit()
    return user


def log_in_as(client, user, minutes_ago=0):
    """Gives this client a login cookie issued `minutes_ago` minutes ago."""
    issued_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    client.cookies.set("owl_session", create_session_token(user.id, user.token_version, now=issued_at))


def test_me_describes_a_password_account(client):
    sign_up(client)

    me = client.get("/api/auth/me").json()

    assert me["email"] == "reader@example.com"
    assert me["displayName"] is None
    assert me["hasPassword"] is True
    assert me["canSetPassword"] is False
    assert me["providers"] == []
    assert me["createdAt"]


def test_me_describes_a_google_only_account(client, db):
    log_in_as(client, google_user(db))

    me = client.get("/api/auth/me").json()

    assert me["hasPassword"] is False
    assert me["providers"] == ["google"]
    assert me["canSetPassword"] is True


def test_the_set_password_offer_ends_ten_minutes_after_logging_in(client, db):
    log_in_as(client, google_user(db), minutes_ago=11)

    assert client.get("/api/auth/me").json()["canSetPassword"] is False
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_account.py -q
```

Expected: 3 failed (`KeyError: 'displayName'` and similar).

- [ ] **Step 3: The column and its migration**

In `backend/app/models.py`, in `class User`, add below `password_hash`:

```python
    # Shown instead of the email when set (Profile & settings).
    display_name: Mapped[str | None] = mapped_column(String(60))
```

Create `backend/alembic/versions/7a1c4e2b9d05_add_display_name.py`:

```python
"""add an optional display name to users

Revision ID: 7a1c4e2b9d05
Revises: 5d2f8a91c3b7
Create Date: 2026-12-03 10:00:00.000000

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7a1c4e2b9d05"
down_revision: Union[str, Sequence[str], None] = "5d2f8a91c3b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("users", sa.Column("display_name", sa.String(length=60), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "display_name")
```

- [ ] **Step 4: The login time**

In `backend/app/auth/tokens.py`, add `issued_at: datetime` to `SessionClaims`, below `token_version`, and change the `return` inside `read_session_token` to:

```python
        return SessionClaims(
            user_id=uuid.UUID(payload["sub"]),
            token_version=int(payload["ver"]),
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
        )
```

Replace `backend/app/auth/dependencies.py` with:

```python
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.tokens import read_session_token
from app.database import get_db
from app.models import User

SESSION_COOKIE = "owl_session"

DbSession = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class LoggedIn:
    """Who is logged in, and when this browser's login happened."""

    user: User
    issued_at: datetime


def get_logged_in(db: DbSession, owl_session: Annotated[str | None, Cookie()] = None) -> LoggedIn:
    """The login, or a 401 if the cookie is missing, forged, expired or from before a password change."""
    claims = read_session_token(owl_session) if owl_session else None
    user = db.get(User, claims.user_id) if claims else None
    if user is None or user.token_version != claims.token_version:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in.")
    return LoggedIn(user=user, issued_at=claims.issued_at)


CurrentLogin = Annotated[LoggedIn, Depends(get_logged_in)]


def get_current_user(login: CurrentLogin) -> User:
    return login.user


CurrentUser = Annotated[User, Depends(get_current_user)]
```

- [ ] **Step 5: The fuller user answer**

In `backend/app/auth/schemas.py`:
- add `from datetime import datetime` and `from app.schemas import CamelModel`;
- replace `class UserOut` with:

```python
class UserOut(CamelModel):
    """What the frontend may see about a user. Never the password hash."""

    id: uuid.UUID
    email: str
    display_name: str | None
    has_password: bool
    can_set_password: bool
    providers: list[str]
    created_at: datetime
```

`ConfigDict` is now unused in this file: remove it from the `pydantic` import.

Create `backend/app/auth/account.py`:

```python
"""The account as the frontend sees it, and whether a first password may be set now."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.schemas import UserOut
from app.models import User, UserIdentity

# A first password may only be set this soon after logging in. Otherwise anyone holding a session
# (an unlocked shared computer, a stolen cookie) could add a lasting way in.
RECENT_LOGIN = timedelta(minutes=10)


def can_set_password(user: User, issued_at: datetime | None, now: datetime | None = None) -> bool:
    if user.password_hash is not None or issued_at is None:
        return False
    return (now or datetime.now(UTC)) - issued_at <= RECENT_LOGIN


def user_out(db: Session, user: User, issued_at: datetime | None = None) -> UserOut:
    providers = sorted(db.scalars(select(UserIdentity.provider).where(UserIdentity.user_id == user.id)))
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        has_password=user.password_hash is not None,
        can_set_password=can_set_password(user, issued_at),
        providers=providers,
        created_at=user.created_at,
    )
```

In `backend/app/auth/routes.py`:
- add `from app.auth.account import user_out`;
- add `CurrentLogin` to the `app.auth.dependencies` import;
- in `signup` and `login`, change `return UserOut.model_validate(user)` to `return user_out(db, user)`;
- replace the `me` route with:

```python
@router.get("/me")
def me(login: CurrentLogin, db: DbSession) -> UserOut:
    return user_out(db, login.user, login.issued_at)
```

- [ ] **Step 6: Run the tests, check the migration, format**

```bash
uv run pytest -q
uv run --env-file .env.test alembic check
uv run ruff format .
```

Expected: `199 passed`; `No new upgrade operations detected.`

- [ ] **Step 7: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add display names, login time and a fuller /me answer"
```

---

### Task 2: Saving the display name

**What you'll learn:** a PATCH route, and cleaning input with a Pydantic validator.

**Files:**
- Modify: `backend/app/auth/schemas.py`, `backend/app/auth/routes.py`, `backend/tests/test_account.py`

**Interfaces:**
- Consumes: `CurrentLogin`, `user_out` (Task 1).
- Produces: `ProfileUpdate` (`display_name: str | None`, JSON `displayName`) and `PATCH /api/auth/me`.

- [ ] **Step 1: Write the failing tests**

Add to the end of `backend/tests/test_account.py`:

```python
def save_name(client, name):
    return client.patch("/api/auth/me", json={"displayName": name})


def test_display_name_is_saved_trimmed(client):
    sign_up(client)

    response = save_name(client, "  Ada  ")

    assert response.status_code == 200
    assert response.json()["displayName"] == "Ada"
    assert client.get("/api/auth/me").json()["displayName"] == "Ada"


def test_an_empty_display_name_clears_it(client):
    sign_up(client)
    save_name(client, "Ada")

    assert save_name(client, "").json()["displayName"] is None


def test_a_display_name_over_60_characters_is_refused(client):
    sign_up(client)

    assert save_name(client, "a" * 61).status_code == 422


def test_saving_a_display_name_needs_a_login(client):
    assert save_name(client, "Ada").status_code == 401
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_account.py -q
```

Expected: 4 failed (405 Method Not Allowed; the last one too, because 405 ≠ 401).

- [ ] **Step 3: The request shape and the route**

Add to the end of `backend/app/auth/schemas.py`:

```python
class ProfileUpdate(CamelModel):
    display_name: str | None = Field(default=None, max_length=60)

    @field_validator("display_name", mode="before")
    @classmethod
    def blank_means_no_name(cls, value: object) -> object:
        # Trimmed first, so the 60-character limit counts only real characters; "" clears the name.
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value
```

Add to `backend/app/auth/routes.py`, below `me`, with `ProfileUpdate` added to the `app.auth.schemas` import:

```python
@router.patch("/me")
def update_me(body: ProfileUpdate, login: CurrentLogin, db: DbSession) -> UserOut:
    login.user.display_name = body.display_name
    db.commit()
    return user_out(db, login.user, login.issued_at)
```

- [ ] **Step 4: Run the tests and format**

```bash
uv run pytest -q
uv run ruff format .
```

Expected: `203 passed`.

- [ ] **Step 5: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): save an optional display name"
```

---

### Task 3: Change or set a password while logged in

**What you'll learn:** a required keyword argument that makes every caller decide, and keeping this browser logged in while logging out the others.

**Files:**
- Modify: `backend/app/auth/admin.py`, `backend/app/auth/reset.py`, `backend/app/auth/schemas.py`, `backend/app/auth/routes.py`, `backend/tests/test_account.py`

**Interfaces:**
- Consumes: `CurrentLogin`, `can_set_password`, `user_out` (Task 1).
- Produces:
  - `set_new_password(db, user, new_password, *, remove_unverified_links: bool)`
  - `ChangePasswordRequest` (`current_password: str | None`, `new_password: str`)
  - `POST /api/auth/change-password`
  - `WRONG_CURRENT_PASSWORD`, `LOG_IN_AGAIN` (`app.auth.routes`)

- [ ] **Step 1: Write the failing tests**

Add to `backend/tests/test_account.py`. Add these imports at the top:

```python
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.main import app
```

Then at the end:

```python
PASSWORD = "correct horse battery"  # what tests.helpers.sign_up uses
NEW_PASSWORD = "a brand new password"


def second_browser():
    """Another device, with its own cookies."""
    return TestClient(app, headers={"Origin": get_settings().frontend_url})


def change_password(client, current, new=NEW_PASSWORD):
    body = {"newPassword": new} if current is None else {"currentPassword": current, "newPassword": new}
    return client.post("/api/auth/change-password", json=body)


def log_in(client, password):
    return client.post("/api/auth/login", json={"email": "reader@example.com", "password": password})


def test_changing_the_password_keeps_this_browser_and_logs_out_others(client):
    sign_up(client)
    other = second_browser()
    log_in(other, PASSWORD)

    response = change_password(client, PASSWORD)

    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200  # fresh cookie: still logged in here
    assert other.get("/api/auth/me").status_code == 401  # logged out elsewhere
    assert log_in(second_browser(), NEW_PASSWORD).status_code == 200


def test_a_wrong_current_password_changes_nothing(client):
    sign_up(client)

    response = change_password(client, "not my password")

    assert response.status_code == 400
    assert response.json() == {"detail": "Your current password is wrong."}
    assert log_in(second_browser(), PASSWORD).status_code == 200


def test_a_google_only_account_can_set_a_first_password_right_after_logging_in(client, db):
    log_in_as(client, google_user(db))

    response = change_password(client, None)

    assert response.status_code == 200
    assert response.json()["hasPassword"] is True
    assert log_in(second_browser(), NEW_PASSWORD).status_code == 200


def test_setting_a_first_password_needs_a_recent_login(client, db):
    user = google_user(db)
    log_in_as(client, user, minutes_ago=11)

    response = change_password(client, None)

    assert response.status_code == 403
    assert response.json() == {"detail": "For your safety, log in again with Google or Facebook, then set your password."}
    db.refresh(user)
    assert user.password_hash is None


def test_setting_a_password_keeps_unverified_links(client, db):
    log_in_as(client, google_user(db, provider="facebook", email_verified=False))

    change_password(client, None)

    assert [identity.provider for identity in db.scalars(select(UserIdentity))] == ["facebook"]


def test_changing_the_password_needs_a_login(client):
    assert change_password(client, PASSWORD).status_code == 401
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_account.py -q
```

Expected: 6 failed (the route doesn't exist: 404 or 405).

- [ ] **Step 3: The switch in the shared password function**

In `backend/app/auth/admin.py`, replace `set_new_password` with:

```python
def set_new_password(db: Session, user: User, new_password: str, *, remove_unverified_links: bool) -> None:
    """Changes the password and logs the user out on every device. The caller commits.

    remove_unverified_links: True when the change proves who owns the email (a reset link sent to the
    inbox, or the admin acting for the owner). Google or Facebook links that came from an unverified
    email are then removed, so they can't keep access. False when the person is simply logged in,
    which proves nothing about the email (and they may be logged in through that very link).
    """
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    if remove_unverified_links:
        db.execute(
            delete(UserIdentity).where(UserIdentity.user_id == user.id, UserIdentity.email_verified.is_(False))
        )
```

In `reset_password` (same file), change the call to `set_new_password(session, user, new_password, remove_unverified_links=True)`.

In `backend/app/auth/reset.py`, change the call in `complete_reset` to `set_new_password(db, user, new_password, remove_unverified_links=True)`.

- [ ] **Step 4: The request shape and the route**

Add to the end of `backend/app/auth/schemas.py`:

```python
class ChangePasswordRequest(CamelModel):
    # Required when the account already has a password; ignored when it doesn't.
    current_password: str | None = Field(default=None, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
```

In `backend/app/auth/routes.py`:
- add `from datetime import UTC, datetime`;
- add `from app.auth.admin import set_new_password`;
- change `from app.auth.account import user_out` to `from app.auth.account import can_set_password, user_out`;
- add `ChangePasswordRequest` to the `app.auth.schemas` import;
- below `router = APIRouter(...)` add:

```python
WRONG_CURRENT_PASSWORD = "Your current password is wrong."
LOG_IN_AGAIN = "For your safety, log in again with Google or Facebook, then set your password."
```

- add below `update_me`:

```python
@router.post("/change-password")
def change_password(
    body: ChangePasswordRequest, request: Request, response: Response, login: CurrentLogin, db: DbSession
) -> UserOut:
    if not login_by_ip.allow(client_ip(request)):
        raise too_many_attempts()
    user = login.user
    if user.password_hash is None:
        # A first password: only soon after logging in (see app.auth.account.RECENT_LOGIN).
        if not can_set_password(user, login.issued_at):
            raise HTTPException(status.HTTP_403_FORBIDDEN, LOG_IN_AGAIN)
    elif not (body.current_password and verify_password(body.current_password, user.password_hash)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CURRENT_PASSWORD)
    # Being logged in proves nothing about who owns the email, so Google/Facebook links stay.
    set_new_password(db, user, body.new_password, remove_unverified_links=False)
    db.commit()
    # Every other device is now logged out; this browser gets a fresh cookie with the new version.
    set_session_cookie(response, user)
    return user_out(db, user, datetime.now(UTC))
```

- [ ] **Step 5: Run the tests and format**

```bash
uv run pytest -q
uv run ruff format .
```

Expected: `209 passed`. The existing reset and admin tests still pass, and still remove unverified links.

- [ ] **Step 6: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): change or set a password while logged in"
```

---

### Task 4: Log out everywhere

**What you'll learn:** ending every session with one number, `token_version`.

**Files:**
- Modify: `backend/app/auth/routes.py`, `backend/tests/test_account.py`

**Interfaces:**
- Consumes: `CurrentLogin` (Task 1).
- Produces: `POST /api/auth/logout-everywhere` (204); `clear_session_cookie(response)` (`app.auth.routes`).

- [ ] **Step 1: Write the failing tests**

Add to the end of `backend/tests/test_account.py`:

```python
def test_log_out_everywhere_ends_every_session(client):
    sign_up(client)
    other = second_browser()
    log_in(other, PASSWORD)

    response = client.post("/api/auth/logout-everywhere")

    assert response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert other.get("/api/auth/me").status_code == 401


def test_log_out_everywhere_needs_a_login(client):
    assert client.post("/api/auth/logout-everywhere").status_code == 401
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_account.py -q
```

Expected: 2 failed.

- [ ] **Step 3: The route**

In `backend/app/auth/routes.py`, replace the `logout` route with:

```python
def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().cookie_secure, samesite="lax")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    clear_session_cookie(response)


@router.post("/logout-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(response: Response, login: CurrentLogin, db: DbSession) -> None:
    # Every login cookie carries the version it was made with; bumping it ends them all, this one too.
    login.user.token_version += 1
    db.commit()
    clear_session_cookie(response)
```

- [ ] **Step 4: Run the tests and format**

```bash
uv run pytest -q
uv run ruff format .
```

Expected: `211 passed`.

- [ ] **Step 5: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): log out on every device"
```

---

### Task 5: The account menu

**What you'll learn:** a dropdown menu that opens a dialog without freezing the page, and testing Radix menus in jsdom.

**Files:**
- Create: `frontend/src/components/ui/dropdown-menu.tsx` (shadcn CLI), `frontend/src/components/AccountMenu.tsx`, `frontend/src/components/AccountMenu.test.tsx`
- From `feature/logout-confirm`: `frontend/src/components/ConfirmDialog.tsx`
- Modify: `frontend/src/components/ConfirmDeleteDialog.tsx`, `frontend/src/layouts/AppLayout.tsx`, `frontend/src/lib/apiTypes.ts`
- Delete: `frontend/src/components/ThemeToggle.tsx`

**Interfaces:**
- Consumes: the `/me` shape (Task 1); `useCurrentUser`, `useLogout` (`@/hooks/useAuth`); `useUiStore` (`theme`, `toggleTheme`).
- Produces:
  - `ConfirmDialog({ trigger?, open?, onOpenChange?, title, description, confirmLabel, onConfirm })`
  - `AccountMenu()`
  - `User` type with `displayName`, `hasPassword`, `canSetPassword`, `providers`, `createdAt`

- [ ] **Step 1: The menu component and the dialog**

Ask the owner first: the shadcn CLI downloads the component's source from shadcn's official registry.

```bash
cd frontend
npx shadcn add dropdown-menu --yes
git checkout feature/logout-confirm -- src/components/ConfirmDialog.tsx
```

Expected:
- `src/components/ui/dropdown-menu.tsx` is created;
- `package.json` is unchanged (it uses the installed `radix-ui`). If the CLI wants to install a package, stop and ask the owner.

In `frontend/src/lib/apiTypes.ts`, replace `User` with:

```ts
export type User = {
  id: string
  email: string
  displayName: string | null
  hasPassword: boolean
  canSetPassword: boolean
  providers: string[]
  createdAt: string
}
```

- [ ] **Step 2: Write the failing tests**

Create `frontend/src/components/AccountMenu.test.tsx`:

```tsx
import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { AccountMenu } from "@/components/AccountMenu"
import { SidebarProvider } from "@/components/ui/sidebar"
import { renderRoutes } from "@/test/renderRoutes"

const USER = {
  id: "u1",
  email: "reader@example.com",
  displayName: "Ada",
  hasPassword: true,
  canSetPassword: false,
  providers: [],
  createdAt: "2026-11-19T00:00:00Z",
}

function renderMenu() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.endsWith("/auth/me") ? new Response(JSON.stringify(USER)) : new Response(null, { status: 204 }),
    ),
  )
  // The test browser lacks these; the sidebar and the menu's positioning need them.
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  renderRoutes(
    [
      {
        path: "/chat",
        element: (
          <SidebarProvider>
            <AccountMenu />
          </SidebarProvider>
        ),
      },
      { path: "/login", element: <p>Login page</p> },
    ],
    "/chat",
  )
}

async function chooseLogOut() {
  // Radix menus open on pointer or keyboard, not a plain click event.
  fireEvent.keyDown(await screen.findByRole("button", { name: /Account menu/ }), { key: "Enter" })
  fireEvent.click(await screen.findByRole("menuitem", { name: "Log out" }))
}

describe("AccountMenu", () => {
  it("shows the display name and its initial", async () => {
    renderMenu()

    const button = await screen.findByRole("button", { name: /Account menu/ })
    expect(await within(button).findByText("Ada")).toBeInTheDocument()
    expect(within(button).getByText("A")).toBeInTheDocument() // the round initial, separate from the name
  })

  it("asks before logging out, and Cancel keeps you logged in", async () => {
    renderMenu()
    await chooseLogOut()

    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }))

    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith("/auth/logout"))).toBe(false)
    // The page must be clickable again once the dialog has closed (a frozen page stays "none" and fails).
    await waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"))
  })

  it("logs out after the user confirms", async () => {
    renderMenu()
    await chooseLogOut()

    fireEvent.click(await screen.findByRole("button", { name: "Log out" }))

    expect(await screen.findByText("Login page")).toBeInTheDocument()
  })
})
```

- [ ] **Step 3: Run them and watch them fail**

```bash
npx vitest run src/components/AccountMenu.test.tsx
```

Expected: `Failed to resolve import "@/components/AccountMenu"`.

- [ ] **Step 4: The dialog, opened from outside**

Replace `frontend/src/components/ConfirmDialog.tsx` with:

```tsx
import type { ReactElement } from "react"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"

type ConfirmDialogProps = {
  /** The button that opens the question. Leave it out and use open/onOpenChange to open it from elsewhere (a menu). */
  trigger?: ReactElement
  open?: boolean
  onOpenChange?: (open: boolean) => void
  title: string
  description: string
  confirmLabel: string
  onConfirm: () => void
}

/** Asks "are you sure?" before an action that is hard to undo. Nothing happens on Cancel. */
export function ConfirmDialog({
  trigger,
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  onConfirm,
}: ConfirmDialogProps) {
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      {trigger && <AlertDialogTrigger asChild>{trigger}</AlertDialogTrigger>}
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={onConfirm}>{confirmLabel}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
```

Replace `frontend/src/components/ConfirmDeleteDialog.tsx` with:

```tsx
import { Trash2 } from "lucide-react"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { Button } from "@/components/ui/button"

type ConfirmDeleteDialogProps = {
  itemName: string
  description: string
  onConfirm: () => void
  triggerClassName?: string
}

/** A trash button that deletes only after the user confirms. Used for documents and conversations. */
export function ConfirmDeleteDialog({ itemName, description, onConfirm, triggerClassName }: ConfirmDeleteDialogProps) {
  return (
    <ConfirmDialog
      trigger={
        <Button variant="ghost" size="icon" className={triggerClassName} aria-label={`Delete ${itemName}`}>
          <Trash2 />
        </Button>
      }
      title={`Delete ${itemName}?`}
      description={description}
      confirmLabel="Delete"
      onConfirm={onConfirm}
    />
  )
}
```

- [ ] **Step 5: The account menu**

Create `frontend/src/components/AccountMenu.tsx`:

```tsx
import { ChevronsUpDown, LogOut, Moon, Settings, Sun } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { SidebarMenuButton } from "@/components/ui/sidebar"
import { useCurrentUser, useLogout } from "@/hooks/useAuth"
import { useUiStore } from "@/stores/uiStore"

function initial(name: string) {
  return name.trim().charAt(0).toUpperCase() || "?"
}

/** The sidebar footer: who you are, and a menu with Profile & settings, the theme, and Log out. */
export function AccountMenu() {
  const { data: user } = useCurrentUser()
  const logout = useLogout()
  const theme = useUiStore((state) => state.theme)
  const toggleTheme = useUiStore((state) => state.toggleTheme)
  // The dialog lives outside the menu: the menu closes when an item is chosen, which would close the dialog too.
  const [confirmingLogout, setConfirmingLogout] = useState(false)
  const name = user?.displayName || user?.email || ""

  return (
    <>
      {/* modal={false}: a modal menu opening a dialog can leave the page unclickable (a known Radix issue). */}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <SidebarMenuButton size="lg" aria-label={`Account menu, ${name}`}>
            <span
              aria-hidden
              className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-medium text-primary-foreground"
            >
              {initial(name)}
            </span>
            <span className="truncate">{name}</span>
            <ChevronsUpDown className="ml-auto" />
          </SidebarMenuButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="start" className="min-w-56">
          <DropdownMenuItem asChild>
            <Link to="/settings">
              <Settings />
              Profile & settings
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={toggleTheme}>
            {theme === "dark" ? <Sun /> : <Moon />}
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setConfirmingLogout(true)}>
            <LogOut />
            Log out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ConfirmDialog
        open={confirmingLogout}
        onOpenChange={setConfirmingLogout}
        title="Log out?"
        description="You'll need your email and password to log back in. An answer that's still being written will be lost."
        confirmLabel="Log out"
        onConfirm={() => logout.mutate()}
      />
    </>
  )
}
```

- [ ] **Step 6: Put it in the sidebar**

In `frontend/src/layouts/AppLayout.tsx`:
- replace the two `<SidebarMenuItem>` blocks inside `<SidebarFooter><SidebarMenu>` (the theme toggle and the log out button) with:

```tsx
            <SidebarMenuItem>
              <AccountMenu />
            </SidebarMenuItem>
```

- add `import { AccountMenu } from "@/components/AccountMenu"`;
- remove the now-unused `ThemeToggle` import, `LogOut` from the `lucide-react` import, `useLogout` and `useCurrentUser` from the `@/hooks/useAuth` import (delete the import if it's empty), and the `const { data: user } = …` and `const logout = …` lines.

Then delete the old toggle:

```bash
git rm src/components/ThemeToggle.tsx
grep -rn "ThemeToggle" src
```

Expected: no output.

- [ ] **Step 7: Run tests, build, lint and format**

```bash
npm run format
npm test
npm run build
npm run lint
```

Expected: `29 passed`; the build succeeds; lint shows the same 4 old warnings (plus any in the generated `ui/dropdown-menu.tsx`, which are fine).

- [ ] **Step 8: Commit**

```bash
cd ..
git add frontend
git commit -m "feat(frontend): replace the sidebar footer with an account menu"
```

---

### Task 6: The settings page

**What you'll learn:** a page made of small forms, each with its own mutation, and showing different forms for different kinds of accounts.

**Files:**
- Create: `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/SettingsPage.test.tsx`
- Modify: `frontend/src/hooks/useAuth.ts`, `frontend/src/lib/validation.ts`, `frontend/src/router.tsx`

**Interfaces:**
- Consumes: `PATCH /api/auth/me`, `change-password`, `logout-everywhere` (Tasks 2–4); `User` (Task 5); `ConfirmDialog` (Task 5); `useAppConfig`; `formatDate` (`@/lib/format`); `FormField`, `FormError`.
- Produces: `useUpdateProfile()`, `useChangePassword()`, `useLogoutEverywhere()`; `profileSchema`, `changePasswordSchema`; route `/settings`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/pages/SettingsPage.test.tsx`:

```tsx
import { fireEvent, screen, waitFor } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { SettingsPage } from "@/pages/SettingsPage"
import { renderRoutes } from "@/test/renderRoutes"

const PASSWORD_USER = {
  id: "u1",
  email: "reader@example.com",
  displayName: null,
  hasPassword: true,
  canSetPassword: false,
  providers: [],
  createdAt: "2026-11-19T00:00:00Z",
}

function renderSettings(user: object) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/config"))
        return new Response(
          JSON.stringify({ storageEnabled: false, emailEnabled: false, googleEnabled: true, facebookEnabled: false }),
        )
      if (init?.method === "PATCH") return new Response(JSON.stringify({ ...user, displayName: "Ada" }))
      return new Response(JSON.stringify(user))
    }),
  )
  renderRoutes([{ path: "/settings", element: <SettingsPage /> }], "/settings")
}

describe("SettingsPage", () => {
  it("offers to set a first password, without asking for a current one", async () => {
    renderSettings({ ...PASSWORD_USER, hasPassword: false, canSetPassword: true, providers: ["google"] })

    expect(await screen.findByRole("heading", { name: "Set a password" })).toBeInTheDocument()
    expect(screen.queryByLabelText("Current password")).not.toBeInTheDocument()
  })

  it("asks to log in again when a first password can't be set yet", async () => {
    renderSettings({ ...PASSWORD_USER, hasPassword: false, canSetPassword: false, providers: ["google"] })

    expect(
      await screen.findByText("For your safety, log in again with Google or Facebook, then set your password here."),
    ).toBeInTheDocument()
  })

  it("asks for the current password to change it", async () => {
    renderSettings(PASSWORD_USER)

    expect(await screen.findByRole("heading", { name: "Change password" })).toBeInTheDocument()
    expect(screen.getByLabelText("Current password")).toBeInTheDocument()
  })

  it("saves the display name trimmed", async () => {
    renderSettings(PASSWORD_USER)

    fireEvent.change(await screen.findByLabelText("Display name"), { target: { value: "  Ada  " } })
    fireEvent.click(screen.getByRole("button", { name: "Save name" }))

    await waitFor(() => {
      const patch = vi.mocked(fetch).mock.calls.find(([, init]) => init?.method === "PATCH")
      expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ displayName: "Ada" })
    })
  })
})
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd frontend
npx vitest run src/pages/SettingsPage.test.tsx
```

Expected: `Failed to resolve import "@/pages/SettingsPage"`.

- [ ] **Step 3: The form rules**

Add to `frontend/src/lib/validation.ts`, above the `export type` lines:

```ts
export const profileSchema = z.object({
  displayName: z.string().trim().max(60, { error: "Names can be up to 60 characters." }),
})

export const changePasswordSchema = z
  .object({
    currentPassword: z.string(),
    newPassword: newPassword,
    confirmPassword: z.string(),
  })
  .refine((values) => values.newPassword === values.confirmPassword, {
    error: "Passwords don't match",
    path: ["confirmPassword"],
  })
```

and with the other types:

```ts
export type ProfileValues = z.infer<typeof profileSchema>
export type ChangePasswordValues = z.infer<typeof changePasswordSchema>
```

- [ ] **Step 4: The hooks**

Add to the end of `frontend/src/hooks/useAuth.ts`:

```ts
export function useUpdateProfile() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (displayName: string) => apiFetch<User>("/auth/me", { method: "PATCH", body: { displayName } }),
    onSuccess: (user) => {
      queryClient.setQueryData(CURRENT_USER_KEY, user)
      toast.success("Profile saved.")
    },
  })
}

export function useChangePassword() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (values: { currentPassword?: string; newPassword: string }) =>
      apiFetch<User>("/auth/change-password", { method: "POST", body: values }),
    onSuccess: (user, values) => {
      queryClient.setQueryData(CURRENT_USER_KEY, user)
      toast.success(
        values.currentPassword
          ? "Password changed. Other devices are logged out."
          : "Password set. You can now also log in with your email and password.",
      )
    },
  })
}

export function useLogoutEverywhere() {
  const leaveApp = useLeaveApp()
  return useMutation({
    mutationFn: () => apiFetch<null>("/auth/logout-everywhere", { method: "POST" }),
    onSuccess: () => {
      leaveApp()
      toast.success("You've been logged out on every device.")
    },
  })
}
```

- [ ] **Step 5: The page**

Create `frontend/src/pages/SettingsPage.tsx`:

```tsx
import { zodResolver } from "@hookform/resolvers/zod"
import { useForm } from "react-hook-form"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { FormError } from "@/components/FormError"
import { FormField } from "@/components/FormField"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { useAppConfig } from "@/hooks/useAppConfig"
import {
  useChangePassword,
  useCurrentUser,
  useLogout,
  useLogoutEverywhere,
  useUpdateProfile,
} from "@/hooks/useAuth"
import type { User } from "@/lib/apiTypes"
import { formatDate } from "@/lib/format"
import {
  changePasswordSchema,
  profileSchema,
  type ChangePasswordValues,
  type ProfileValues,
} from "@/lib/validation"

function ProfileCard({ user }: { user: User }) {
  const config = useAppConfig().data
  const updateProfile = useUpdateProfile()
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ProfileValues>({
    resolver: zodResolver(profileSchema),
    defaultValues: { displayName: user.displayName ?? "" },
  })
  // Each provider line appears when that provider is on, or when the account already uses it.
  const providerLines = [
    { id: "google", label: "Google", shown: config?.googleEnabled },
    { id: "facebook", label: "Facebook", shown: config?.facebookEnabled },
  ].filter((line) => line.shown || user.providers.includes(line.id))

  return (
    <Card>
      <CardHeader>
        <CardTitle>Profile</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-6">
        <div className="grid gap-1">
          <p className="text-sm text-muted-foreground">Email</p>
          <p>{user.email}</p>
        </div>
        <form
          onSubmit={handleSubmit((values) => updateProfile.mutate(values.displayName))}
          className="grid gap-3"
          noValidate
        >
          <FormField
            id="displayName"
            label="Display name"
            autoComplete="name"
            error={errors.displayName?.message}
            {...register("displayName")}
          />
          <FormError message={updateProfile.error?.message} />
          <Button type="submit" variant="outline" className="justify-self-start" disabled={updateProfile.isPending}>
            Save name
          </Button>
        </form>
        <div className="grid gap-1">
          <p className="text-sm text-muted-foreground">How you log in</p>
          <ul className="grid gap-1">
            <li>Password: {user.hasPassword ? "Set" : "Not set"}</li>
            {providerLines.map((line) => (
              <li key={line.id}>
                {line.label}: {user.providers.includes(line.id) ? "Connected" : "Not connected"}
              </li>
            ))}
          </ul>
        </div>
        <div className="grid gap-1">
          <p className="text-sm text-muted-foreground">Member since</p>
          <p>{formatDate(user.createdAt)}</p>
        </div>
      </CardContent>
    </Card>
  )
}

function PasswordForm({ user }: { user: User }) {
  const changePassword = useChangePassword()
  const logout = useLogout()
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ChangePasswordValues>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: { currentPassword: "", newPassword: "", confirmPassword: "" },
  })
  const title = user.hasPassword ? "Change password" : "Set a password"

  if (!user.hasPassword && !user.canSetPassword) {
    return (
      <div className="grid gap-3">
        <h3 className="font-medium">{title}</h3>
        <p className="text-sm text-muted-foreground">
          For your safety, log in again with Google or Facebook, then set your password here.
        </p>
        <Button variant="outline" className="justify-self-start" onClick={() => logout.mutate()}>
          Log out
        </Button>
      </div>
    )
  }

  return (
    <form
      onSubmit={handleSubmit((values) =>
        changePassword.mutate(
          {
            currentPassword: user.hasPassword ? values.currentPassword : undefined,
            newPassword: values.newPassword,
          },
          { onSuccess: () => reset() },
        ),
      )}
      className="grid gap-3"
      noValidate
    >
      <h3 className="font-medium">{title}</h3>
      {user.hasPassword && (
        <FormField
          id="currentPassword"
          label="Current password"
          type="password"
          autoComplete="current-password"
          {...register("currentPassword")}
        />
      )}
      <FormField
        id="newPassword"
        label="New password"
        type="password"
        autoComplete="new-password"
        error={errors.newPassword?.message}
        {...register("newPassword")}
      />
      <FormField
        id="confirmPassword"
        label="Confirm new password"
        type="password"
        autoComplete="new-password"
        error={errors.confirmPassword?.message}
        {...register("confirmPassword")}
      />
      <FormError message={changePassword.error?.message} />
      <Button type="submit" className="justify-self-start" disabled={changePassword.isPending}>
        Save password
      </Button>
    </form>
  )
}

function SecurityCard({ user }: { user: User }) {
  const logoutEverywhere = useLogoutEverywhere()
  return (
    <Card>
      <CardHeader>
        <CardTitle>Security</CardTitle>
        <CardDescription>Changing your password logs you out on your other devices.</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6">
        <PasswordForm user={user} />
        <div className="grid gap-3">
          <h3 className="font-medium">Log out everywhere</h3>
          <ConfirmDialog
            trigger={
              <Button variant="outline" className="justify-self-start">
                Log out everywhere
              </Button>
            }
            title="Log out everywhere?"
            description="This ends your session on every device, including this one."
            confirmLabel="Log out everywhere"
            onConfirm={() => logoutEverywhere.mutate()}
          />
        </div>
      </CardContent>
    </Card>
  )
}

export function SettingsPage() {
  const { data: user } = useCurrentUser()
  if (!user) return null
  return (
    <div className="mx-auto grid w-full max-w-2xl gap-6 p-4 md:p-8">
      <h1 className="text-2xl font-semibold">Profile & settings</h1>
      <ProfileCard user={user} />
      <SecurityCard user={user} />
    </div>
  )
}
```

In `frontend/src/router.tsx`:
- add `import { SettingsPage } from "@/pages/SettingsPage"`;
- add `{ path: "/settings", element: <SettingsPage /> },` below the `/documents` route.

- [ ] **Step 6: Run tests, build, lint and format**

```bash
npm run format
npm test
npm run build
npm run lint
```

Expected: `33 passed`; the build succeeds; lint shows no new warnings in our own files.

- [ ] **Step 7: Commit**

```bash
cd ..
git add frontend
git commit -m "feat(frontend): add the profile and settings page"
```

---

### Task 7: Upgrade the real database, try it, retire the logout branch, open the PR

**Files:** none (fixes only if a check fails).

- [ ] **Step 1: Upgrade the real `owl` database** (only with the owner's OK)

```bash
cd backend
uv run alembic upgrade head
```

Expected: `Running upgrade 5d2f8a91c3b7 -> 7a1c4e2b9d05`. Restart the backend; it must start cleanly.

- [ ] **Step 2: Walk through it at http://localhost:5173**
  - [ ] The footer shows one row with your initial and email. Click it → the menu shows Profile & settings, the theme item and Log out.
  - [ ] Light/Dark mode works from the menu.
  - [ ] Log out → "Log out?" → Cancel keeps you logged in, **and the page still responds to clicks**. Log out again → confirm → the Log in page.
  - [ ] Profile & settings:
    - set a display name → "Profile saved." → the footer shows it;
    - clear it → the email is back.
  - [ ] How you log in shows Password "Set", and Google "Connected" for a Google account.
  - [ ] Change password, with a second browser (or a private window) logged in too: this window stays logged in; the other is logged out at its next click.
  - [ ] With a Google-only account, right after logging in: "Set a password" works, then email + password login works.
  - [ ] Log out everywhere → confirm → the Log in page with "You've been logged out on every device."

- [ ] **Step 3: Run every test, one suite at a time**

```bash
cd backend && uv run pytest -q && cd ..
cd frontend && npm test && npm run build && npm run lint && npm run format:check && cd ..
cd frontend && npm run e2e && cd ..
```

Expected: backend `211 passed`; frontend `33 passed`; the build, lint and format check are clean; e2e `1 passed`.

- [ ] **Step 4: Retire the logout branch** (only with the owner's OK: deleting a branch)

```bash
git branch -D feature/logout-confirm
```

(It was never pushed. Its `ConfirmDialog` now lives here; its `LogoutButton` was replaced by the account menu.)

- [ ] **Step 5: Push and open the PR** (when the owner says so, after the Google login PR is merged)

```bash
git push -u origin feature/account-settings
gh pr create --base main --head feature/account-settings --title "Account menu and settings page"
```
