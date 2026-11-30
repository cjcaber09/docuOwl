# Owl Social Login Implementation Plan (Google and Facebook, OAuth 2)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "Continue with Google" and "Continue with Facebook" log users into Owl next to email and password. Each provider is optional and switched on only by its own settings.

**Architecture:**
- `backend/app/auth/oauth.py` has two small httpx clients behind an `OAuthProvider` interface, which turn a returned code into an `OAuthProfile`.
- `backend/app/auth/social.py` decides which Owl user that profile is: an existing identity, a verified email match, or a new user.
- `backend/app/auth/social_routes.py` adds `/api/auth/{provider}/start` and `/callback`. The short-lived `state` and PKCE verifier travel in a signed `owl_oauth` cookie with its own JWT audience.
- A migration makes `users.password_hash` nullable and adds `user_identities`.
- The frontend adds provider buttons and the `?error=` messages.

**Tech Stack:** httpx (Google OAuth 2 / OpenID Connect with PKCE, Facebook Graph API v21.0), PyJWT (audience claim), FastAPI `RedirectResponse`, SQLAlchemy 2 and Alembic, pytest with `httpx.MockTransport`, React, React Router and Vitest.

**Spec:** `docs/superpowers/specs/2026-12-01-owl-social-login-design.md`

## Global Constraints

- **Learner mode:** before each task, explain the files and the new ideas in plain words. The owner checks each task before the next one starts.
- **Settings:** `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` and `FACEBOOK_APP_ID` + `FACEBOOK_APP_SECRET`, all or none per provider. A partial set stops the backend with a message naming the missing setting. `/api/config` adds `googleEnabled` and `facebookEnabled`.
- **Redirect URI:** always `{FRONTEND_URL}/api/auth/{provider}/callback`, never built from the request.
- **Google:** authorize at `https://accounts.google.com/o/oauth2/v2/auth`, scope `openid email profile`, PKCE `S256`, token at `https://oauth2.googleapis.com/token`, profile from `https://openidconnect.googleapis.com/v1/userinfo` (`sub`, `email`, `email_verified`).
- **Facebook:** authorize at `https://www.facebook.com/v21.0/dialog/oauth`, scope `email`, no PKCE. Token from `https://graph.facebook.com/v21.0/oauth/access_token`. Profile from `https://graph.facebook.com/v21.0/me?fields=id,email`, sent with `appsecret_proof` (HMAC-SHA256 of the access token, keyed with the app secret). `email_verified` is always false.
- **The `owl_oauth` cookie:**
  - a JWT signed with `JWT_SECRET` holding the provider, state and verifier;
  - `aud: "owl-oauth"`, expiring after 10 minutes, read only with `audience="owl-oauth"`;
  - httpOnly, `SameSite=Lax`, `Secure` when `FRONTEND_URL` is https, with path `/api/auth`.
- **Callback outcome:**
  - success: 303 to `{FRONTEND_URL}/chat` with the normal session cookie;
  - problems: 303 to `{FRONTEND_URL}/login?error=` with code `cancelled`, `expired`, `failed`, `no_email` or `use_password`;
  - `owl_oauth` is always deleted.
- **Login rules, in order:**
  1. a known identity logs in;
  2. no email → `no_email`;
  3. the email matches an existing user: verified → link and log in; not verified → `use_password`;
  4. otherwise, create a user without a password, plus the identity (recording `email_verified`).
- **Security rule:** `set_new_password()` (email reset and admin script) deletes the user's identities with `email_verified = false`.
- **Passwords:** password login for a user with no password answers 401 "Wrong email or password." (still timed against `DUMMY_HASH`).
- **Tests and secrets:** tests never call Google or Facebook and never touch the real `owl` database. `conftest.py` and the Playwright backend force both providers off. Never print or paste `backend/.env`.
- **Migration:** one migration with RLS on `user_identities`. The real database is upgraded only with the owner's OK (Task 8).
- **Expected test counts:**
  - Backend: 165 → 168 (T1) → 170 (T2) → 172 (T3) → 178 (T4) → 187 (T5) → 196 (T6).
  - Frontend: 23 → 26 (T7).
  - End-to-end: still 1.

## File map

| File | New? | Responsibility |
|---|---|---|
| `backend/app/config.py` | change | Google and Facebook settings; one table of optional features |
| `backend/app/main.py` | change | `googleEnabled`, `facebookEnabled` in `/api/config`; include the social router |
| `backend/app/models.py`, `backend/alembic/versions/5d2f8a91c3b7_add_user_identities.py` | change / new | Nullable `password_hash`; `UserIdentity` |
| `backend/app/auth/routes.py` | change | Password login refuses users without a password |
| `backend/app/auth/admin.py`, `backend/app/auth/reset.py` | change | `set_new_password(db, user, password)` also removes unverified identities |
| `backend/app/auth/oauth.py` | new | `OAuthProfile`, `OAuthError`, `OAuthProvider`, `code_challenge`, `GoogleProvider`, `FacebookProvider`, `get_oauth_providers` |
| `backend/app/auth/tokens.py` | change | `OAuthState`, `create_oauth_state_token`, `read_oauth_state_token` |
| `backend/app/auth/social.py` | new | `SocialLoginRefused`, `log_in_with_profile` |
| `backend/app/auth/social_routes.py` | new | `/api/auth/{provider}/start` and `/callback` |
| `backend/tests/fakes.py`, `conftest.py` | change | `FakeOAuthProvider`; fixture `fake_google`; providers forced off |
| `frontend/src/lib/socialLogin.ts` | new | Provider list and `?error=` messages |
| `frontend/src/components/PrivacyNote.tsx`, `SocialLoginButtons.tsx` | new | The shared note; the provider buttons |
| `frontend/src/pages/LoginPage.tsx`, `SignupPage.tsx` | change | Show the buttons and the errors |

## Before Task 1: branch

The branch `feature/social-login` already exists (the spec was committed there):

```bash
git checkout feature/social-login
```

---

### Task 1: Settings and `/api/config`

**What you'll learn:** turning a repeated rule into one table of data, so a third and fourth optional feature cost two lines each.

**Files:**
- Modify: `backend/app/config.py`, `backend/app/main.py`, `backend/tests/conftest.py`, `backend/tests/test_config.py`, `backend/tests/test_health.py`, `backend/.env.example`, `backend/README.md`, `frontend/playwright.config.ts`

**Interfaces:**
- Produces:
  - `Settings.google_client_id`, `google_client_secret`, `facebook_app_id`, `facebook_app_secret` (`str`, default `""`)
  - properties `Settings.google_enabled: bool` and `Settings.facebook_enabled: bool`
  - `/api/config` returns `{"storageEnabled", "emailEnabled", "googleEnabled", "facebookEnabled"}`

- [ ] **Step 1: Keep the providers off in tests**

In `backend/tests/conftest.py`, add these four names to the `for optional_setting in (...)` tuple:

```python
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "FACEBOOK_APP_ID",
    "FACEBOOK_APP_SECRET",
```

In `frontend/playwright.config.ts`, add to the backend `webServer.env`, below `EMAIL_FROM: "",`:

```ts
        GOOGLE_CLIENT_ID: "",
        GOOGLE_CLIENT_SECRET: "",
        FACEBOOK_APP_ID: "",
        FACEBOOK_APP_SECRET: "",
```

- [ ] **Step 2: Write the failing tests**

Add to the end of `backend/tests/test_config.py`:

```python
def test_social_login_is_off_without_settings_and_on_with_them():
    off = Settings(_env_file=None, database_url="postgresql://u:p@h/db")
    on = Settings(
        _env_file=None,
        database_url="postgresql://u:p@h/db",
        google_client_id="id.apps.googleusercontent.com",
        google_client_secret="google-secret",
        facebook_app_id="1234",
        facebook_app_secret="facebook-secret",
    )

    assert (off.google_enabled, off.facebook_enabled) == (False, False)
    assert (on.google_enabled, on.facebook_enabled) == (True, True)


def test_half_the_google_settings_are_an_error():
    with pytest.raises(ValidationError, match="GOOGLE_CLIENT_SECRET"):
        Settings(_env_file=None, database_url="postgresql://u:p@h/db", google_client_id="id")


def test_half_the_facebook_settings_are_an_error():
    with pytest.raises(ValidationError, match="FACEBOOK_APP_SECRET"):
        Settings(_env_file=None, database_url="postgresql://u:p@h/db", facebook_app_id="1234")
```

In `backend/tests/test_health.py`, change the expected JSON in `test_config_reports_optional_features_off` to:

```python
    assert response.json() == {
        "storageEnabled": False,
        "emailEnabled": False,
        "googleEnabled": False,
        "facebookEnabled": False,
    }
```

- [ ] **Step 3: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_config.py tests/test_health.py -q
```

Expected: 4 failed (`google_enabled` doesn't exist, partial settings are accepted, `/api/config` lacks the new keys).

- [ ] **Step 4: One table of optional features**

In `backend/app/config.py`, replace the two lines `STORAGE_SETTINGS = ...` and `EMAIL_SETTINGS = ...` with:

```python
STORAGE_SETTINGS = ("storage_bucket", "storage_endpoint", "storage_region", "storage_access_key", "storage_secret_key")
EMAIL_SETTINGS = ("resend_api_key", "email_from")
GOOGLE_SETTINGS = ("google_client_id", "google_client_secret")
FACEBOOK_SETTINGS = ("facebook_app_id", "facebook_app_secret")
# Each optional feature is on when all of its settings are set, and off when none are.
OPTIONAL_FEATURES = {
    "storage": STORAGE_SETTINGS,
    "email": EMAIL_SETTINGS,
    "Google login": GOOGLE_SETTINGS,
    "Facebook login": FACEBOOK_SETTINGS,
}
```

Add these fields below `email_from: str = ""`:

```python
    # Optional: "Continue with Google" (Google Cloud Console → Credentials → OAuth client ID). Both, or neither.
    google_client_id: str = ""
    google_client_secret: str = ""
    # Optional: "Continue with Facebook" (Meta for Developers → your app → App settings → Basic). Both, or neither.
    facebook_app_id: str = ""
    facebook_app_secret: str = ""
```

Replace `optional_features_are_complete`, `storage_enabled` and `email_enabled` with:

```python
    @model_validator(mode="after")
    def optional_features_are_complete(self) -> "Settings":
        # Half a feature is almost always a typo in .env, so say exactly what's missing.
        for feature, names in OPTIONAL_FEATURES.items():
            missing = [name.upper() for name in names if not getattr(self, name)]
            if 0 < len(missing) < len(names):
                raise ValueError(f"Set all {feature} settings or none. Missing: {', '.join(missing)}.")
        return self

    def _all_set(self, names: tuple[str, ...]) -> bool:
        return all(getattr(self, name) for name in names)

    @property
    def storage_enabled(self) -> bool:
        return self._all_set(STORAGE_SETTINGS)

    @property
    def email_enabled(self) -> bool:
        return self._all_set(EMAIL_SETTINGS)

    @property
    def google_enabled(self) -> bool:
        return self._all_set(GOOGLE_SETTINGS)

    @property
    def facebook_enabled(self) -> bool:
        return self._all_set(FACEBOOK_SETTINGS)
```

In `backend/app/main.py`, replace the `return` line of `public_config` with:

```python
    return {
        "storageEnabled": settings.storage_enabled,
        "emailEnabled": settings.email_enabled,
        "googleEnabled": settings.google_enabled,
        "facebookEnabled": settings.facebook_enabled,
    }
```

and change its docstring to `"""Which optional features are on, so the frontend can show or hide them."""`.

- [ ] **Step 5: Document the settings**

Append to `backend/.env.example`:

```
# Optional: "Continue with Google". Set both, or neither.
# Redirect URI to register: http://localhost:5173/api/auth/google/callback
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=

# Optional: "Continue with Facebook". Set both, or neither.
# Redirect URI to register: http://localhost:5173/api/auth/facebook/callback
FACEBOOK_APP_ID=
FACEBOOK_APP_SECRET=
```

Append to the "Optional features" section of `backend/README.md`:

```markdown
### Log in with Google

1. In the Google Cloud Console, create a project, then **APIs & Services → OAuth consent screen**: External, Testing, with your Google account as a test user. Only test users can log in while it's in Testing.
2. **Credentials → Create credentials → OAuth client ID**, type **Web application**:
   - Authorized JavaScript origin: `http://localhost:5173`
   - Authorized redirect URI: `http://localhost:5173/api/auth/google/callback`
3. In `backend/.env`, set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

### Log in with Facebook

1. At Meta for Developers, create an app and add the **Facebook Login** product.
2. **Facebook Login → Settings**: Valid OAuth Redirect URI `http://localhost:5173/api/auth/facebook/callback`.
3. **App settings → Basic**: App Domains `localhost`; add the Website platform with Site URL `http://localhost:5173/`.
4. In `backend/.env`, set `FACEBOOK_APP_ID` and `FACEBOOK_APP_SECRET`.

While the app is in Development mode, only people with a role on it (admin, developer, tester) can log in.
When deploying, register the same paths on your real web address.
```

- [ ] **Step 6: Run all backend tests**

```bash
uv run pytest -q
```

Expected: `168 passed`.

- [ ] **Step 7: Commit**

```bash
cd ..
git add backend frontend/playwright.config.ts
git commit -m "feat(backend): add optional Google and Facebook login settings"
```

---

### Task 2: Users without a password, and `user_identities`

**What you'll learn:** writing a migration by hand (changing a column, adding a table with a unique pair and RLS), and keeping login timing the same for accounts with no password.

**Files:**
- Create: `backend/alembic/versions/5d2f8a91c3b7_add_user_identities.py`
- Modify: `backend/app/models.py`, `backend/app/auth/routes.py`, `backend/tests/test_models.py`, `backend/tests/test_auth_routes.py`

**Interfaces:**
- Produces:
  - `User.password_hash: str | None`
  - model `UserIdentity(id, user_id, provider, provider_user_id, email_verified, created_at)`, unique on (`provider`, `provider_user_id`)

- [ ] **Step 1: Write the failing tests**

Add to the end of `backend/tests/test_models.py`, with `UserIdentity` added to its `from app.models import ...` line, and `import pytest` / `from sqlalchemy.exc import IntegrityError` added at the top if missing:

```python
def test_a_provider_account_can_belong_to_only_one_user(db):
    first, second = User(email="a@example.com"), User(email="b@example.com")  # no password: allowed now
    db.add_all([first, second])
    db.commit()
    db.add(UserIdentity(user_id=first.id, provider="google", provider_user_id="g1", email_verified=True))
    db.commit()

    db.add(UserIdentity(user_id=second.id, provider="google", provider_user_id="g1", email_verified=True))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
```

Add to the end of `backend/tests/test_auth_routes.py`:

```python
def test_account_without_a_password_cannot_log_in_with_one(client, db):
    db.add(User(email="reader@example.com"))  # made by Google or Facebook
    db.commit()

    response = login(client)

    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password."}
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_models.py tests/test_auth_routes.py -q
```

Expected: an import error for `UserIdentity`.

- [ ] **Step 3: The models**

In `backend/app/models.py`:
- add `Boolean` to the `from sqlalchemy import ...` line;
- change `User.password_hash` to:

```python
    # None for people who only log in with Google or Facebook.
    password_hash: Mapped[str | None] = mapped_column(String(255))
```

- add this class below `class User`:

```python
class UserIdentity(Base):
    """A Google or Facebook account that can log in as an Owl user."""

    __tablename__ = "user_identities"
    __table_args__ = (
        UniqueConstraint("provider", "provider_user_id", name="uq_user_identities_provider_user"),
        CheckConstraint("provider IN ('google', 'facebook')", name="ck_user_identities_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = user_id_column()
    provider: Mapped[str] = mapped_column(String(20))
    provider_user_id: Mapped[str] = mapped_column(String(255))
    # Whether the provider confirmed the email. Unverified links are removed when a password is set.
    email_verified: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()
```

- [ ] **Step 4: The migration**

Create `backend/alembic/versions/5d2f8a91c3b7_add_user_identities.py`:

```python
"""add user identities for Google and Facebook login

Revision ID: 5d2f8a91c3b7
Revises: 2b61adc00c22
Create Date: 2026-12-01 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5d2f8a91c3b7'
down_revision: Union[str, Sequence[str], None] = '2b61adc00c22'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=True)
    op.create_table(
        "user_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_user_id", sa.String(length=255), nullable=False),
        sa.Column("email_verified", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("provider IN ('google', 'facebook')", name="ck_user_identities_provider"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "provider_user_id", name="uq_user_identities_provider_user"),
    )
    op.create_index(op.f("ix_user_identities_user_id"), "user_identities", ["user_id"], unique=False)
    # Like every Owl table: locked from Supabase's public Data API.
    op.execute('ALTER TABLE "user_identities" ENABLE ROW LEVEL SECURITY')


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f("ix_user_identities_user_id"), table_name="user_identities")
    op.drop_table("user_identities")
    # Fails on purpose while any user has no password, instead of deleting their account.
    op.alter_column("users", "password_hash", existing_type=sa.String(length=255), nullable=False)
```

- [ ] **Step 5: Password login refuses users without a password**

In `backend/app/auth/routes.py`, inside `login`, replace these lines

```python
    password_ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok:
```

with

```python
    # Always check a hash (the dummy one when there's no user or no password), so every case takes the same time.
    stored_hash = user.password_hash if user and user.password_hash else DUMMY_HASH
    password_ok = verify_password(body.password, stored_hash)
    if user is None or user.password_hash is None or not password_ok:
```

(and delete the old comment line above it, `# Always check a hash, even for unknown emails, ...`).

- [ ] **Step 6: Run the tests, then check the migration matches the models**

```bash
uv run pytest -q
uv run --env-file .env.test alembic check
```

Expected:
- `170 passed`;
- `No new upgrade operations detected.` (`alembic check` compares the models with the **test** database, which the tests just migrated);
- `test_every_table_has_row_level_security` passes with the new table.

- [ ] **Step 7: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): allow accounts without a password and add user identities"
```

---

### Task 3: Setting a password removes unverified links

**What you'll learn:** putting a security rule in the one function every password change goes through, so no path can skip it.

**Files:**
- Modify: `backend/app/auth/admin.py`, `backend/app/auth/reset.py`, `backend/tests/test_admin.py`, `backend/tests/test_password_reset.py`

**Interfaces:**
- Consumes: `UserIdentity` (Task 2).
- Produces: `set_new_password(db: Session, user: User, new_password: str) -> None` (was `set_new_password(user, new_password)`).

- [ ] **Step 1: Write the failing tests**

Add to the end of `backend/tests/test_admin.py`, with `from sqlalchemy import select` and `UserIdentity` (from `app.models`) added to its imports:

```python
def test_new_password_removes_unverified_links_and_keeps_verified_ones(db):
    user = make_user(db)
    db.add_all([
        UserIdentity(user_id=user.id, provider="facebook", provider_user_id="fb1", email_verified=False),
        UserIdentity(user_id=user.id, provider="google", provider_user_id="g1", email_verified=True),
    ])
    db.commit()

    reset_password(db, "reader@example.com", "new password 456")

    assert [identity.provider for identity in db.scalars(select(UserIdentity))] == ["google"]
```

Add to the end of `backend/tests/test_password_reset.py`, with `from sqlalchemy import select` and `from app.models import PasswordReset, User, UserIdentity` replacing its `app.models` import:

```python
def test_reset_link_removes_unverified_links(client, fake_email, db):
    sign_up(client)
    user = db.scalar(select(User))
    db.add(UserIdentity(user_id=user.id, provider="facebook", provider_user_id="fb1", email_verified=False))
    db.commit()
    forgot(client)

    reset(client, token_from(fake_email.sent[0]))

    assert db.scalars(select(UserIdentity)).all() == []
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_admin.py tests/test_password_reset.py -q
```

Expected: 2 failed (the Facebook link is still there).

- [ ] **Step 3: The shared rule**

In `backend/app/auth/admin.py`:
- add `from sqlalchemy import delete, select` (replacing `from sqlalchemy import select`);
- add `UserIdentity` to the `app.models` import;
- replace `set_new_password` with:

```python
def set_new_password(db: Session, user: User, new_password: str) -> None:
    """Changes the password and logs the user out on every device. The caller commits.

    Setting a password proves who owns the email, so Google or Facebook links that came from an
    unverified email are removed: they must not keep access to this account.
    """
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    db.execute(delete(UserIdentity).where(UserIdentity.user_id == user.id, UserIdentity.email_verified.is_(False)))
```

- in `reset_password`, change `set_new_password(user, new_password)` to `set_new_password(session, user, new_password)`.

In `backend/app/auth/reset.py`, inside `complete_reset`, change `set_new_password(user, new_password)` to `set_new_password(db, user, new_password)`.

- [ ] **Step 4: Run all backend tests**

```bash
uv run pytest -q
```

Expected: `172 passed`.

- [ ] **Step 5: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): setting a password removes unverified Google and Facebook links"
```

---

### Task 4: The Google and Facebook clients

**What you'll learn:** the two halves of OAuth 2 (the authorize address, then the server-to-server code exchange), PKCE, and `appsecret_proof`. All of it is tested offline with `MockTransport`.

**Files:**
- Create: `backend/app/auth/oauth.py`, `backend/tests/test_oauth.py`

**Interfaces:**
- Consumes: `Settings.google_*`, `facebook_*`, `google_enabled`, `facebook_enabled` (Task 1).
- Produces (`app.auth.oauth`):
  - `OAuthError(Exception)`
  - `OAuthProfile(provider_user_id: str, email: str | None, email_verified: bool)` (frozen dataclass)
  - protocol `OAuthProvider` with `name: str`, `authorize_url(state, code_challenge, redirect_uri) -> str`, `fetch_profile(code, code_verifier, redirect_uri) -> OAuthProfile`
  - `code_challenge(verifier: str) -> str`
  - `GoogleProvider(client_id, client_secret, transport=None)` and `FacebookProvider(app_id, app_secret, transport=None)`
  - `get_oauth_providers() -> dict[str, OAuthProvider]`
  - `GRAPH_VERSION = "v21.0"`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_oauth.py`:

```python
import hashlib
import hmac
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.auth.oauth import FacebookProvider, GoogleProvider, OAuthError, OAuthProfile, code_challenge

REDIRECT = "http://localhost:5173/api/auth/google/callback"


def query(url: str) -> dict[str, str]:
    return {key: values[0] for key, values in parse_qs(urlparse(url).query).items()}


def answering(routes: dict[str, httpx.Response], seen: list[httpx.Request]) -> httpx.MockTransport:
    """A fake network: each request's address (without the query) picks the answer."""

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return routes[f"{request.url.scheme}://{request.url.host}{request.url.path}"]

    return httpx.MockTransport(handler)


def test_pkce_challenge_matches_the_rfc_example():
    # The worked example from RFC 7636, appendix B.
    assert code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_google_authorize_url_asks_for_email_with_pkce():
    url = GoogleProvider("client-1", "secret").authorize_url("state-1", "challenge-1", REDIRECT)

    assert url.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert query(url) == {
        "client_id": "client-1",
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "scope": "openid email profile",
        "state": "state-1",
        "code_challenge": "challenge-1",
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }


def test_google_code_becomes_a_profile():
    seen: list[httpx.Request] = []
    transport = answering(
        {
            "https://oauth2.googleapis.com/token": httpx.Response(200, json={"access_token": "google-token"}),
            "https://openidconnect.googleapis.com/v1/userinfo": httpx.Response(
                200, json={"sub": "g-123", "email": "Reader@Example.com", "email_verified": True}
            ),
        },
        seen,
    )

    profile = GoogleProvider("client-1", "secret", transport=transport).fetch_profile("code-1", "verifier-1", REDIRECT)

    assert profile == OAuthProfile(provider_user_id="g-123", email="Reader@Example.com", email_verified=True)
    token_form = parse_qs(seen[0].content.decode())
    assert token_form["code"] == ["code-1"]
    assert token_form["code_verifier"] == ["verifier-1"]
    assert token_form["client_secret"] == ["secret"]
    assert seen[1].headers["Authorization"] == "Bearer google-token"


def test_a_refused_google_code_is_an_oauth_error():
    transport = answering({"https://oauth2.googleapis.com/token": httpx.Response(400, json={"error": "invalid_grant"})}, [])

    with pytest.raises(OAuthError, match="HTTP 400"):
        GoogleProvider("client-1", "secret", transport=transport).fetch_profile("bad", "verifier-1", REDIRECT)


def test_facebook_authorize_url_asks_for_email_without_pkce():
    url = FacebookProvider("app-1", "secret").authorize_url("state-1", "ignored", REDIRECT)

    assert url.startswith("https://www.facebook.com/v21.0/dialog/oauth?")
    assert query(url) == {
        "client_id": "app-1",
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "scope": "email",
        "state": "state-1",
    }


def test_facebook_code_becomes_an_unverified_profile_with_appsecret_proof():
    seen: list[httpx.Request] = []
    transport = answering(
        {
            "https://graph.facebook.com/v21.0/oauth/access_token": httpx.Response(200, json={"access_token": "fb-token"}),
            "https://graph.facebook.com/v21.0/me": httpx.Response(200, json={"id": "fb-9"}),  # no email shared
        },
        seen,
    )

    profile = FacebookProvider("app-1", "secret", transport=transport).fetch_profile("code-1", "unused", REDIRECT)

    assert profile == OAuthProfile(provider_user_id="fb-9", email=None, email_verified=False)
    me = query(str(seen[1].url))
    assert me["fields"] == "id,email"
    assert me["appsecret_proof"] == hmac.new(b"secret", b"fb-token", hashlib.sha256).hexdigest()
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_oauth.py -q
```

Expected: error `No module named 'app.auth.oauth'`.

- [ ] **Step 3: Write the clients**

Create `backend/app/auth/oauth.py`:

```python
"""Logging in with Google or Facebook (OAuth 2). Each provider turns the code it sends back into who the user is.

Optional: get_oauth_providers() only contains the providers whose settings are set.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlencode

import httpx

from app.config import get_settings

GRAPH_VERSION = "v21.0"  # Facebook's API version; raise it here when Meta retires it


class OAuthError(Exception):
    """The provider refused the code or couldn't be reached. Details are for the server log only."""


@dataclass(frozen=True)
class OAuthProfile:
    provider_user_id: str
    email: str | None
    email_verified: bool


class OAuthProvider(Protocol):
    name: str

    def authorize_url(self, state: str, code_challenge: str, redirect_uri: str) -> str: ...

    def fetch_profile(self, code: str, code_verifier: str, redirect_uri: str) -> OAuthProfile: ...


def code_challenge(verifier: str) -> str:
    """PKCE (RFC 7636): the SHA-256 of the verifier, base64url without padding."""
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _json(response: httpx.Response, what: str) -> dict:
    if response.status_code != 200:
        raise OAuthError(f"{what} answered HTTP {response.status_code}: {response.text[:200]}")
    return response.json()


class GoogleProvider:
    name = "google"
    AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

    def __init__(self, client_id: str, client_secret: str, transport: httpx.BaseTransport | None = None) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = httpx.Client(timeout=15, transport=transport)

    def authorize_url(self, state: str, code_challenge: str, redirect_uri: str) -> str:
        params = {
            "client_id": self._client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",  # let people pick which Google account, every time
        }
        return f"{self.AUTHORIZE_URL}?{urlencode(params)}"

    def fetch_profile(self, code: str, code_verifier: str, redirect_uri: str) -> OAuthProfile:
        try:
            token = _json(
                self._http.post(
                    self.TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "redirect_uri": redirect_uri,
                        "grant_type": "authorization_code",
                        "code_verifier": code_verifier,
                    },
                ),
                "Google token",
            )
            info = _json(
                self._http.get(self.USERINFO_URL, headers={"Authorization": f"Bearer {token['access_token']}"}),
                "Google userinfo",
            )
            return OAuthProfile(
                provider_user_id=str(info["sub"]),
                email=info.get("email"),
                email_verified=info.get("email_verified") is True,
            )
        except httpx.TransportError as error:
            raise OAuthError(f"Google network error: {error}") from error
        except (KeyError, ValueError) as error:
            raise OAuthError(f"Google sent an unexpected answer: {error!r}") from error


class FacebookProvider:
    name = "facebook"
    AUTHORIZE_URL = f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
    TOKEN_URL = f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token"
    ME_URL = f"https://graph.facebook.com/{GRAPH_VERSION}/me"

    def __init__(self, app_id: str, app_secret: str, transport: httpx.BaseTransport | None = None) -> None:
        self._app_id = app_id
        self._app_secret = app_secret
        self._http = httpx.Client(timeout=15, transport=transport)

    def authorize_url(self, state: str, code_challenge: str, redirect_uri: str) -> str:
        # Facebook's code exchange is protected by the app secret, so code_challenge isn't sent.
        params = {
            "client_id": self._app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "email",
            "state": state,
        }
        return f"{self.AUTHORIZE_URL}?{urlencode(params)}"

    def fetch_profile(self, code: str, code_verifier: str, redirect_uri: str) -> OAuthProfile:
        try:
            token = _json(
                self._http.get(
                    self.TOKEN_URL,
                    params={
                        "client_id": self._app_id,
                        "client_secret": self._app_secret,
                        "redirect_uri": redirect_uri,
                        "code": code,
                    },
                ),
                "Facebook token",
            )
            access_token = token["access_token"]
            # Proves the request comes from Owl's server, which knows the app secret.
            proof = hmac.new(self._app_secret.encode(), access_token.encode(), hashlib.sha256).hexdigest()
            me = _json(
                self._http.get(
                    self.ME_URL, params={"fields": "id,email", "access_token": access_token, "appsecret_proof": proof}
                ),
                "Facebook profile",
            )
            # Facebook doesn't say whether the email was verified, so Owl treats it as unverified.
            return OAuthProfile(provider_user_id=str(me["id"]), email=me.get("email"), email_verified=False)
        except httpx.TransportError as error:
            raise OAuthError(f"Facebook network error: {error}") from error
        except (KeyError, ValueError) as error:
            raise OAuthError(f"Facebook sent an unexpected answer: {error!r}") from error


@lru_cache
def get_oauth_providers() -> dict[str, OAuthProvider]:
    """The providers that are switched on, by name. Tests replace this with a fake."""
    settings = get_settings()
    providers: dict[str, OAuthProvider] = {}
    if settings.google_enabled:
        providers["google"] = GoogleProvider(settings.google_client_id, settings.google_client_secret)
    if settings.facebook_enabled:
        providers["facebook"] = FacebookProvider(settings.facebook_app_id, settings.facebook_app_secret)
    return providers
```

- [ ] **Step 4: Run the tests**

```bash
uv run pytest -q
```

Expected: `178 passed`.

- [ ] **Step 5: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add the Google and Facebook OAuth clients"
```

---

### Task 5: The `state` cookie and the login rules

**What you'll learn:** a JWT audience keeping two kinds of token apart, and turning a profile into a user with four ordered rules.

**Files:**
- Create: `backend/app/auth/social.py`, `backend/tests/test_social.py`
- Modify: `backend/app/auth/tokens.py`, `backend/tests/test_tokens.py`

**Interfaces:**
- Consumes: `OAuthProfile` (Task 4); `UserIdentity` (Task 2); `normalize_email` (`app.auth.schemas`).
- Produces:
  - `app.auth.tokens`: `OAUTH_STATE_LIFETIME = timedelta(minutes=10)`, `OAuthState(provider, state, code_verifier)`, `create_oauth_state_token(value: OAuthState, now=None) -> str`, `read_oauth_state_token(token: str) -> OAuthState | None`
  - `app.auth.social`: `SocialLoginRefused(code)` (attribute `.code`), `log_in_with_profile(db, provider: str, profile: OAuthProfile) -> User`

- [ ] **Step 1: Write the failing tests**

Add to the end of `backend/tests/test_tokens.py`, with `from datetime import UTC, datetime, timedelta` and these imports added at the top if missing:

```python
from app.auth.tokens import (
    OAuthState,
    create_oauth_state_token,
    create_session_token,
    read_oauth_state_token,
    read_session_token,
)
```

```python
STATE = OAuthState(provider="google", state="state-1", code_verifier="verifier-1")


def test_oauth_state_round_trips():
    assert read_oauth_state_token(create_oauth_state_token(STATE)) == STATE


def test_oauth_state_expires_after_ten_minutes():
    old = create_oauth_state_token(STATE, now=datetime.now(UTC) - timedelta(minutes=11))

    assert read_oauth_state_token(old) is None


def test_oauth_state_is_never_a_login_token():
    assert read_session_token(create_oauth_state_token(STATE)) is None


def test_a_login_token_is_never_an_oauth_state():
    import uuid

    assert read_oauth_state_token(create_session_token(uuid.uuid4(), 0)) is None
```

Create `backend/tests/test_social.py`:

```python
import pytest
from sqlalchemy import select

from app.auth.oauth import OAuthProfile
from app.auth.passwords import hash_password
from app.auth.social import SocialLoginRefused, log_in_with_profile
from app.models import User, UserIdentity


def identities(db):
    return db.scalars(select(UserIdentity)).all()


def test_a_returning_identity_logs_in_as_its_user(db):
    user = User(email="reader@example.com")
    db.add(user)
    db.commit()
    db.add(UserIdentity(user_id=user.id, provider="google", provider_user_id="g1", email_verified=True))
    db.commit()

    # Even if the email at Google changed meanwhile.
    logged_in = log_in_with_profile(db, "google", OAuthProfile("g1", "new@example.com", True))

    assert logged_in.id == user.id


def test_a_new_profile_without_email_is_refused(db):
    with pytest.raises(SocialLoginRefused) as refusal:
        log_in_with_profile(db, "facebook", OAuthProfile("fb1", None, False))

    assert refusal.value.code == "no_email"


def test_a_verified_email_links_to_the_existing_account(db):
    user = User(email="reader@example.com", password_hash=hash_password("old password 123"))
    db.add(user)
    db.commit()

    logged_in = log_in_with_profile(db, "google", OAuthProfile("g1", " Reader@Example.com ", True))

    assert logged_in.id == user.id
    assert logged_in.password_hash is not None  # the password still works
    assert [(i.provider, i.email_verified) for i in identities(db)] == [("google", True)]


def test_an_unverified_email_matching_an_account_must_use_the_password(db):
    db.add(User(email="reader@example.com", password_hash=hash_password("old password 123")))
    db.commit()

    with pytest.raises(SocialLoginRefused) as refusal:
        log_in_with_profile(db, "facebook", OAuthProfile("fb1", "reader@example.com", False))

    assert refusal.value.code == "use_password"
    assert identities(db) == []


def test_a_new_profile_creates_a_user_without_a_password(db):
    user = log_in_with_profile(db, "facebook", OAuthProfile("fb1", "New@Example.com", False))

    assert user.email == "new@example.com"
    assert user.password_hash is None
    assert [(i.provider, i.provider_user_id, i.email_verified) for i in identities(db)] == [("facebook", "fb1", False)]
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_tokens.py tests/test_social.py -q
```

Expected: import errors (`OAuthState`, `app.auth.social`).

- [ ] **Step 3: The `state` token**

Add to the end of `backend/app/auth/tokens.py`:

```python
OAUTH_STATE_LIFETIME = timedelta(minutes=10)
# A different audience from login tokens: PyJWT then refuses each kind of token in the other's place.
OAUTH_AUDIENCE = "owl-oauth"


@dataclass(frozen=True)
class OAuthState:
    """What the browser carries between "Continue with Google" and Google sending it back."""

    provider: str
    state: str
    code_verifier: str


def create_oauth_state_token(value: OAuthState, now: datetime | None = None) -> str:
    issued_at = now or datetime.now(UTC)
    payload = {
        "aud": OAUTH_AUDIENCE,
        "provider": value.provider,
        "state": value.state,
        "verifier": value.code_verifier,
        "iat": issued_at,
        "exp": issued_at + OAUTH_STATE_LIFETIME,
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm=ALGORITHM)


def read_oauth_state_token(token: str) -> OAuthState | None:
    """The saved state if the token is genuine, meant for OAuth and not expired, otherwise None."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM], audience=OAUTH_AUDIENCE)
        return OAuthState(provider=payload["provider"], state=payload["state"], code_verifier=payload["verifier"])
    except (jwt.InvalidTokenError, KeyError):
        return None
```

- [ ] **Step 4: The login rules**

Create `backend/app/auth/social.py`:

```python
"""Which Owl user a Google or Facebook profile is: an existing link, a verified email match, or someone new."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.oauth import OAuthProfile
from app.auth.schemas import normalize_email
from app.models import User, UserIdentity


class SocialLoginRefused(Exception):
    """The login can't go ahead. `code` is what the login page shows a message for."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def log_in_with_profile(db: Session, provider: str, profile: OAuthProfile) -> User:
    # 1. This provider account is already linked: it is that user, whatever its email says today.
    identity = db.scalar(
        select(UserIdentity).where(
            UserIdentity.provider == provider, UserIdentity.provider_user_id == profile.provider_user_id
        )
    )
    if identity is not None:
        return db.get(User, identity.user_id)

    # 2. Without an email there's nothing to match or create an account with.
    if not profile.email:
        raise SocialLoginRefused("no_email")

    # 3. An account with this email exists: link only when the provider confirmed the email.
    email = normalize_email(profile.email)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and not profile.email_verified:
        raise SocialLoginRefused("use_password")

    # 4. Someone new: an account without a password.
    if user is None:
        user = User(email=email)
        db.add(user)
        db.flush()  # gives the user an id now; a duplicate email arriving at the same moment fails here
    db.add(
        UserIdentity(
            user_id=user.id,
            provider=provider,
            provider_user_id=profile.provider_user_id,
            email_verified=profile.email_verified,
        )
    )
    db.commit()
    return user
```

- [ ] **Step 5: Run the tests**

```bash
uv run pytest -q
```

Expected: `187 passed`.

- [ ] **Step 6: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add the OAuth state token and the social login rules"
```

---

### Task 6: The `/start` and `/callback` routes

**What you'll learn:** redirect responses, a cookie that lives for one round trip, and turning every failure into a friendly message on the login page instead of an error page.

**Files:**
- Create: `backend/app/auth/social_routes.py`, `backend/tests/test_social_routes.py`
- Modify: `backend/app/main.py`, `backend/tests/fakes.py`, `backend/tests/conftest.py`

**Interfaces:**
- Consumes: `get_oauth_providers`, `OAuthProvider`, `OAuthError`, `OAuthProfile`, `code_challenge` (Task 4); `OAuthState`, `OAUTH_STATE_LIFETIME`, `create_oauth_state_token`, `read_oauth_state_token` (Task 5); `log_in_with_profile`, `SocialLoginRefused` (Task 5); `client_ip`, `set_session_cookie` (`app.auth.routes`); `login_by_ip` (`app.auth.rate_limit`).
- Produces: `GET /api/auth/{provider_name}/start` and `GET /api/auth/{provider_name}/callback`; `tests.fakes.FakeOAuthProvider`; fixture `fake_google`.

- [ ] **Step 1: The fake provider and its fixture**

Add to `backend/tests/fakes.py`, with `from urllib.parse import urlencode` and `from app.auth.oauth import OAuthError, OAuthProfile` among the imports:

```python
class FakeOAuthProvider:
    """Stands in for Google: a scripted profile, and the codes it was asked about."""

    def __init__(self, name: str = "google") -> None:
        self.name = name
        self.profile = OAuthProfile(provider_user_id="g-1", email="reader@example.com", email_verified=True)
        self.fail = False
        self.exchanges: list[tuple[str, str, str]] = []

    def authorize_url(self, state, code_challenge, redirect_uri):
        params = {"state": state, "code_challenge": code_challenge, "redirect_uri": redirect_uri}
        return f"https://provider.example/auth?{urlencode(params)}"

    def fetch_profile(self, code, code_verifier, redirect_uri):
        self.exchanges.append((code, code_verifier, redirect_uri))
        if self.fail:
            raise OAuthError("provider down")
        return self.profile
```

Add to the end of `backend/tests/conftest.py`:

```python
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
```

- [ ] **Step 2: Write the failing tests**

Create `backend/tests/test_social_routes.py`:

```python
from urllib.parse import parse_qs, urlparse

from sqlalchemy.exc import IntegrityError

from app.auth import social_routes
from app.auth.oauth import OAuthProfile, code_challenge
from tests.helpers import sign_up

LOGIN = "http://localhost:5173/login?error="


def start(client):
    """Clicks "Continue with Google" and returns the redirect and the state Owl chose."""
    response = client.get("/api/auth/google/start", follow_redirects=False)
    sent = parse_qs(urlparse(response.headers["location"]).query)
    return response, sent


def callback(client, **params):
    return client.get("/api/auth/google/callback", params=params, follow_redirects=False)


def test_start_sends_the_browser_to_google_with_a_state_cookie(client, fake_google):
    response, sent = start(client)

    assert response.status_code == 302
    assert sent["redirect_uri"] == ["http://localhost:5173/api/auth/google/callback"]
    assert "owl_oauth" in response.cookies


def test_callback_logs_in_a_new_user(client, fake_google):
    _, sent = start(client)

    response = callback(client, code="code-1", state=sent["state"][0])

    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:5173/chat"
    assert client.get("/api/auth/me").json()["email"] == "reader@example.com"
    code, verifier, redirect_uri = fake_google.exchanges[0]
    assert code == "code-1"
    assert code_challenge(verifier) == sent["code_challenge"][0]  # the same browser started and finished


def test_a_different_state_is_expired(client, fake_google):
    start(client)

    response = callback(client, code="code-1", state="someone-elses-state")

    assert response.headers["location"] == LOGIN + "expired"
    assert fake_google.exchanges == []


def test_a_callback_without_the_cookie_is_expired(client, fake_google):
    assert callback(client, code="code-1", state="state").headers["location"] == LOGIN + "expired"


def test_cancelling_at_google_is_cancelled(client, fake_google):
    _, sent = start(client)

    response = callback(client, error="access_denied", state=sent["state"][0])

    assert response.headers["location"] == LOGIN + "cancelled"


def test_google_trouble_is_failed(client, fake_google):
    fake_google.fail = True
    _, sent = start(client)

    assert callback(client, code="code-1", state=sent["state"][0]).headers["location"] == LOGIN + "failed"


def test_an_unverified_email_of_an_existing_account_must_use_the_password(client, fake_google):
    sign_up(client)
    client.cookies.clear()
    fake_google.profile = OAuthProfile(provider_user_id="g-1", email="reader@example.com", email_verified=False)
    _, sent = start(client)

    response = callback(client, code="code-1", state=sent["state"][0])

    assert response.headers["location"] == LOGIN + "use_password"
    assert client.get("/api/auth/me").status_code == 401


def test_the_same_email_created_at_the_same_moment_is_failed(client, fake_google, monkeypatch):
    def duplicate(*_args):
        raise IntegrityError("INSERT INTO users", {}, Exception("duplicate key"))

    monkeypatch.setattr(social_routes, "log_in_with_profile", duplicate)
    _, sent = start(client)

    assert callback(client, code="code-1", state=sent["state"][0]).headers["location"] == LOGIN + "failed"


def test_social_login_is_off_without_settings(client):
    assert client.get("/api/auth/google/start", follow_redirects=False).status_code == 404
    assert callback(client, code="code-1", state="state").status_code == 404
```

- [ ] **Step 3: Run them and watch them fail**

```bash
cd backend
uv run pytest tests/test_social_routes.py -q
```

Expected: error `cannot import name 'social_routes' from 'app.auth'`.

- [ ] **Step 4: The routes**

Create `backend/app/auth/social_routes.py`:

```python
"""Log in with Google or Facebook: send the browser to the provider, then handle it coming back."""

import logging
import secrets
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import DbSession
from app.auth.oauth import OAuthError, OAuthProvider, code_challenge, get_oauth_providers
from app.auth.rate_limit import login_by_ip
from app.auth.routes import client_ip, set_session_cookie
from app.auth.social import SocialLoginRefused, log_in_with_profile
from app.auth.tokens import OAUTH_STATE_LIFETIME, OAuthState, create_oauth_state_token, read_oauth_state_token
from app.config import get_settings

logger = logging.getLogger("owl.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])

OAUTH_COOKIE = "owl_oauth"
OAUTH_COOKIE_PATH = "/api/auth"  # only sent to the auth routes, never to the rest of the API

ProvidersDep = Annotated[dict[str, OAuthProvider], Depends(get_oauth_providers)]


def enabled_provider(providers: dict[str, OAuthProvider], name: str) -> OAuthProvider:
    # A provider that's off doesn't exist, just like any unknown address.
    provider = providers.get(name)
    if provider is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return provider


def redirect_uri(name: str) -> str:
    # Built from the FRONTEND_URL setting, never from the request; it must match what's registered.
    return f"{get_settings().frontend_url}/api/auth/{name}/callback"


def back_to_login(code: str) -> RedirectResponse:
    response = RedirectResponse(f"{get_settings().frontend_url}/login?error={code}", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(OAUTH_COOKIE, path=OAUTH_COOKIE_PATH)
    return response


@router.get("/{provider_name}/start")
def start_social_login(provider_name: str, providers: ProvidersDep) -> RedirectResponse:
    provider = enabled_provider(providers, provider_name)
    saved = OAuthState(provider=provider_name, state=secrets.token_urlsafe(32), code_verifier=secrets.token_urlsafe(32))
    response = RedirectResponse(
        provider.authorize_url(saved.state, code_challenge(saved.code_verifier), redirect_uri(provider_name)),
        status_code=status.HTTP_302_FOUND,
    )
    response.set_cookie(
        OAUTH_COOKIE,
        create_oauth_state_token(saved),
        max_age=int(OAUTH_STATE_LIFETIME.total_seconds()),
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",  # sent along when the provider sends the browser back with a normal link
        path=OAUTH_COOKIE_PATH,
    )
    return response


@router.get("/{provider_name}/callback")
def finish_social_login(
    provider_name: str,
    request: Request,
    db: DbSession,
    providers: ProvidersDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    owl_oauth: Annotated[str | None, Cookie()] = None,
) -> RedirectResponse:
    provider = enabled_provider(providers, provider_name)
    if error:
        return back_to_login("cancelled")  # the person pressed Cancel (or refused) at the provider

    # The state must match what this same browser was given at /start, and be under 10 minutes old.
    saved = read_oauth_state_token(owl_oauth) if owl_oauth else None
    if (
        saved is None
        or saved.provider != provider_name
        or not state
        or not code
        or not secrets.compare_digest(saved.state, state)
    ):
        return back_to_login("expired")

    if not login_by_ip.allow(client_ip(request)):
        return back_to_login("failed")

    try:
        profile = provider.fetch_profile(code, saved.code_verifier, redirect_uri(provider_name))
        user = log_in_with_profile(db, provider_name, profile)
    except OAuthError:
        logger.exception("%s login failed", provider_name)
        return back_to_login("failed")
    except SocialLoginRefused as refusal:
        return back_to_login(refusal.code)
    except IntegrityError:
        db.rollback()  # the same email (or provider account) was created at the same moment
        return back_to_login("failed")

    response = RedirectResponse(f"{get_settings().frontend_url}/chat", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(OAUTH_COOKIE, path=OAUTH_COOKIE_PATH)
    set_session_cookie(response, user)
    return response
```

In `backend/app/main.py`, add `from app.auth.social_routes import router as social_router` to the imports and `app.include_router(social_router)` below `app.include_router(auth_router)`.

- [ ] **Step 5: Run the tests**

```bash
uv run pytest -q
```

Expected: `196 passed`.

- [ ] **Step 6: Commit**

```bash
cd ..
git add backend
git commit -m "feat(backend): add the Google and Facebook login routes"
```

---

### Task 7: The buttons and the messages

**What you'll learn:** a button that's really a link (the browser leaves Owl for Google), and reading `?error=` from the address.

**Files:**
- Create: `frontend/src/lib/socialLogin.ts`, `frontend/src/components/PrivacyNote.tsx`, `frontend/src/components/SocialLoginButtons.tsx`, `frontend/src/pages/LoginPage.test.tsx`
- Modify: `frontend/src/lib/apiTypes.ts`, `frontend/src/pages/LoginPage.tsx`, `frontend/src/pages/SignupPage.tsx`

**Interfaces:**
- Consumes: `/api/config` (`googleEnabled`, `facebookEnabled`); `/api/auth/{provider}/start`; the `?error=` codes (Task 6); `renderRoutes` (`@/test/renderRoutes`).
- Produces:
  - `SocialProvider`, `enabledProviders(config)`, `socialLoginError(code)` (`@/lib/socialLogin`)
  - `<PrivacyNote />` and `<SocialLoginButtons providers={…} />`

- [ ] **Step 1: Write the failing tests**

Create `frontend/src/pages/LoginPage.test.tsx`:

```tsx
import { screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { LoginPage } from "@/pages/LoginPage"
import { renderRoutes } from "@/test/renderRoutes"

function renderLogin(path: string, config: { googleEnabled: boolean; facebookEnabled: boolean }) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ storageEnabled: false, emailEnabled: false, ...config }), { status: 200 })),
  )
  renderRoutes([{ path: "/login", element: <LoginPage /> }], path)
}

describe("LoginPage", () => {
  it("shows only the providers that are on", async () => {
    renderLogin("/login", { googleEnabled: true, facebookEnabled: false })

    const google = await screen.findByRole("link", { name: "Continue with Google" })
    expect(google).toHaveAttribute("href", "/api/auth/google/start")
    expect(screen.queryByRole("link", { name: "Continue with Facebook" })).not.toBeInTheDocument()
  })

  it("explains a provider login that needs the password", async () => {
    renderLogin("/login?error=use_password", { googleEnabled: true, facebookEnabled: true })

    expect(
      await screen.findByText("An account with this email already exists. Log in the way you did before, with your password or Google."),
    ).toBeInTheDocument()
  })

  it("shows a general message for an unknown error code", async () => {
    renderLogin("/login?error=something-new", { googleEnabled: true, facebookEnabled: true })

    expect(await screen.findByText("Couldn't log in with Google or Facebook right now. Please try again.")).toBeInTheDocument()
  })
})
```

- [ ] **Step 2: Run them and watch them fail**

```bash
cd frontend
npm test
```

Expected: 3 failed (no provider links, no messages).

- [ ] **Step 3: The provider list and messages**

In `frontend/src/lib/apiTypes.ts`, add to `AppConfig`:

```ts
  googleEnabled: boolean
  facebookEnabled: boolean
```

Create `frontend/src/lib/socialLogin.ts`:

```ts
import type { AppConfig } from "@/lib/apiTypes"

export type SocialProvider = { id: "google" | "facebook"; label: string }

const PROVIDERS: SocialProvider[] = [
  { id: "google", label: "Continue with Google" },
  { id: "facebook", label: "Continue with Facebook" },
]

/** The providers the backend has switched on (none until the config has loaded). */
export function enabledProviders(config: AppConfig | undefined): SocialProvider[] {
  if (!config) return []
  return PROVIDERS.filter((provider) => (provider.id === "google" ? config.googleEnabled : config.facebookEnabled))
}

const GENERIC = "Couldn't log in with Google or Facebook right now. Please try again."

// The codes the backend puts in /login?error=… after a Google or Facebook login.
const MESSAGES: Record<string, string> = {
  cancelled: "Login was cancelled.",
  expired: "That login link expired. Please try again.",
  use_password: "An account with this email already exists. Log in the way you did before, with your password or Google.",
  no_email: "Facebook didn't share your email address, so Owl can't create an account.",
  failed: GENERIC,
}

export function socialLoginError(code: string | null): string | undefined {
  if (!code) return undefined
  return MESSAGES[code] ?? GENERIC
}
```

- [ ] **Step 4: The shared note and the buttons**

Create `frontend/src/components/PrivacyNote.tsx`:

```tsx
export function PrivacyNote() {
  return (
    <p className="text-xs text-muted-foreground">
      To answer your questions, the text of your documents is sent to Voyage AI (for search) and Anthropic (for answers).
    </p>
  )
}
```

Create `frontend/src/components/SocialLoginButtons.tsx`:

```tsx
import { PrivacyNote } from "@/components/PrivacyNote"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import type { SocialProvider } from "@/lib/socialLogin"

/** "Continue with Google / Facebook". Plain links: the whole round trip happens in the browser and the backend. */
export function SocialLoginButtons({ providers }: { providers: SocialProvider[] }) {
  if (providers.length === 0) return null
  return (
    <div className="grid gap-3">
      {providers.map((provider) => (
        <Button key={provider.id} asChild variant="outline">
          <a href={`/api/auth/${provider.id}/start`}>{provider.label}</a>
        </Button>
      ))}
      <PrivacyNote />
      <div className="flex items-center gap-3 text-xs text-muted-foreground">
        <Separator className="flex-1" />
        or
        <Separator className="flex-1" />
      </div>
    </div>
  )
}
```

- [ ] **Step 5: The pages**

In `frontend/src/pages/LoginPage.tsx`:
- change `import { Link } from "react-router"` to `import { Link, useSearchParams } from "react-router"`;
- add `import { SocialLoginButtons } from "@/components/SocialLoginButtons"` and `import { enabledProviders, socialLoginError } from "@/lib/socialLogin"`;
- add below `const login = useLogin()`:

```tsx
  const [searchParams] = useSearchParams()
  const socialError = socialLoginError(searchParams.get("error"))
```

- change `<CardContent>` to `<CardContent className="grid gap-4">` and put this as its first child, above `<form …>`:

```tsx
        <SocialLoginButtons providers={enabledProviders(config.data)} />
```

- change `<FormError message={login.error?.message} />` to `<FormError message={login.error?.message ?? socialError} />`.

In `frontend/src/pages/SignupPage.tsx`:
- add `import { PrivacyNote } from "@/components/PrivacyNote"`, `import { SocialLoginButtons } from "@/components/SocialLoginButtons"`, `import { useAppConfig } from "@/hooks/useAppConfig"` and `import { enabledProviders } from "@/lib/socialLogin"`;
- add below `const signup = useSignup()`:

```tsx
  const providers = enabledProviders(useAppConfig().data)
```

- change `<CardContent>` to `<CardContent className="grid gap-4">` and put `<SocialLoginButtons providers={providers} />` as its first child;
- replace the `<p className="text-xs text-muted-foreground">To answer your questions…</p>` paragraph with:

```tsx
          {/* With provider buttons the note is shown under them, so it isn't repeated here. */}
          {providers.length === 0 && <PrivacyNote />}
```

- [ ] **Step 6: Run tests, build and lint**

```bash
npm test
npm run build
npm run lint
```

Expected: `26 passed`; the build succeeds; lint shows no errors (the same 4 warnings in shadcn's generated files).

- [ ] **Step 7: Commit**

```bash
cd ..
git add frontend
git commit -m "feat(frontend): add Continue with Google and Facebook, and their error messages"
```

---

### Task 8: Upgrade the real database, try it, then open the PR

**Files:** none (fixes only if a check fails).

- [ ] **Step 1: Upgrade the real `owl` database** (only with the owner's OK: this changes the real database)

```bash
cd backend
uv run alembic upgrade head
```

Expected: `Running upgrade 2b61adc00c22 -> 5d2f8a91c3b7`. Then start the backend: it must start without errors (the RLS check passes with the new table).

- [ ] **Step 2: With both providers off** (the default), at http://localhost:5173:
  - [ ] Log in and Sign up show **no** provider buttons; Sign up still shows the privacy note.
  - [ ] Password login, chat and logout work as before.
  - [ ] `/api/auth/google/start` answers 404.
  - [ ] `/login?error=use_password` shows the "already exists" message.

- [ ] **Step 3 (optional, only if the owner registered a provider):** with the keys in `backend/.env` and the backend restarted:
  - [ ] Log in → "Continue with Google" → choose a test account → you land in `/chat`, logged in.
  - [ ] Log out → "Continue with Google" again → the same account (no duplicate).
  - [ ] Press Cancel at Google → back on Log in with "Login was cancelled."

- [ ] **Step 4: Run every test one at a time** (`pytest` and `e2e` share the test database, so never at the same time)

```bash
cd backend && uv run pytest -q && cd ..
cd frontend && npm test && npm run build && npm run lint && cd ..
cd frontend && npm run e2e && cd ..
```

Expected: backend `196 passed`; frontend `26 passed`; build and lint clean; e2e `1 passed`.

- [ ] **Step 5: Push and open the PR** (when the owner says so)

```bash
git push -u origin feature/social-login
gh pr create --base main --head feature/social-login --title "Log in with Google and Facebook (OAuth 2)"
```
