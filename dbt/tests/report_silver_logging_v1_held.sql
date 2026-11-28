{{ config(enabled=var('silver_logging_v1_enabled',false) and var('silver_logging_v1_selective',false),
 severity='warn',store_failures=false,tags=['silver_logging_v1_audit']) }}
with input as (
 select * from {{ ref('silver_events_v2') }}
 where event_dt between
 {% if var('start_date',none) is not none %}parse_date('%Y%m%d','{{ var("start_date") }}'){% else %}date_sub(current_date('Asia/Seoul'),interval 3 day){% endif %}
 and
 {% if var('end_date',none) is not none %}parse_date('%Y%m%d','{{ var("end_date") }}'){% else %}date_sub(current_date('Asia/Seoul'),interval 1 day){% endif %}
), audit as ({{ silver_logging_v1_audit_query('input') }})
select * from audit where contract_status='held_for_review'
