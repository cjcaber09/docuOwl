from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.auth.tokens import create_session_token
from app.config import get_settings
from app.main import app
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
    assert response.json() == {
        "detail": "For your safety, log in again with Google or Facebook, then set your password."
    }
    db.refresh(user)
    assert user.password_hash is None


def test_setting_a_password_keeps_unverified_links(client, db):
    log_in_as(client, google_user(db, provider="facebook", email_verified=False))

    change_password(client, None)

    assert [identity.provider for identity in db.scalars(select(UserIdentity))] == ["facebook"]


def test_changing_the_password_needs_a_login(client):
    assert change_password(client, PASSWORD).status_code == 401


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
