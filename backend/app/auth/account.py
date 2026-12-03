"""The account as the frontend sees it, and whether a first password may be set now."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.schemas import UserOut
from app.models import User, UserIdentity

# A first password may only be set this soon after logging in. Otherwise anyone holding a session
# (an unlocked shared computer, a stolen cookie) could add a lasting way in.
RECENT_LOGIN = timedelta(minutes=10)


def can_set_password(user: User, issued_at: datetime | None, now: datetime | None = None) -> bool:
    if user.password_hash is not None or issued_at is None:
        return False
    return (now or datetime.now(UTC)) - issued_at <= RECENT_LOGIN


def user_out(db: Session, user: User, issued_at: datetime | None = None) -> UserOut:
    providers = sorted(db.scalars(select(UserIdentity.provider).where(UserIdentity.user_id == user.id)))
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        has_password=user.password_hash is not None,
        can_set_password=can_set_password(user, issued_at),
        providers=providers,
        created_at=user.created_at,
    )
