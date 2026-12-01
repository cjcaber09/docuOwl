from urllib.parse import parse_qs, urlparse

from sqlalchemy.exc import IntegrityError

from app.auth import social_routes
from app.auth.oauth import OAuthProfile, code_challenge
from tests.helpers import sign_up

LOGIN = "http://localhost:5173/login?error="


def start(client):
    """Clicks "Continue with Google" and returns the redirect and what Owl sent to Google."""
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
    code, verifier, _redirect_uri = fake_google.exchanges[0]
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
