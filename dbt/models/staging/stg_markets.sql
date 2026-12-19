-- one row per market
-- cast with cast(), not try_cast(): profiling (phase 4) found no bad values,
-- so a value that does not convert is a new problem and should stop the build

select
    market_code,
    country                   as country_name,
    currency_code,
    cast(launch_date as date) as launch_date,
    _loaded_at
from {{ source('raw', 'markets') }}
