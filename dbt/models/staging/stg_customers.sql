-- one row per account
-- guest orders use customer_id = 0, which has no row here (it gets its own "guest" row in dim_customer, phase 8)

with source as (

    select
        cast(customer_id as bigint)          as customer_id,
        country                              as market_code,
        cast(creation_date as date)          as creation_date,
        cast(birth_date as date)             as birth_date,
        gender,
        cast(subscription_date as date)      as subscription_date,
        cast(unsubscription_date as date)    as unsubscription_date,
        _loaded_at
    from {{ source('raw', 'customers') }}

)

select
    customer_id,
    market_code,
    creation_date,
    -- finding #7: 1,000 accounts have no creation date. Kept empty, and left out of rules that need it (new buyer, CAC)
    creation_date is null                         as is_creation_date_missing,
    -- finding #12: birth date is empty for about 70%, age is used only where it is known
    birth_date,
    -- finding #14: "unknown" is kept as its own value
    gender,
    -- finding #13: empty subscription_date = never subscribed, empty unsubscription_date = still subscribed
    subscription_date,
    unsubscription_date,
    -- finding #6: the source keeps only the last subscription date, so a customer who unsubscribed
    -- and subscribed again has an unsubscribe date before it. They count as subscribed from subscription_date on
    coalesce(unsubscription_date < subscription_date, false) as is_resubscribed,
    _loaded_at
from source
