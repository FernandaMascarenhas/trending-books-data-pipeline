{{ config(severity='warn') }}

select
    count(*) as total_books,
    avg(case when match_strategy = 'unmatched' then 1.0 else 0.0 end) as unmatched_rate
from {{ ref('dim_books') }}
having avg(case when match_strategy = 'unmatched' then 1.0 else 0.0 end) > 0.30
