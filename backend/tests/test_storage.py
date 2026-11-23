import io

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from app.documents.storage import S3FileStore, StoredFileMissing, storage_key


def make_store():
    """A real boto3 client whose network calls are answered by a Stubber instead of Supabase."""
    client = boto3.client(
        "s3",
        endpoint_url="https://example.test/storage/v1/s3",
        region_name="eu-central-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    return S3FileStore(client, "owl-documents"), Stubber(client)


def test_keys_are_per_user_and_document():
    assert storage_key("u1", "d1") == "users/u1/d1"


def test_save_puts_the_file_under_its_key(tmp_path):
    store, stub = make_store()
    path = tmp_path / "upload"
    path.write_bytes(b"hello")
    stub.add_response("put_object", {}, {"Bucket": "owl-documents", "Key": "users/u1/d1", "Body": ANY})

    with stub:
        store.save("users/u1/d1", path)

    stub.assert_no_pending_responses()


def test_open_streams_the_file():
    store, stub = make_store()
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(b"hello"), 5)},
        {"Bucket": "owl-documents", "Key": "users/u1/d1"},
    )

    with stub:
        assert b"".join(store.open("users/u1/d1")) == b"hello"


def test_a_missing_file_is_reported():
    store, stub = make_store()
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)

    with stub, pytest.raises(StoredFileMissing):
        store.open("users/u1/d1")
