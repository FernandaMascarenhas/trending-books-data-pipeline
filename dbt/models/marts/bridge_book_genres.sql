select distinct
    md5(work_id || '|' || genre_id) as book_genre_sk,
    work_id,
    genre_id
from {{ ref('int_book_genres') }}
