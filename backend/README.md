# Owl backend

Python + FastAPI. Uses Postgres (Supabase, as plain Postgres) with the pgvector extension.
Every table has Row Level Security turned on, so Supabase's public Data API can't read it.

## First-time setup

1. Install uv: `winget install --id=astral-sh.uv -e`
2. Copy `.env.example` to `.env` (your **owl** Supabase project, plus your Voyage AI and Anthropic keys) and to `.env.test` (your separate **owl-test** project).
3. From this folder:

```bash
uv sync                      # install the libraries
uv run alembic upgrade head  # create or update the tables
```

## Everyday commands

| Command | What it does |
|---|---|
| `uv run fastapi dev app/main.py` | Start the API at http://localhost:8000 (docs at /docs) |
| `uv run ruff format .` | Format all Python code (lines up to 120 characters). The frontend's equivalent is `npm run format` in `frontend/` |
| `uv run pytest` | Run the tests (uses `.env.test`, never your real database). Don't run it at the same time as the frontend's `npm run e2e`: both use the test database and would disturb each other |
| `uv run alembic revision --autogenerate -m "describe the change"` | Create a migration after changing `app/models.py` (always read it before applying) |
| `uv run alembic upgrade head` | Apply new migrations to the database in `.env` |
| `uv run alembic downgrade -1` | Undo the most recent migration |
| `CHAT_MODEL=demo` in `.env` | Free demo answers (quotes the best passage) instead of Claude; no Anthropic key needed |
| `uv run python -m scripts.reset_password <email>` | Set a new password for a user and log them out everywhere (run it in PowerShell, which can hide the typed password) |

## When the server refuses to start

At startup the backend checks that the database is reachable, that the `vector` extension is installed,
and that every table has Row Level Security on. If one fails it stops with `StartupCheckError` and a message
saying what to fix. New tables need a migration that runs `ALTER TABLE "<name>" ENABLE ROW LEVEL SECURITY`.

If it can't reach the database (a connection timeout), check that `DATABASE_URL` uses Supabase's **Session pooler**
address (`…pooler.supabase.com:5432`). The direct address (`db.….supabase.co`) only works on networks with IPv6.

## Optional features

Both are off until their settings are in `backend/.env`. Set all of a feature's settings or none: half a feature
stops the backend with a message naming what's missing.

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

Until you verify your own domain in Resend, emails only reach your own Resend account address.
With a domain, change `EMAIL_FROM` only.

### Log in with Google

1. In the Google Cloud Console, create a project, then **APIs & Services → OAuth consent screen**: External, Testing,
   with your Google account as a test user. Only test users can log in while it's in Testing.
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
