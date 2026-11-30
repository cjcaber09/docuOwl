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
