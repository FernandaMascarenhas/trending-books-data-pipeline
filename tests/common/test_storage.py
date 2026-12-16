from collections.abc import Iterator

import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from pydantic import SecretStr

from trending_books_data_pipeline.common.config import SiloSettings
from trending_books_data_pipeline.common.storage import SiloStorage


@pytest.fixture
def storage() -> Iterator[SiloStorage]:
    with mock_aws():
        settings = SiloSettings(
            _env_file=None,
            root_user="test",
            root_password=SecretStr("test1234"),
            endpoint_url=None,
            bucket="books-test",
        )
        yield SiloStorage(settings)


def test_ensure_bucket_is_idempotent(storage: SiloStorage) -> None:
    storage.ensure_bucket()
    storage.ensure_bucket()

    storage._client.head_bucket(Bucket="books-test")


def test_upload_and_download_json_preserves_utf8(storage: SiloStorage) -> None:
    storage.ensure_bucket()
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"
    payload = {"title": "Hábitos Atômicos", "author": "James Clear", "rank": 1}

    returned_key = storage.upload_json(key=key, data=payload)
    downloaded = storage.download_json(key=key)

    assert returned_key == key
    assert downloaded == payload


def test_upload_json_overwrites_same_key(storage: SiloStorage) -> None:
    storage.ensure_bucket()
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"

    storage.upload_json(key=key, data={"versao": 1})
    storage.upload_json(key=key, data={"versao": 2})

    downloaded = storage.download_json(key=key)
    assert downloaded == {"versao": 2}


def test_download_nonexistent_key_raises_error(storage: SiloStorage) -> None:
    storage.ensure_bucket()
    key = "bronze/open_library/trending/extraction_date=2026-12-16/daily.json"

    with pytest.raises(ClientError):
        storage.download_json(key=key)
