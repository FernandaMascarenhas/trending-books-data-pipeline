select
    work_id,
    title,
    first_publish_year,
    publication_decade,
    edition_count,
    cover_i,
    cover_url,
    page_count,
    length_category,
    primary_language,
    isbn_13,
    google_volume_id,
    match_strategy,
    match_confidence
from {{ ref('int_books_latest') }}
