# Owl build step 8: file storage and password reset by email

Date: 2026-11-24. Extends the main design (`2026-11-19-owl-rag-mvp-design.md`, sections 4–6). Where this file differs from the main design, this file wins.

## 1. Goal

Two optional features, each switched on by settings:

- **Storage:** keep each uploaded original in a private bucket so its owner can download it again.
- **Email:** "Forgot password" sends a single-use reset link.

With neither configured, Owl works exactly as it does after step 7.

## 2. Decisions

| Topic | Choice | Why |
|---|---|---|
| Bucket | Supabase Storage through its S3-compatible API (boto3) | Already on Supabase; free 1 GB; switching to R2 or S3 later is a settings change only |
| Email | Resend HTTP API (httpx) | HTTPS can't be blocked by a host the way outgoing SMTP often is; free tier |
| Sender for now | `Owl <onboarding@resend.dev>` | No domain yet. Resend then only delivers to the Resend account owner's own address. A verified domain later means changing `EMAIL_FROM` only |
| Downloads | The backend streams the file from the bucket | The bucket stays private and the session cookie just works; files are at most 20 MB |

This replaces the main design's "optional SMTP" with Resend.

## 3. Settings

| Feature | Settings | Off | On | Otherwise |
|---|---|---|---|---|
| Storage | `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_REGION`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY` | none set | all set, and the bucket is reachable at startup | the backend refuses to start with a message naming the missing settings, or saying the bucket can't be reached |
| Email | `RESEND_API_KEY`, `EMAIL_FROM` | none set | both set | the backend refuses to start with a message naming the missing setting |

- `GET /api/config` returns the real `storageEnabled` and `emailEnabled` values.
- `backend/.env.example` and `backend/README.md` document every setting, plus the Supabase and Resend setup steps.
- Secrets live only in `backend/.env`, which the owner edits.

## 4. Storage

### Units

- `app/documents/storage.py`:
  - a `FileStore` protocol with `save(key, path)`, `open(key)` (returns a readable stream), `delete(key)` and `list_keys(prefix)`
  - `S3FileStore`, built with boto3 from the settings
  - `get_file_store()`, which returns `None` when storage is off
- `tests/fakes.py`: a `FakeFileStore` that keeps files in a dict.

### Behaviour

- **Key:** `users/{user_id}/{document_id}`.
- **Processing:**
  - The first step saves the original and records `storage_key`.
  - If saving fails, the error is logged, `storage_key` stays empty, and processing continues. The document can still become `ready` and be used in chat; it just has no copy to download.
  - If processing later fails, the stored copy is deleted and `storage_key` is cleared.
- **Delete:** the document row is deleted first (chunks follow by cascade), then the stored file. A storage error here is logged and not shown to the user.
- **`GET /api/documents/{id}/download`:**
  - It returns 404 "Document not found." when storage is off, the document belongs to someone else or doesn't exist, the document has no `storage_key`, or the stored file is missing.
  - Otherwise it streams the file with `Content-Disposition: attachment` and the original filename, and the content type for its file type.
- **`scripts/cleanup_storage.py`:**
  - It lists all keys under `users/` and deletes every key that no document's `storage_key` points to.
  - It prints how many it removed and has a `--dry-run` option.
  - Keys of documents still `processing` are kept.

## 5. Password reset

### Units

- `app/auth/email.py`:
  - an `EmailSender` protocol with `send(to, subject, text)`
  - `ResendEmailSender`, which POSTs to `https://api.resend.com/emails` over httpx with a timeout
  - `get_email_sender()`, which returns `None` when email is off
- `app/auth/reset.py`:
  - `request_reset(db, sender, email)`
  - `complete_reset(db, token, new_password)`
  - The function that sets the new password is shared with the existing admin script (`app/auth/admin.py`), not copied.
- `tests/fakes.py`: a `FakeEmailSender` that records sent emails.

### `POST /api/auth/forgot-password {email}`

- **Always** answers 202 `{"message": "If that email has an account, we sent a link. It expires in 30 minutes."}`, whether or not the account exists.
- If the account exists:
  - Creates a random token (`secrets.token_urlsafe(32)`) and stores only its SHA-256 hash, with `expires_at` 30 minutes from now.
  - Emails a plain-text message containing `{FRONTEND_URL}/reset-password?token={token}`. The link is built from the setting, never from the request.
- A send failure is logged, and the answer is unchanged.
- Rate limits answer 429 with the existing message: 5 per hour per IP, and 3 per hour per normalized email.
- Answers 404 when email is off.

### `POST /api/auth/reset-password {token, password}`

- The password uses the same length rule as sign-up (10–128 characters).
- The token is accepted only when its hash matches a row with `used_at` empty and `expires_at` in the future.
- On success:
  - sets the new password hash
  - marks this token used
  - marks every other unused token of that user as used
  - adds 1 to `token_version`, which logs out every device
  - answers 204
- Otherwise answers 400 "This reset link is invalid or has expired."
- Answers 404 when email is off.
- Requesting a new link does not cancel older ones; each is still single-use and short-lived.

## 6. Frontend

- **Documents page:** the document list gains `downloadable` (the document has a stored copy, which is only set once it's Ready). The Download button, shown only when `storageEnabled` and `downloadable`, becomes a link to `/api/documents/{id}/download`. Files uploaded before storage was on show no Download button.
- **Forgot password page:**
  - Submits the email.
  - On 202, replaces the form with the server's message.
  - On an error, shows the error message above the form.
- **Reset password page:**
  - Submits the token and the new password.
  - On 204, goes to `/login` and shows the toast "Password changed. Please log in."
  - On an error, shows the server's message; the existing "Request a new link" link stays.
- **Cleanup:** `lib/notConnected.ts` is deleted, since nothing uses it any more.
- New API calls go through the existing `apiFetch`, with types in `apiTypes.ts`.

## 7. Testing

**Backend (pytest):** fakes stand in for the bucket and Resend, so tests are free and never send email.

- Settings:
  - storage and email are each off, on, or partly set (refuse to start)
  - `/api/config` reflects them
- Forgot password:
  - same answer for known and unknown emails
  - a known email gets exactly one email whose link works
  - rate limit
  - 404 when off
- Reset password:
  - works once
  - an expired, used or unknown token gets 400
  - other unused links stop working
  - the old session cookie is rejected afterwards
  - a short password gets 422
- Storage:
  - the copy is saved during processing
  - it is removed when processing fails and when the document is deleted
  - a save failure still ends `ready` with no `storage_key`
  - download works for the owner, with the filename header
  - download gives 404 for someone else's document, for a document with no copy, and when storage is off
- Cleanup script: removes orphans, keeps processing documents' files, `--dry-run` deletes nothing.

**Frontend (Vitest):**
- Forgot password shows the confirmation after submitting.
- Reset password goes to login on success, and shows the error on an invalid link.

**By hand (walkthrough, real services):**
- Upload, download and delete with the real Supabase bucket; check the bucket in the Supabase dashboard.
- A reset email arrives at the owner's own address, the link works once, and old sessions are logged out.

## 8. Owner setup

1. **Supabase:** Storage → create a **private** bucket `owl-documents`. Storage settings → S3 connection → copy the endpoint and region, and create an access key pair.
2. **Resend:** sign up with the email you'll test with, then create an API key.
3. **`backend/.env`:** add `STORAGE_*`, `RESEND_API_KEY`, and `EMAIL_FROM=Owl <onboarding@resend.dev>`. Don't paste keys into chat.

## 9. Out of scope

- Verifying a domain in Resend; deploy-time email checks are step 9.
- Signed download links.
- Moving or cleaning up stored files if the storage settings are removed later. In that case documents keep their chunks, Download is hidden (main design §6), and the old copies simply stay in the bucket.
- HTML emails; plain text is enough.
