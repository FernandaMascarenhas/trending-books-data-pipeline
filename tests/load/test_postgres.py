from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import duckdb
from pydantic import SecretStr

from trending_books_data_pipeline.common.config import PostgresSettings
from trending_books_data_pipeline.load.postgres import (
    TABLE_SPECS,
    PostgresLoader,
    TableSpec,
)

EXTRACTION_DATE = date(2026, 12, 18)
DATE_STR = EXTRACTION_DATE.isoformat()


def _make_postgres_settings() -> PostgresSettings:
    return PostgresSettings(
        _env_file=None,
        host="localhost",
        port=5432,
        db="trending_books",
        user="postgres",
        password=SecretStr("secret"),
    )


def _write_parquet(base_dir: Path, spec: TableSpec, query: str) -> None:
    target = base_dir / spec.parquet_subpath.format(date=DATE_STR)
    target.parent.mkdir(parents=True, exist_ok=True)
    duckdb.sql(f"COPY ({query}) TO '{target}' (FORMAT PARQUET, COMPRESSION SNAPPY);")


def _make_fake_conn() -> tuple[MagicMock, MagicMock]:
    conn = MagicMock()
    cursor = MagicMock()
    conn.__enter__.return_value = conn
    conn.transaction.return_value.__enter__.return_value = None
    conn.cursor.return_value.__enter__.return_value = cursor
    return conn, cursor


def test_ensure_schema_and_tables_creates_schema_and_all_tables(
    tmp_path: Path,
) -> None:
    conn, cursor = _make_fake_conn()

    with (
        patch(
            "trending_books_data_pipeline.load.postgres.psycopg.connect",
            return_value=conn,
        ),
        PostgresLoader(
            postgres_settings=_make_postgres_settings(),
            base_uri=str(tmp_path),
        ) as loader,
    ):
        loader.ensure_schema_and_tables()

    executed = [call.args[0] for call in cursor.execute.call_args_list]
    assert executed[0] == "CREATE SCHEMA IF NOT EXISTS silver;"
    assert len(executed) == 1 + len(TABLE_SPECS)
    conn.transaction.assert_called_once()


def test_load_table_deletes_then_inserts_in_single_transaction(
    tmp_path: Path,
) -> None:
    ratings_spec = next(spec for spec in TABLE_SPECS if spec.name == "ratings")
    _write_parquet(
        tmp_path,
        ratings_spec,
        f"""
        SELECT
            'OL1W' AS work_id,
            DATE '{DATE_STR}' AS extraction_date,
            4.5::DOUBLE AS rating_avg,
            100::BIGINT AS rating_count,
            4.2::DOUBLE AS rating_sortable
        """,
    )
    conn, cursor = _make_fake_conn()

    with (
        patch(
            "trending_books_data_pipeline.load.postgres.psycopg.connect",
            return_value=conn,
        ),
        PostgresLoader(
            postgres_settings=_make_postgres_settings(),
            base_uri=str(tmp_path),
        ) as loader,
    ):
        loaded = loader.load_table(ratings_spec, EXTRACTION_DATE)

    assert loaded == 1
    conn.transaction.assert_called_once()
    cursor.execute.assert_called_once()
    _, params = cursor.execute.call_args.args
    assert params == (EXTRACTION_DATE,)

    cursor.executemany.assert_called_once()
    _, rows = cursor.executemany.call_args.args
    assert rows == [("OL1W", EXTRACTION_DATE, 4.5, 100, 4.2)]


def test_load_table_with_empty_parquet_deletes_without_inserting(
    tmp_path: Path,
) -> None:
    works_spec = next(spec for spec in TABLE_SPECS if spec.name == "works")
    _write_parquet(
        tmp_path,
        works_spec,
        """
        SELECT
            NULL::VARCHAR AS work_id,
            NULL::DATE AS extraction_date,
            []::VARCHAR[] AS subjects
        WHERE FALSE
        """,
    )
    conn, cursor = _make_fake_conn()

    with (
        patch(
            "trending_books_data_pipeline.load.postgres.psycopg.connect",
            return_value=conn,
        ),
        PostgresLoader(
            postgres_settings=_make_postgres_settings(),
            base_uri=str(tmp_path),
        ) as loader,
    ):
        loaded = loader.load_table(works_spec, EXTRACTION_DATE)

    assert loaded == 0
    conn.transaction.assert_called_once()
    cursor.execute.assert_called_once()
    cursor.executemany.assert_not_called()


def test_load_all_returns_counts_for_all_tables(tmp_path: Path) -> None:
    with (
        PostgresLoader(
            postgres_settings=_make_postgres_settings(),
            base_uri=str(tmp_path),
        ) as loader,
        patch.object(loader, "ensure_schema_and_tables") as ensure_mock,
        patch.object(loader, "load_table", side_effect=[300, 100, 95, 90]) as load_mock,
    ):
        result = loader.load_all(EXTRACTION_DATE)

    ensure_mock.assert_called_once()
    assert load_mock.call_count == len(TABLE_SPECS)
    assert result == {
        "trending": 300,
        "works": 100,
        "ratings": 95,
        "google_books_enriched": 90,
    }
