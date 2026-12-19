-- singular test: a test is a query that returns the rows that break the rule, so 0 rows = pass
-- dim_product (phase 8) has two levels, category then subcategory,
-- which works only if every subcategory belongs to exactly one category

select
    subcategory,
    count(distinct category) as categories
from {{ ref('stg_products') }}
group by subcategory
having count(distinct category) > 1
