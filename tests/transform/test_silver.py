import json
from datetime import date
from pathlib import Path

import duckdb

from trending_books_data_pipeline.transform.silver import SilverTransformer

EXTRACTION_DATE = date(2026, 12, 18)
DATE_STR = EXTRACTION_DATE.isoformat()


def _write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_transform_ratings_deduplicates_and_casts_types(tmp_path: Path) -> None:
    input_path = (
        tmp_path
        / f"bronze/open_library/ratings/extraction_date={DATE_STR}/ratings.json"
    )
    _write_json(
        input_path,
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "payload": {
                    "summary": {"average": 4.25, "count": 120, "sortable": 4.12}
                },
            },
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "payload": {
                    "summary": {"average": 4.99, "count": 999, "sortable": 4.90}
                },
            },
            {
                "work_id": None,
                "extraction_date": DATE_STR,
                "payload": {"summary": {"average": 3.0, "count": 10, "sortable": 2.8}},
            },
        ],
    )

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        output_uri = transformer.transform_ratings(EXTRACTION_DATE)

    rows = duckdb.sql(
        f"""
        SELECT work_id, extraction_date, rating_avg, rating_count, rating_sortable
        FROM read_parquet('{output_uri}')
        """
    ).fetchall()

    # Com ORDER BY rating_count DESC, o registro com 999 votos vence de forma determinística
    assert rows == [("OL1W", EXTRACTION_DATE, 4.99, 999, 4.90)]


def test_transform_works_cleans_subjects_and_handles_null(tmp_path: Path) -> None:
    input_path = (
        tmp_path / f"bronze/open_library/works/extraction_date={DATE_STR}/works.json"
    )
    _write_json(
        input_path,
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "payload": {"subjects": ["  Fiction ", "", None, "Sci-Fi"]},
            },
            {
                "work_id": "OL2W",
                "extraction_date": DATE_STR,
                "payload": {"subjects": None},
            },
        ],
    )

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        output_uri = transformer.transform_works(EXTRACTION_DATE)

    rows = duckdb.sql(
        f"""
        SELECT work_id, extraction_date, subjects
        FROM read_parquet('{output_uri}')
        ORDER BY work_id
        """
    ).fetchall()

    assert rows == [
        ("OL1W", EXTRACTION_DATE, ["Fiction", "Sci-Fi"]),
        ("OL2W", EXTRACTION_DATE, []),
    ]


def test_transform_trending_ranks_normalizes_languages_and_validates_year(
    tmp_path: Path,
) -> None:
    base_trending = (
        tmp_path / f"bronze/open_library/trending/extraction_date={DATE_STR}"
    )
    _write_json(
        base_trending / "daily.json",
        {
            "works": [
                {
                    "key": "/works/OL1W",
                    "title": "  Duna  ",
                    "first_publish_year": 9999,
                    "edition_count": 42,
                    "cover_i": 123456,
                    "author_key": ["OL1A"],
                    "author_name": ["Frank Herbert"],
                    "language": ["por", "eng", "jpn"],
                    "editions": {"docs": [{"availability": {"isbn": "9788576573135"}}]},
                },
                {
                    "key": "/works/OL2W",
                    "title": "O Problema dos Três Corpos",
                    "first_publish_year": 2016,
                    "edition_count": 15,
                    "cover_i": None,
                    "author_key": ["OL2A"],
                    "author_name": ["Cixin Liu"],
                    "language": ["spa", "fre", "ger", "ita"],
                },
            ]
        },
    )
    _write_json(
        base_trending / "weekly.json",
        {
            "works": [
                {
                    "key": "/works/OL1W",
                    "title": "Duna",
                    "first_publish_year": 1965,
                    "edition_count": 42,
                    "cover_i": 123456,
                    "author_key": ["OL1A"],
                    "author_name": ["Frank Herbert"],
                    "language": ["eng"],
                }
            ]
        },
    )
    _write_json(
        base_trending / "monthly.json",
        {
            "works": [
                {
                    "key": "/works/OL2W",
                    "title": "O Problema dos Três Corpos",
                    "first_publish_year": 2016,
                    "edition_count": 15,
                    "cover_i": None,
                    "author_key": ["OL2A"],
                    "author_name": ["Cixin Liu"],
                    "language": ["por"],
                }
            ]
        },
    )

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        output_uri = transformer.transform_trending(EXTRACTION_DATE)

    rows = duckdb.sql(
        f"""
        SELECT
            period,
            extraction_date,
            rank_position,
            work_id,
            title,
            first_publish_year,
            edition_count,
            cover_i,
            author_keys,
            author_names,
            languages,
            isbn
        FROM read_parquet('{output_uri}')
        ORDER BY period, rank_position
        """
    ).fetchall()

    assert rows == [
        (
            "daily",
            EXTRACTION_DATE,
            1,
            "OL1W",
            "Duna",
            None,
            42,
            123456,
            ["OL1A"],
            ["Frank Herbert"],
            ["en", "jpn", "pt"],
            "9788576573135",
        ),
        (
            "daily",
            EXTRACTION_DATE,
            2,
            "OL2W",
            "O Problema dos Três Corpos",
            2016,
            15,
            None,
            ["OL2A"],
            ["Cixin Liu"],
            ["de", "es", "fr", "it"],
            None,
        ),
        (
            "monthly",
            EXTRACTION_DATE,
            1,
            "OL2W",
            "O Problema dos Três Corpos",
            2016,
            15,
            None,
            ["OL2A"],
            ["Cixin Liu"],
            ["pt"],
            None,
        ),
        (
            "weekly",
            EXTRACTION_DATE,
            1,
            "OL1W",
            "Duna",
            1965,
            42,
            123456,
            ["OL1A"],
            ["Frank Herbert"],
            ["en"],
            None,
        ),
    ]


def test_transform_google_books_writes_typed_parquet(tmp_path: Path) -> None:
    input_path = (
        tmp_path
        / f"bronze/google_books/volumes/extraction_date={DATE_STR}/volumes.json"
    )
    _write_json(
        input_path,
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "author_searched": "Frank Herbert",
                "isbn_response": {
                    "items": [
                        {
                            "id": "gb-1",
                            "volumeInfo": {
                                "title": "Dune",
                                "pageCount": 688,
                                "publishedDate": "1965-08-01",
                                "language": "en-US",
                                "categories": ["Fiction"],
                                "averageRating": 4.5,
                                "ratingsCount": 1200,
                                "industryIdentifiers": [
                                    {"type": "ISBN_13", "identifier": "9780441172719"}
                                ],
                            },
                            "saleInfo": {
                                "saleability": "FOR_SALE",
                                "isEbook": True,
                                "listPrice": {"amount": 49.9, "currencyCode": "BRL"},
                                "retailPrice": {"amount": 39.9, "currencyCode": "BRL"},
                            },
                        }
                    ]
                },
                "fallback_response": None,
            },
            {
                "work_id": "OL2W",
                "extraction_date": DATE_STR,
                "author_searched": "Autor Desconhecido",
                "isbn_response": None,
                "fallback_response": {"items": []},
            },
        ],
    )

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        output_uri = transformer.transform_google_books(EXTRACTION_DATE)

    rows = duckdb.sql(
        f"""
        SELECT
            work_id,
            extraction_date,
            google_volume_id,
            match_strategy,
            match_confidence,
            isbn_13,
            isbn_10,
            page_count,
            published_year,
            language,
            categories,
            gb_rating_avg,
            gb_rating_count,
            saleability,
            is_ebook,
            list_price_brl,
            retail_price_brl
        FROM read_parquet('{output_uri}')
        ORDER BY work_id
        """
    ).fetchall()

    assert rows == [
        (
            "OL1W",
            EXTRACTION_DATE,
            "gb-1",
            "isbn_exact",
            "high",
            "9780441172719",
            None,
            688,
            1965,
            "en",
            ["Fiction"],
            4.5,
            1200,
            "FOR_SALE",
            True,
            49.9,
            39.9,
        ),
        (
            "OL2W",
            EXTRACTION_DATE,
            None,
            "unmatched",
            "none",
            None,
            None,
            None,
            None,
            None,
            [],
            None,
            None,
            None,
            None,
            None,
            None,
        ),
    ]


def test_transform_google_books_empty_input_keeps_schema(tmp_path: Path) -> None:
    input_path = (
        tmp_path
        / f"bronze/google_books/volumes/extraction_date={DATE_STR}/volumes.json"
    )
    _write_json(input_path, [])

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        output_uri = transformer.transform_google_books(EXTRACTION_DATE)

    result = duckdb.sql(f"SELECT * FROM read_parquet('{output_uri}')")
    assert result.fetchall() == []
    assert len(result.columns) == 17


def test_transform_all_generates_all_silver_datasets(tmp_path: Path) -> None:
    trending_dir = tmp_path / f"bronze/open_library/trending/extraction_date={DATE_STR}"
    work_item = {
        "key": "/works/OL1W",
        "title": "Dune",
        "first_publish_year": 1965,
        "edition_count": 42,
        "cover_i": 123456,
        "author_key": ["OL1A"],
        "author_name": ["Frank Herbert"],
        "language": ["eng"],
    }
    for period in ("daily", "weekly", "monthly"):
        _write_json(trending_dir / f"{period}.json", {"works": [work_item]})

    _write_json(
        tmp_path / f"bronze/open_library/works/extraction_date={DATE_STR}/works.json",
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "payload": {"subjects": ["Sci-Fi"]},
            }
        ],
    )
    _write_json(
        tmp_path
        / f"bronze/open_library/ratings/extraction_date={DATE_STR}/ratings.json",
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "payload": {"summary": {"average": 4.5, "count": 10, "sortable": 4.2}},
            }
        ],
    )
    _write_json(
        tmp_path
        / f"bronze/google_books/volumes/extraction_date={DATE_STR}/volumes.json",
        [
            {
                "work_id": "OL1W",
                "extraction_date": DATE_STR,
                "author_searched": None,
                "isbn_response": None,
                "fallback_response": {"items": []},
            }
        ],
    )

    with SilverTransformer(base_uri=str(tmp_path)) as transformer:
        outputs = transformer.transform_all(EXTRACTION_DATE)

    assert set(outputs.keys()) == {
        "trending",
        "works",
        "ratings",
        "google_books_enriched",
    }
    for output_uri in outputs.values():
        assert Path(output_uri).exists()
