"""Which Owl user a Google or Facebook profile is: an existing link, a verified email match, or someone new."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.oauth import OAuthProfile
from app.auth.schemas import normalize_email
from app.models import User, UserIdentity


class SocialLoginRefused(Exception):
    """The login can't go ahead. `code` is what the login page shows a message for."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def log_in_with_profile(db: Session, provider: str, profile: OAuthProfile) -> User:
    # 1. This provider account is already linked: it is that user, whatever its email says today.
    identity = db.scalar(
        select(UserIdentity).where(
            UserIdentity.provider == provider, UserIdentity.provider_user_id == profile.provider_user_id
        )
    )
    if identity is not None:
        return db.get(User, identity.user_id)

    # 2. Without an email there's nothing to match or create an account with.
    if not profile.email:
        raise SocialLoginRefused("no_email")

    # 3. An account with this email exists: link only when the provider confirmed the email.
    email = normalize_email(profile.email)
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and not profile.email_verified:
        raise SocialLoginRefused("use_password")

    # 4. Someone new: an account without a password.
    if user is None:
        user = User(email=email)
        db.add(user)
        db.flush()  # gives the user an id now; a duplicate email arriving at the same moment fails here
    db.add(
        UserIdentity(
            user_id=user.id,
            provider=provider,
            provider_user_id=profile.provider_user_id,
            email_verified=profile.email_verified,
        )
    )
    db.commit()
    return user
