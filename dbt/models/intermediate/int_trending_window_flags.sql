with trending as (
    select
        extraction_date,
        work_id,
        period
    from {{ ref('stg_trending') }}
),

flags as (
    select
        extraction_date,
        work_id,
        bool_or(period = 'daily') as is_in_daily,
        bool_or(period = 'weekly') as is_in_weekly,
        bool_or(period = 'monthly') as is_in_monthly
    from trending
    group by extraction_date, work_id
)

select
    extraction_date,
    work_id,
    is_in_daily,
    is_in_weekly,
    is_in_monthly,
    case
        when is_in_daily and is_in_weekly and is_in_monthly then 'Consistente'
        when is_in_daily and not is_in_monthly then 'Hype Emergente'
        else 'Em Alta'
    end as trend_profile
from flags
