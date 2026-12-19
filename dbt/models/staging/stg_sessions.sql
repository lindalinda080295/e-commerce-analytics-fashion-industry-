-- one row per website or app visit
-- session_ts is already standard text (2024-01-01 00:01:32), unlike order_ts, so a plain cast works

select
    cast(session_id as bigint)          as session_id,
    -- finding #15: empty = not logged in
    cast(customer_id as bigint)         as customer_id,
    cast(session_ts as timestamp)       as session_ts,
    -- finding #17: a visit can pass midnight, so session_date can be the day before its order_date
    cast(session_ts as date)            as session_date,
    market_code,
    platform,
    traffic_channel,
    -- finding #10: the source writes true/false as the text True / False
    cast(added_to_cart as boolean)      as added_to_cart,
    -- finding #15: empty = the visit did not end in an order
    cast(order_id as bigint)            as order_id,
    order_id is not null                as is_converted,
    _loaded_at
from {{ source('raw', 'sessions') }}
