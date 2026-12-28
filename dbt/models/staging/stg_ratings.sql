with source as (
    select * from {{ source('silver', 'ratings') }}
),

renamed as (
    select
        work_id,
        extraction_date,
        rating_avg,
        rating_count,
        rating_sortable
    from source
)

select * from renamed
