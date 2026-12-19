-- a sale line is booked on the order day, a cancel on the order day or later, a return after the order day
-- returns the lines that break the rule (0 rows = pass)

select
    l.order_id,
    l.line_nr,
    l.line_type,
    o.order_date,
    l.movement_date
from {{ ref('stg_order_lines') }} as l
join {{ ref('stg_orders') }} as o
    on l.order_id = o.order_id
where (l.line_type = 'SALE'   and l.movement_date <> o.order_date)
   or (l.line_type = 'CANCEL' and l.movement_date <  o.order_date)
   or (l.line_type = 'RETURN' and l.movement_date <= o.order_date)
