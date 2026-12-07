select
    order_id,
    line_no,
    sku,
    qty
from {{ ref('raw_order_lines') }}
