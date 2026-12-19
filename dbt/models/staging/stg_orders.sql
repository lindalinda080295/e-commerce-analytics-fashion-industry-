-- one row per order
-- finding #2: the source repeats the order header on every order line (458,061 rows for 195,701 orders).
-- group by keeps one row per order. If two lines of one order ever had different headers,
-- the order would get two rows and the unique test on order_id would fail the build

with source as (

    select
        cast(order_id as bigint)                         as order_id,
        -- finding #1: day-first text (31/12/2025 23:59:59). Read with a fixed format, never a guessed one,
        -- because 39.5% of the rows also fit month-first and would get a wrong date without any error
        strptime(order_ts, '%d/%m/%Y %H:%M:%S')          as order_ts,
        cast(customer_id as bigint)                      as customer_id,
        market_code,
        currency_code,
        channel,
        -- finding #3: origin is always "ONLINE", so it is left out
        _loaded_at
    from {{ source('raw', 'orders') }}

)

select
    order_id,
    order_ts,
    cast(order_ts as date)    as order_date,
    customer_id,
    -- finding #11: customer_id = 0 is a guest checkout. Counts in sales, not in customer KPIs
    customer_id = 0           as is_guest,
    market_code,
    currency_code,
    channel,
    max(_loaded_at)           as _loaded_at
from source
group by order_id, order_ts, customer_id, market_code, currency_code, channel
