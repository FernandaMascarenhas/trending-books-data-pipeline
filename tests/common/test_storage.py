import pytest
from botocore.exceptions import ClientError

from trending_books_data_pipeline.common.storage import SiloStorage


def test_ensure_bucket_is_idempotent(storage: SiloStorage) -> None:
    storage.ensure_bucket()
    storage.ensure_bucket()

    storage._client.head_bucket(Bucket="books-test")


def test_upload_and_download_json_preserves_utf8(ready_storage: SiloStorage) -> None:
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"
    payload = {"title": "Hábitos Atômicos", "author": "James Clear", "rank": 1}

    returned_key = ready_storage.upload_json(key=key, data=payload)
    downloaded = ready_storage.download_json(key=key)

    assert returned_key == key
    assert downloaded == payload


def test_upload_json_overwrites_same_key(ready_storage: SiloStorage) -> None:
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"

    ready_storage.upload_json(key=key, data={"versao": 1})
    ready_storage.upload_json(key=key, data={"versao": 2})

    downloaded = ready_storage.download_json(key=key)
    assert downloaded == {"versao": 2}


def test_download_nonexistent_key_raises_error(ready_storage: SiloStorage) -> None:
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"

    with pytest.raises(ClientError):
        ready_storage.download_json(key=key)
