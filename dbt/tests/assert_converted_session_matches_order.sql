-- a session with an order must agree with that order:
-- it added to cart, it is in the order's market, it starts before the order,
-- and if the visitor was logged in, it is the order's customer
-- returns the sessions that break a rule (0 rows = pass)

select
    s.session_id,
    s.order_id,
    s.added_to_cart,
    s.market_code       as session_market,
    o.market_code       as order_market,
    s.session_ts,
    o.order_ts,
    s.customer_id       as session_customer,
    o.customer_id       as order_customer
from {{ ref('stg_sessions') }} as s
join {{ ref('stg_orders') }} as o
    on s.order_id = o.order_id
where not s.added_to_cart
   or s.market_code <> o.market_code
   or s.session_ts > o.order_ts
   or s.customer_id <> o.customer_id
