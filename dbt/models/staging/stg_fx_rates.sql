-- one row per currency and month
-- rate_per_eur = currency units per 1 EUR, so amount_eur = amount_local / rate_per_eur

select
    cast(month as date)            as rate_month,
    currency_code,
    cast(rate_per_eur as double)   as rate_per_eur,
    _loaded_at
from {{ source('raw', 'fx_rates') }}
