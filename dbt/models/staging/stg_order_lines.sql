-- one row per order line: sale, return and cancel lines, kept as they are (finding #9)
-- returns and cancels are linked to their sale line in the intermediate layer (order + SKU), never by line_nr
--
-- exception to "one source per staging model": the line has no currency or date of its own,
-- so the order's currency and month come from stg_orders, and the rate from stg_fx_rates.
-- A rate lookup is not a business rule, so the conversion stays here (finding #8)

with lines as (

    select
        cast(order_id as bigint)            as order_id,
        cast(line_nr as integer)            as line_nr,
        sku,
        line_type,
        cast(qty as integer)                as qty,
        cast(gross as decimal(10, 2))       as gross_local,
        cast(discount as decimal(10, 2))    as discount_local,
        cast(movement_date as date)         as movement_date,
        _loaded_at
    from {{ source('raw', 'order_lines') }}

),

orders as (

    select order_id, order_date, currency_code
    from {{ ref('stg_orders') }}

),

fx_rates as (

    select rate_month, currency_code, rate_per_eur
    from {{ ref('stg_fx_rates') }}

)

select
    lines.order_id,
    lines.line_nr,
    lines.sku,
    lines.line_type,
    -- returns and cancels are negative: qty, gross and discount are all below 0 on those lines
    lines.qty,
    orders.currency_code,
    lines.gross_local,
    lines.discount_local,
    -- rate of the ORDER's month, also for a return booked months later (docs/brief.md, section 4)
    fx_rates.rate_per_eur,
    lines.gross_local / fx_rates.rate_per_eur       as gross_eur,
    lines.discount_local / fx_rates.rate_per_eur    as discount_eur,
    -- day the line is booked: the order day for sales, the return or cancel day for the others
    lines.movement_date,
    lines._loaded_at
from lines
-- left join: a line whose order or rate is missing stays in the model with an empty gross_eur,
-- and the not_null test on gross_eur fails, instead of the line silently disappearing
left join orders
    on lines.order_id = orders.order_id
left join fx_rates
    on  fx_rates.currency_code = orders.currency_code
    and fx_rates.rate_month    = date_trunc('month', orders.order_date)
