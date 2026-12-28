select distinct on (author_entry.author_id)
    author_entry.author_id,
    author_entry.author_name
from {{ ref('int_books_latest') }} as books
cross join lateral unnest(books.author_keys, books.author_names)
    as author_entry(author_id, author_name)
where author_entry.author_id is not null
order by author_entry.author_id, author_entry.author_name
