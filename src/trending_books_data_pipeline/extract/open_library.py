import logging
import time
from datetime import date
from typing import Any, Self

import httpx
import stamina

from trending_books_data_pipeline.common.config import OpenLibrarySettings
from trending_books_data_pipeline.common.storage import SiloStorage

TRENDING_PERIODS = ("daily", "weekly", "monthly")
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
logger = logging.getLogger(__name__)


def _is_transient_error(exc: BaseException) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in TRANSIENT_STATUS_CODES
    return False


class OpenLibraryExtractor:
    def __init__(
        self,
        storage: SiloStorage,
        settings: OpenLibrarySettings,
        client: httpx.Client | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=settings.base_url,
            timeout=httpx.Timeout(15.0, connect=5.0),
            headers={"User-Agent": settings.user_agent},
            follow_redirects=True,
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    @stamina.retry(
        on=_is_transient_error,
        attempts=3,
        wait_initial=1.0,
        wait_max=10.0,
    )
    def _get_json(
        self, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        response = self._client.get(path, params=params)
        response.raise_for_status()
        data: dict[str, Any] = response.json()
        return data

    def extract_trending(self, extraction_date: date, limit: int = 100) -> list[str]:
        unique_work_ids: set[str] = set()

        for index, period in enumerate(TRENDING_PERIODS):
            if index > 0 and self._settings.rate_limit_sleep > 0:
                time.sleep(self._settings.rate_limit_sleep)

            payload = self._get_json(
                f"/trending/{period}.json", params={"limit": limit}
            )
            key = (
                f"bronze/open_library/trending/"
                f"extraction_date={extraction_date.isoformat()}/{period}.json"
            )
            self._storage.upload_json(key=key, data=payload)

            works = payload.get("works", [])
            logger.info("Trending '%s': %d obras salvas em %s", period, len(works), key)

            for work in works:
                raw_key = work.get("key")
                if isinstance(raw_key, str) and raw_key.startswith("/works/"):
                    unique_work_ids.add(raw_key.removeprefix("/works/"))

        result = sorted(unique_work_ids)
        logger.info("Total de obras únicas deduplicadas: %d", len(result))
        return result

    def _extract_per_work(
        self,
        extraction_date: date,
        work_ids: list[str],
        path_template: str,
        dataset_name: str,
    ) -> str:
        extraction_date_str = extraction_date.isoformat()
        records: list[dict[str, Any]] = []

        for index, work_id in enumerate(work_ids):
            if index > 0 and self._settings.rate_limit_sleep > 0:
                time.sleep(self._settings.rate_limit_sleep)

            path = path_template.format(work_id=work_id)
            try:
                payload = self._get_json(path)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 404:
                    logger.warning(
                        "Obra '%s' retornou 404 em %s; ignorando registro.",
                        work_id,
                        path,
                    )
                    continue
                raise

            records.append(
                {
                    "work_id": work_id,
                    "extraction_date": extraction_date_str,
                    "payload": payload,
                }
            )

        key = (
            f"bronze/open_library/{dataset_name}/"
            f"extraction_date={extraction_date_str}/{dataset_name}.json"
        )
        self._storage.upload_json(key=key, data=records)
        logger.info(
            "Dataset '%s': %d/%d obras salvas em %s",
            dataset_name,
            len(records),
            len(work_ids),
            key,
        )
        return key

    def extract_works(self, extraction_date: date, work_ids: list[str]) -> str:
        return self._extract_per_work(
            extraction_date=extraction_date,
            work_ids=work_ids,
            path_template="/works/{work_id}.json",
            dataset_name="works",
        )

    def extract_ratings(self, extraction_date: date, work_ids: list[str]) -> str:
        return self._extract_per_work(
            extraction_date=extraction_date,
            work_ids=work_ids,
            path_template="/works/{work_id}/ratings.json",
            dataset_name="ratings",
        )
