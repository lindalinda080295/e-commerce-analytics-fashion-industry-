-- one row per market and campaign
-- fixes two source problems found in profiling (phase 4, findings #4 and #5)

with source as (

    select
        campaign_id,
        market_code,
        family,
        name,
        cast(start_date as date)        as start_date,
        cast(end_date as date)          as end_date,
        cast(discount_depth as double)  as discount_depth,
        _loaded_at
    from {{ source('raw', 'campaigns') }}

)

select
    campaign_id,
    market_code,
    name                                 as campaign_name,
    -- finding #5: the source family "Promo" mixes two kinds of campaign with different effects,
    -- so for those rows the family comes from the campaign name
    case
        when name like 'Capsule drop%'  then 'Capsule drop'
        when name like 'Free shipping%' then 'Free shipping'
        else family
    end                                  as campaign_family,
    -- finding #4: 3 campaigns end before they start, so the two dates are swapped back
    least(start_date, end_date)          as start_date,
    greatest(start_date, end_date)       as end_date,
    -- source. in front: compare the dates as delivered, not the swapped ones above
    source.end_date < source.start_date  as has_swapped_dates,
    discount_depth,
    _loaded_at
from source
