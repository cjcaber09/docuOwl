import pytest
from sqlalchemy import select

from app.auth.admin import UnknownUserError, reset_password
from app.auth.passwords import hash_password, verify_password
from app.models import User, UserIdentity


def make_user(db):
    user = User(email="reader@example.com", password_hash=hash_password("old password 123"))
    db.add(user)
    db.commit()
    return user


def test_reset_changes_the_password_and_logs_out_everywhere(db):
    user = make_user(db)
    old_version = user.token_version

    reset_password(db, "  Reader@Example.com ", "new password 456")

    db.refresh(user)
    assert verify_password("new password 456", user.password_hash)
    assert user.token_version == old_version + 1


def test_reset_for_an_unknown_email_fails(db):
    with pytest.raises(UnknownUserError):
        reset_password(db, "nobody@example.com", "new password 456")


def test_reset_rejects_a_short_password(db):
    make_user(db)

    with pytest.raises(ValueError):
        reset_password(db, "reader@example.com", "short")


def test_new_password_removes_unverified_links_and_keeps_verified_ones(db):
    user = make_user(db)
    db.add_all(
        [
            UserIdentity(user_id=user.id, provider="facebook", provider_user_id="fb1", email_verified=False),
            UserIdentity(user_id=user.id, provider="google", provider_user_id="g1", email_verified=True),
        ]
    )
    db.commit()

    reset_password(db, "reader@example.com", "new password 456")

    assert [identity.provider for identity in db.scalars(select(UserIdentity))] == ["google"]
