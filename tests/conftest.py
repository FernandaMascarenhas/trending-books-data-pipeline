from collections.abc import Iterator

import pytest
from moto import mock_aws
from pydantic import SecretStr

from trending_books_data_pipeline.common.config import (
    GoogleBooksSettings,
    OpenLibrarySettings,
    SiloSettings,
)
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


@pytest.fixture
def ready_storage(storage: SiloStorage) -> SiloStorage:
    storage.ensure_bucket()
    return storage


@pytest.fixture
def ol_settings() -> OpenLibrarySettings:
    return OpenLibrarySettings(
        _env_file=None,
        user_agent="trending-books-test/0.1",
        rate_limit_sleep=0,
    )


@pytest.fixture
def gb_settings() -> GoogleBooksSettings:
    return GoogleBooksSettings(
        _env_file=None,
        api_key=SecretStr("test-key"),
        rate_limit_sleep=0,
    )
