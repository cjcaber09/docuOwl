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
    assert (
        code_challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
    )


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
    transport = answering(
        {"https://oauth2.googleapis.com/token": httpx.Response(400, json={"error": "invalid_grant"})}, []
    )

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
            "https://graph.facebook.com/v21.0/oauth/access_token": httpx.Response(
                200, json={"access_token": "fb-token"}
            ),
            "https://graph.facebook.com/v21.0/me": httpx.Response(200, json={"id": "fb-9"}),  # no email shared
        },
        seen,
    )

    profile = FacebookProvider("app-1", "secret", transport=transport).fetch_profile("code-1", "unused", REDIRECT)

    assert profile == OAuthProfile(provider_user_id="fb-9", email=None, email_verified=False)
    me = query(str(seen[1].url))
    assert me["fields"] == "id,email"
    assert me["appsecret_proof"] == hmac.new(b"secret", b"fb-token", hashlib.sha256).hexdigest()
