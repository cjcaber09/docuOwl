# Owl: log in with Google and Facebook (OAuth 2)

Date: 2026-12-01. Extends the main design (`2026-11-19-owl-rag-mvp-design.md`, section 5, Auth). Where this file differs from it, this file wins.

## 1. Goal

"Continue with Google" and "Continue with Facebook" next to the existing email and password login. Each provider is optional and switched on by its own settings. With neither configured, Owl works exactly as it does now.

## 2. Decisions

| Topic | Choice | Why |
|---|---|---|
| Protocol | OAuth 2 authorization code flow. Google also uses OpenID Connect (`openid email profile`) and PKCE; Facebook's code exchange is protected by the app secret instead (no PKCE) | Standard, and the backend talks to the provider server to server |
| Implementation | Our own small clients over httpx, behind an `OAuthProvider` interface, with a fake for tests | Same pattern as the Voyage and Resend clients; no second session system (Authlib would need Starlette's session middleware) |
| Email matching an existing account | Link only when the provider says the email is verified. Google gives `email_verified`. Facebook doesn't, so a Facebook email counts as **unverified** | Stops someone who registers a provider account with your email from entering your Owl account |
| Optional | `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET`, `FACEBOOK_APP_ID` + `FACEBOOK_APP_SECRET`, all or none per provider | Same rule as step 8 |
| After login | The normal Owl session cookie (JWT with `token_version`) | Logout, logout everywhere and resets keep working unchanged |

## 3. Settings

- Off when none of a provider's settings are set; on when both are set.
- Anything else: the backend refuses to start with a message naming the missing setting.
- `GET /api/config` adds `googleEnabled` and `facebookEnabled`.
- The redirect address is always built from `FRONTEND_URL`: `{FRONTEND_URL}/api/auth/{provider}/callback`, never from the request. In development that is `http://localhost:5173/api/auth/google/callback`, reaching the backend through Vite's `/api` proxy, so cookies stay on one site.
- Tests and the Playwright backend force both providers off.

## 4. Database (one Alembic migration)

- `users.password_hash` becomes nullable: a user who only uses Google or Facebook has no password.
- New table `user_identities`:
  - columns: `id`, `user_id` (foreign key to users, cascade delete), `provider` (`google` or `facebook`, check constraint), `provider_user_id`, `email_verified` (bool), `created_at`;
  - unique on (`provider`, `provider_user_id`);
  - Row Level Security enabled, like every other table.

## 5. Backend

### Units

- `app/auth/oauth.py`:
  - `OAuthProfile(provider_user_id, email | None, email_verified)`
  - `OAuthError`
  - protocol `OAuthProvider` with `name`, `authorize_url(state, code_challenge, redirect_uri) -> str` and `fetch_profile(code, code_verifier, redirect_uri) -> OAuthProfile` (Facebook ignores `code_challenge` and `code_verifier`)
  - `GoogleProvider` and `FacebookProvider`
  - `get_oauth_providers() -> dict[str, OAuthProvider]` (only the enabled ones)
- `app/auth/social.py`: `log_in_with_profile(db, provider, profile) -> User`, which raises `SocialLoginRefused(code)`.
- `tests/fakes.py`: a `FakeOAuthProvider`.

### Provider details

| | Google | Facebook |
|---|---|---|
| Authorize | `https://accounts.google.com/o/oauth2/v2/auth`, scope `openid email profile`, PKCE `S256` | `https://www.facebook.com/v21.0/dialog/oauth`, scope `email` |
| Code exchange | POST `https://oauth2.googleapis.com/token` | GET `https://graph.facebook.com/v21.0/oauth/access_token` |
| Profile | GET `https://openidconnect.googleapis.com/v1/userinfo` gives `sub`, `email`, `email_verified` | GET `https://graph.facebook.com/v21.0/me?fields=id,email&appsecret_proof=…` gives `id`, `email` (may be missing); `email_verified` is always false |

- The Graph API version is one constant, easy to raise later.
- `appsecret_proof` is the HMAC-SHA256 of the access token, keyed with the app secret. Meta recommends it, and requires it when the app's "Require App Secret" setting is on.
- Emails from both providers are normalized (trimmed, lower-case) like sign-up emails.

### `GET /api/auth/{provider}/start`

- 404 when the provider is off.
- Creates a random `state` and a PKCE `code_verifier`, both with `secrets.token_urlsafe(32)`.
- Stores them in a cookie named `owl_oauth`: a JWT signed with `JWT_SECRET` holding the provider, state and verifier, with audience `aud: "owl-oauth"` and expiring after 10 minutes.
  - It is read only with `audience="owl-oauth"`. PyJWT then refuses a login token used as this cookie, and the existing login check refuses this cookie used as a login token, because a token with an unexpected `aud` fails to decode there.
  - The cookie is httpOnly, `SameSite=Lax`, `Secure` when `FRONTEND_URL` is https, with path `/api/auth`. Lax is enough because the provider sends the browser back with a top-level GET.
- Redirects (302) to the provider's authorize address.

### `GET /api/auth/{provider}/callback`

- 404 when the provider is off.
- Counts against the existing per-IP login rate limit; over the limit it redirects with `failed`.
- On success, deletes the `owl_oauth` cookie, sets the session cookie and redirects (303) to `{FRONTEND_URL}/chat`.
- On any problem, deletes the `owl_oauth` cookie and redirects to `{FRONTEND_URL}/login?error=<code>`:

| Code | When |
|---|---|
| `cancelled` | The provider returned `error` (for example `access_denied`) instead of a code |
| `expired` | The `owl_oauth` cookie is missing, expired, for another provider, or its `state` differs from the query |
| `failed` | `OAuthError` (the provider is down, or the exchange was refused; the details are logged), the rate limit was hit, or the same email was created at the same moment by another request (the database's unique-email error is caught) |
| `no_email` | A new user's profile has no email |
| `use_password` | The email matches an existing account and the email isn't verified |

### `log_in_with_profile` rules, in order

1. The identity (`provider`, `provider_user_id`) exists: log in as its user.
2. Otherwise, no email: refuse with `no_email`.
3. Otherwise, a user exists with that (normalized) email:
   - email verified: add the identity to that user and log in;
   - not verified: refuse with `use_password`.
4. Otherwise: create a user with that email and no password, add the identity (recording `email_verified`), and log in.

### Other rules

- Password login for a user with no password always answers 401 "Wrong email or password." It still checks against `DUMMY_HASH`, so it takes the same time.
- **Forgot password** and the admin script can give a password-less user a password.
- **Security:** setting a new password also deletes that user's identities whose `email_verified` is false.
  - This happens inside the shared `set_new_password()`, so it applies to both the email reset link and the admin reset script (the only fix when email is off).
  - A reset proves who owns the email, so a Facebook link created from an unverified email must not keep access. That covers the case of someone registering Facebook with your email before you joined Owl.
  - Known limitation: a genuine Facebook user who later resets their password must log in with the password afterwards, because linking a provider while logged in is out of scope.

## 6. Frontend

- **Log in** and **Sign up** pages:
  - show "Continue with Google" and/or "Continue with Facebook" above the form when enabled, followed by an "or" divider;
  - the buttons are links to `/api/auth/{provider}/start`.
- The privacy note ("your documents' text is sent to Voyage AI and Anthropic") appears under the provider buttons on both pages.
- The Log in page reads `?error=` and shows:

| Code | Message |
|---|---|
| `cancelled` | Login was cancelled. |
| `expired` | That login link expired. Please try again. |
| `use_password` | An account with this email already exists. Log in the way you did before, with your password or Google. |
| `no_email` | Facebook didn't share your email address, so Owl can't create an account. |
| `failed` / anything else | Couldn't log in with Google or Facebook right now. Please try again. |

## 7. Testing

**Backend (pytest, no real provider calls):**
- `GoogleProvider` and `FacebookProvider` with `httpx.MockTransport`: the authorize URL parameters, the code exchange, the profile reading, and errors becoming `OAuthError`.
- Routes with `FakeOAuthProvider`:
  - `start`: redirects and sets `owl_oauth`;
  - missing or wrong `state` → `expired`; `error=access_denied` → `cancelled`; a provider failure → `failed`;
  - a new user is created; a returning identity logs in;
  - a verified email links to the existing account; an unverified match → `use_password`; no email → `no_email`;
  - a provider that's off → 404;
  - a password-less user gets 401 on password login;
  - the email reset and the admin script both remove unverified identities and keep verified ones;
  - an `owl_oauth` cookie is refused as a login token, and a login token is refused as `owl_oauth`;
  - a duplicate email created at the same moment ends in `failed`, not a server error.
- Settings (all or none per provider) and `/api/config`.
- The migration keeps RLS on (the existing startup check).

**Frontend (Vitest):** the buttons only appear when enabled; each `?error=` code shows its message.

**By hand (optional, once the apps are registered):** one real Google login and one real Facebook login.

## 8. Owner setup (only to switch a provider on)

1. **Google Cloud Console:**
   - create a project;
   - set up an OAuth consent screen: External, Testing, with your Google account as a test user;
   - under Credentials, create an OAuth client ID of type "Web application" with:
     - Authorized JavaScript origin: `http://localhost:5173`
     - Authorized redirect URI: `http://localhost:5173/api/auth/google/callback`
   - copy the client ID and secret into `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
   - In Testing mode, only the Google accounts listed as test users can log in.
2. **Meta for Developers:**
   - create an app and add the "Facebook Login" product;
   - in Facebook Login settings, set Valid OAuth Redirect URI to `http://localhost:5173/api/auth/facebook/callback`;
   - in App settings → Basic, set App Domains to `localhost` and the website Site URL to `http://localhost:5173/`;
   - copy the App ID and App Secret into `FACEBOOK_APP_ID` and `FACEBOOK_APP_SECRET`.
   - In Development mode, only people with a role on the app (admin, developer, tester) can log in. Facebook allows `http://localhost` redirects in this mode without HTTPS.
3. At deploy time (step 9), add the same paths on the real web address, for example `https://<your-domain>/api/auth/google/callback`.

## 9. Out of scope

- Linking or unlinking a provider while logged in, and a "connected accounts" page.
- Other providers (Apple, GitHub, Microsoft).
- Using provider profile pictures or names in the UI.
- Facebook App Review and Google consent-screen verification for public launch (step 9).
