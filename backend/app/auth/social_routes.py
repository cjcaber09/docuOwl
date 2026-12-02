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
    response = RedirectResponse(
        f"{get_settings().frontend_url}/login?error={code}", status_code=status.HTTP_303_SEE_OTHER
    )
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
