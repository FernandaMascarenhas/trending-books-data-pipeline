select
    md5(
        trending.extraction_date::text
        || '|' || trending.period
        || '|' || trending.work_id
    ) as trending_snapshot_sk,
    trending.extraction_date,
    trending.period,
    trending.work_id,
    trending.rank_position,
    ratings.rating_avg,
    ratings.rating_count,
    ratings.rating_sortable,
    google_books.gb_rating_avg,
    google_books.gb_rating_count,
    google_books.saleability,
    google_books.is_ebook,
    google_books.list_price_brl,
    google_books.retail_price_brl,
    case
        when google_books.saleability = 'FREE'
            or coalesce(google_books.retail_price_brl, google_books.list_price_brl) = 0
            then 'Gratuito'
        when coalesce(google_books.retail_price_brl, google_books.list_price_brl) <= 20
            then 'Até R$ 20'
        when coalesce(google_books.retail_price_brl, google_books.list_price_brl) <= 50
            then 'R$ 20–50'
        when coalesce(google_books.retail_price_brl, google_books.list_price_brl) > 50
            then 'Acima de R$ 50'
        else 'Indisponível'
    end as price_tier,
    window_flags.is_in_daily,
    window_flags.is_in_weekly,
    window_flags.is_in_monthly,
    window_flags.trend_profile
from {{ ref('stg_trending') }} as trending
left join {{ ref('stg_ratings') }} as ratings
    on trending.work_id = ratings.work_id
    and trending.extraction_date = ratings.extraction_date
left join {{ ref('stg_google_books_enriched') }} as google_books
    on trending.work_id = google_books.work_id
    and trending.extraction_date = google_books.extraction_date
left join {{ ref('int_trending_window_flags') }} as window_flags
    on trending.work_id = window_flags.work_id
    and trending.extraction_date = window_flags.extraction_date
