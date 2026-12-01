import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.auth.tokens import (
    OAuthState,
    create_oauth_state_token,
    create_session_token,
    read_oauth_state_token,
    read_session_token,
)


def test_token_round_trip():
    user_id = uuid.uuid4()

    claims = read_session_token(create_session_token(user_id, token_version=3))

    assert claims is not None
    assert claims.user_id == user_id
    assert claims.token_version == 3


def test_expired_token_is_rejected():
    eight_days_ago = datetime.now(UTC) - timedelta(days=8)

    assert read_session_token(create_session_token(uuid.uuid4(), 0, now=eight_days_ago)) is None


def test_tampered_token_is_rejected():
    token = create_session_token(uuid.uuid4(), 0)
    tampered = token[:-2] + ("aa" if not token.endswith("aa") else "bb")

    assert read_session_token(tampered) is None


def test_token_signed_with_another_secret_is_rejected():
    forged = jwt.encode({"sub": str(uuid.uuid4()), "ver": 0}, "some-other-secret-" * 4, algorithm="HS256")

    assert read_session_token(forged) is None


STATE = OAuthState(provider="google", state="state-1", code_verifier="verifier-1")


def test_oauth_state_round_trips():
    assert read_oauth_state_token(create_oauth_state_token(STATE)) == STATE


def test_oauth_state_expires_after_ten_minutes():
    old = create_oauth_state_token(STATE, now=datetime.now(UTC) - timedelta(minutes=11))

    assert read_oauth_state_token(old) is None


def test_oauth_state_is_never_a_login_token():
    assert read_session_token(create_oauth_state_token(STATE)) is None


def test_a_login_token_is_never_an_oauth_state():
    assert read_oauth_state_token(create_session_token(uuid.uuid4(), 0)) is None
