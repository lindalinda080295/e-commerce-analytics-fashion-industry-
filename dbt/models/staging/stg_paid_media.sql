-- one row per market, day and paid channel, spend in local currency and in EUR
--
-- same exception as stg_order_lines: the source has no currency column, so the currency comes
-- from stg_markets and the rate of the spend month from stg_fx_rates

with spend as (

    select
        cast(date as date)                  as spend_date,
        market_code,
        channel,
        cast(spend as decimal(10, 2))       as spend_local,
        _loaded_at
    from {{ source('raw', 'paid_media') }}

),

markets as (

    select market_code, currency_code
    from {{ ref('stg_markets') }}

),

fx_rates as (

    select rate_month, currency_code, rate_per_eur
    from {{ ref('stg_fx_rates') }}

)

select
    spend.spend_date,
    spend.market_code,
    -- same names as traffic_channel in stg_sessions, so spend and attributed orders can be joined for ROAS
    spend.channel,
    markets.currency_code,
    spend.spend_local,
    fx_rates.rate_per_eur,
    spend.spend_local / fx_rates.rate_per_eur   as spend_eur,
    spend._loaded_at
from spend
-- left join for the same reason as in stg_order_lines: a missing rate gives an empty spend_eur and fails its test
left join markets
    on spend.market_code = markets.market_code
left join fx_rates
    on  fx_rates.currency_code = markets.currency_code
    and fx_rates.rate_month    = date_trunc('month', spend.spend_date)
