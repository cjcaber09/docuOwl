"""Finds stored files that no document points to (left behind when a delete's storage call failed)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.documents.storage import FileStore, storage_key
from app.models import Document


def find_orphans(session: Session, file_store: FileStore) -> list[str]:
    known = set(session.scalars(select(Document.storage_key).where(Document.storage_key.is_not(None))))
    # A document still processing has its file saved but its storage_key not recorded yet: keep it.
    processing = {
        storage_key(user_id, document_id)
        for user_id, document_id in session.execute(
            select(Document.user_id, Document.id).where(Document.status == "processing")
        )
    }
    return [key for key in file_store.list_keys("users/") if key not in known and key not in processing]
