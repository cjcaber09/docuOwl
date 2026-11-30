from sqlalchemy import select

from app.models import Document
from tests.helpers import sign_up, upload

NOTES = b"# Refunds\nWithin 30 days."


def only_document(db) -> Document:
    db.expire_all()  # read what the request saved, not an old copy
    return db.scalar(select(Document))


def test_upload_keeps_a_copy_of_the_original(client, fake_embedder, fake_file_store, db):
    sign_up(client)

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "ready"
    assert document.storage_key == f"users/{document.user_id}/{document.id}"
    assert fake_file_store.files == {document.storage_key: NOTES}
    assert client.get("/api/documents").json()[0]["downloadable"] is True


def test_failed_processing_removes_the_copy(client, fake_embedder, fake_file_store, db):
    sign_up(client)
    fake_embedder.fail = True

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "failed"
    assert document.storage_key is None
    assert fake_file_store.files == {}


def test_storage_trouble_still_makes_the_document_ready(client, fake_embedder, fake_file_store, db):
    sign_up(client)
    fake_file_store.fail_saves = True

    upload(client, "notes.md", NOTES)

    document = only_document(db)
    assert document.status == "ready"
    assert document.storage_key is None
    assert client.get("/api/documents").json()[0]["downloadable"] is False


def test_delete_removes_the_copy(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    assert client.delete(f"/api/documents/{document_id}").status_code == 204

    assert fake_file_store.files == {}


def test_owner_can_download_the_original(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    response = client.get(f"/api/documents/{document_id}/download")

    assert response.status_code == 200
    assert response.content == NOTES
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.headers["content-disposition"] == "attachment; filename*=UTF-8''notes.md"


def test_other_users_cannot_download(client, fake_embedder, fake_file_store):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]
    client.cookies.clear()
    sign_up(client, "b@example.com")

    assert client.get(f"/api/documents/{document_id}/download").status_code == 404


def test_document_without_a_copy_cannot_be_downloaded(client, fake_embedder, fake_file_store):
    sign_up(client)
    fake_file_store.fail_saves = True
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    response = client.get(f"/api/documents/{document_id}/download")

    assert response.status_code == 404
    assert response.json() == {"detail": "Document not found."}


def test_download_is_off_without_storage(client, fake_embedder):
    sign_up(client)
    document_id = upload(client, "notes.md", NOTES).json()["id"]

    assert client.get(f"/api/documents/{document_id}/download").status_code == 404
