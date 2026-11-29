import sys
from pathlib import Path
root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root/'scripts'))
from gold_platform_activity import pack_sql
from gold_followup_observation import retention_sql,nonreturn_sql,range_sql
import argparse
s="""CREATE TEMP TABLE input_events AS
SELECT DATE(dt) event_dt,uid user_pseudo_id,platform,sid ga_session_id,CAST(NULL AS STRING) custom_session_id,TRUE is_entry_event,FALSE is_core_action,10 engagement_time_msec,service reporting_service_key
FROM UNNEST([STRUCT('2026-11-02' AS dt,'u1' AS uid,'ANDROID' AS platform,'1' AS sid,'shop' AS service),('2026-11-02','u1','IOS','2','food'),('2026-11-02','u2','ANDROID','3','shop'),('2026-11-03','u1','IOS','4','shop'),('2026-11-09','u1','ANDROID','5','shop')]);
CREATE TEMP TABLE service_eligible_events AS SELECT * FROM input_events;
CREATE TEMP TABLE mart_kpi_user_daily_candidate AS
WITH services AS (SELECT event_dt,user_pseudo_id,reporting_service_key,COUNT(*) event_cnt_day FROM input_events GROUP BY 1,2,3), packed AS (SELECT event_dt,user_pseudo_id,ARRAY_AGG(STRUCT(reporting_service_key,event_cnt_day)) service_activity FROM services GROUP BY 1,2)
SELECT e.event_dt,e.user_pseudo_id,COUNT(*) event_cnt_day,COUNTIF(is_entry_event) entry_event_cnt_day,COUNTIF(is_core_action) core_action_cnt_day,ANY_VALUE(p.service_activity) service_activity
FROM input_events e JOIN packed p USING(event_dt,user_pseudo_id) GROUP BY 1,2;
"""+pack_sql()+"""
ASSERT (SELECT ARRAY_LENGTH(platform_activity)=2 FROM mart_kpi_user_daily_candidate WHERE user_pseudo_id='u1' AND event_dt=DATE('2026-11-02')) AS 'Multiple platforms preserved';
ASSERT (SELECT SUM(p.event_cnt_day)=5 FROM mart_kpi_user_daily_candidate u,UNNEST(platform_activity) p) AS 'All platform event counts';
ASSERT (SELECT SUM(s.event_cnt_day)=5 FROM mart_kpi_user_daily_candidate u,UNNEST(platform_activity) p,UNNEST(p.services) s) AS 'All service platform counts';
CREATE TEMP TABLE fixture_gold AS
WITH seed_rows AS (
 SELECT dt,'clock' uid,'WEB' platform,CAST(NULL AS STRING) service FROM UNNEST(GENERATE_DATE_ARRAY(DATE('2026-11-02'),DATE('2026-11-29'))) dt
 UNION ALL SELECT DATE(dt),uid,platform,service FROM UNNEST([STRUCT('2026-11-02' AS dt,'u1' AS uid,'ANDROID' AS platform,'shop' AS service),('2026-11-02','u2','ANDROID','shop'),('2026-11-02','u3','IOS','shop'),('2026-11-03','u1','IOS','shop'),('2026-11-08','u3','IOS','shop'),('2026-11-09','u1','ANDROID','shop')])
)
SELECT dt event_dt,uid user_pseudo_id,DATE('2026-11-02') event_complete_start_dt,DATE('2026-11-29') event_complete_dt,TIMESTAMP('2026-11-30') user_snapshot_at,'one' build_id,1 is_active_any_event,DATE('2026-11-02') first_seen_dt,IF(dt=DATE('2026-11-02'),1,0) is_new_user,
 [STRUCT(platform,1 AS event_cnt_day,IF(service IS NULL,0,1) AS entry_event_cnt_day,IF(service IS NULL,ARRAY<STRUCT<reporting_service_key STRING,event_cnt_day INT64>>[],[STRUCT(service AS reporting_service_key,1 AS event_cnt_day)]) AS services)] platform_activity
FROM seed_rows;
"""
def q(query):return query.replace('`kap-chat.gold.mart_kpi_user_daily`','fixture_gold')
s+='CREATE TEMP TABLE range_facts AS '+q(range_sql())+';\n'
s+="""ASSERT (SELECT COUNT(DISTINCT observation_user_id)=4 FROM range_facts WHERE metric_dt=DATE('2026-11-02') AND observation_window_available) AS 'Range denominator includes mature nonreturners';
ASSERT (SELECT COUNT(DISTINCT IF(ARRAY_LENGTH(observation_return_platforms)>0,observation_user_id,NULL))=2 FROM range_facts WHERE metric_dt=DATE('2026-11-02')) AS 'D1 D7 Entry return only and D0 excluded';
"""
s+='CREATE TEMP TABLE retention AS '+q(retention_sql())+';\n'
s+="""
ASSERT (SELECT COUNT(DISTINCT observation_user_id)=3 FROM retention WHERE reporting_service_key='shop' AND graph_type='cohort' AND metric_dt=DATE('2026-11-02') AND period_n=0) AS 'Complete baseline denominator';
ASSERT (SELECT COUNT(DISTINCT IF('IOS' IN UNNEST(observation_return_platforms),observation_user_id,NULL))=1 FROM retention WHERE reporting_service_key='shop' AND graph_type='cohort' AND metric_dt=DATE('2026-11-02') AND period_n=1) AS 'Cross-platform return represented';
ASSERT (SELECT COUNT(DISTINCT IF('ANDROID' IN UNNEST(observation_return_platforms),observation_user_id,NULL))=0 FROM retention WHERE reporting_service_key='shop' AND graph_type='cohort' AND metric_dt=DATE('2026-11-02') AND platform_dominant='ANDROID' AND period_n=1) AS 'Return platform respects selection';
ASSERT (SELECT COUNT(DISTINCT IF(ARRAY_LENGTH(observation_return_platforms)>0,observation_user_id,NULL))=2 AND LOGICAL_AND(observation_window_available) FROM retention WHERE reporting_service_key='shop' AND graph_type='curve' AND metric_dt=DATE('2026-11-02') AND period_n=1) AS 'Weekly window OR counts users once';
ASSERT (SELECT COUNTIF(ARRAY_LENGTH(observation_return_platforms)>0)=0 AND LOGICAL_AND(observation_window_available) FROM retention WHERE reporting_service_key='shop' AND graph_type='curve' AND metric_dt=DATE('2026-11-02') AND period_n=2) AS 'Observed no-return week is zero';
ASSERT (SELECT NOT LOGICAL_OR(observation_window_available) FROM retention WHERE reporting_service_key='shop' AND graph_type='curve' AND metric_dt=DATE('2026-11-02') AND period_n=4) AS 'Incomplete future week unavailable';
"""
s+='CREATE TEMP TABLE nonreturn AS '+q(nonreturn_sql(True))+';\n'
s+="""
ASSERT (SELECT COUNT(DISTINCT observation_user_id)=3 AND COUNT(DISTINCT IF(ARRAY_LENGTH(observation_return_platforms)=0,observation_user_id,NULL))=2 FROM nonreturn WHERE reporting_service_key='shop' AND metric_dt=DATE('2026-11-02') AND observation_window_available) AS 'Calendar next-week denominator and nonreturn';
"""
s+='CREATE TEMP TABLE pending_nonreturn AS '+q(nonreturn_sql(False))+';\n'
s+="ASSERT (SELECT COUNTIF(observation_window_available)=0 FROM pending_nonreturn WHERE reporting_service_key='shop') AS 'Unapproved nonreturn definition blocked';\nDELETE FROM fixture_gold WHERE event_dt=DATE('2026-11-04');\n"
s+='CREATE TEMP TABLE range_hole AS '+q(range_sql())+';\n'
s+="ASSERT (SELECT COUNTIF(observation_window_available)=0 FROM range_hole WHERE metric_dt=DATE('2026-11-02')) AS 'Early return cannot bypass missing range day';\n"
s+='CREATE TEMP TABLE with_hole AS '+q(retention_sql())+';\n'
s+="ASSERT (SELECT NOT LOGICAL_OR(observation_window_available) FROM with_hole WHERE reporting_service_key='shop' AND graph_type='curve' AND metric_dt=DATE('2026-11-02') AND period_n=1) AS 'Missing middle day blocks full-week evaluation';\nUPDATE fixture_gold SET build_id='other' WHERE user_pseudo_id='u2';\n"
s+='CREATE TEMP TABLE mixed_build AS '+q(retention_sql())+';\n'
s+="ASSERT (SELECT COUNT(*)=0 FROM mixed_build) AS 'Mixed batches fail closed';\nSELECT 16 AS passed_checks;\n"
if __name__=='__main__':
 parser=argparse.ArgumentParser(description='Generate temporary-table-only platform semantics fixture')
 parser.add_argument('--output',type=Path,required=True)
 args=parser.parse_args();args.output.write_text(s)
