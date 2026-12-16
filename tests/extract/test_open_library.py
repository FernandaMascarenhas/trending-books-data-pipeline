from collections.abc import Callable
from datetime import date

import httpx
import pytest
import stamina

from trending_books_data_pipeline.common.config import OpenLibrarySettings
from trending_books_data_pipeline.common.storage import SiloStorage
from trending_books_data_pipeline.extract.open_library import OpenLibraryExtractor

EXTRACTION_DATE = date(2026, 12, 16)


def _make_extractor(
    storage: SiloStorage,
    settings: OpenLibrarySettings,
    handler: Callable[[httpx.Request], httpx.Response],
) -> OpenLibraryExtractor:
    client = httpx.Client(
        base_url=settings.base_url,
        transport=httpx.MockTransport(handler),
    )
    return OpenLibraryExtractor(
        storage=storage,
        settings=settings,
        client=client,
    )


def test_extract_trending_saves_all_periods_and_deduplicates(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    responses_by_path: dict[str, dict[str, object]] = {
        "/trending/daily.json": {
            "works": [{"key": "/works/OL2W"}, {"key": "/works/OL1W"}]
        },
        "/trending/weekly.json": {
            "works": [{"key": "/works/OL1W"}, {"key": "/works/OL3W"}]
        },
        "/trending/monthly.json": {"works": [{"key": "/works/OL3W"}]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["limit"] == "100"
        payload = responses_by_path[request.url.path]
        return httpx.Response(200, json=payload)

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    work_ids = extractor.extract_trending(extraction_date=EXTRACTION_DATE)

    assert work_ids == ["OL1W", "OL2W", "OL3W"]
    for period in ("daily", "weekly", "monthly"):
        key = f"bronze/open_library/trending/extraction_date=2026-12-16/{period}.json"
        assert (
            ready_storage.download_json(key)
            == responses_by_path[f"/trending/{period}.json"]
        )


def test_extract_works_saves_enveloped_records(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    work_payload = {"key": "/works/OL1W", "title": "Dune"}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/works/OL1W.json"
        return httpx.Response(200, json=work_payload)

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    key = extractor.extract_works(extraction_date=EXTRACTION_DATE, work_ids=["OL1W"])

    assert key == "bronze/open_library/works/extraction_date=2026-12-16/works.json"
    assert ready_storage.download_json(key) == [
        {
            "work_id": "OL1W",
            "extraction_date": "2026-12-16",
            "payload": work_payload,
        }
    ]


def test_extract_ratings_saves_enveloped_records(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    ratings_payload = {"summary": {"average": 4.5, "count": 120}}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/works/OL1W/ratings.json"
        return httpx.Response(200, json=ratings_payload)

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    key = extractor.extract_ratings(extraction_date=EXTRACTION_DATE, work_ids=["OL1W"])

    assert key == "bronze/open_library/ratings/extraction_date=2026-12-16/ratings.json"
    assert ready_storage.download_json(key) == [
        {
            "work_id": "OL1W",
            "extraction_date": "2026-12-16",
            "payload": ratings_payload,
        }
    ]


def test_extract_works_skips_404_without_retrying_and_keeps_valid(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    missing_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal missing_calls
        if request.url.path == "/works/OL_MISSING.json":
            missing_calls += 1
            return httpx.Response(404, json={"error": "not found"})
        return httpx.Response(200, json={"key": "/works/OL1W", "title": "Foundation"})

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    with stamina.set_testing(True, attempts=3):
        key = extractor.extract_works(
            extraction_date=EXTRACTION_DATE,
            work_ids=["OL_MISSING", "OL1W"],
        )

    assert missing_calls == 1
    records = ready_storage.download_json(key)
    assert len(records) == 1
    assert records[0]["work_id"] == "OL1W"


def test_retries_on_transient_503_and_succeeds(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, json={"error": "service unavailable"})
        return httpx.Response(200, json={"key": "/works/OL1W", "title": "Neuromancer"})

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    with stamina.set_testing(True, attempts=3):
        key = extractor.extract_works(
            extraction_date=EXTRACTION_DATE, work_ids=["OL1W"]
        )

    assert attempts == 2
    records = ready_storage.download_json(key)
    assert records[0]["payload"]["title"] == "Neuromancer"


def test_extract_works_reraises_persistent_500_after_retries(
    ready_storage: SiloStorage,
    ol_settings: OpenLibrarySettings,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, json={"error": "internal server error"})

    extractor = _make_extractor(ready_storage, ol_settings, handler)

    with (
        stamina.set_testing(True, attempts=3),
        pytest.raises(httpx.HTTPStatusError),
    ):
        extractor.extract_works(extraction_date=EXTRACTION_DATE, work_ids=["OL1W"])

    assert attempts == 3
