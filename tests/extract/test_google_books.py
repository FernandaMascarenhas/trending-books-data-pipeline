from collections.abc import Callable
from datetime import date
from typing import Any

import httpx
import stamina

from trending_books_data_pipeline.common.config import GoogleBooksSettings
from trending_books_data_pipeline.common.storage import SiloStorage
from trending_books_data_pipeline.extract.google_books import (
    BookLookup,
    GoogleBooksExtractor,
)

EXTRACTION_DATE = date(2026, 12, 16)


def _seed_trending(
    storage: SiloStorage,
    *,
    daily: list[dict[str, Any]] | None = None,
    weekly: list[dict[str, Any]] | None = None,
    monthly: list[dict[str, Any]] | None = None,
) -> None:
    date_str = EXTRACTION_DATE.isoformat()
    for period, works in (
        ("daily", daily or []),
        ("weekly", weekly or []),
        ("monthly", monthly or []),
    ):
        key = f"bronze/open_library/trending/extraction_date={date_str}/{period}.json"
        storage.upload_json(key=key, data={"works": works})


def _make_extractor(
    storage: SiloStorage,
    settings: GoogleBooksSettings,
    handler: Callable[[httpx.Request], httpx.Response],
) -> GoogleBooksExtractor:
    client = httpx.Client(
        base_url=settings.base_url,
        transport=httpx.MockTransport(handler),
    )
    return GoogleBooksExtractor(
        storage=storage,
        settings=settings,
        client=client,
    )


def test_isbn_complete_skips_fallback(
    ready_storage: SiloStorage,
    gb_settings: GoogleBooksSettings,
) -> None:
    _seed_trending(
        ready_storage,
        daily=[
            {
                "key": "/works/OL1W",
                "title": "Dune",
                "author_name": ["Frank Herbert"],
                "availability": {"isbn": "9780441172719"},
            }
        ],
    )
    complete_response = {
        "items": [
            {
                "id": "gb-1",
                "volumeInfo": {"title": "Dune", "pageCount": 688},
                "saleInfo": {"saleability": "FOR_SALE"},
            }
        ]
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.params["q"] == "isbn:9780441172719"
        return httpx.Response(200, json=complete_response)

    extractor = _make_extractor(ready_storage, gb_settings, handler)

    key = extractor.extract_volumes(extraction_date=EXTRACTION_DATE)

    assert len(calls) == 1
    assert key == "bronze/google_books/volumes/extraction_date=2026-12-16/volumes.json"
    records = ready_storage.download_json(key)
    assert len(records) == 1
    assert records[0]["isbn_searched"] == "9780441172719"
    assert records[0]["isbn_response"] == complete_response
    assert records[0]["fallback_response"] is None


def test_isbn_incomplete_triggers_fallback(
    ready_storage: SiloStorage,
    gb_settings: GoogleBooksSettings,
) -> None:
    _seed_trending(
        ready_storage,
        daily=[
            {
                "key": "/works/OL1W",
                "title": "Dune",
                "author_name": ["Frank Herbert"],
                "availability": {"isbn": "9780441172719"},
            }
        ],
    )
    incomplete_response = {
        "items": [
            {
                "id": "gb-incomplete",
                "volumeInfo": {"title": "Dune", "pageCount": 0},
                "saleInfo": {"saleability": "NOT_FOR_SALE"},
            }
        ]
    }
    fallback_payload = {
        "items": [
            {
                "id": "gb-complete",
                "volumeInfo": {"title": "Dune", "pageCount": 688},
                "saleInfo": {"saleability": "FOR_SALE"},
            }
        ]
    }
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params["q"]
        queries.append(q)
        if q.startswith("isbn:"):
            return httpx.Response(200, json=incomplete_response)
        return httpx.Response(200, json=fallback_payload)

    extractor = _make_extractor(ready_storage, gb_settings, handler)

    key = extractor.extract_volumes(extraction_date=EXTRACTION_DATE)

    assert len(queries) == 2
    assert queries[0] == "isbn:9780441172719"
    assert queries[1] == "intitle:Dune inauthor:Frank Herbert"
    records = ready_storage.download_json(key)
    assert records[0]["isbn_response"] == incomplete_response
    assert records[0]["fallback_response"] == fallback_payload


def test_without_isbn_goes_directly_to_fallback(
    ready_storage: SiloStorage,
    gb_settings: GoogleBooksSettings,
) -> None:
    _seed_trending(
        ready_storage,
        daily=[
            {
                "key": "/works/OL2W",
                "title": "Foundation",
                "author_name": ["Isaac Asimov"],
            }
        ],
    )
    fallback_payload = {
        "items": [
            {
                "id": "gb-foundation",
                "volumeInfo": {"title": "Foundation", "pageCount": 255},
                "saleInfo": {"saleability": "FOR_SALE"},
            }
        ]
    }
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.params["q"] == "intitle:Foundation inauthor:Isaac Asimov"
        return httpx.Response(200, json=fallback_payload)

    extractor = _make_extractor(ready_storage, gb_settings, handler)

    key = extractor.extract_volumes(extraction_date=EXTRACTION_DATE)

    assert len(calls) == 1
    records = ready_storage.download_json(key)
    assert records[0]["isbn_searched"] is None
    assert records[0]["isbn_response"] is None
    assert records[0]["fallback_response"] == fallback_payload


def test_load_unique_books_merges_isbn_across_periods(
    ready_storage: SiloStorage,
    gb_settings: GoogleBooksSettings,
) -> None:
    _seed_trending(
        ready_storage,
        daily=[
            {
                "key": "/works/OL3W",
                "title": "Neuromancer",
                "author_name": ["William Gibson"],
            }
        ],
        weekly=[
            {
                "key": "/works/OL3W",
                "title": "Neuromancer",
                "author_name": ["William Gibson"],
                "editions": {"docs": [{"availability": {"isbn": "9780441569595"}}]},
            }
        ],
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected HTTP call: {request.url}")

    extractor = _make_extractor(ready_storage, gb_settings, handler)

    books = extractor.load_unique_books(EXTRACTION_DATE)

    assert books == [
        BookLookup(
            work_id="OL3W",
            title="Neuromancer",
            author="William Gibson",
            isbn="9780441569595",
        )
    ]


def test_retries_on_transient_429_and_succeeds(
    ready_storage: SiloStorage,
    gb_settings: GoogleBooksSettings,
) -> None:
    _seed_trending(
        ready_storage,
        daily=[
            {
                "key": "/works/OL1W",
                "title": "Dune",
                "author_name": ["Frank Herbert"],
                "availability": {"isbn": "9780441172719"},
            }
        ],
    )
    complete_response = {
        "items": [
            {
                "id": "gb-1",
                "volumeInfo": {"title": "Dune", "pageCount": 688},
                "saleInfo": {"saleability": "FOR_SALE"},
            }
        ]
    }
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, json={"error": "rate limit exceeded"})
        return httpx.Response(200, json=complete_response)

    extractor = _make_extractor(ready_storage, gb_settings, handler)

    with stamina.set_testing(True, attempts=3):
        key = extractor.extract_volumes(extraction_date=EXTRACTION_DATE)

    assert attempts == 2
    records = ready_storage.download_json(key)
    assert records[0]["isbn_response"] == complete_response
