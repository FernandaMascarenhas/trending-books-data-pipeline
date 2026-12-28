with latest_works as (
    select distinct on (work_id)
        work_id,
        subjects
    from {{ ref('stg_works') }}
    order by work_id, extraction_date desc
),

latest_google as (
    select distinct on (work_id)
        work_id,
        categories
    from {{ ref('stg_google_books_enriched') }}
    order by work_id, extraction_date desc
),

raw_tags as (
    select
        w.work_id,
        tag as raw_tag
    from latest_works as w
    cross join lateral unnest(w.subjects) as tag

    union all

    select
        g.work_id,
        tag as raw_tag
    from latest_google as g
    cross join lateral unnest(g.categories) as tag
),

normalized as (
    select
        work_id,
        case
            when raw_tag ilike '%true crime%' then 'True Crime'
            when raw_tag ilike '%science fiction%'
                or raw_tag ilike '%sci-fi%'
                or raw_tag ilike '%fantasy%'
                or raw_tag ilike '%dystopia%'
                then 'Science Fiction & Fantasy'
            when raw_tag ilike '%romance%' then 'Romance'
            when raw_tag ilike '%mystery%'
                or raw_tag ilike '%thriller%'
                or raw_tag ilike '%suspense%'
                or raw_tag ilike '%detective%'
                then 'Mystery & Thriller'
            when raw_tag ilike '%horror%' then 'Horror'
            when raw_tag ilike '%young adult%'
                or raw_tag ilike '%juvenile%'
                or raw_tag ilike '%children%'
                then 'Young Adult & Children'
            when raw_tag ilike '%self-help%'
                or raw_tag ilike '%self-actualization%'
                or raw_tag ilike '%self-improvement%'
                or raw_tag ilike '%habit%'
                or raw_tag ilike '%motivation%'
                or raw_tag ilike '%personal growth%'
                then 'Self-Help'
            when raw_tag ilike '%business%'
                or raw_tag ilike '%economics%'
                or raw_tag ilike '%finance%'
                or raw_tag ilike '%leadership%'
                or raw_tag ilike '%management%'
                or raw_tag ilike '%success%'
                then 'Business & Economics'
            when raw_tag ilike '%psychology%'
                or raw_tag ilike '%persuasion%'
                or raw_tag ilike '%influence%'
                or raw_tag ilike '%behavior%'
                then 'Psychology'
            when raw_tag ilike '%biography%'
                or raw_tag ilike '%autobiography%'
                or raw_tag ilike '%memoir%'
                then 'Biography & Memoir'
            when raw_tag ilike '%history%'
                or raw_tag ilike '%historical%'
                then 'History'
            when raw_tag ilike '%philosophy%'
                or raw_tag ilike '%religion%'
                or raw_tag ilike '%spirituality%'
                then 'Philosophy & Religion'
            when raw_tag ilike '%health%'
                or raw_tag ilike '%fitness%'
                or raw_tag ilike '%medicine%'
                then 'Health & Fitness'
            when raw_tag ilike '%science%'
                or raw_tag ilike '%technology%'
                or raw_tag ilike '%computer%'
                then 'Science & Technology'
            when raw_tag ilike '%fiction%'
                or raw_tag ilike '%novel%'
                or raw_tag ilike '%literature%'
                then 'Fiction'
        end as genre_name
    from raw_tags
),

deduplicated as (
    select distinct
        work_id,
        genre_name
    from normalized
    where genre_name is not null
)

select
    work_id,
    md5(genre_name) as genre_id,
    genre_name
from deduplicated
