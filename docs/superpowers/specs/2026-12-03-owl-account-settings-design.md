# Owl: account menu and settings page

Date: 2026-12-03. Builds on the social login design (`2026-12-01-owl-social-login-design.md`). Where this file differs from earlier designs, this file wins.

## 1. Goal

- Replace the sidebar footer's two rows ("Light mode" and "Log out (email)") with one **account menu**.
- Add a **`/settings`** page where people see their account, set a display name, change or set a password, and log out everywhere.

## 2. Decisions

| Topic | Choice | Why |
|---|---|---|
| Footer layout | One account row; clicking opens a menu: Profile & settings, Light/Dark mode, Log out | Tidy, and common in chat apps |
| Settings | A full page at `/settings`, not a dialog | Room for two sections; a real address |
| Log out | Asks first, using the `ConfirmDialog` from the branch `feature/logout-confirm` | Reuse instead of rebuilding; that branch is then retired |
| Display name | A new optional `users.display_name` column, 1–60 characters | Shown instead of the email when set |
| Change password while logged in | Does **not** remove unverified Google/Facebook links | Being logged in proves nothing about who owns the email (see §5) |
| Facebook rule | Unchanged (option A): a reset by email or the admin script still removes unverified links | Already built and tested |

## 3. What people see

### Sidebar footer

One row:
- a round avatar with the first letter of the display name, or of the email when no name is set;
- the display name, or the email (truncated);
- a ⌄ chevron.

Clicking the row opens a menu above it:

| Item | Does |
|---|---|
| Profile & settings | Opens `/settings` |
| Light mode / Dark mode | Switches the theme (today's toggle, moved here) |
| Log out | Opens "Log out?" ("You'll need your email and password to log back in. An answer that's still being written will be lost."), with Cancel / Log out |

### `/settings` page

Inside the normal app layout (sidebar on the left), and only for logged-in users. Two sections:

**Profile**
- **Email**: read-only.
- **Display name**:
  - a text field and a Save button; 1–60 characters after trimming;
  - an empty field saves "no name";
  - after saving: the toast "Profile saved." and the sidebar shows the new name.
- **How you log in**: one line each:
  - Password: "Set" or "Not set";
  - Google and Facebook: "Connected" or "Not connected", shown only when that provider is switched on or the account already uses it.

  These lines only inform: this page can't link or unlink accounts (§10).
- **Member since**: the account's creation date.

**Security**
- **Change password**, when the account has a password:
  - fields: current password, new password, confirm new password;
  - after saving: the toast "Password changed. Other devices are logged out." You stay logged in here.
- **Set a password**, when the account has no password (Google/Facebook only):
  - fields: new password and confirm, with no current password;
  - only allowed within 10 minutes of logging in (§4). Otherwise the form is replaced by "For your safety, log in again with Google or Facebook, then set your password here." and a Log out button;
  - after saving: the toast "Password set. You can now also log in with your email and password."
- **Log out everywhere**:
  - a button that asks first ("Log out everywhere?" / "This ends your session on every device, including this one.");
  - then logs out and shows Log in, with the toast "You've been logged out on every device."

## 4. Backend

### Database (one migration, after `5d2f8a91c3b7`)

- `users.display_name`: `String(60)`, nullable.
- Tests apply it to the test database automatically. The real `owl` database is upgraded only with the owner's OK, at the end of the work.

### `GET /api/auth/me` (and the signup and login answers) return more

```json
{
  "id": "…",
  "email": "reader@example.com",
  "displayName": "Ada",
  "hasPassword": true,
  "canSetPassword": false,
  "providers": ["google"],
  "createdAt": "2026-11-19T…"
}
```

- `providers` lists the user's linked providers, sorted, from `user_identities`.
- `canSetPassword` (`true`/`false`) is added: true when the account has no password and this session logged in within the last 10 minutes. The page uses it to show the form or the "log in again" message.
- The output uses the shared `CamelModel`, like the rest of the API.
- Sign-up and login return the same fuller shape. Tests that compare their whole answer are updated to match.

### `PATCH /api/auth/me` with `{"displayName": "Ada"}`

- The name is trimmed; `""` or `null` clears it.
- Longer than 60 characters → 422.
- Answers with the updated user (same shape as `/me`).

### `POST /api/auth/change-password` with `{"currentPassword": "…", "newPassword": "…"}`

- `currentPassword` is required when the account has a password: missing or wrong → 400 "Your current password is wrong." It's ignored for accounts without a password.
- **Recent login for a first password.** An account without a password may set one only if this session's login token was issued within the last 10 minutes (its `iat`). Otherwise → 403 "For your safety, log in again with Google or Facebook, then set your password."
  - Why: without this, anyone holding a session (an unlocked shared computer, a stolen cookie) could add a lasting password that "Log out everywhere" doesn't remove. Without email switched on, the real owner couldn't reset it.
  - `SessionClaims` gains `issued_at`, read from the token's existing `iat`.
- `newPassword` follows the sign-up rule (10–128 characters, 422 otherwise).
- Counts against the existing per-IP login rate limit (429 when over).
- On success:
  - sets the new password and adds 1 to `token_version`, so every other device is logged out;
  - does **not** remove any Google or Facebook links;
  - sets a **fresh** session cookie on this response, so this browser stays logged in;
  - answers with the updated user.

### `POST /api/auth/logout-everywhere`

- Adds 1 to `token_version` (every session, this one included, stops working) and clears this browser's cookie.
- Answers 204.

### The shared password function

- `set_new_password(db, user, new_password, *, remove_unverified_links: bool)`.
- The switch is a required keyword, so every caller must decide:
  - the reset link: `True`;
  - the admin script: `True`;
  - change-password: `False`.

All new routes need a login (401 otherwise), and the existing CSRF Origin check covers the POST and PATCH routes.

## 5. Why change-password keeps Facebook links

- A reset by email proves inbox ownership, so it removes links that never proved it (social login spec, §5).
- Changing a password while logged in proves only that someone holds a session, possibly through that very Facebook link.
- Removing links there would lock genuine Facebook users out of Facebook login without protecting anyone.

## 6. Frontend

- **`components/ui/dropdown-menu.tsx`:** shadcn's dropdown menu. It's built on the already installed `radix-ui` package, so there's no new dependency.
- **`components/ConfirmDialog.tsx`:**
  - brought over from `feature/logout-confirm`;
  - extended with optional `open` and `onOpenChange`, so a menu item can open it after the menu closes (the trigger becomes optional);
  - `ConfirmDeleteDialog` keeps using it unchanged.
- **Menu → dialog pattern** (avoids a known Radix problem where the page stays unclickable after a dialog opened from a menu closes):
  - the menu item's `onSelect` only sets a "show the dialog" state;
  - the dialog is rendered outside the menu;
  - the account menu uses `modal={false}`.
- **`components/AccountMenu.tsx`:** the footer row and its menu. It replaces `ThemeToggle.tsx` and the logout row; `LogoutButton` from the logout branch is not brought over.
- **`pages/SettingsPage.tsx`:** the two sections, with forms in React Hook Form and Zod like the other forms. It's added to the router at `/settings` inside the logged-in routes.
- **`hooks/useAuth.ts`:**
  - `useUpdateProfile`, `useChangePassword` and `useLogoutEverywhere`;
  - each updates the cached current user;
  - `useLogoutEverywhere` uses the existing `useLeaveApp`.
- **`lib/apiTypes.ts`:** `User` gains `displayName`, `hasPassword`, `providers` and `createdAt`.
- **`lib/validation.ts`:** a `displayNameSchema` (max 60) and a `changePasswordSchema` (current optional, new 10–128, confirm must match).

## 7. Errors

| Situation | What people see |
|---|---|
| Display name over 60 characters | "Names can be up to 60 characters." under the field (checked before sending) |
| Wrong current password | "Your current password is wrong." above the Save button |
| Setting a first password long after logging in | "For your safety, log in again with Google or Facebook, then set your password." |
| New password too short or the two don't match | The existing sign-up messages under the fields |
| Too many tries | "Too many attempts. Please wait a few minutes and try again." |
| Session already ended elsewhere | The existing 401 handling: back to Log in |

## 8. Testing

**Backend (pytest):**
- `/me` returns the new fields, for a password account and for a Google-only account.
- `PATCH /me`: sets a name, trims it, clears it with `""`; 61 characters → 422; needs a login.
- `change-password`:
  - the right current password works, this client stays logged in, and another client with the old cookie gets 401;
  - a wrong current password → 400 and the password is unchanged;
  - a password-less account with a fresh login sets one without a current password and can then log in with it;
  - a password-less account whose login is older than 10 minutes → 403, and no password is set;
  - `/me` reports `canSetPassword` true for a fresh password-less session, and false for an old one or for a password account;
  - unverified identities are **kept**;
  - needs a login.
- `logout-everywhere`: afterwards `/me` → 401, for this client and another one.
- The existing reset and admin tests still pass, and still remove unverified links.

**Frontend (Vitest):**
- `AccountMenu` shows the name (or email) and its initial; Log out asks first, Cancel keeps you logged in (and the page is still clickable afterwards), and confirming logs out.
- `SettingsPage`:
  - shows "Set a password" with no current-password field when `canSetPassword` is true;
  - shows the "log in again" message when the account has no password and `canSetPassword` is false;
  - shows "Change password" with the current-password field for a password account.
- Saving a display name sends the trimmed name.

**By hand:** the walkthrough of the menu, the settings page, and a password change seen from two browsers.

## 9. Branches

- This work lives on `feature/account-settings`, started from `feature/social-login`. The Google login PR is merged first.
- The `ConfirmDialog` commit is brought over from `feature/logout-confirm`, and that branch is then deleted (it never had a PR).

## 10. Out of scope

- Profile pictures.
- Changing the email address.
- Deleting the account.
- Linking or unlinking Google or Facebook from the settings page.
- Email verification for sign-ups.
