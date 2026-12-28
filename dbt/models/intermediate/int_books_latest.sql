with latest_trending as (
    select distinct on (work_id)
        work_id,
        title,
        first_publish_year,
        edition_count,
        cover_i,
        cover_url,
        author_keys,
        author_names,
        languages,
        isbn
    from {{ ref('stg_trending') }}
    order by work_id, extraction_date desc, rank_position asc
),

latest_google as (
    select distinct on (work_id)
        work_id,
        google_volume_id,
        match_strategy,
        match_confidence,
        isbn_13,
        page_count,
        language
    from {{ ref('stg_google_books_enriched') }}
    order by work_id, extraction_date desc
)

select
    t.work_id,
    t.title,
    t.first_publish_year,
    case
        when t.first_publish_year is not null
        then (floor(t.first_publish_year / 10.0) * 10)::int::text || 's'
    end as publication_decade,
    t.edition_count,
    t.cover_i,
    t.cover_url,
    t.author_keys,
    t.author_names,
    g.page_count,
    case
        when g.page_count < 200 then 'Curto'
        when g.page_count between 200 and 400 then 'Médio'
        when g.page_count > 400 then 'Longo'
    end as length_category,
    coalesce(g.language, t.languages[1]) as primary_language,
    coalesce(
        g.isbn_13,
        case when length(t.isbn) = 13 then t.isbn end
    ) as isbn_13,
    g.google_volume_id,
    coalesce(g.match_strategy, 'unmatched') as match_strategy,
    coalesce(g.match_confidence, 'none') as match_confidence
from latest_trending as t
left join latest_google as g
    on t.work_id = g.work_id
