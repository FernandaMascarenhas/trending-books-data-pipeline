with source as (
    select * from {{ source('silver', 'trending') }}
),

renamed as (
    select
        period,
        extraction_date,
        rank_position,
        work_id,
        title,
        first_publish_year,
        edition_count,
        cover_i,
        case
            when cover_i is not null
            then 'https://covers.openlibrary.org/b/id/' || cover_i::text || '-M.jpg'
        end as cover_url,
        author_keys,
        author_names,
        languages,
        isbn
    from source
)

select * from renamed
