select distinct
    md5(books.work_id || '|' || author_entry.author_id) as book_author_sk,
    books.work_id,
    author_entry.author_id
from {{ ref('int_books_latest') }} as books
cross join lateral unnest(books.author_keys, books.author_names)
    as author_entry(author_id, author_name)
where author_entry.author_id is not null
