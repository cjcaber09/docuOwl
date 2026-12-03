"""Password reset by email: a single-use link that expires after 30 minutes. Only a hash of the token is stored."""

import hashlib
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.admin import set_new_password
from app.auth.email import EmailError, EmailSender
from app.models import PasswordReset, User

logger = logging.getLogger("owl.auth")

RESET_LIFETIME = timedelta(minutes=30)
SENT_MESSAGE = "If that email has an account, we sent a link. It expires in 30 minutes."
INVALID_LINK = "This reset link is invalid or has expired."
SUBJECT = "Reset your Owl password"


@dataclass
class ResetEmail:
    to: str
    subject: str
    text: str


def hash_token(token: str) -> str:
    # The database only ever sees this hash, so a leaked table can't be used to reset passwords.
    return hashlib.sha256(token.encode()).hexdigest()


def reset_email_text(link: str) -> str:
    return (
        "Someone asked to reset the password for your Owl account.\n\n"
        "Set a new password here (the link works once and expires in 30 minutes):\n"
        f"{link}\n\n"
        "If this wasn't you, ignore this email. Your password stays the same.\n"
    )


def create_reset_email(db: Session, email: str, frontend_url: str) -> ResetEmail | None:
    """Saves a new reset token and returns the email to send, or None when no account has that email."""
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        return None
    token = secrets.token_urlsafe(32)
    db.add(PasswordReset(user_id=user.id, token_hash=hash_token(token), expires_at=datetime.now(UTC) + RESET_LIFETIME))
    db.commit()
    # Built from the FRONTEND_URL setting, never from the request, so nobody can point the link elsewhere.
    return ResetEmail(
        to=user.email, subject=SUBJECT, text=reset_email_text(f"{frontend_url}/reset-password?token={token}")
    )


def send_reset_email(sender: EmailSender, email: ResetEmail) -> None:
    """Runs after the response is sent. A failure is only logged: the answer must not reveal anything."""
    try:
        sender.send(email.to, email.subject, email.text)
    except EmailError:
        logger.exception("Sending a password reset email failed")


def complete_reset(db: Session, token: str, new_password: str) -> bool:
    """Sets the new password if the link is valid. Every unused link of that user stops working."""
    now = datetime.now(UTC)
    reset = db.scalar(
        select(PasswordReset)
        .where(
            PasswordReset.token_hash == hash_token(token),
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > now,
        )
        .with_for_update()  # two clicks at the same moment can't both use the link
    )
    if reset is None:
        return False
    user = db.get(User, reset.user_id)
    set_new_password(db, user, new_password, remove_unverified_links=True)
    db.execute(
        update(PasswordReset)
        .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
        .values(used_at=now)
    )
    db.commit()
    return True
