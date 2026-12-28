import logging
from dataclasses import dataclass
from datetime import date
from typing import Self

import duckdb
import psycopg
from psycopg import sql

from trending_books_data_pipeline.common.config import PostgresSettings, SiloSettings
from trending_books_data_pipeline.common.duckdb import configure_s3

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TableSpec:
    name: str
    parquet_subpath: str
    columns: tuple[str, ...]
    ddl: str


TABLE_SPECS: tuple[TableSpec, ...] = (
    TableSpec(
        name="trending",
        parquet_subpath="silver/trending/extraction_date={date}/trending.parquet",
        columns=(
            "period",
            "extraction_date",
            "rank_position",
            "work_id",
            "title",
            "first_publish_year",
            "edition_count",
            "cover_i",
            "author_keys",
            "author_names",
            "languages",
            "isbn",
        ),
        ddl="""
            CREATE TABLE IF NOT EXISTS silver.trending (
                period TEXT NOT NULL,
                extraction_date DATE NOT NULL,
                rank_position INTEGER NOT NULL,
                work_id TEXT NOT NULL,
                title TEXT,
                first_publish_year INTEGER,
                edition_count INTEGER,
                cover_i BIGINT,
                author_keys TEXT[] NOT NULL DEFAULT '{}',
                author_names TEXT[] NOT NULL DEFAULT '{}',
                languages TEXT[] NOT NULL DEFAULT '{}',
                isbn TEXT,
                PRIMARY KEY (extraction_date, period, work_id)
            );
        """,
    ),
    TableSpec(
        name="works",
        parquet_subpath="silver/works/extraction_date={date}/works.parquet",
        columns=("work_id", "extraction_date", "subjects"),
        ddl="""
            CREATE TABLE IF NOT EXISTS silver.works (
                work_id TEXT NOT NULL,
                extraction_date DATE NOT NULL,
                subjects TEXT[] NOT NULL DEFAULT '{}',
                PRIMARY KEY (extraction_date, work_id)
            );
        """,
    ),
    TableSpec(
        name="ratings",
        parquet_subpath="silver/ratings/extraction_date={date}/ratings.parquet",
        columns=(
            "work_id",
            "extraction_date",
            "rating_avg",
            "rating_count",
            "rating_sortable",
        ),
        ddl="""
            CREATE TABLE IF NOT EXISTS silver.ratings (
                work_id TEXT NOT NULL,
                extraction_date DATE NOT NULL,
                rating_avg DOUBLE PRECISION,
                rating_count BIGINT,
                rating_sortable DOUBLE PRECISION,
                PRIMARY KEY (extraction_date, work_id)
            );
        """,
    ),
    TableSpec(
        name="google_books_enriched",
        parquet_subpath=(
            "silver/google_books_enriched/"
            "extraction_date={date}/google_books_enriched.parquet"
        ),
        columns=(
            "work_id",
            "extraction_date",
            "google_volume_id",
            "match_strategy",
            "match_confidence",
            "isbn_13",
            "isbn_10",
            "page_count",
            "published_year",
            "language",
            "categories",
            "gb_rating_avg",
            "gb_rating_count",
            "saleability",
            "is_ebook",
            "list_price_brl",
            "retail_price_brl",
        ),
        ddl="""
            CREATE TABLE IF NOT EXISTS silver.google_books_enriched (
                work_id TEXT NOT NULL,
                extraction_date DATE NOT NULL,
                google_volume_id TEXT,
                match_strategy TEXT NOT NULL,
                match_confidence TEXT NOT NULL,
                isbn_13 TEXT,
                isbn_10 TEXT,
                page_count INTEGER,
                published_year INTEGER,
                language TEXT,
                categories TEXT[] NOT NULL DEFAULT '{}',
                gb_rating_avg DOUBLE PRECISION,
                gb_rating_count INTEGER,
                saleability TEXT,
                is_ebook BOOLEAN,
                list_price_brl DOUBLE PRECISION,
                retail_price_brl DOUBLE PRECISION,
                PRIMARY KEY (extraction_date, work_id)
            );
        """,
    ),
)


class PostgresLoader:
    def __init__(
        self,
        postgres_settings: PostgresSettings,
        silo_settings: SiloSettings | None = None,
        base_uri: str | None = None,
    ) -> None:
        if silo_settings is None and base_uri is None:
            raise ValueError("Informe 'silo_settings' ou 'base_uri'.")

        self._postgres_settings = postgres_settings
        self._duck = duckdb.connect()

        if base_uri is not None:
            self._base_uri = base_uri.rstrip("/")
        else:
            assert silo_settings is not None
            self._base_uri = f"s3://{silo_settings.bucket}"
            configure_s3(self._duck, silo_settings)

    def close(self) -> None:
        self._duck.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _connect(self) -> psycopg.Connection[tuple[object, ...]]:
        return psycopg.connect(self._postgres_settings.url)

    def ensure_schema_and_tables(self) -> None:
        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS silver;")
            for spec in TABLE_SPECS:
                cur.execute(spec.ddl)
        logger.info(
            "Schema 'silver' e %d tabelas garantidos no Postgres.", len(TABLE_SPECS)
        )

    def _read_parquet_rows(
        self,
        spec: TableSpec,
        extraction_date: date,
    ) -> list[tuple[object, ...]]:
        date_str = extraction_date.isoformat()
        parquet_uri = f"{self._base_uri}/{spec.parquet_subpath.format(date=date_str)}"
        cols = ", ".join(spec.columns)
        return self._duck.execute(
            f"SELECT {cols} FROM read_parquet('{parquet_uri}')"
        ).fetchall()

    def load_table(self, spec: TableSpec, extraction_date: date) -> int:
        rows = self._read_parquet_rows(spec, extraction_date)

        delete_query = sql.SQL("DELETE FROM {}.{} WHERE extraction_date = %s;").format(
            sql.Identifier("silver"), sql.Identifier(spec.name)
        )

        insert_query = sql.SQL("INSERT INTO {}.{} ({}) VALUES ({});").format(
            sql.Identifier("silver"),
            sql.Identifier(spec.name),
            sql.SQL(", ").join(sql.Identifier(col) for col in spec.columns),
            sql.SQL(", ").join(sql.Placeholder() for _ in spec.columns),
        )

        with self._connect() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute(delete_query, (extraction_date,))
            if rows:
                cur.executemany(insert_query, rows)

        logger.info(
            "Carga silver.%s (extraction_date=%s): %d linhas carregadas.",
            spec.name,
            extraction_date.isoformat(),
            len(rows),
        )
        return len(rows)

    def load_all(self, extraction_date: date) -> dict[str, int]:
        self.ensure_schema_and_tables()
        return {
            spec.name: self.load_table(spec, extraction_date) for spec in TABLE_SPECS
        }
