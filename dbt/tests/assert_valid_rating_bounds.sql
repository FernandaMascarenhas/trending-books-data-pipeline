select
    trending_snapshot_sk,
    rating_avg,
    rating_count,
    gb_rating_avg,
    gb_rating_count
from {{ ref('fct_trending_snapshots') }}
where (rating_avg is not null and rating_avg not between 0 and 5)
   or (rating_count is not null and rating_count < 0)
   or (gb_rating_avg is not null and gb_rating_avg not between 0 and 5)
   or (gb_rating_count is not null and gb_rating_count < 0)
