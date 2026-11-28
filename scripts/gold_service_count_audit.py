"""관측 서비스 사용자·DAU의 독립 계산. 임시 테이블 외 쓰기는 없다."""
import json
from gold_service_extension import registry

def audit_sql(meta):
 rev,groups,rules=registry()
 def lit(x):return json.dumps(x,ensure_ascii=False)
 if rev!=meta['logging_spec_revision']:raise ValueError('Gold specification differs from GitHub contract')
 rows=','.join('STRUCT('+','.join(lit(x) for x in r)+')' for r in rules)
 snap=lit(meta['snapshot_at']);start=lit(meta['start_dt']);end=lit(meta['end_dt']);build=lit(meta['build_id'])
 return f"""CREATE TEMP TABLE expected_events AS
SELECT DISTINCT e.event_id,e.event_dt,e.user_pseudo_id,e.event_at,e.platform,r.service_key
FROM `kap-chat.silver.silver_events_v2` AS e FOR SYSTEM_TIME AS OF TIMESTAMP({snap})
JOIN UNNEST(ARRAY<STRUCT<service_key STRING,label STRING,event_name STRING,category STRING,platform STRING,logical_service STRING,route_policy STRING>>[{rows}]) r
ON (CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END)=r.label
AND e.event_name=r.event_name AND e.event_category=r.category AND e.platform=r.platform AND e.service_name=r.logical_service
WHERE e.event_dt BETWEEN DATE({start}) AND DATE({end}) AND e.user_pseudo_id IS NOT NULL
AND (r.route_policy='any' OR COALESCE(REGEXP_CONTAINS(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),FALSE));
CREATE TEMP TABLE expected_daily_units AS
WITH platform_counts AS (
 SELECT event_dt,user_pseudo_id,service_key,platform,COUNT(*) n,MAX(event_at) latest FROM expected_events GROUP BY 1,2,3,4
)
SELECT event_dt,user_pseudo_id,service_key,SUM(n) expected_event_count,
 ARRAY_AGG(STRUCT(platform,n,latest) ORDER BY n DESC,latest DESC,platform ASC LIMIT 1)[OFFSET(0)].platform expected_platform
FROM platform_counts GROUP BY 1,2,3;
CREATE TEMP TABLE audit_failures AS
SELECT 'user_day_membership' check_name,COUNT(*) failures FROM expected_daily_units e FULL JOIN `kap-chat.gold.mart_service_user_daily` a ON a.event_dt=e.event_dt AND a.user_pseudo_id=e.user_pseudo_id AND a.reporting_service_key=e.service_key
WHERE a.user_pseudo_id IS NULL OR e.user_pseudo_id IS NULL
UNION ALL SELECT 'event_counts',COUNT(*) FROM expected_daily_units e JOIN `kap-chat.gold.mart_service_user_daily` a ON a.event_dt=e.event_dt AND a.user_pseudo_id=e.user_pseudo_id AND a.reporting_service_key=e.service_key WHERE e.expected_event_count IS DISTINCT FROM a.event_cnt_day
UNION ALL SELECT 'dominant_platform',COUNT(*) FROM expected_daily_units e JOIN `kap-chat.gold.mart_service_user_daily` a ON a.event_dt=e.event_dt AND a.user_pseudo_id=e.user_pseudo_id AND a.reporting_service_key=e.service_key WHERE e.expected_platform IS DISTINCT FROM a.platform_dominant
UNION ALL SELECT 'unexpected_build',COUNT(*) FROM `kap-chat.gold.mart_service_user_daily` WHERE build_id!={build}
UNION ALL SELECT 'duplicate_gold_units',COUNT(*) FROM (SELECT event_dt,user_pseudo_id,reporting_service_key FROM `kap-chat.gold.mart_service_user_daily` GROUP BY 1,2,3 HAVING COUNT(*)!=1)
UNION ALL SELECT 'unobserved_fake_users',COUNT(*) FROM `kap-chat.gold.vw_service_usage_daily` WHERE NOT is_observed AND (user_pseudo_id IS NOT NULL OR event_cnt_day IS NOT NULL)
UNION ALL SELECT 'unexpected_service',COUNT(*) FROM `kap-chat.gold.mart_service_user_daily` WHERE reporting_service_key IN ('03','09','10') OR (reporting_service_key='23' AND platform_dominant!='WEB');
ASSERT NOT EXISTS(SELECT 1 FROM audit_failures WHERE failures!=0) AS 'Service count independent audit';
SELECT 'checks' section,TO_JSON_STRING(ARRAY_AGG(t)) detail FROM audit_failures t
UNION ALL SELECT 'usage',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT c.service_label,COUNT(DISTINCT e.user_pseudo_id) users,COALESCE(SUM(e.expected_event_count),0) events
 FROM `kap-chat.gold.dim_logging_services` c LEFT JOIN expected_daily_units e ON e.service_key=c.reporting_service_key GROUP BY 1) t
UNION ALL SELECT 'dau',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT e.event_dt,c.service_label,COUNT(DISTINCT e.user_pseudo_id) users
 FROM expected_daily_units e JOIN `kap-chat.gold.dim_logging_services` c ON e.service_key=c.reporting_service_key GROUP BY 1,2) t
UNION ALL SELECT 'platform_usage',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT e.expected_platform platform,c.service_label,COUNT(DISTINCT e.user_pseudo_id) users FROM expected_daily_units e JOIN `kap-chat.gold.dim_logging_services` c ON e.service_key=c.reporting_service_key GROUP BY 1,2) t
UNION ALL SELECT 'daily_sum_vs_period',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT c.service_label,COUNT(*) user_day_sum,COUNT(DISTINCT e.user_pseudo_id) period_users FROM expected_daily_units e JOIN `kap-chat.gold.dim_logging_services` c ON e.service_key=c.reporting_service_key GROUP BY 1) t;"""
