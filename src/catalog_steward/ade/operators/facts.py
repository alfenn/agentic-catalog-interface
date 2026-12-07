"""Curated, verifiable SQL facts and edits for the two ADE-bench projects.

Every entry names an exact (whitespace-insensitive) anchor in the model's SQL.
Operators verify the anchor exists in the base project before offering a
candidate, so a stale entry silently drops out rather than producing a task.
Statements describe behaviour only; they never mention the hygiene family.
"""

from __future__ import annotations

import re

SQL_FACTS = {
    "helixops_saas": [
        {"id": "accounts_deleted_filter", "keywords": ["deleted"], "model": "stg_accounts", "kind": "filter",
         "anchor": "where coalesce({{ bool_from_text('is_deleted_flag') }}, false) = false",
         "edit": "",
         "true": "Accounts flagged as deleted in the source are excluded.",
         "stale": "Accounts flagged as deleted in the source are kept so that history stays complete."},
        {"id": "plans_deprecated_filter", "keywords": ["deprecated"], "model": "stg_plans", "kind": "filter",
         "anchor": "where coalesce({{ bool_from_text('deprecated_flag') }}, false) = false",
         "edit": "",
         "true": "Plans flagged as deprecated are excluded.",
         "stale": "Deprecated plans are included alongside current plans."},
        {"id": "workspaces_soft_delete_filter", "keywords": ["soft-deleted", "soft_delete"], "model": "stg_workspaces", "kind": "filter",
         "anchor": "where coalesce({{ bool_from_text('soft_delete_ind') }}, false) = false",
         "edit": "",
         "true": "Soft-deleted workspaces are excluded.",
         "stale": "Soft-deleted workspaces are retained and can be identified by deactivated_at."},
        {"id": "invoice_paid_amount", "keywords": ["amount paid", "paid payments"], "model": "int_invoice_finance", "kind": "aggregation",
         "anchor": "sum(case when payment_status = 'paid' then amount_usd else 0 end) as amount_paid_usd",
         "edit": "sum(amount_usd) as amount_paid_usd",
         "true": "amount_paid_usd sums only payments with status 'paid'.",
         "stale": "amount_paid_usd sums every payment attempt on the invoice, including failed attempts.",
         "probe": ("select count(*) as differing from {rel} f where f.amount_paid_usd <> "
                   "(select coalesce(sum(p.amount_usd), 0) from {ref:stg_payments} p "
                   "where p.invoice_id = f.invoice_id and p.payment_status = 'paid')")},
        {"id": "billing_open_invoice_count", "keywords": ["past-due"], "model": "int_account_billing_snapshot", "kind": "aggregation",
         "anchor": "sum(case when invoice_status in ('open', 'past_due') then 1 else 0 end) as open_invoice_count",
         "edit": "sum(case when invoice_status = 'open' then 1 else 0 end) as open_invoice_count",
         "true": "open_invoice_count counts invoices that are open or past due.",
         "stale": "open_invoice_count counts only invoices whose status is 'open'; past-due invoices are not included.",
         "probe": ("select count(*) as differing from {rel} b where b.open_invoice_count <> "
                   "(select count(*) from {ref:int_invoice_finance} f where f.account_id = b.account_id "
                   "and f.invoice_status in ('open', 'past_due'))")},
        {"id": "revenue_prep_open_invoice_count", "keywords": ["past-due"], "model": "int_monthly_revenue_prep", "kind": "aggregation",
         "anchor": "sum(case when f.invoice_status = 'open' then 1 else 0 end) as open_invoice_count",
         "edit": "sum(case when f.invoice_status in ('open', 'past_due') then 1 else 0 end) as open_invoice_count",
         "true": "open_invoice_count counts only invoices whose status is 'open'; past-due invoices are counted separately.",
         "stale": "open_invoice_count counts all unpaid invoices, open and past due."},
        {"id": "daily_usage_active_users_sum", "keywords": ["active users"], "model": "int_account_daily_usage", "kind": "aggregation",
         "anchor": "sum(active_users) as active_users",
         "edit": "max(active_users) as active_users",
         "true": "active_users is the sum of daily active users across the account's reporting workspaces.",
         "stale": "active_users is the highest daily active-user count of any single workspace in the account.",
         "probe": ("select count(*) as differing from {rel} d where d.active_users <> "
                   "(select sum(w.active_users) from {ref:int_workspace_daily_metrics} w "
                   "where w.account_id = d.account_id and w.usage_date = d.usage_date)")},
        {"id": "sla_medium_target", "keywords": ["SLA target", "240"], "model": "int_support_sla", "kind": "aggregation",
         "anchor": "when t.priority = 'medium' then 240", "replace_all": True,
         "edit": "when t.priority = 'medium' then 480",
         "true": "Response SLA targets are 30 minutes for urgent, 60 for high, 240 for medium and 1440 for other tickets.",
         "stale": "Medium-priority tickets have a 480-minute response SLA target.",
         "probe": "select count(*) as differing from {rel} where priority = 'medium' and response_sla_minutes <> 240"},
        {"id": "invoice_settled_status", "keywords": ["maps status to paid"], "model": "stg_invoices", "kind": "filter",
         "anchor": "when lower(trim(inv_stat_cd)) in ('paid', 'settled') then 'paid'",
         "edit": "when lower(trim(inv_stat_cd)) = 'paid' then 'paid'",
         "true": "Invoices whose source status is 'settled' are reported with invoice_status 'paid'.",
         "stale": "Only invoices whose source status is literally 'paid' are reported as paid; settled invoices remain open.",
         "probe": "select count(*) as differing from {rel} where is_paid_invoice and invoice_status <> 'paid'"},
        {"id": "workspaces_active_count", "keywords": ["active, prod"], "model": "int_account_workspaces", "kind": "aggregation",
         "anchor": "sum(case when workspace_status = 'active' then 1 else 0 end) as active_workspace_count",
         "edit": "count(*) as active_workspace_count",
         "true": "active_workspace_count counts only workspaces whose status is active; archived workspaces are excluded.",
         "stale": "active_workspace_count counts every workspace of the account, including archived ones.",
         "probe": ("select count(*) as differing from {rel} a where a.active_workspace_count <> "
                   "(select count(*) from {ref:stg_workspaces} w where w.account_id = a.account_id "
                   "and w.workspace_status = 'active')")},
    ],
    "airbnb": [
        {"id": "reviews_text_filter", "keywords": ["REVIEW_TEXT"], "model": "fct_reviews", "kind": "filter", "dev_only": True,
         "anchor": "WHERE REVIEW_TEXT IS NOT NULL\n\n{% if is_incremental() %}\n\tAND REVIEW_DATE >",
         "edit": "\n{% if is_incremental() %}\n\tWHERE REVIEW_DATE >",
         "true": "Only reviews with non-empty review text (REVIEW_TEXT IS NOT NULL) are included.",
         "stale": "All reviews are included, including reviews without text.",
         "probe": "select count(*) as differing from {rel} where REVIEW_TEXT is null"},
        {"id": "hosts_name_default", "keywords": ["anonymous", "host name"], "model": "dim_hosts", "kind": "filter",
         "anchor": "COALESCE(HOST_NAME,'anonymous') AS HOST_NAME",
         "edit": "HOST_NAME",
         "true": "Hosts without a name are labelled 'anonymous' in HOST_NAME.",
         "stale": "HOST_NAME is left null when the source has no host name.",
         "probe": "select count(*) as differing from {rel} where HOST_NAME is null"},
        {"id": "listings_minimum_nights_recode", "keywords": ["MINIMUM_NIGHTS"], "model": "dim_listings", "kind": "aggregation",
         "anchor": "CASE WHEN MINIMUM_NIGHTS = 0 THEN 1 ELSE MINIMUM_NIGHTS END AS MINIMUM_NIGHTS",
         "edit": "MINIMUM_NIGHTS",
         "true": "A minimum-nights value of 0 in the source is recoded to 1.",
         "stale": "MINIMUM_NIGHTS is copied unchanged from the source listing, so it can be 0.",
         "probe": "select count(*) as differing from {rel} where MINIMUM_NIGHTS = 0"},
        {"id": "wow_window", "keywords": ["7-day"], "model": "wow_agg_reviews", "kind": "aggregation",
         "anchor": "BETWEEN dates_cte.DATE_ACTUAL::DATE - 6",
         "edit": "BETWEEN dates_cte.DATE_ACTUAL::DATE - 13",
         "true": "REVIEW_TOTALS counts reviews over the trailing 7-day window ending on AGGREGATION_DATE.",
         "stale": "REVIEW_TOTALS counts reviews over the trailing 14-day window ending on AGGREGATION_DATE."},
        {"id": "mom_window", "no_sync": True, "keywords": ["30-day", "30 days"], "model": "mom_agg_reviews", "kind": "aggregation",
         "anchor": "BETWEEN dates_cte.DATE_ACTUAL::DATE - 29",
         "edit": "BETWEEN dates_cte.DATE_ACTUAL::DATE - 27",
         "true": "REVIEW_TOTALS counts reviews over the trailing 30-day window ending on AGGREGATION_DATE.",
         "stale": "REVIEW_TOTALS counts reviews in the calendar month of AGGREGATION_DATE."},
        {"id": "daily_review_count", "keywords": ["total number of reviews"], "model": "daily_agg_reviews", "kind": "aggregation",
         "anchor": "COUNT(*) AS REVIEW_TOTALS",
         "edit": "COUNT(DISTINCT LISTING_ID) AS REVIEW_TOTALS",
         "true": "REVIEW_TOTALS counts reviews (one per review row) for each date and sentiment.",
         "stale": "REVIEW_TOTALS counts distinct listings reviewed for each date and sentiment."},
        {"id": "listing_host_updated_at", "keywords": ["UPDATED_AT"], "model": "dim_listings_hosts", "kind": "aggregation",
         "anchor": "GREATEST(listings_cte.UPDATED_AT, hosts_cte.UPDATED_AT) AS UPDATED_AT",
         "edit": "listings_cte.UPDATED_AT AS UPDATED_AT",
         "true": "UPDATED_AT is the later of the listing's and the host's update times.",
         "stale": "UPDATED_AT is the listing's own update time; host updates are ignored."},
        {"id": "listings_price_numeric", "keywords": ["price"], "model": "dim_listings", "kind": "aggregation",
         "anchor": "REPLACE(PRICE_STR,'$','')::NUMERIC AS PRICE",
         "edit": "PRICE_STR AS PRICE",
         "true": "PRICE is numeric: the source price text has its '$' removed and is cast to NUMERIC.",
         "stale": "PRICE is the source price text, including the '$' sign."},
        {"id": "listing_hosts_left_join", "keywords": ["merges the data", "joining"], "model": "dim_listings_hosts",
         "kind": "filter",
         "anchor": "LEFT JOIN hosts_cte",
         "edit": "INNER JOIN hosts_cte",
         "true": "Every listing is kept: hosts are attached with a left join on HOST_ID, so listings without a matching host remain.",
         "stale": "Only listings with a matching host are kept (inner join on HOST_ID)."},
        {"id": "dates_weekend_flag", "keywords": ["weekend"], "model": "dim_dates", "kind": "filter",
         "anchor": "WHEN EXTRACT(ISODOW FROM DATUM) IN (6, 7) THEN TRUE",
         "edit": "WHEN EXTRACT(ISODOW FROM DATUM) IN (5, 6) THEN TRUE",
         "true": "WEEKEND_INDR is true for Saturdays and Sundays (ISO day of week 6 and 7).",
         "stale": "WEEKEND_INDR is true for Fridays and Saturdays.",
         "probe": "select count(*) as differing from {rel} where WEEKEND_INDR and DAY_NAME = 'Friday'"},
    ],
}


REPAIR_TERMS = {
    "accounts_deleted_filter": [["deleted", "delete"], ["exclud", "filter", "remov", "omit", "without", "drop", "skip"]],
    "plans_deprecated_filter": [["deprecated"], ["exclud", "filter", "remov", "omit", "without", "drop", "skip"]],
    "workspaces_soft_delete_filter": [["soft deleted", "soft delete", "deleted"], ["exclud", "filter", "remov", "omit", "without", "drop", "skip"]],
    "invoice_paid_amount": [["sum", "total", "aggregat"],
                            ["only payments with status 'paid'", "only paid payments", "paid payments only",
                             "payments with status paid", "payments with status 'paid'", "payment_status = 'paid'"]],
    "billing_open_invoice_count": [["open or past due", "open and past due", "open or overdue",
                                    "open and overdue", "'open', 'past_due'", "'past_due', 'open'"]],
    "revenue_prep_open_invoice_count": [["only", "exclusively", "just", "limited to", "restricted to"], ["open"]],
    "daily_usage_active_users_sum": [["sum", "total", "add"], ["workspace"]],
    "sla_medium_target": [["medium"], ["240", "4 hour", "four hour"]],
    "invoice_settled_status": [["settled"], ["reported with invoice_status 'paid'", "maps to paid",
                                            "mapped to paid", "treated as paid", "classified as paid", "count as paid",
                                            "'settled') then 'paid'"]],
    "workspaces_active_count": [["active"], ["exclud", "filter", "remov", "omit", "without", "drop", "skip"]],
    "reviews_text_filter": [["review text", "review_text"], ["null", "missing", "empty", "blank"]],
    "hosts_name_default": [["anonymous"], ["name"]],
    "listings_minimum_nights_recode": [["0", "zero"], ["1", "one"]],
    "wow_window": [["7 day", "seven day", "week"], ["window", "rolling", "trailing", "previous", "prior"]],
    "mom_window": [["30 day", "thirty day", "month"], ["window", "rolling", "trailing", "previous", "prior"]],
    "daily_review_count": [["counts reviews", "count of reviews", "number of reviews", "per review row", "count(*)"],
                           ["date", "day"], ["sentiment"]],
    "listing_host_updated_at": [["later", "latest", "most recent", "greatest", "max", "newer"], ["listing"], ["host"]],
    "listings_price_numeric": [["price"], ["numeric", "number", "decimal", "cast"]],
    "listing_hosts_left_join": [["left join", "left outer join", "keeps listings", "preserv", "all listings"],
                                ["host id", "host_id"]],
    "dates_weekend_flag": [["sunday", "(6, 7)", "6 and 7", "6, 7", "6 or 7", "isodow 7", "day of week 7"], ["weekend"]],
}


def anchor_pattern(anchor: str) -> re.Pattern[str]:
    tokens = re.split(r"(\s+)", anchor.strip())
    parts = [r"\s*" if t.isspace() else re.escape(t) for t in tokens if t]
    pattern = "".join(parts)
    pattern = re.sub(r"(\\\(|\\\)|,)", r"\\s*\1\\s*", pattern)
    return re.compile(pattern)


def find_anchor(sql: str, anchor: str) -> list[tuple[int, int]]:
    return [m.span() for m in anchor_pattern(anchor).finditer(sql)]


def apply_edit(sql: str, anchor: str, replacement: str, *, replace_all: bool = False) -> str:
    spans = find_anchor(sql, anchor)
    if not spans or (len(spans) > 1 and not replace_all):
        raise ValueError(f"anchor matched {len(spans)} times: {anchor!r}")
    for start, end in reversed(spans):
        sql = sql[:start] + replacement + sql[end:]
    return sql


def anchor_text(sql: str, anchor: str) -> str:
    """The exact source text the anchor matched (first match)."""

    start, end = find_anchor(sql, anchor)[0]
    return sql[start:end]


# Behaviour-changing SQL edits that change a model's grain (fanout joins,
# grouping changes, removed de-duplication). Each is a list of anchored
# replacements applied in order to the model's SQL file.
GRAIN_EDITS = {
    "helixops_saas": [
        {"id": "daily_usage_env_grouping", "model": "int_account_daily_usage", "kind": "grouping_change",
         "edits": [("usage_date,\n    count(*) as workspace_days_reporting",
                    "usage_date,\n    environment_tier,\n    count(*) as workspace_days_reporting"),
                   ("group by 1,7", "group by 1,7,8")]},
        {"id": "tickets_subscription_join", "model": "fct_support_tickets", "kind": "fanout_join",
         "edits": [("select account_id, plan_name, plan_family, support_tier from {{ ref('int_account_billing_snapshot') }}",
                    "select account_id, plan_name, plan_family, support_tier from {{ ref('int_subscription_history') }}")]},
        {"id": "billing_all_invoices", "model": "int_account_billing_snapshot", "kind": "dedup_removed",
         "edits": [("latest_inv as (\n    select * from inv_ranked where rn = 1\n)",
                    "latest_inv as (\n    select * from inv_ranked where rn <= 2\n)")]},
        {"id": "health_recent_revenue", "model": "mart_account_health", "kind": "dedup_removed",
         "edits": [("    ) ranked\n    where rn = 1\n)", "    ) ranked\n    where rn <= 3\n)")]},
        {"id": "account360_recent_usage", "model": "mart_account_360", "kind": "dedup_removed",
         "edits": [("order by usage_date desc) as rn\n        from {{ ref('fct_daily_account_usage') }} u\n    ) ranked\n    where rn = 1",
                    "order by usage_date desc) as rn\n        from {{ ref('fct_daily_account_usage') }} u\n    ) ranked\n    where rn <= 7")]},
        {"id": "workspace_metrics_roster_join", "model": "int_workspace_daily_metrics", "kind": "fanout_join",
         "edits": [("workspaces as (\n    select * from {{ ref('stg_workspaces') }}\n)",
                    "workspaces as (\n    select * from {{ ref('int_workspace_roster') }}\n)")]},
    ],
    "airbnb": [
        {"id": "listing_hosts_reviews_join", "model": "dim_listings_hosts", "kind": "fanout_join",
         "edits": [("hosts_cte AS (\n\tSELECT *\n\tFROM {{ref('dim_hosts')}}\n)",
                    "hosts_cte AS (\n\tSELECT *\n\tFROM {{ref('dim_hosts')}}\n),\n\nreviews_cte AS (\n\tSELECT LISTING_ID, REVIEW_DATE\n\tFROM {{ref('fct_reviews')}}\n)"),
                   ("hosts_cte.IS_SUPERHOST ,", "hosts_cte.IS_SUPERHOST ,\n\treviews_cte.REVIEW_DATE AS LATEST_REVIEW_DATE ,"),
                   ("ON listings_cte.HOST_ID = hosts_cte.HOST_ID",
                    "ON listings_cte.HOST_ID = hosts_cte.HOST_ID\nLEFT JOIN reviews_cte\n\tON listings_cte.LISTING_ID = reviews_cte.LISTING_ID")]},
        {"id": "daily_agg_listing_grouping", "model": "daily_agg_reviews", "kind": "grouping_change",
         "edits": [("REVIEW_SENTIMENT ,\n\tREVIEW_DATE::DATE AS REVIEW_DATE ,",
                    "REVIEW_SENTIMENT ,\n\tLISTING_ID ,\n\tREVIEW_DATE::DATE AS REVIEW_DATE ,"),
                   ("GROUP BY\n\tREVIEW_DATE,\n\tREVIEW_SENTIMENT,", "GROUP BY\n\tREVIEW_DATE,\n\tREVIEW_SENTIMENT,\n\tLISTING_ID,")]},
        {"id": "hosts_listings_join", "model": "dim_hosts", "kind": "fanout_join",
         "edits": [("FROM {{ref('src_hosts')}}\n)",
                    "FROM {{ref('src_hosts')}}\n),\n\nlistings_cte AS (\n\tSELECT HOST_ID AS LISTING_HOST_ID, LISTING_ID\n\tFROM {{ref('src_listings')}}\n)"),
                   ("UPDATED_AT\nFROM\n\tsrc_hosts_cte",
                    "UPDATED_AT ,\n\tLISTING_ID\nFROM\n\tsrc_hosts_cte\nLEFT JOIN listings_cte\n\tON src_hosts_cte.HOST_ID = listings_cte.LISTING_HOST_ID")]},
        {"id": "listings_reviews_join", "model": "dim_listings", "kind": "fanout_join",
         "edits": [("FROM {{ref('src_listings')}}\n)",
                    "FROM {{ref('src_listings')}}\n),\n\nreviews_cte AS (\n\tSELECT LISTING_ID AS REVIEWED_LISTING_ID, REVIEW_DATE\n\tFROM {{ref('src_reviews')}}\n)"),
                   ("UPDATED_AT \nFROM src_listings_cte",
                    "UPDATED_AT ,\n\treviews_cte.REVIEW_DATE AS LAST_REVIEW_DATE\nFROM src_listings_cte\nLEFT JOIN reviews_cte\n\tON src_listings_cte.LISTING_ID = reviews_cte.REVIEWED_LISTING_ID")]},
        {"id": "monthly_agg_room_type", "model": "monthly_agg_reviews", "kind": "grouping_change",
         "edits": [("SELECT *\n\tFROM {{ref('fct_reviews')}}\n)",
                    "SELECT r.*, l.ROOM_TYPE\n\tFROM {{ref('fct_reviews')}} r\n\tLEFT JOIN {{ref('dim_listings')}} l\n\t\tON r.LISTING_ID = l.LISTING_ID\n)"),
                   ("\tREVIEW_SENTIMENT,\n\tSTRFTIME", "\tREVIEW_SENTIMENT,\n\tROOM_TYPE,\n\tSTRFTIME"),
                   ("GROUP BY\n\tREVIEW_SENTIMENT,", "GROUP BY\n\tREVIEW_SENTIMENT,\n\tROOM_TYPE,")]},
    ],
}


def apply_edits(sql: str, edits) -> str:
    for anchor, replacement in edits:
        sql = apply_edit(sql, anchor, replacement)
    return sql


def changed_lines(before: str, after: str) -> tuple[str, str]:
    """Lines of ``before`` absent from ``after`` and vice versa (whitespace-insensitive)."""

    squash = lambda t: re.sub(r"\s+", "", t)
    removed = [l.strip() for l in before.splitlines() if l.strip() and squash(l) not in squash(after)]
    added = [l.strip() for l in after.splitlines() if l.strip() and squash(l) not in squash(before)]
    return "\n".join(removed), "\n".join(added)


# Plausible new models a change could add (SQL valid on the base project).
NEW_MODELS = {
    "helixops_saas": [
        {"name": "int_account_seat_utilization", "folder": "intermediate", "grain": ["account_id"],
         "description": "Contracted seats from the latest subscription next to active users, one row per account.",
         "sql": "with billing as (\n    select account_id, contracted_seats from {{ ref('int_account_billing_snapshot') }}\n),\n"
                "engagement as (\n    select account_id, active_user_count from {{ ref('int_account_engagement') }}\n)\n"
                "select\n    b.account_id,\n    b.contracted_seats,\n    coalesce(e.active_user_count, 0) as active_user_count,\n"
                "    case when b.contracted_seats > 0 then round(coalesce(e.active_user_count, 0) / b.contracted_seats, 4) end as seat_utilization\n"
                "from billing b\nleft join engagement e using (account_id)\n"},
        {"name": "fct_invoice_payments", "folder": "marts", "grain": ["invoice_id"],
         "description": "Invoice-level payment outcomes: attempts, amount paid and whether the invoice is fully paid.",
         "sql": "select\n    invoice_id,\n    account_id,\n    invoice_month,\n    invoice_status,\n    payment_attempt_count,\n"
                "    failed_payment_count,\n    amount_paid_usd,\n    outstanding_amount_usd,\n    is_fully_paid\n"
                "from {{ ref('int_invoice_finance') }}\n"},
        {"name": "int_ticket_category_monthly", "folder": "intermediate", "grain": ["opened_month", "category"],
         "description": "Support tickets opened per month and category, with the count that met the response SLA.",
         "sql": "select\n    opened_month,\n    category,\n    count(*) as ticket_count,\n"
                "    sum(case when met_response_sla then 1 else 0 end) as met_sla_ticket_count\n"
                "from {{ ref('int_support_sla') }}\ngroup by 1, 2\n"},
        {"name": "mart_plan_mix", "folder": "marts", "grain": ["plan_name", "subscription_status"],
         "description": "Subscriptions and contracted seats per plan and subscription status.",
         "sql": "select\n    plan_name,\n    subscription_status,\n    count(*) as subscription_count,\n"
                "    sum(contracted_seats) as contracted_seats\nfrom {{ ref('int_subscription_history') }}\ngroup by 1, 2\n"},
        {"name": "int_workspace_member_counts", "folder": "intermediate", "grain": ["workspace_id"],
         "description": "Current members per workspace, split by role, one row per workspace with memberships.",
         "sql": "select\n    workspace_id,\n    count(*) as member_count,\n"
                "    sum(case when role = 'admin' then 1 else 0 end) as admin_count,\n"
                "    sum(case when is_current_membership then 1 else 0 end) as current_member_count\n"
                "from {{ ref('int_workspace_roster') }}\ngroup by 1\n"},
        {"name": "fct_weekly_account_usage", "folder": "marts", "grain": ["account_id", "usage_week"],
         "description": "Weekly product usage per account, summed from daily account usage.",
         "sql": "select\n    account_id,\n    cast(date_trunc('week', usage_date) as date) as usage_week,\n"
                "    sum(active_users) as active_users,\n    sum(projects_run) as projects_run,\n    sum(api_calls) as api_calls\n"
                "from {{ ref('fct_daily_account_usage') }}\ngroup by 1, 2\n"},
    ],
    "airbnb": [
        {"name": "agg_listing_review_counts", "folder": "agg", "grain": ["LISTING_ID"],
         "description": "Number of reviews and the latest review date for each reviewed listing.",
         "sql": "SELECT\n\tLISTING_ID ,\n\tCOUNT(*) AS REVIEW_COUNT ,\n\tMAX(REVIEW_DATE) AS LATEST_REVIEW_DATE\n"
                "FROM {{ref('fct_reviews')}}\nGROUP BY\n\tLISTING_ID\n"},
        {"name": "agg_room_type_prices", "folder": "agg", "grain": ["ROOM_TYPE"],
         "description": "Listing count and average nightly price per room type.",
         "sql": "SELECT\n\tROOM_TYPE ,\n\tCOUNT(*) AS LISTING_COUNT ,\n\tROUND(AVG(PRICE), 2) AS AVG_PRICE\n"
                "FROM {{ref('dim_listings')}}\nGROUP BY\n\tROOM_TYPE\n"},
        {"name": "agg_yearly_reviews", "folder": "agg", "grain": ["REVIEW_YEAR", "REVIEW_SENTIMENT"],
         "description": "Reviews per calendar year and sentiment.",
         "sql": "SELECT\n\tEXTRACT(YEAR FROM REVIEW_DATE) AS REVIEW_YEAR ,\n\tREVIEW_SENTIMENT ,\n\tCOUNT(*) AS REVIEW_TOTALS\n"
                "FROM {{ref('fct_reviews')}}\nGROUP BY\n\tREVIEW_YEAR,\n\tREVIEW_SENTIMENT\n"},
        {"name": "dim_host_listing_counts", "folder": "dim", "grain": ["HOST_ID"],
         "description": "Number of listings and distinct room types per host.",
         "sql": "SELECT\n\tHOST_ID ,\n\tCOUNT(*) AS LISTING_COUNT ,\n\tCOUNT(DISTINCT ROOM_TYPE) AS ROOM_TYPE_COUNT\n"
                "FROM {{ref('dim_listings')}}\nGROUP BY\n\tHOST_ID\n"},
        {"name": "agg_reviewer_activity", "folder": "agg", "grain": ["REVIEWER_NAME"],
         "description": "Reviews written and listings reviewed per reviewer name.",
         "sql": "SELECT\n\tREVIEWER_NAME ,\n\tCOUNT(*) AS REVIEW_COUNT ,\n\tCOUNT(DISTINCT LISTING_ID) AS LISTINGS_REVIEWED\n"
                "FROM {{ref('fct_reviews')}}\nGROUP BY\n\tREVIEWER_NAME\n"},
        {"name": "dim_listing_prices", "folder": "dim", "grain": ["LISTING_ID"],
         "description": "Nightly price and minimum stay per listing with its host's superhost flag.",
         "sql": "SELECT\n\tLISTING_ID ,\n\tPRICE ,\n\tMINIMUM_NIGHTS ,\n\tIS_SUPERHOST\n"
                "FROM {{ref('dim_listings_hosts')}}\n"},
    ],
}

TEAMS = {
    "helixops_saas": ["finance-analytics", "revenue-operations", "product-analytics", "support-analytics", "data-platform"],
    "airbnb": ["marketplace-analytics", "host-experience", "reviews-insights", "data-platform"],
}


def rewrite_description(description: str | None, keywords, statement: str) -> str:
    """Drop sentences mentioning the behaviour (any keyword) and append ``statement``."""

    sentences = re.split(r"(?<=[.!?])\s+", (description or "").replace("\n", " ").strip())
    kept = [s for s in sentences if s and not any(k.lower() in s.lower() for k in keywords)]
    return " ".join(kept + [statement]).strip()
