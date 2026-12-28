import re
import unicodedata
from datetime import date
from typing import Any

NOISE_TERMS = (
    "book summary",
    "study guide",
    "conversation starters",
    "summary",
    "resumo",
    "workbook",
    "companion",
    "memoir",
    "analysis",
)

ALLOWED_FALLBACK_LANGUAGES = {"pt", "en"}
YEAR_PATTERN = re.compile(r"^(\d{4})")


def _strip_accents(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _normalize_text(text: str) -> str:
    return _strip_accents(text).lower().strip()


def clean_page_count(raw: Any) -> int | None:
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    return raw if raw > 0 else None


def extract_published_year(raw: Any) -> int | None:
    if not isinstance(raw, str):
        return None
    match = YEAR_PATTERN.match(raw.strip())
    if not match:
        return None
    year = int(match.group(1))
    max_year = date.today().year + 1
    if 1400 <= year <= max_year:
        return year
    return None


def normalize_language(raw: Any) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().lower()
    if not cleaned:
        return None
    return cleaned.split("-")[0]


def extract_isbns(identifiers: Any) -> tuple[str | None, str | None]:
    isbn_13: str | None = None
    isbn_10: str | None = None

    if not isinstance(identifiers, list):
        return None, None

    for item in identifiers:
        if not isinstance(item, dict):
            continue
        id_type = item.get("type")
        identifier = item.get("identifier")
        if not isinstance(identifier, str) or not identifier.strip():
            continue
        cleaned = identifier.strip()
        if id_type == "ISBN_13" and isbn_13 is None:
            isbn_13 = cleaned
        elif id_type == "ISBN_10" and isbn_10 is None:
            isbn_10 = cleaned

    return isbn_13, isbn_10


def is_noise_volume(volume_info: dict[str, Any]) -> bool:
    parts: list[str] = []
    for field in ("title", "subtitle"):
        value = volume_info.get(field)
        if isinstance(value, str) and value.strip():
            parts.append(_normalize_text(value))

    if not parts:
        return False

    combined = " ".join(parts)
    return any(re.search(rf"\b{re.escape(term)}\b", combined) for term in NOISE_TERMS)


def author_matches(expected_author: str | None, volume_authors: Any) -> bool:
    if expected_author is None or not expected_author.strip():
        return True
    if not isinstance(volume_authors, list) or not volume_authors:
        return False

    expected_norm = _normalize_text(expected_author)
    for author in volume_authors:
        if not isinstance(author, str) or not author.strip():
            continue
        candidate_norm = _normalize_text(author)
        if expected_norm in candidate_norm or candidate_norm in expected_norm:
            return True
    return False


def _extract_price_brl(sale_info: dict[str, Any], field: str) -> float | None:
    if sale_info.get("saleability") == "NOT_FOR_SALE":
        return None
    price_obj = sale_info.get(field)
    if not isinstance(price_obj, dict):
        return None
    if price_obj.get("currencyCode") != "BRL":
        return None
    amount = price_obj.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        return None
    if amount < 0:
        return None
    return float(amount)


def _is_complete_item(item: dict[str, Any]) -> bool:
    volume_info = item.get("volumeInfo")
    sale_info = item.get("saleInfo")
    page_count = (
        clean_page_count(volume_info.get("pageCount"))
        if isinstance(volume_info, dict)
        else None
    )
    saleability = sale_info.get("saleability") if isinstance(sale_info, dict) else None
    return page_count is not None and saleability == "FOR_SALE"


def _score_fallback_candidate(item: dict[str, Any]) -> int:
    volume_info = item.get("volumeInfo")
    sale_info = item.get("saleInfo")
    if not isinstance(volume_info, dict):
        return 0

    page_count = clean_page_count(volume_info.get("pageCount"))
    saleability = sale_info.get("saleability") if isinstance(sale_info, dict) else None
    categories = volume_info.get("categories")
    has_categories = isinstance(categories, list) and len(categories) > 0

    if page_count is not None and saleability == "FOR_SALE":
        return 3
    if page_count is not None and has_categories:
        return 2
    if page_count is not None:
        return 1
    return 0


def _build_flat_row(
    record: dict[str, Any],
    item: dict[str, Any] | None,
    match_strategy: str,
    match_confidence: str,
) -> dict[str, Any]:
    work_id = record.get("work_id")
    extraction_date = record.get("extraction_date")

    if item is None:
        return {
            "work_id": work_id,
            "extraction_date": extraction_date,
            "google_volume_id": None,
            "match_strategy": match_strategy,
            "match_confidence": match_confidence,
            "isbn_13": None,
            "isbn_10": None,
            "page_count": None,
            "published_year": None,
            "language": None,
            "categories": [],
            "gb_rating_avg": None,
            "gb_rating_count": None,
            "saleability": None,
            "is_ebook": None,
            "list_price_brl": None,
            "retail_price_brl": None,
        }

    volume_info = item.get("volumeInfo")
    volume_info = volume_info if isinstance(volume_info, dict) else {}
    sale_info = item.get("saleInfo")
    sale_info = sale_info if isinstance(sale_info, dict) else {}

    isbn_13, isbn_10 = extract_isbns(volume_info.get("industryIdentifiers"))
    raw_categories = volume_info.get("categories")
    categories = (
        [c.strip() for c in raw_categories if isinstance(c, str) and c.strip()]
        if isinstance(raw_categories, list)
        else []
    )
    avg_rating = volume_info.get("averageRating")
    ratings_count = volume_info.get("ratingsCount")
    is_ebook = sale_info.get("isEbook")

    return {
        "work_id": work_id,
        "extraction_date": extraction_date,
        "google_volume_id": item.get("id"),
        "match_strategy": match_strategy,
        "match_confidence": match_confidence,
        "isbn_13": isbn_13,
        "isbn_10": isbn_10,
        "page_count": clean_page_count(volume_info.get("pageCount")),
        "published_year": extract_published_year(volume_info.get("publishedDate")),
        "language": normalize_language(volume_info.get("language")),
        "categories": categories,
        "gb_rating_avg": (
            float(avg_rating)
            if isinstance(avg_rating, (int, float)) and not isinstance(avg_rating, bool)
            else None
        ),
        "gb_rating_count": (
            int(ratings_count)
            if isinstance(ratings_count, int) and not isinstance(ratings_count, bool)
            else None
        ),
        "saleability": sale_info.get("saleability"),
        "is_ebook": is_ebook if isinstance(is_ebook, bool) else None,
        "list_price_brl": _extract_price_brl(sale_info, "listPrice"),
        "retail_price_brl": _extract_price_brl(sale_info, "retailPrice"),
    }


def _first_item(response: Any) -> dict[str, Any] | None:
    if not isinstance(response, dict):
        return None
    items = response.get("items")
    if not isinstance(items, list) or not items:
        return None
    first = items[0]
    return first if isinstance(first, dict) else None


def select_best_volume(record: dict[str, Any]) -> dict[str, Any]:
    isbn_item = _first_item(record.get("isbn_response"))

    if isbn_item is not None and _is_complete_item(isbn_item):
        return _build_flat_row(
            record=record,
            item=isbn_item,
            match_strategy="isbn_exact",
            match_confidence="high",
        )

    fallback_response = record.get("fallback_response")
    fallback_items = (
        fallback_response.get("items") if isinstance(fallback_response, dict) else None
    )
    expected_author = record.get("author_searched")
    expected_author = expected_author if isinstance(expected_author, str) else None

    valid_candidates: list[tuple[int, dict[str, Any]]] = []
    if isinstance(fallback_items, list):
        for item in fallback_items:
            if not isinstance(item, dict):
                continue
            volume_info = item.get("volumeInfo")
            if not isinstance(volume_info, dict):
                continue
            if is_noise_volume(volume_info):
                continue
            lang = normalize_language(volume_info.get("language"))
            if lang not in ALLOWED_FALLBACK_LANGUAGES:
                continue
            if not author_matches(expected_author, volume_info.get("authors")):
                continue

            valid_candidates.append((_score_fallback_candidate(item), item))

    if valid_candidates:
        best_score, best_item = max(valid_candidates, key=lambda pair: pair[0])
        if isbn_item is None or best_score > 0:
            confidence = "medium" if best_score >= 2 else "low"
            return _build_flat_row(
                record=record,
                item=best_item,
                match_strategy="title_author_fallback",
                match_confidence=confidence,
            )

    if isbn_item is not None:
        return _build_flat_row(
            record=record,
            item=isbn_item,
            match_strategy="isbn_exact_partial",
            match_confidence="high",
        )

    return _build_flat_row(
        record=record,
        item=None,
        match_strategy="unmatched",
        match_confidence="none",
    )
