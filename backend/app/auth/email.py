"""Sends email through Resend's HTTP API (https://resend.com/docs/api-reference/emails/send-email).

HTTPS instead of SMTP: hosting providers often block outgoing SMTP, never HTTPS.
Optional: get_email_sender() returns None unless RESEND_API_KEY and EMAIL_FROM are set.
"""

from functools import lru_cache
from typing import Protocol

import httpx

from app.config import get_settings

RESEND_URL = "https://api.resend.com/emails"


class EmailError(Exception):
    """The email couldn't be sent. Details are for the server log only."""


class EmailSender(Protocol):
    def send(self, to: str, subject: str, text: str) -> None: ...


class ResendEmailSender:
    def __init__(self, api_key: str, sender: str, transport: httpx.BaseTransport | None = None) -> None:
        self._sender = sender
        self._client = httpx.Client(headers={"Authorization": f"Bearer {api_key}"}, timeout=15, transport=transport)

    def send(self, to: str, subject: str, text: str) -> None:
        body = {"from": self._sender, "to": [to], "subject": subject, "text": text}
        try:
            response = self._client.post(RESEND_URL, json=body)
        except httpx.TransportError as error:
            raise EmailError(f"Resend network error: {error}") from error
        if response.status_code != 200:
            raise EmailError(f"Resend answered HTTP {response.status_code}: {response.text[:200]}")


@lru_cache
def get_email_sender() -> EmailSender | None:
    """One shared sender for the whole app, or None when email is off. Tests replace it with a fake."""
    settings = get_settings()
    return ResendEmailSender(settings.resend_api_key, settings.email_from) if settings.email_enabled else None
