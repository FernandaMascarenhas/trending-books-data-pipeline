select
    work_id,
    page_count
from {{ ref('dim_books') }}
where page_count is not null
  and page_count <= 0
