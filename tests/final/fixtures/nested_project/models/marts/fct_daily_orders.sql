{% set kept = ['completed'] %}

with orders as (
    select * from {{ ref('stg_orders') }}
),

lines as (
    select order_id, count(*) as line_count
    from {{ ref('stg_order_lines') }}
    group by 1
)

select
    o.order_date,
    count(*) as order_count,
    sum(o.amount) as revenue,
    sum(coalesce(l.line_count, 0)) as line_count
from orders o
left join lines l on o.order_id = l.order_id
where o.status in ({% for status in kept %}'{{ status }}'{% if not loop.last %}, {% endif %}{% endfor %})
group by 1
