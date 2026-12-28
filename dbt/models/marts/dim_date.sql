with distinct_dates as (
    select distinct
        extraction_date as date_day
    from {{ ref('stg_trending') }}
)

select
    date_day,
    extract(year from date_day)::int as year,
    extract(month from date_day)::int as month,
    extract(day from date_day)::int as day,
    extract(isodow from date_day)::int as day_of_week,
    extract(isodow from date_day) in (6, 7) as is_weekend
from distinct_dates
