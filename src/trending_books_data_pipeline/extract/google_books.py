import logging
import time
from dataclasses import dataclass
from datetime import date
from typing import Any, Self

import httpx
import stamina

from trending_books_data_pipeline.common.config import GoogleBooksSettings
from trending_books_data_pipeline.common.http import is_transient_error
from trending_books_data_pipeline.common.storage import SiloStorage

TRENDING_PERIODS = ("daily", "weekly", "monthly")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BookLookup:
    work_id: str
    title: str
    author: str | None = None
    isbn: str | None = None


def _extract_isbn(work: dict[str, Any]) -> str | None:
    availability = work.get("availability")
    if isinstance(availability, dict):
        isbn = availability.get("isbn")
        if isinstance(isbn, str) and isbn.strip():
            return isbn.strip()

    editions = work.get("editions")
    docs = editions.get("docs") if isinstance(editions, dict) else None
    if isinstance(docs, list):
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            doc_availability = doc.get("availability")
            if isinstance(doc_availability, dict):
                isbn = doc_availability.get("isbn")
                if isinstance(isbn, str) and isbn.strip():
                    return isbn.strip()
            isbns = doc.get("isbn")
            if isinstance(isbns, list):
                for candidate in isbns:
                    if isinstance(candidate, str) and candidate.strip():
                        return candidate.strip()

    return None


def _extract_author(work: dict[str, Any]) -> str | None:
    authors = work.get("author_name")
    if isinstance(authors, list) and authors:
        first = authors[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
    return None


def _needs_fallback(isbn_response: dict[str, Any] | None) -> bool:
    if isbn_response is None:
        return True

    items = isbn_response.get("items")
    if not isinstance(items, list) or not items:
        return True

    first_item = items[0]
    if not isinstance(first_item, dict):
        return True

    volume_info = first_item.get("volumeInfo")
    page_count = volume_info.get("pageCount") if isinstance(volume_info, dict) else None
    has_valid_page_count = isinstance(page_count, int) and page_count > 0

    sale_info = first_item.get("saleInfo")
    saleability = sale_info.get("saleability") if isinstance(sale_info, dict) else None
    is_for_sale = saleability == "FOR_SALE"

    return not (has_valid_page_count and is_for_sale)


class GoogleBooksExtractor:
    def __init__(
        self,
        storage: SiloStorage,
        settings: GoogleBooksSettings,
        client: httpx.Client | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=settings.base_url,
            timeout=httpx.Timeout(15.0, connect=5.0),
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @stamina.retry(
        on=is_transient_error,
        attempts=3,
        wait_initial=1.0,
        wait_max=10.0,
    )
    def _get_volumes(self, params: dict[str, Any]) -> dict[str, Any]:
        full_params = {
            **params,
            "printType": "books",
            "country": self._settings.country,
            "key": self._settings.api_key.get_secret_value(),
        }
        response = self._client.get("/volumes", params=full_params)
        response.raise_for_status()
        data: dict[str, Any] = response.json()
        return data

    def _sleep_if_needed(self) -> None:
        if self._settings.rate_limit_sleep > 0:
            time.sleep(self._settings.rate_limit_sleep)

    def load_unique_books(self, extraction_date: date) -> list[BookLookup]:
        extraction_date_str = extraction_date.isoformat()
        books_by_id: dict[str, BookLookup] = {}

        for period in TRENDING_PERIODS:
            key = (
                f"bronze/open_library/trending/"
                f"extraction_date={extraction_date_str}/{period}.json"
            )
            payload = self._storage.download_json(key)
            works = payload.get("works", []) if isinstance(payload, dict) else []

            for work in works:
                if not isinstance(work, dict):
                    continue
                raw_key = work.get("key")
                if not (isinstance(raw_key, str) and raw_key.startswith("/works/")):
                    continue

                work_id = raw_key.removeprefix("/works/")
                title = work.get("title")
                if not isinstance(title, str) or not title.strip():
                    continue

                author = _extract_author(work)
                isbn = _extract_isbn(work)

                existing = books_by_id.get(work_id)
                if existing is None:
                    books_by_id[work_id] = BookLookup(
                        work_id=work_id,
                        title=title.strip(),
                        author=author,
                        isbn=isbn,
                    )
                else:
                    merged_author = existing.author or author
                    merged_isbn = existing.isbn or isbn
                    if merged_author != existing.author or merged_isbn != existing.isbn:
                        books_by_id[work_id] = BookLookup(
                            work_id=existing.work_id,
                            title=existing.title,
                            author=merged_author,
                            isbn=merged_isbn,
                        )

        return [books_by_id[work_id] for work_id in sorted(books_by_id)]

    def _build_fallback_query(self, book: BookLookup) -> str:
        query = f"intitle:{book.title}"
        if book.author:
            query = f"{query} inauthor:{book.author}"
        return query

    def extract_volumes(
        self,
        extraction_date: date,
        max_books: int | None = None,
    ) -> str:
        extraction_date_str = extraction_date.isoformat()
        books = self.load_unique_books(extraction_date)

        if max_books is not None:
            books = books[:max_books]

        records: list[dict[str, Any]] = []
        request_count = 0

        for book in books:
            isbn_response: dict[str, Any] | None = None
            fallback_response: dict[str, Any] | None = None

            if book.isbn is not None:
                if request_count > 0:
                    self._sleep_if_needed()
                isbn_response = self._get_volumes({"q": f"isbn:{book.isbn}"})
                request_count += 1

            if _needs_fallback(isbn_response):
                if request_count > 0:
                    self._sleep_if_needed()
                fallback_query = self._build_fallback_query(book)
                fallback_response = self._get_volumes(
                    {
                        "q": fallback_query,
                        "maxResults": self._settings.max_results,
                    }
                )
                request_count += 1

            records.append(
                {
                    "work_id": book.work_id,
                    "extraction_date": extraction_date_str,
                    "title_searched": book.title,
                    "author_searched": book.author,
                    "isbn_searched": book.isbn,
                    "isbn_response": isbn_response,
                    "fallback_response": fallback_response,
                }
            )

            logger.info(
                "Google Books '%s': isbn_hit=%s fallback_used=%s",
                book.work_id,
                isbn_response is not None,
                fallback_response is not None,
            )

        key = (
            f"bronze/google_books/volumes/"
            f"extraction_date={extraction_date_str}/volumes.json"
        )
        self._storage.upload_json(key=key, data=records)
        logger.info(
            "Dataset 'volumes': %d obras salvas em %s (%d requisições)",
            len(records),
            key,
            request_count,
        )
        return key
