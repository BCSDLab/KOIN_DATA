"""현행 서비스 진입 후보와 재관측 진단을 내부 후보에 연결하고 최종 45/20 저장 구조로 반영한다.

원래 퍼널 버전은 구분해 보존한다. 모든 새 수치는 공식 검증 전 비공개다.
재관측 진단은 서비스별 공식 Entry/Any Event 리텐션과 혼용하지 않는다.
"""
from gold_funnel_current import candidate_sql,q
from gold_reporting_retention import query

def candidate_updates(p, completion_policy=None):
 if completion_policy is None:
  from gold_funnel_completion import from_environment
  from gold_funnel_current import load
  completion_policy=from_environment(p,load()) if p.get('funnel_completion_enabled') is True else None
 snapshot=q(p['snapshot_at']);build=q(p['build_id']);start=q(p['logging_start_dt']);end=q(p['metric_end_dt'])
 disabled_check="ASSERT NOT EXISTS(SELECT 1 FROM current_funnel_candidate WHERE is_complete) AS 'Completion disabled without verified policy';\n" if completion_policy is None or completion_policy.get('enabled') is not True else ''
 return candidate_sql(completion_policy=completion_policy,build=p)+disabled_check+f"""
CREATE TEMP TABLE current_funnel_arrays AS
SELECT user_pseudo_id,anchor_dt,
 ARRAY_AGG(STRUCT(funnel_id AS funnel_id,'github_current_service_entry_v1' AS funnel_version,
 TO_HEX(SHA256(TO_JSON_STRING(STRUCT(user_pseudo_id,ga_session_id)))) AS session_key,
 anchor_dt AS anchor_dt,is_complete AS is_complete,max_step_reached AS max_step_reached,total_steps AS total_steps,step_reached_at AS step_reached_at)) AS facts
FROM current_funnel_candidate WHERE NOT evidence_ambiguous GROUP BY 1,2;
ASSERT NOT EXISTS(SELECT 1 FROM current_funnel_arrays f LEFT JOIN mart_kpi_user_daily_candidate u ON u.user_pseudo_id=f.user_pseudo_id AND u.event_dt=f.anchor_dt WHERE u.user_pseudo_id IS NULL) AS 'Current funnel anchor membership';
UPDATE mart_kpi_user_daily_candidate u SET funnel_session_facts=ARRAY_CONCAT(u.funnel_session_facts,f.facts)
FROM current_funnel_arrays f WHERE u.user_pseudo_id=f.user_pseudo_id AND u.event_dt=f.anchor_dt;
ASSERT NOT EXISTS(SELECT user_pseudo_id,f.funnel_id,f.funnel_version,f.session_key FROM mart_kpi_user_daily_candidate,UNNEST(funnel_session_facts) f GROUP BY 1,2,3,4 HAVING COUNT(*)!=1) AS 'Current funnel fact key';
ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate,UNNEST(funnel_session_facts) f WHERE f.funnel_version='github_current_service_entry_v1' AND (ARRAY_LENGTH(f.step_reached_at)!=f.max_step_reached OR f.max_step_reached>f.total_steps)) AS 'Current funnel nonpublic evidence';
CREATE TEMP TABLE reporting_activity AS SELECT DISTINCT reporting_service_key,user_pseudo_id,event_dt FROM service_eligible_events;
CREATE TEMP TABLE reporting_retention_candidate AS {query()};
ASSERT NOT EXISTS(SELECT 1 FROM reporting_retention_candidate WHERE observed_return_users>observed_cohort_users OR observed_cohort_users<=0 OR rate IS NOT NULL OR numerator_users IS NOT NULL OR is_complete) AS 'Reporting retention gate';
INSERT INTO mart_service_metrics_daily_candidate
SELECT TO_HEX(SHA256(TO_JSON_STRING(STRUCT(CONCAT('observed_contract_',metric_type) AS metric_type,cohort_dt AS metric_dt,CONCAT('reporting:',reporting_service_key) AS service_name,period_n,CAST(NULL AS STRING) AS gender,CAST(NULL AS STRING) AS major,CAST(NULL AS INT64) AS entry_year,CAST(NULL AS STRING) AS user_type,'unverified' AS cohort_user_segment)))) AS metric_row_id,
 CONCAT('observed_contract_',metric_type),cohort_dt,CONCAT('reporting:',reporting_service_key),period_n,window_start_dt,window_end_dt,
 CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS INT64),CAST(NULL AS STRING),'unverified',observed_cohort_users,CAST(NULL AS INT64),FALSE,
 DATE({start}),DATE({end}),TIMESTAMP({snapshot}),{build},TIMESTAMP({snapshot})
FROM reporting_retention_candidate;
ASSERT NOT EXISTS(SELECT metric_row_id FROM mart_service_metrics_daily_candidate GROUP BY 1 HAVING COUNT(*)!=1) AS 'Expanded metric key';
ASSERT NOT EXISTS(SELECT 1 FROM mart_service_metrics_daily_candidate WHERE numerator_users IS NOT NULL OR is_complete IS DISTINCT FROM FALSE) AS 'Expanded metric nonpublic gate';
"""
