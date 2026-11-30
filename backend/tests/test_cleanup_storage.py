from app.documents.storage import storage_key
from app.models import Document
from scripts import cleanup_storage
from tests.fakes import FakeFileStore
from tests.helpers import make_user


def store_with_one_orphan(db, monkeypatch):
    """A ready document with its file, a processing one with its file, and one file nobody points to."""
    user = make_user(db)
    ready = Document(user_id=user.id, filename="a.md", file_type="md", content_hash="a" * 64, status="ready")
    processing = Document(user_id=user.id, filename="b.md", file_type="md", content_hash="b" * 64, status="processing")
    db.add_all([ready, processing])
    db.commit()
    ready.storage_key = storage_key(user.id, ready.id)
    db.commit()
    store = FakeFileStore()
    store.files = {ready.storage_key: b"a", storage_key(user.id, processing.id): b"b", "users/gone/file": b"c"}
    monkeypatch.setattr(cleanup_storage, "get_file_store", lambda: store)
    return store


def test_orphans_are_removed_and_other_files_kept(db, monkeypatch, capsys):
    store = store_with_one_orphan(db, monkeypatch)

    assert cleanup_storage.main([]) == 0

    assert "users/gone/file" not in store.files
    assert len(store.files) == 2
    assert "Removed 1 file(s)" in capsys.readouterr().out


def test_dry_run_removes_nothing(db, monkeypatch, capsys):
    store = store_with_one_orphan(db, monkeypatch)

    assert cleanup_storage.main(["--dry-run"]) == 0

    assert len(store.files) == 3
    assert "Would remove 1 file(s)" in capsys.readouterr().out


def test_cleanup_needs_storage(monkeypatch, capsys):
    monkeypatch.setattr(cleanup_storage, "get_file_store", lambda: None)

    assert cleanup_storage.main([]) == 1
    assert "Storage is off" in capsys.readouterr().out
