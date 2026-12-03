import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.auth.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.schemas import CamelModel


def normalize_email(value: str) -> str:
    return value.strip().lower()


class Credentials(BaseModel):
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def clean_email(cls, value: object) -> object:
        return normalize_email(value) if isinstance(value, str) else value


class SignupRequest(Credentials):
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class LoginRequest(Credentials):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class UserOut(CamelModel):
    """What the frontend may see about a user. Never the password hash."""

    id: uuid.UUID
    email: str
    display_name: str | None
    has_password: bool
    can_set_password: bool
    providers: list[str]
    created_at: datetime


class ForgotPasswordRequest(Credentials):
    pass


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class ProfileUpdate(CamelModel):
    display_name: str | None = Field(default=None, max_length=60)

    @field_validator("display_name", mode="before")
    @classmethod
    def blank_means_no_name(cls, value: object) -> object:
        # Trimmed first, so the 60-character limit counts only real characters; "" clears the name.
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class ChangePasswordRequest(CamelModel):
    # Required when the account already has a password; ignored when it doesn't.
    current_password: str | None = Field(default=None, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
