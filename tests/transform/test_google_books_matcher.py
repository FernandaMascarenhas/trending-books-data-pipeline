import pytest

from trending_books_data_pipeline.transform.google_books_matcher import (
    author_matches,
    clean_page_count,
    extract_isbns,
    extract_published_year,
    is_noise_volume,
    normalize_language,
    select_best_volume,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (320, 320),
        (0, None),
        (-10, None),
        (True, None),
        ("320", None),
        (None, None),
    ],
)
def test_clean_page_count(raw: object, expected: int | None) -> None:
    assert clean_page_count(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2019-08-21", 2019),
        ("2018-10", 2018),
        ("2018", 2018),
        ("1399", None),
        ("2099", None),
        ("invalid", None),
        (None, None),
    ],
)
def test_extract_published_year(raw: object, expected: int | None) -> None:
    assert extract_published_year(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("pt-BR", "pt"),
        ("en-US", "en"),
        ("  ES  ", "es"),
        ("", None),
        (None, None),
    ],
)
def test_normalize_language(raw: object, expected: str | None) -> None:
    assert normalize_language(raw) == expected


def test_extract_isbns_ignores_other_types() -> None:
    identifiers = [
        {"type": "OTHER", "identifier": "OCLC:123456"},
        {"type": "ISBN_10", "identifier": "0441172717"},
        {"type": "ISBN_13", "identifier": "9780441172719"},
    ]
    assert extract_isbns(identifiers) == ("9780441172719", "0441172717")


@pytest.mark.parametrize(
    ("volume_info", "expected"),
    [
        ({"title": "Atomic Habits", "subtitle": "A Summary Guide"}, True),
        ({"title": "Resumo de Hábitos Atômicos"}, True),
        ({"title": "Dune Workbook"}, True),
        ({"title": "Dune", "subtitle": "A Novel"}, False),
        ({}, False),
    ],
)
def test_is_noise_volume(volume_info: dict[str, object], expected: bool) -> None:
    assert is_noise_volume(volume_info) is expected


def test_author_matches_ignores_case_and_accents() -> None:
    assert author_matches("José Saramago", ["JOSE SARAMAGO"]) is True
    assert author_matches(None, ["Qualquer Autor"]) is True
    assert author_matches("Frank Herbert", ["Isaac Asimov"]) is False
    assert author_matches("Frank Herbert", []) is False


def test_select_best_volume_prefers_complete_isbn_exact() -> None:
    record = {
        "work_id": "OL1W",
        "extraction_date": "2026-12-18",
        "author_searched": "Frank Herbert",
        "isbn_response": {
            "items": [
                {
                    "id": "gb-isbn-complete",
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
    }

    row = select_best_volume(record)

    assert row["google_volume_id"] == "gb-isbn-complete"
    assert row["match_strategy"] == "isbn_exact"
    assert row["match_confidence"] == "high"
    assert row["page_count"] == 688
    assert row["published_year"] == 1965
    assert row["language"] == "en"
    assert row["isbn_13"] == "9780441172719"
    assert row["list_price_brl"] == 49.9
    assert row["retail_price_brl"] == 39.9


def test_select_best_volume_filters_noise_and_picks_best_fallback() -> None:
    record = {
        "work_id": "OL1W",
        "extraction_date": "2026-12-18",
        "author_searched": "Frank Herbert",
        "isbn_response": None,
        "fallback_response": {
            "items": [
                {
                    "id": "gb-noise",
                    "volumeInfo": {
                        "title": "Book Summary: Dune",
                        "authors": ["Frank Herbert"],
                        "language": "en",
                        "pageCount": 50,
                    },
                    "saleInfo": {"saleability": "FOR_SALE"},
                },
                {
                    "id": "gb-wrong-lang",
                    "volumeInfo": {
                        "title": "Dune",
                        "authors": ["Frank Herbert"],
                        "language": "fr",
                        "pageCount": 700,
                    },
                    "saleInfo": {"saleability": "FOR_SALE"},
                },
                {
                    "id": "gb-valid-best",
                    "volumeInfo": {
                        "title": "Duna",
                        "authors": ["Frank Herbert"],
                        "language": "pt-BR",
                        "pageCount": 680,
                        "categories": ["Ficção Científica"],
                    },
                    "saleInfo": {
                        "saleability": "FOR_SALE",
                        "listPrice": {"amount": -10.0, "currencyCode": "BRL"},
                    },
                },
            ]
        },
    }

    row = select_best_volume(record)

    assert row["google_volume_id"] == "gb-valid-best"
    assert row["match_strategy"] == "title_author_fallback"
    assert row["match_confidence"] == "medium"
    assert row["language"] == "pt"
    assert row["list_price_brl"] is None


def test_select_best_volume_keeps_partial_isbn_over_empty_fallback() -> None:
    record = {
        "work_id": "OL2W",
        "extraction_date": "2026-12-18",
        "author_searched": "Isaac Asimov",
        "isbn_response": {
            "items": [
                {
                    "id": "gb-isbn-partial",
                    "volumeInfo": {"title": "Foundation", "pageCount": 0},
                    "saleInfo": {
                        "saleability": "NOT_FOR_SALE",
                        "listPrice": {"amount": 25.0, "currencyCode": "BRL"},
                    },
                }
            ]
        },
        "fallback_response": {
            "items": [
                {
                    "id": "gb-fallback-empty",
                    "volumeInfo": {
                        "title": "Foundation",
                        "authors": ["Isaac Asimov"],
                        "language": "en",
                        "pageCount": 0,
                    },
                    "saleInfo": {"saleability": "NOT_FOR_SALE"},
                }
            ]
        },
    }

    row = select_best_volume(record)

    assert row["google_volume_id"] == "gb-isbn-partial"
    assert row["match_strategy"] == "isbn_exact_partial"
    assert row["match_confidence"] == "high"
    assert row["list_price_brl"] is None


def test_select_best_volume_unmatched() -> None:
    record = {
        "work_id": "OL3W",
        "extraction_date": "2026-12-18",
        "author_searched": "Autor X",
        "isbn_response": None,
        "fallback_response": {"items": []},
    }

    row = select_best_volume(record)

    assert row["google_volume_id"] is None
    assert row["match_strategy"] == "unmatched"
    assert row["match_confidence"] == "none"
    assert row["categories"] == []
