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
