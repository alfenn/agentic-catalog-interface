{{ config(alias='orders_clean') }}

select
    id as order_id,
    customer_id,
    cast(order_date as date) as order_date,
    lower(status) as status,
    {{ cents_to_dollars('amount_cents') }} as amount
from {{ ref('raw_orders') }}
