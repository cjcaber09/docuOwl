import pytest
from sqlalchemy import select

from app.auth.oauth import OAuthProfile
from app.auth.passwords import hash_password
from app.auth.social import SocialLoginRefused, log_in_with_profile
from app.models import User, UserIdentity


def identities(db):
    return db.scalars(select(UserIdentity)).all()


def test_a_returning_identity_logs_in_as_its_user(db):
    user = User(email="reader@example.com")
    db.add(user)
    db.commit()
    db.add(UserIdentity(user_id=user.id, provider="google", provider_user_id="g1", email_verified=True))
    db.commit()

    # Even if the email at Google changed meanwhile.
    logged_in = log_in_with_profile(db, "google", OAuthProfile("g1", "new@example.com", True))

    assert logged_in.id == user.id


def test_a_new_profile_without_email_is_refused(db):
    with pytest.raises(SocialLoginRefused) as refusal:
        log_in_with_profile(db, "facebook", OAuthProfile("fb1", None, False))

    assert refusal.value.code == "no_email"


def test_a_verified_email_links_to_the_existing_account(db):
    user = User(email="reader@example.com", password_hash=hash_password("old password 123"))
    db.add(user)
    db.commit()

    logged_in = log_in_with_profile(db, "google", OAuthProfile("g1", " Reader@Example.com ", True))

    assert logged_in.id == user.id
    assert logged_in.password_hash is not None  # the password still works
    assert [(i.provider, i.email_verified) for i in identities(db)] == [("google", True)]


def test_an_unverified_email_matching_an_account_must_use_the_password(db):
    db.add(User(email="reader@example.com", password_hash=hash_password("old password 123")))
    db.commit()

    with pytest.raises(SocialLoginRefused) as refusal:
        log_in_with_profile(db, "facebook", OAuthProfile("fb1", "reader@example.com", False))

    assert refusal.value.code == "use_password"
    assert identities(db) == []


def test_a_new_profile_creates_a_user_without_a_password(db):
    user = log_in_with_profile(db, "facebook", OAuthProfile("fb1", "New@Example.com", False))

    assert user.email == "new@example.com"
    assert user.password_hash is None
    assert [(i.provider, i.provider_user_id, i.email_verified) for i in identities(db)] == [("facebook", "fb1", False)]
