from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

STORAGE_SETTINGS = ("storage_bucket", "storage_endpoint", "storage_region", "storage_access_key", "storage_secret_key")
EMAIL_SETTINGS = ("resend_api_key", "email_from")
GOOGLE_SETTINGS = ("google_client_id", "google_client_secret")
FACEBOOK_SETTINGS = ("facebook_app_id", "facebook_app_secret")
# Each optional feature is on when all of its settings are set, and off when none are.
OPTIONAL_FEATURES = {
    "storage": STORAGE_SETTINGS,
    "email": EMAIL_SETTINGS,
    "Google login": GOOGLE_SETTINGS,
    "Facebook login": FACEBOOK_SETTINGS,
}


class Settings(BaseSettings):
    """Every setting Owl needs, read from environment variables or the .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # Signs login tokens. Anyone who knows it could forge a login, so it is long, random and secret.
    jwt_secret: str = Field(min_length=32)
    # Where the frontend runs. Used for the CSRF check and to decide if cookies need HTTPS.
    frontend_url: str = "http://localhost:5173"
    # Voyage AI turns text into embeddings (lists of numbers) so Owl can search by meaning.
    voyage_api_key: str = Field(min_length=1)
    embedding_model: str = "voyage-4"
    # Upload limits.
    max_upload_mb: int = Field(default=20, gt=0)
    max_pdf_pages: int = Field(default=500, gt=0)
    max_documents_per_user: int = Field(default=50, gt=0)
    # "claude" writes real answers (paid). "demo" quotes the best-matching passage instead (free, for building).
    chat_model: Literal["claude", "demo"] = "claude"
    # Needed only when chat_model is "claude". Create a key at https://platform.claude.com/
    anthropic_api_key: str = ""
    max_questions_per_day: int = Field(default=100, gt=0)
    # Optional: keep original files in an S3-compatible bucket (Supabase Storage) for downloads. All five, or none.
    storage_bucket: str = ""
    storage_endpoint: str = ""
    storage_region: str = ""
    storage_access_key: str = ""
    storage_secret_key: str = ""
    # Optional: password reset emails through Resend (https://resend.com). Both, or neither.
    resend_api_key: str = ""
    email_from: str = ""
    # Optional: "Continue with Google" (Google Cloud Console → Credentials → OAuth client ID). Both, or neither.
    google_client_id: str = ""
    google_client_secret: str = ""
    # Optional: "Continue with Facebook" (Meta for Developers → your app → App settings → Basic). Both, or neither.
    facebook_app_id: str = ""
    facebook_app_secret: str = ""

    @field_validator("database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str) -> str:
        # Supabase gives "postgresql://..."; SQLAlchemy needs to know which driver to use.
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    @field_validator("frontend_url")
    @classmethod
    def remove_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def claude_needs_a_key(self) -> "Settings":
        if self.chat_model == "claude" and not self.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required unless CHAT_MODEL=demo.")
        return self

    @model_validator(mode="after")
    def optional_features_are_complete(self) -> "Settings":
        # Half a feature is almost always a typo in .env, so say exactly what's missing.
        for feature, names in OPTIONAL_FEATURES.items():
            missing = [name.upper() for name in names if not getattr(self, name)]
            if 0 < len(missing) < len(names):
                raise ValueError(f"Set all {feature} settings or none. Missing: {', '.join(missing)}.")
        return self

    def _all_set(self, names: tuple[str, ...]) -> bool:
        return all(getattr(self, name) for name in names)

    @property
    def storage_enabled(self) -> bool:
        return self._all_set(STORAGE_SETTINGS)

    @property
    def email_enabled(self) -> bool:
        return self._all_set(EMAIL_SETTINGS)

    @property
    def google_enabled(self) -> bool:
        return self._all_set(GOOGLE_SETTINGS)

    @property
    def facebook_enabled(self) -> bool:
        return self._all_set(FACEBOOK_SETTINGS)

    @property
    def cookie_secure(self) -> bool:
        return self.frontend_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
