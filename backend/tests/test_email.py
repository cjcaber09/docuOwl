import json

import httpx
import pytest

from app.auth.email import EmailError, ResendEmailSender


def sender_answering(status_code: int, seen: list[httpx.Request]) -> ResendEmailSender:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status_code, json={"id": "email-1"})

    return ResendEmailSender("re_test", "Owl <onboarding@resend.dev>", transport=httpx.MockTransport(handler))


def test_resend_receives_the_message():
    seen: list[httpx.Request] = []

    sender_answering(200, seen).send("reader@example.com", "Reset your Owl password", "The link")

    [request] = seen
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == "Bearer re_test"
    assert json.loads(request.content) == {
        "from": "Owl <onboarding@resend.dev>",
        "to": ["reader@example.com"],
        "subject": "Reset your Owl password",
        "text": "The link",
    }


def test_a_refused_email_is_an_error():
    with pytest.raises(EmailError, match="HTTP 422"):
        sender_answering(422, []).send("reader@example.com", "Subject", "Text")
