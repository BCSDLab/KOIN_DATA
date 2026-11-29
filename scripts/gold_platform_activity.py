"""Gold 안에 실제 플랫폼별 활동을 보존한다. Silver와 기존 사용자 속성은 수정하지 않는다."""

def pack_sql():
    return r"""
ASSERT NOT EXISTS(SELECT 1 FROM input_events WHERE user_pseudo_id IS NOT NULL AND (platform IS NULL OR platform NOT IN ('WEB','ANDROID','IOS'))) AS 'Platform inventory';
CREATE TEMP TABLE platform_services AS
SELECT event_dt,user_pseudo_id,platform,
 ARRAY_AGG(STRUCT(reporting_service_key,event_cnt_day,entry_event_cnt_day,core_action_cnt_day,session_cnt_day,engagement_msec_day) ORDER BY reporting_service_key) services
FROM (
 SELECT event_dt,user_pseudo_id,platform,reporting_service_key,COUNT(*) event_cnt_day,COUNTIF(is_entry_event IS TRUE) entry_event_cnt_day,COUNTIF(is_core_action IS TRUE) core_action_cnt_day,COUNT(DISTINCT COALESCE(custom_session_id,ga_session_id)) session_cnt_day,SUM(COALESCE(engagement_time_msec,0)) engagement_msec_day
 FROM service_eligible_events GROUP BY 1,2,3,4
) GROUP BY 1,2,3;
CREATE TEMP TABLE platform_days AS
SELECT event_dt,user_pseudo_id,platform,COUNT(*) event_cnt_day,
 COUNTIF(is_entry_event IS TRUE) entry_event_cnt_day,COUNTIF(is_core_action IS TRUE) core_action_cnt_day,COUNT(DISTINCT COALESCE(custom_session_id,ga_session_id)) session_cnt_day,SUM(COALESCE(engagement_time_msec,0)) engagement_msec_day,
 ARRAY_AGG(DISTINCT IF(SAFE_CAST(ga_session_id AS INT64)>0,TO_HEX(SHA256(TO_JSON_STRING(STRUCT(user_pseudo_id,ga_session_id)))),NULL) IGNORE NULLS) session_keys
FROM input_events WHERE user_pseudo_id IS NOT NULL GROUP BY 1,2,3;
CREATE TEMP TABLE platform_arrays AS
SELECT d.event_dt,d.user_pseudo_id,
 ARRAY_AGG(STRUCT(d.platform,d.event_cnt_day,d.entry_event_cnt_day,d.core_action_cnt_day,d.session_cnt_day,d.engagement_msec_day,d.session_keys,IFNULL(s.services,[]) AS services) ORDER BY d.platform) AS platform_activity
FROM platform_days d LEFT JOIN platform_services s USING(event_dt,user_pseudo_id,platform) GROUP BY 1,2;
ASSERT NOT EXISTS(SELECT 1 FROM platform_arrays a LEFT JOIN mart_kpi_user_daily_candidate u USING(event_dt,user_pseudo_id) WHERE u.user_pseudo_id IS NULL) AS 'Platform parent membership';
CREATE OR REPLACE TEMP TABLE mart_kpi_user_daily_candidate AS
SELECT u.*,IFNULL(p.platform_activity,[]) AS platform_activity
FROM mart_kpi_user_daily_candidate u LEFT JOIN platform_arrays p USING(event_dt,user_pseudo_id);
ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate u
 WHERE COALESCE((SELECT SUM(p.event_cnt_day) FROM UNNEST(u.platform_activity) p),0)!=u.event_cnt_day
 OR COALESCE((SELECT SUM(p.entry_event_cnt_day) FROM UNNEST(u.platform_activity) p),0)!=u.entry_event_cnt_day
 OR COALESCE((SELECT SUM(p.core_action_cnt_day) FROM UNNEST(u.platform_activity) p),0)!=u.core_action_cnt_day) AS 'Platform event conservation';
ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate u,UNNEST(u.service_activity) a
 WHERE a.event_cnt_day!=COALESCE((SELECT SUM(s.event_cnt_day) FROM UNNEST(u.platform_activity) p,UNNEST(p.services) s WHERE s.reporting_service_key=a.reporting_service_key),0)) AS 'Platform service conservation';
ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate u
 WHERE ARRAY_LENGTH(u.platform_activity)!=(SELECT COUNT(DISTINCT p.platform) FROM UNNEST(u.platform_activity) p)) AS 'Platform array key';
"""
