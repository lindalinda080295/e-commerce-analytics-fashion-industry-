-- one row per email sent to a customer (customer, send date and email type together are unique)

select
    cast(customer_id as bigint)     as customer_id,
    cast(send_date as date)         as send_date,
    email_type,
    -- finding #10: the source writes true/false as the text True / False
    cast(delivered as boolean)      as is_delivered,
    cast(opened as boolean)         as is_opened,
    cast(clicked as boolean)        as is_clicked,
    _loaded_at
from {{ source('raw', 'emails') }}
