from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.account import can_set_password, user_out
from app.auth.admin import set_new_password
from app.auth.dependencies import SESSION_COOKIE, CurrentLogin, DbSession
from app.auth.email import EmailSender, get_email_sender
from app.auth.passwords import DUMMY_HASH, hash_password, verify_password
from app.auth.rate_limit import forgot_by_email, forgot_by_ip, login_by_email, login_by_ip, signup_by_ip
from app.auth.reset import INVALID_LINK, SENT_MESSAGE, complete_reset, create_reset_email, send_reset_email
from app.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdate,
    ResetPasswordRequest,
    SignupRequest,
    UserOut,
)
from app.auth.tokens import SESSION_LIFETIME, create_session_token
from app.config import get_settings
from app.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])

WRONG_CURRENT_PASSWORD = "Your current password is wrong."
LOG_IN_AGAIN = "For your safety, log in again with Google or Facebook, then set your password."

EmailSenderDep = Annotated[EmailSender | None, Depends(get_email_sender)]


def email_must_be_on(sender: EmailSender | None) -> EmailSender:
    # With email off, the reset endpoints don't exist, just like any unknown address.
    if sender is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return sender


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def too_many_attempts() -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Please wait a few minutes and try again."
    )


def set_session_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, user.token_version),
        max_age=int(SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, request: Request, response: Response, db: DbSession) -> UserOut:
    if not signup_by_ip.allow(client_ip(request)):
        raise too_many_attempts()
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    set_session_cookie(response, user)
    return user_out(db, user)


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: DbSession) -> UserOut:
    if not (login_by_ip.allow(client_ip(request)) and login_by_email.allow(body.email)):
        raise too_many_attempts()
    user = db.scalar(select(User).where(User.email == body.email))
    # Always check a hash (the dummy one when there's no user or no password), so every case takes the same time.
    stored_hash = user.password_hash if user and user.password_hash else DUMMY_HASH
    password_ok = verify_password(body.password, stored_hash)
    if user is None or user.password_hash is None or not password_ok:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    set_session_cookie(response, user)
    return user_out(db, user)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=get_settings().cookie_secure, samesite="lax")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    clear_session_cookie(response)


@router.post("/logout-everywhere", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(response: Response, login: CurrentLogin, db: DbSession) -> None:
    # Every login cookie carries the version it was made with; bumping it ends them all, this one too.
    login.user.token_version += 1
    db.commit()
    clear_session_cookie(response)


@router.get("/me")
def me(login: CurrentLogin, db: DbSession) -> UserOut:
    return user_out(db, login.user, login.issued_at)


@router.patch("/me")
def update_me(body: ProfileUpdate, login: CurrentLogin, db: DbSession) -> UserOut:
    login.user.display_name = body.display_name
    db.commit()
    return user_out(db, login.user, login.issued_at)


@router.post("/change-password")
def change_password(
    body: ChangePasswordRequest, request: Request, response: Response, login: CurrentLogin, db: DbSession
) -> UserOut:
    if not login_by_ip.allow(client_ip(request)):
        raise too_many_attempts()
    user = login.user
    if user.password_hash is None:
        # A first password: only soon after logging in (see app.auth.account.RECENT_LOGIN).
        if not can_set_password(user, login.issued_at):
            raise HTTPException(status.HTTP_403_FORBIDDEN, LOG_IN_AGAIN)
    elif not (body.current_password and verify_password(body.current_password, user.password_hash)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, WRONG_CURRENT_PASSWORD)
    # Being logged in proves nothing about who owns the email, so Google/Facebook links stay.
    set_new_password(db, user, body.new_password, remove_unverified_links=False)
    db.commit()
    # Every other device is now logged out; this browser gets a fresh cookie with the new version.
    set_session_cookie(response, user)
    return user_out(db, user, datetime.now(UTC))


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(
    body: ForgotPasswordRequest, request: Request, db: DbSession, sender: EmailSenderDep, background: BackgroundTasks
) -> dict[str, str]:
    sender = email_must_be_on(sender)
    if not (forgot_by_ip.allow(client_ip(request)) and forgot_by_email.allow(body.email)):
        raise too_many_attempts()
    email = create_reset_email(db, body.email, get_settings().frontend_url)
    if email is not None:
        # Sent after the response, so known and unknown emails answer equally fast.
        background.add_task(send_reset_email, sender, email)
    return {"message": SENT_MESSAGE}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password_with_link(body: ResetPasswordRequest, db: DbSession, sender: EmailSenderDep) -> None:
    email_must_be_on(sender)
    if not complete_reset(db, body.token, body.password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, INVALID_LINK)
