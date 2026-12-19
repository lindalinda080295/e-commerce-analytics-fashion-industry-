-- one row per SKU, prices in EUR
-- decimal(10, 2): money is stored exact to the cent (profiling: at most 2 decimals)

select
    sku,
    category,
    subcategory,
    cast(base_price as decimal(10, 2))  as base_price_eur,
    cast(unit_cost as decimal(10, 2))   as unit_cost_eur,
    cast(launch_date as date)           as launch_date,
    _loaded_at
from {{ source('raw', 'products') }}
