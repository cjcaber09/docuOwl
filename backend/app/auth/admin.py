from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password
from app.auth.schemas import normalize_email
from app.models import User, UserIdentity


class UnknownUserError(LookupError):
    """No account has that email."""


def set_new_password(db: Session, user: User, new_password: str, *, remove_unverified_links: bool) -> None:
    """Changes the password and logs the user out on every device. The caller commits.

    remove_unverified_links: True when the change proves who owns the email (a reset link sent to the
    inbox, or the admin acting for the owner). Google or Facebook links that came from an unverified
    email are then removed, so they can't keep access. False when the person is simply logged in,
    which proves nothing about the email (and they may be logged in through that very link).
    """
    user.password_hash = hash_password(new_password)
    user.token_version += 1
    if remove_unverified_links:
        db.execute(delete(UserIdentity).where(UserIdentity.user_id == user.id, UserIdentity.email_verified.is_(False)))


def reset_password(session: Session, email: str, new_password: str) -> None:
    """Set a new password and log the user out on every device."""
    if not MIN_PASSWORD_LENGTH <= len(new_password) <= MAX_PASSWORD_LENGTH:
        raise ValueError(f"Passwords must be {MIN_PASSWORD_LENGTH}–{MAX_PASSWORD_LENGTH} characters.")
    user = session.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None:
        raise UnknownUserError(f"No account with the email {email.strip()}.")
    set_new_password(session, user, new_password, remove_unverified_links=True)
    session.commit()
