"""서비스 그래프 틀·현행 퍼널 경로 목록. 미검증 수치는 NULL로 보존한다."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def stage_rows():
 p=json.loads((ROOT/'contracts/gold_funnel_steps.json').read_text());rows=[]
 for f in p['funnels']:
  for s in f['steps']:
   values=[f['reporting_service_key'],f['funnel_id'],f['title'],str(s['step_no'])+'. '+s['label'],', '.join(f['supported_platforms'])]
   rows.append('STRUCT('+','.join(json.dumps(x,ensure_ascii=False) for x in values)+','+str(s['step_no'])+')')
 return ','.join(rows)
def _base_view_sql(layout='four_table_v1'):
 if layout=='two_table_v1':
  from gold_two_table import catalog_select
  catalog=catalog_select()
 elif layout=='four_table_v1':catalog='SELECT * FROM `kap-chat.gold.dim_logging_services`'
 else:raise ValueError('Unknown Gold storage layout')
 stages=stage_rows()
 return f"""CREATE OR REPLACE VIEW `kap-chat.gold.vw_service_graph_readiness` AS
WITH catalog AS ({catalog}),
stages AS (SELECT * FROM UNNEST(ARRAY<STRUCT<service_key STRING,configured_funnel_id STRING,funnel_title STRING,step_label STRING,supported_platforms STRING,step_no INT64>>[{stages}])),
slots AS (
 SELECT c.*, 'funnel' AS graph_type,dt AS metric_dt,CAST(NULL AS INT64) period_n,s.step_no,s.step_label,s.configured_funnel_id,s.funnel_title,s.supported_platforms
 FROM catalog c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(c.history_start_dt,c.history_end_dt)) dt LEFT JOIN stages s ON s.service_key=c.reporting_service_key
 UNION ALL SELECT c.*,'cohort',dt,n,CAST(NULL AS INT64),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING)
 FROM catalog c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(c.history_start_dt,c.history_end_dt)) dt CROSS JOIN UNNEST(ARRAY_CONCAT(GENERATE_ARRAY(0,14), [30])) n
 UNION ALL SELECT c.*,'curve',dt,n,CAST(NULL AS INT64),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING)
 FROM catalog c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(c.history_start_dt,c.history_end_dt)) dt CROSS JOIN UNNEST(GENERATE_ARRAY(0,8)) n
 UNION ALL SELECT c.*,'churn',week_start,CAST(NULL AS INT64),CAST(NULL AS INT64),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING),CAST(NULL AS STRING) FROM catalog c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(DATE_TRUNC(c.history_start_dt,WEEK(MONDAY)),DATE_TRUNC(c.history_end_dt,WEEK(MONDAY)),INTERVAL 7 DAY)) week_start
), funnel_facts AS (
 SELECT u.event_dt,u.user_pseudo_id,u.build_id,f.* FROM `kap-chat.gold.mart_kpi_user_daily` u,UNNEST(u.funnel_session_facts) f
 WHERE f.funnel_version='github_current_service_entry_v1'
), reporting_metrics AS (
 SELECT service_name,metric_dt,metric_type,period_n,build_id,SUM(denominator_users) denominator_users,
 IF(COUNTIF(is_complete IS DISTINCT FROM TRUE)=0,SUM(numerator_users),NULL) numerator_users,
 COUNTIF(is_complete IS DISTINCT FROM TRUE)=0 AS is_complete
 FROM `kap-chat.gold.mart_service_metrics_daily` WHERE STARTS_WITH(metric_type,'observed_contract_retention_') GROUP BY 1,2,3,4,5
)
SELECT s.reporting_service_key,s.service_label,s.graph_type,s.metric_dt,FORMAT_DATE('%m-%d',s.metric_dt) cohort_label,s.period_n,
 CONCAT(IF(s.graph_type='curve','W','D'),CAST(s.period_n AS STRING)) period_label,s.step_no,s.step_label,
 -- These diagnostic metrics remain nonpublic until official activity semantics are verified.
 CAST(NULL AS FLOAT64) rate,
 IF(f.is_complete AND f.max_step_reached>=s.step_no,1,NULL) reached_users,
 IF(s.graph_type='funnel',f.is_complete IS TRUE,FALSE) metric_ready,
 CASE WHEN s.graph_type='churn' THEN '서비스 이탈 정의·계산 대기' WHEN s.graph_type='funnel' AND s.configured_funnel_id IS NULL THEN '퍼널 미정의' ELSE '계산 검사 통과·공개 검증 대기' END data_status,
 s.history_start_dt,s.history_end_dt,s.build_id,s.logging_spec_revision,s.configured_funnel_id,s.funnel_title,s.supported_platforms,
 f.user_pseudo_id,f.max_step_reached,f.total_steps,f.session_key AS diagnostic_session_key,
 m.denominator_users AS diagnostic_cohort_users,m.numerator_users AS verified_return_users
FROM slots s
LEFT JOIN funnel_facts f ON s.graph_type='funnel' AND f.funnel_id=s.configured_funnel_id AND f.event_dt=s.metric_dt AND f.build_id=s.build_id
LEFT JOIN reporting_metrics m ON s.graph_type IN ('cohort','curve') AND m.service_name=CONCAT('reporting:',s.reporting_service_key)
 AND m.metric_dt=s.metric_dt AND m.period_n=s.period_n AND m.build_id=s.build_id
 AND m.metric_type=IF(s.graph_type='cohort','observed_contract_retention_daily','observed_contract_retention_weekly')"""
def view_sql(layout='four_table_v1'):
 if layout=='four_table_v1':
  return _base_view_sql(layout)
 from gold_followup_observation import append_sql
 from gold_cohort_observation import append_observation_columns
 prefix='CREATE OR REPLACE VIEW `kap-chat.gold.vw_service_graph_readiness` AS\n'
 base=_base_view_sql(layout)
 if not base.startswith(prefix):raise ValueError('Unexpected view statement')
 policy=json.loads((ROOT/'contracts/gold_followup_policy.json').read_text())
 return prefix+append_sql(append_observation_columns(base[len(prefix):]),policy['service_nonreturn_definition_approved'])

def catalog_sql():
 return """CREATE OR REPLACE VIEW `kap-chat.gold.vw_logging_funnel_catalog` AS
SELECT DISTINCT reporting_service_key,service_label,configured_funnel_id,funnel_title,supported_platforms,logging_spec_revision
FROM `kap-chat.gold.vw_service_graph_readiness` WHERE graph_type='funnel' AND configured_funnel_id IS NOT NULL"""

def platform_sql():
 return "CREATE OR REPLACE VIEW `kap-chat.gold.dim_reporting_platforms` AS SELECT platform AS platform_dominant FROM UNNEST(['WEB','ANDROID','IOS']) platform"
