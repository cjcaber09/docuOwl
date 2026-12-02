import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update

from app.auth.reset import INVALID_LINK, SENT_MESSAGE
from app.models import PasswordReset, User, UserIdentity
from tests.helpers import sign_up

NEW_PASSWORD = "a brand new password"


def forgot(client, email="reader@example.com"):
    return client.post("/api/auth/forgot-password", json={"email": email})


def reset(client, token, password=NEW_PASSWORD):
    return client.post("/api/auth/reset-password", json={"token": token, "password": password})


def token_from(sent_email: dict[str, str]) -> str:
    return re.search(r"reset-password\?token=(\S+)", sent_email["text"]).group(1)


def test_known_email_gets_a_link(client, fake_email):
    sign_up(client)

    response = forgot(client, " Reader@Example.com ")

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}
    [sent] = fake_email.sent
    assert sent["to"] == "reader@example.com"
    assert "http://localhost:5173/reset-password?token=" in sent["text"]


def test_unknown_email_gets_the_same_answer_and_no_email(client, fake_email):
    response = forgot(client, "nobody@example.com")

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}
    assert fake_email.sent == []


def test_link_works_once(client, fake_email):
    sign_up(client)
    forgot(client)
    token = token_from(fake_email.sent[0])

    assert reset(client, token).status_code == 204

    login = client.post("/api/auth/login", json={"email": "reader@example.com", "password": NEW_PASSWORD})
    assert login.status_code == 200
    again = reset(client, token, "another new password")
    assert again.status_code == 400
    assert again.json() == {"detail": INVALID_LINK}


def test_expired_link_is_refused(client, fake_email, db):
    sign_up(client)
    forgot(client)
    db.execute(update(PasswordReset).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.commit()

    assert reset(client, token_from(fake_email.sent[0])).status_code == 400


def test_unknown_token_is_refused(client, fake_email):
    assert reset(client, "not-a-real-token").status_code == 400


def test_using_one_link_cancels_the_others(client, fake_email):
    sign_up(client)
    forgot(client)
    forgot(client)
    first, second = (token_from(sent) for sent in fake_email.sent)

    assert reset(client, second).status_code == 204

    assert reset(client, first, "another new password").status_code == 400


def test_reset_logs_out_every_device(client, fake_email):
    sign_up(client)  # this browser is now logged in
    forgot(client)

    reset(client, token_from(fake_email.sent[0]))

    assert client.get("/api/auth/me").status_code == 401


def test_short_new_password_is_refused(client, fake_email):
    sign_up(client)
    forgot(client)

    assert reset(client, token_from(fake_email.sent[0]), "short").status_code == 422


def test_too_many_requests_for_one_email(client, fake_email):
    for _ in range(3):
        assert forgot(client).status_code == 202

    assert forgot(client).status_code == 429


def test_email_trouble_still_gives_the_same_answer(client, fake_email):
    sign_up(client)
    fake_email.fail = True

    response = forgot(client)

    assert response.status_code == 202
    assert response.json() == {"message": SENT_MESSAGE}


def test_reset_is_off_without_email(client):
    assert forgot(client).status_code == 404
    assert reset(client, "anything").status_code == 404


def test_reset_link_removes_unverified_links(client, fake_email, db):
    sign_up(client)
    user = db.scalar(select(User))
    db.add(UserIdentity(user_id=user.id, provider="facebook", provider_user_id="fb1", email_verified=False))
    db.commit()
    forgot(client)

    reset(client, token_from(fake_email.sent[0]))

    assert db.scalars(select(UserIdentity)).all() == []
