"""Keeps each uploaded original in an S3-compatible bucket (Supabase Storage), so its owner can download it.

Optional: get_file_store() returns None unless all STORAGE_* settings are set.
"""

import logging
import uuid
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings, get_settings

logger = logging.getLogger("owl.documents")

CHUNK_SIZE = 64 * 1024  # how much of a file is sent to the browser at a time


class StoredFileMissing(LookupError):
    """The bucket has no file under that key."""


class FileStore(Protocol):
    """Anything that can keep files by key. The bucket in the app, a dict in tests."""

    def check(self) -> None: ...

    def save(self, key: str, path: Path) -> None: ...

    def open(self, key: str) -> Iterator[bytes]: ...

    def delete(self, key: str) -> None: ...

    def list_keys(self, prefix: str) -> list[str]: ...


def storage_key(user_id: uuid.UUID | str, document_id: uuid.UUID | str) -> str:
    return f"users/{user_id}/{document_id}"


class S3FileStore:
    def __init__(self, client, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> "S3FileStore":
        client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint,
            region_name=settings.storage_region,
            aws_access_key_id=settings.storage_access_key,
            aws_secret_access_key=settings.storage_secret_key,
            # Supabase wants the bucket in the path (…/s3/owl-documents/key), not in the host name.
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 3, "mode": "standard"}),
        )
        return cls(client, settings.storage_bucket)

    def check(self) -> None:
        self._client.head_bucket(Bucket=self._bucket)

    def save(self, key: str, path: Path) -> None:
        with path.open("rb") as file:
            self._client.put_object(Bucket=self._bucket, Key=key, Body=file)

    def open(self, key: str) -> Iterator[bytes]:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            if error.response["Error"]["Code"] in {"NoSuchKey", "404"}:
                raise StoredFileMissing(key) from error
            raise
        return response["Body"].iter_chunks(CHUNK_SIZE)

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        for page in self._client.get_paginator("list_objects_v2").paginate(Bucket=self._bucket, Prefix=prefix):
            keys.extend(item["Key"] for item in page.get("Contents", []))
        return keys


@lru_cache
def get_file_store() -> FileStore | None:
    """One shared store for the whole app, or None when storage is off. Tests replace it with a fake."""
    settings = get_settings()
    return S3FileStore.from_settings(settings) if settings.storage_enabled else None


def save_original(file_store: FileStore | None, key: str, path: Path) -> str | None:
    """Keeps a copy for downloads and returns its key. A storage problem never stops processing."""
    if file_store is None:
        return None
    try:
        file_store.save(key, path)
    except Exception:
        logger.exception("Saving the original file %s failed", key)
        return None
    return key


def remove_original(file_store: FileStore | None, key: str | None) -> None:
    """Deletes a stored copy. A failure is only logged: the cleanup script removes leftovers later."""
    if file_store is None or key is None:
        return
    try:
        file_store.delete(key)
    except Exception:
        logger.exception("Deleting the stored file %s failed", key)
