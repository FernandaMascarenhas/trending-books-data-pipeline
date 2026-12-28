with source as (
    select * from {{ source('silver', 'google_books_enriched') }}
),

renamed as (
    select
        work_id,
        extraction_date,
        google_volume_id,
        match_strategy,
        match_confidence,
        isbn_13,
        isbn_10,
        page_count,
        published_year,
        language,
        categories,
        gb_rating_avg,
        gb_rating_count,
        saleability,
        is_ebook,
        list_price_brl,
        retail_price_brl
    from source
)

select * from renamed
