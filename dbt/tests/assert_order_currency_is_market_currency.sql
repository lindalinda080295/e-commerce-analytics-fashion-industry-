-- every order is paid in its market's currency, otherwise the EUR conversion would use the wrong rate
-- returns the orders that break the rule (0 rows = pass)

select
    o.order_id,
    o.market_code,
    o.currency_code     as order_currency,
    m.currency_code     as market_currency
from {{ ref('stg_orders') }} as o
join {{ ref('stg_markets') }} as m
    on o.market_code = m.market_code
where o.currency_code <> m.currency_code
