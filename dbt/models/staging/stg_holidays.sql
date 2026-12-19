-- one row per market and holiday date
-- the source calls the column `country`, but it holds market codes (GB, not UK)

select
    country             as market_code,
    cast(date as date)  as holiday_date,
    name                as holiday_name,
    _loaded_at
from {{ source('raw', 'holidays') }}
