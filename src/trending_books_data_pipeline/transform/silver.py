import json
import logging
from datetime import date
from pathlib import Path
from typing import Self

import duckdb

from trending_books_data_pipeline.common.config import SiloSettings
from trending_books_data_pipeline.transform.google_books_matcher import (
    select_best_volume,
)

TRENDING_PERIODS = ("daily", "weekly", "monthly")
logger = logging.getLogger(__name__)


class SilverTransformer:
    def __init__(
        self,
        silo_settings: SiloSettings | None = None,
        base_uri: str | None = None,
    ) -> None:
        if silo_settings is None and base_uri is None:
            raise ValueError("Informe 'silo_settings' ou 'base_uri'.")

        self._conn = duckdb.connect()

        if base_uri is not None:
            self._base_uri = base_uri.rstrip("/")
        else:
            assert silo_settings is not None
            self._base_uri = f"s3://{silo_settings.bucket}"
            self._configure_s3(silo_settings)

    def _configure_s3(self, settings: SiloSettings) -> None:
        raw_endpoint = settings.endpoint_url or ""
        use_ssl = (not raw_endpoint) or raw_endpoint.startswith("https://")
        endpoint = raw_endpoint.removeprefix("https://").removeprefix("http://")

        key_id = settings.root_user.replace("'", "''")
        secret = settings.root_password.get_secret_value().replace("'", "''")

        clauses = [
            "TYPE S3",
            f"KEY_ID '{key_id}'",
            f"SECRET '{secret}'",
            "REGION 'us-east-1'",
            f"USE_SSL {'true' if use_ssl else 'false'}",
        ]
        if endpoint:
            clauses.append(f"ENDPOINT '{endpoint}'")
            clauses.append("URL_STYLE 'path'")

        self._conn.execute("INSTALL httpfs; LOAD httpfs;")
        self._conn.execute(
            f"CREATE OR REPLACE SECRET silo_secret ({', '.join(clauses)});"
        )

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _ensure_local_parent(self, uri: str) -> None:
        """Em disco local (testes), o DuckDB exige que a pasta pai exista."""
        if not uri.startswith("s3://"):
            Path(uri).parent.mkdir(parents=True, exist_ok=True)

    def transform_ratings(self, extraction_date: date) -> str:
        date_str = extraction_date.isoformat()
        input_uri = (
            f"{self._base_uri}/bronze/open_library/ratings/"
            f"extraction_date={date_str}/ratings.json"
        )
        output_uri = (
            f"{self._base_uri}/silver/ratings/"
            f"extraction_date={date_str}/ratings.parquet"
        )
        self._ensure_local_parent(output_uri)

        self._conn.execute(
            f"""
            COPY (
                SELECT DISTINCT ON (work_id)
                    CAST(work_id AS VARCHAR) AS work_id,
                    CAST(extraction_date AS DATE) AS extraction_date,
                    CAST(payload.summary.average AS DOUBLE) AS rating_avg,
                    CAST(payload.summary.count AS BIGINT) AS rating_count,
                    CAST(payload.summary.sortable AS DOUBLE) AS rating_sortable
                FROM read_json_auto('{input_uri}', sample_size=-1)
                WHERE work_id IS NOT NULL
                ORDER BY work_id, rating_count DESC NULLS LAST
            ) TO '{output_uri}' (FORMAT PARQUET, COMPRESSION SNAPPY);
            """
        )
        logger.info("Silver 'ratings' salva em %s", output_uri)
        return output_uri

    def transform_works(self, extraction_date: date) -> str:
        date_str = extraction_date.isoformat()
        input_uri = (
            f"{self._base_uri}/bronze/open_library/works/"
            f"extraction_date={date_str}/works.json"
        )
        output_uri = (
            f"{self._base_uri}/silver/works/extraction_date={date_str}/works.parquet"
        )
        self._ensure_local_parent(output_uri)

        self._conn.execute(
            f"""
            COPY (
                SELECT DISTINCT ON (work_id)
                    CAST(work_id AS VARCHAR) AS work_id,
                    CAST(extraction_date AS DATE) AS extraction_date,
                    COALESCE(
                        list_filter(
                            list_transform(
                                payload.subjects,
                                lambda x: TRIM(CAST(x AS VARCHAR))
                            ),
                            lambda x: x IS NOT NULL AND x != ''
                        ),
                        []::VARCHAR[]
                    ) AS subjects
                FROM read_json_auto('{input_uri}')
                WHERE work_id IS NOT NULL
            ) TO '{output_uri}' (FORMAT PARQUET, COMPRESSION SNAPPY);
            """
        )
        logger.info("Silver 'works' salva em %s", output_uri)
        return output_uri

    def transform_trending(self, extraction_date: date) -> str:
        date_str = extraction_date.isoformat()
        output_uri = (
            f"{self._base_uri}/silver/trending/"
            f"extraction_date={date_str}/trending.parquet"
        )
        self._ensure_local_parent(output_uri)

        period_queries: list[str] = []
        for period in TRENDING_PERIODS:
            input_uri = (
                f"{self._base_uri}/bronze/open_library/trending/"
                f"extraction_date={date_str}/{period}.json"
            )
            period_queries.append(
                f"""
                SELECT
                    '{period}' AS period,
                    CAST('{date_str}' AS DATE) AS extraction_date,
                    CAST(rank_position AS INTEGER) AS rank_position,
                    REPLACE(CAST(work.key AS VARCHAR), '/works/', '') AS work_id,
                    NULLIF(TRIM(CAST(work.title AS VARCHAR)), '') AS title,
                    CASE
                        WHEN TRY_CAST(work.first_publish_year AS INTEGER)
                            BETWEEN 1400 AND EXTRACT(YEAR FROM CURRENT_DATE) + 1
                        THEN TRY_CAST(work.first_publish_year AS INTEGER)
                        ELSE NULL
                    END AS first_publish_year,
                    TRY_CAST(work.edition_count AS INTEGER) AS edition_count,
                    TRY_CAST(work.cover_i AS BIGINT) AS cover_i,
                    COALESCE(
                        list_filter(
                            list_transform(
                                work.author_key,
                                lambda k: TRIM(CAST(k AS VARCHAR))
                            ),
                            lambda k: k IS NOT NULL AND k != ''
                        ),
                        []::VARCHAR[]
                    ) AS author_keys,
                    COALESCE(
                        list_filter(
                            list_transform(
                                work.author_name,
                                lambda n: TRIM(CAST(n AS VARCHAR))
                            ),
                            lambda n: n IS NOT NULL AND n != ''
                        ),
                        []::VARCHAR[]
                    ) AS author_names,
                    list_sort(
                        list_distinct(
                            COALESCE(
                                list_transform(
                                    work.language,
                                    lambda lang: CASE LOWER(TRIM(CAST(lang AS VARCHAR)))
                                        WHEN 'por' THEN 'pt'
                                        WHEN 'eng' THEN 'en'
                                        WHEN 'spa' THEN 'es'
                                        WHEN 'fre' THEN 'fr'
                                        WHEN 'ger' THEN 'de'
                                        WHEN 'ita' THEN 'it'
                                        ELSE LOWER(TRIM(CAST(lang AS VARCHAR)))
                                    END
                                ),
                                []::VARCHAR[]
                            )
                        )
                    ) AS languages,
                    COALESCE(
                        NULLIF(TRIM(json_extract_string(to_json(work), '$.availability.isbn')), ''),
                        NULLIF(TRIM(json_extract_string(to_json(work), '$.editions.docs[0].availability.isbn')), ''),
                        NULLIF(TRIM(json_extract_string(to_json(work), '$.editions.docs[0].isbn[0]')), '')
                    ) AS isbn
                FROM (
                    SELECT
                        UNNEST(works) AS work,
                        generate_subscripts(works, 1) AS rank_position
                    FROM read_json_auto('{input_uri}', sample_size=-1)
                ) AS exploded
                WHERE work.key IS NOT NULL
                """
            )

        union_sql = "\nUNION ALL\n".join(period_queries)
        self._conn.execute(
            f"""
            COPY (
                SELECT *
                FROM (
                    SELECT DISTINCT ON (period, work_id) *
                    FROM ({union_sql})
                    ORDER BY period, work_id, rank_position
                )
                ORDER BY period, rank_position
            ) TO '{output_uri}' (FORMAT PARQUET, COMPRESSION SNAPPY);
            """
        )
        logger.info("Silver 'trending' salva em %s", output_uri)
        return output_uri

    def transform_google_books(self, extraction_date: date) -> str:
        date_str = extraction_date.isoformat()
        input_uri = (
            f"{self._base_uri}/bronze/google_books/volumes/"
            f"extraction_date={date_str}/volumes.json"
        )
        output_uri = (
            f"{self._base_uri}/silver/google_books_enriched/"
            f"extraction_date={date_str}/google_books_enriched.parquet"
        )
        self._ensure_local_parent(output_uri)

        row = self._conn.execute(
            f"SELECT content FROM read_text('{input_uri}')"
        ).fetchone()
        raw_records = json.loads(row[0]) if row is not None and row[0] else []

        matched_rows = [select_best_volume(record) for record in raw_records]

        self._conn.execute(
            """
            CREATE OR REPLACE TEMP TABLE _silver_google_books (
                work_id VARCHAR,
                extraction_date DATE,
                google_volume_id VARCHAR,
                match_strategy VARCHAR,
                match_confidence VARCHAR,
                isbn_13 VARCHAR,
                isbn_10 VARCHAR,
                page_count INTEGER,
                published_year INTEGER,
                language VARCHAR,
                categories VARCHAR[],
                gb_rating_avg DOUBLE,
                gb_rating_count INTEGER,
                saleability VARCHAR,
                is_ebook BOOLEAN,
                list_price_brl DOUBLE,
                retail_price_brl DOUBLE
            );
            """
        )

        if matched_rows:
            tuples = [
                (
                    item["work_id"],
                    item["extraction_date"] or date_str,
                    item["google_volume_id"],
                    item["match_strategy"],
                    item["match_confidence"],
                    item["isbn_13"],
                    item["isbn_10"],
                    item["page_count"],
                    item["published_year"],
                    item["language"],
                    item["categories"],
                    item["gb_rating_avg"],
                    item["gb_rating_count"],
                    item["saleability"],
                    item["is_ebook"],
                    item["list_price_brl"],
                    item["retail_price_brl"],
                )
                for item in matched_rows
            ]
            self._conn.executemany(
                """
                INSERT INTO _silver_google_books VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                tuples,
            )

        self._conn.execute(
            f"""
            COPY (
                SELECT DISTINCT ON (work_id) *
                FROM _silver_google_books
                WHERE work_id IS NOT NULL
                ORDER BY work_id
            ) TO '{output_uri}' (FORMAT PARQUET, COMPRESSION SNAPPY);
            """
        )
        logger.info("Silver 'google_books_enriched' salva em %s", output_uri)
        return output_uri

    def transform_all(self, extraction_date: date) -> dict[str, str]:
        return {
            "trending": self.transform_trending(extraction_date),
            "works": self.transform_works(extraction_date),
            "ratings": self.transform_ratings(extraction_date),
            "google_books_enriched": self.transform_google_books(extraction_date),
        }
