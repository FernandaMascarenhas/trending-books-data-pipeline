select
    work_id,
    first_publish_year
from {{ ref('dim_books') }}
where first_publish_year is not null
  and (
      first_publish_year < 1400
      or first_publish_year > extract(year from current_date)::int + 1
  )
