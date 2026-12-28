with source as (
    select * from {{ source('silver', 'works') }}
),

renamed as (
    select
        work_id,
        extraction_date,
        subjects
    from source
)

select * from renamed
