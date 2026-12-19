-- per order and SKU, returned + cancelled units (negative) can never be more than the units sold
-- returns the order and SKU pairs that break the rule (0 rows = pass)

select
    order_id,
    sku,
    sum(qty) filter (where line_type = 'SALE')   as sold,
    sum(qty) filter (where line_type <> 'SALE')  as back
from {{ ref('stg_order_lines') }}
group by order_id, sku
having sum(qty) < 0
