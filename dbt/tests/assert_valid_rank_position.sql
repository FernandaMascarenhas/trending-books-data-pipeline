select
    extraction_date,
    period,
    rank_position,
    'out_of_range' as violation_type
from {{ ref('fct_trending_snapshots') }}
where rank_position not between 1 and 100

union all

select
    extraction_date,
    period,
    rank_position,
    'duplicate_rank' as violation_type
from {{ ref('fct_trending_snapshots') }}
group by
    extraction_date,
    period,
    rank_position
having count(*) > 1
