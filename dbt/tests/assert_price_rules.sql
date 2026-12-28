select
    trending_snapshot_sk,
    saleability,
    list_price_brl,
    retail_price_brl
from {{ ref('fct_trending_snapshots') }}
where (list_price_brl is not null and list_price_brl < 0)
   or (retail_price_brl is not null and retail_price_brl < 0)
   or (
       saleability = 'NOT_FOR_SALE'
       and (list_price_brl is not null or retail_price_brl is not null)
   )
