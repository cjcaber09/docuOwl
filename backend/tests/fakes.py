"""Stand-ins for paid services, so tests need no network and cost nothing."""

from urllib.parse import urlencode

import anthropic

from app.auth.email import EmailError
from app.auth.oauth import OAuthError, OAuthProfile
from app.chat.claude import AnswerEnd, CitedPassage, TextChunk
from app.documents.embeddings import EmbeddingError
from app.documents.storage import StoredFileMissing
from app.models import EMBEDDING_DIMENSIONS


class FakeEmbedder:
    model = "fake-embedder"

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []
        self.fail = False

    def embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        self.calls.append((list(texts), input_type))
        if self.fail:
            raise EmbeddingError("Voyage embedding failed: HTTP 503")
        return [[0.0] * (EMBEDDING_DIMENSIONS - 1) + [1.0] for _ in texts]


class FakeChatModel:
    """Stands in for Claude: a scripted answer that cites passage 0, and recorded calls."""

    def __init__(self) -> None:
        self.answer_events = [
            TextChunk("Refunds take "),
            TextChunk("30 days."),
            CitedPassage(0, "Within 30 days."),
            AnswerEnd(refused=False),
        ]
        self.fail_midway = False
        self.title = "Refund policy"
        self.rewrites: list[str] = []
        self.answer_calls: list[tuple[list[dict[str, str]], list, str]] = []

    def stream_answer(self, history, passages, question):
        self.answer_calls.append((history, passages, question))
        for event in self.answer_events:
            if self.fail_midway and isinstance(event, AnswerEnd):
                raise anthropic.APIConnectionError(request=None)
            yield event

    def rewrite_question(self, history, question):
        self.rewrites.append(question)
        return f"standalone: {question}"

    def make_title(self, question, answer):
        return self.title


class FakeFileStore:
    """Stands in for the bucket: files kept in a dict."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.fail_saves = False
        self.reachable = True

    def check(self) -> None:
        if not self.reachable:
            raise ConnectionError("bucket unreachable")

    def save(self, key, path) -> None:
        if self.fail_saves:
            raise ConnectionError("bucket unreachable")
        self.files[key] = path.read_bytes()

    def open(self, key):
        if key not in self.files:
            raise StoredFileMissing(key)
        return iter([self.files[key]])

    def delete(self, key) -> None:
        self.files.pop(key, None)

    def list_keys(self, prefix) -> list[str]:
        return sorted(key for key in self.files if key.startswith(prefix))


class FakeEmailSender:
    """Stands in for Resend: remembers every email instead of sending it."""

    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []
        self.fail = False

    def send(self, to: str, subject: str, text: str) -> None:
        if self.fail:
            raise EmailError("Resend answered HTTP 500")
        self.sent.append({"to": to, "subject": subject, "text": text})


class FakeOAuthProvider:
    """Stands in for Google: a scripted profile, and the codes it was asked about."""

    def __init__(self, name: str = "google") -> None:
        self.name = name
        self.profile = OAuthProfile(provider_user_id="g-1", email="reader@example.com", email_verified=True)
        self.fail = False
        self.exchanges: list[tuple[str, str, str]] = []

    def authorize_url(self, state, code_challenge, redirect_uri):
        params = {"state": state, "code_challenge": code_challenge, "redirect_uri": redirect_uri}
        return f"https://provider.example/auth?{urlencode(params)}"

    def fetch_profile(self, code, code_verifier, redirect_uri):
        self.exchanges.append((code, code_verifier, redirect_uri))
        if self.fail:
            raise OAuthError("provider down")
        return self.profile
