import logging
from datetime import date, timedelta
from typing import Any

import pendulum
from airflow.decorators import dag, task
from airflow.operators.bash import BashOperator

DBT_PROJECT_DIR = "/opt/airflow/dbt"
DBT_ENV_PREFIX = "DBT_TARGET_PATH=/tmp/dbt_target DBT_LOG_PATH=/tmp/dbt_logs"


def _parse_execution_date(ds: str | None) -> date:
    if ds is None:
        return date.today()
    return date.fromisoformat(ds)


@dag(
    dag_id="books_trending_daily",
    schedule="0 10 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    catchup=False,
    default_args={
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
    },
    params={"limit": 100},
    tags=["books", "medallion", "dbt"],
)
def books_trending_daily() -> None:
    @task
    def extract_open_library_trending(
        ds: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> list[str]:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.common.storage import SiloStorage
        from trending_books_data_pipeline.extract.open_library import (
            OpenLibraryExtractor,
        )

        extraction_date = _parse_execution_date(ds)
        limit = int((params or {}).get("limit", 100))

        settings = get_settings()
        storage = SiloStorage(settings.silo)
        storage.ensure_bucket()

        with OpenLibraryExtractor(
            storage=storage,
            settings=settings.open_library,
        ) as extractor:
            return extractor.extract_trending(
                extraction_date=extraction_date,
                limit=limit,
            )

    @task
    def extract_open_library_works(
        work_ids: list[str],
        ds: str | None = None,
    ) -> str:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.common.storage import SiloStorage
        from trending_books_data_pipeline.extract.open_library import (
            OpenLibraryExtractor,
        )

        extraction_date = _parse_execution_date(ds)
        settings = get_settings()
        storage = SiloStorage(settings.silo)

        with OpenLibraryExtractor(
            storage=storage,
            settings=settings.open_library,
        ) as extractor:
            return extractor.extract_works(
                extraction_date=extraction_date,
                work_ids=work_ids,
            )

    @task
    def extract_open_library_ratings(
        work_ids: list[str],
        ds: str | None = None,
    ) -> str:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.common.storage import SiloStorage
        from trending_books_data_pipeline.extract.open_library import (
            OpenLibraryExtractor,
        )

        extraction_date = _parse_execution_date(ds)
        settings = get_settings()
        storage = SiloStorage(settings.silo)

        with OpenLibraryExtractor(
            storage=storage,
            settings=settings.open_library,
        ) as extractor:
            return extractor.extract_ratings(
                extraction_date=extraction_date,
                work_ids=work_ids,
            )

    @task
    def extract_google_books(ds: str | None = None) -> str:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.common.storage import SiloStorage
        from trending_books_data_pipeline.extract.google_books import (
            GoogleBooksExtractor,
        )

        logging.getLogger("httpx").setLevel(logging.WARNING)
        extraction_date = _parse_execution_date(ds)
        settings = get_settings()
        storage = SiloStorage(settings.silo)

        with GoogleBooksExtractor(
            storage=storage,
            settings=settings.google_books,
        ) as extractor:
            return extractor.extract_volumes(extraction_date=extraction_date)

    @task
    def transform_bronze_to_silver(ds: str | None = None) -> dict[str, str]:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.transform.silver import SilverTransformer

        extraction_date = _parse_execution_date(ds)
        settings = get_settings()

        with SilverTransformer(silo_settings=settings.silo) as transformer:
            return transformer.transform_all(extraction_date)

    @task
    def load_silver_to_postgres(ds: str | None = None) -> dict[str, int]:
        from trending_books_data_pipeline.common.config import get_settings
        from trending_books_data_pipeline.load.postgres import PostgresLoader

        extraction_date = _parse_execution_date(ds)
        settings = get_settings()

        with PostgresLoader(
            postgres_settings=settings.postgres,
            silo_settings=settings.silo,
        ) as loader:
            return loader.load_all(extraction_date)

    dbt_run = BashOperator(
        task_id="dbt_run",
        bash_command=(
            f"{DBT_ENV_PREFIX} dbt run "
            f"--project-dir {DBT_PROJECT_DIR} --profiles-dir {DBT_PROJECT_DIR}"
        ),
    )

    dbt_test = BashOperator(
        task_id="dbt_test",
        bash_command=(
            f"{DBT_ENV_PREFIX} dbt test "
            f"--project-dir {DBT_PROJECT_DIR} --profiles-dir {DBT_PROJECT_DIR}"
        ),
    )

    work_ids = extract_open_library_trending()
    works_task = extract_open_library_works(work_ids)
    ratings_task = extract_open_library_ratings(work_ids)
    google_task = extract_google_books()
    silver_task = transform_bronze_to_silver()
    load_task = load_silver_to_postgres()

    works_task >> ratings_task
    work_ids >> google_task
    [ratings_task, google_task] >> silver_task >> load_task >> dbt_run >> dbt_test


books_trending_daily()
