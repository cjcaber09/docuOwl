import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings

SESSION_LIFETIME = timedelta(days=7)
ALGORITHM = "HS256"


@dataclass(frozen=True)
class SessionClaims:
    """What a valid login token tells us: who it is, and which login 'generation' it belongs to."""

    user_id: uuid.UUID
    token_version: int
    issued_at: datetime


def create_session_token(user_id: uuid.UUID, token_version: int, now: datetime | None = None) -> str:
    issued_at = now or datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "ver": token_version,
        "iat": issued_at,
        "exp": issued_at + SESSION_LIFETIME,
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm=ALGORITHM)


def read_session_token(token: str) -> SessionClaims | None:
    """The claims if the token is genuine and not expired, otherwise None."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
        return SessionClaims(
            user_id=uuid.UUID(payload["sub"]),
            token_version=int(payload["ver"]),
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
        )
    except jwt.InvalidTokenError, KeyError, ValueError:
        return None


OAUTH_STATE_LIFETIME = timedelta(minutes=10)
# A different audience from login tokens: PyJWT then refuses each kind of token in the other's place.
OAUTH_AUDIENCE = "owl-oauth"


@dataclass(frozen=True)
class OAuthState:
    """What the browser carries between "Continue with Google" and Google sending it back."""

    provider: str
    state: str
    code_verifier: str


def create_oauth_state_token(value: OAuthState, now: datetime | None = None) -> str:
    issued_at = now or datetime.now(UTC)
    payload = {
        "aud": OAUTH_AUDIENCE,
        "provider": value.provider,
        "state": value.state,
        "verifier": value.code_verifier,
        "iat": issued_at,
        "exp": issued_at + OAUTH_STATE_LIFETIME,
    }
    return jwt.encode(payload, get_settings().jwt_secret, algorithm=ALGORITHM)


def read_oauth_state_token(token: str) -> OAuthState | None:
    """The saved state if the token is genuine, meant for OAuth and not expired, otherwise None."""
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM], audience=OAUTH_AUDIENCE)
        return OAuthState(provider=payload["provider"], state=payload["state"], code_verifier=payload["verifier"])
    except jwt.InvalidTokenError, KeyError:
        return None
