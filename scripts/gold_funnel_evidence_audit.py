"""Raw 필드와 Silver 키의 검증용 대조. Gold 모델 입력·원문을 수정하지 않는다."""
import datetime,json
from gold_funnel_current import load,q

def sql(meta):
 p=load();assert p['spec_revision']==meta['logging_spec_revision'];rows=set()
 for f in p['funnels']:
  for step in f['steps']:
   for c in step['contracts']:
    if c['platform'] not in f['supported_platforms']:continue
    vals=[q(f['funnel_id']),str(step['step_no']),q(c['label']),q(c['event_name']),q(c['category']),q(c['platform']),"ARRAY<STRING>["+','.join(q(x) for x in c['screen_views'])+"]",'TRUE' if c['value_required'] else 'FALSE',q(c['fixed_value']) if c['fixed_value'] is not None else 'CAST(NULL AS STRING)',"ARRAY<STRING>["+','.join(q(x) for x in c['allowed_values'])+"]"]
    rows.add('STRUCT('+','.join(vals)+')')
 inv=','.join(sorted(rows));start=datetime.date.fromisoformat(meta['start_dt']);end=datetime.date.fromisoformat(meta['end_dt']);raw=[];day=start-datetime.timedelta(days=1)
 while day<=end:
  raw.append("SELECT * FROM `kap-chat.analytics_432041405.events_"+day.strftime('%Y%m%d')+"` FOR SYSTEM_TIME AS OF TIMESTAMP("+q(meta['snapshot_at'])+")")
  day+=datetime.timedelta(days=1)
 raw=' UNION ALL '.join(raw)
 return f"""CREATE TEMP TABLE raw_scope AS
SELECT r.*,ARRAY(SELECT AS STRUCT ep.key,ep.value FROM UNNEST(r.event_params) ep ORDER BY ep.key,TO_JSON_STRING(ep.value)) canonical_params
FROM ({raw}) r WHERE DATE(TIMESTAMP_MICROS(event_timestamp),'Asia/Seoul') BETWEEN DATE({q(meta['start_dt'])}) AND DATE({q(meta['end_dt'])});
CREATE TEMP TABLE raw_keys AS
SELECT TO_HEX(SHA256(TO_JSON_STRING(STRUCT(stream_id,user_pseudo_id,event_timestamp,event_name,event_bundle_sequence_id,batch_event_index,canonical_params AS event_params)))) event_id,
 platform,event_name,user_pseudo_id,stream_id,event_timestamp,
 (SELECT COALESCE(ep.value.string_value,CAST(ep.value.int_value AS STRING),CAST(ep.value.float_value AS STRING),CAST(ep.value.double_value AS STRING)) FROM UNNEST(canonical_params) ep WITH OFFSET n WHERE ep.key='event_label' ORDER BY n LIMIT 1) event_label,
 (SELECT COALESCE(ep.value.string_value,CAST(ep.value.int_value AS STRING)) FROM UNNEST(canonical_params) ep WITH OFFSET n WHERE ep.key='event_category' ORDER BY n LIMIT 1) event_category,
 (SELECT COALESCE(ep.value.string_value,CAST(ep.value.int_value AS STRING),CAST(ep.value.float_value AS STRING),CAST(ep.value.double_value AS STRING)) FROM UNNEST(canonical_params) ep WITH OFFSET n WHERE ep.key='value' ORDER BY n LIMIT 1) actual_value,
 (SELECT COALESCE(ep.value.string_value,CAST(ep.value.int_value AS STRING)) FROM UNNEST(canonical_params) ep WITH OFFSET n WHERE ep.key='screen_view' ORDER BY n LIMIT 1) custom_screen_view,
 (SELECT COALESCE(ep.value.string_value,CAST(ep.value.int_value AS STRING)) FROM UNNEST(canonical_params) ep WITH OFFSET n WHERE ep.key='ga_session_id' ORDER BY n LIMIT 1) ga_session_id,
 (SELECT COUNT(*) FROM UNNEST(canonical_params) ep WHERE ep.key='screen_view') screen_param_occurrences
FROM raw_scope
QUALIFY ROW_NUMBER() OVER(PARTITION BY event_id ORDER BY event_id)=1;
CREATE TEMP TABLE silver_scope AS SELECT event_id,user_pseudo_id,event_name FROM `kap-chat.silver.silver_events_v2` FOR SYSTEM_TIME AS OF TIMESTAMP({q(meta['snapshot_at'])}) WHERE event_dt BETWEEN DATE({q(meta['start_dt'])}) AND DATE({q(meta['end_dt'])});
CREATE TEMP TABLE field_comparison AS
WITH inventory AS (SELECT * FROM UNNEST(ARRAY<STRUCT<funnel_id STRING,step_no INT64,event_label STRING,event_name STRING,category STRING,platform STRING,expected_screens ARRAY<STRING>,value_required BOOL,fixed_value STRING,allowed_values ARRAY<STRING>>>[{inv}])), candidates AS (
 SELECT e.*,r.funnel_id,r.step_no,
 e.custom_screen_view IN UNNEST(r.expected_screens) AS screen_matches,
 (NOT r.value_required OR NULLIF(TRIM(e.actual_value),'') IS NOT NULL)
 AND (r.fixed_value IS NULL OR e.actual_value=r.fixed_value)
 AND (ARRAY_LENGTH(r.allowed_values)=0 OR e.actual_value IN UNNEST(r.allowed_values)) AS value_matches
 FROM raw_keys e JOIN inventory r ON (CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END)=r.event_label
 AND e.event_name=r.event_name AND e.event_category=r.category AND e.platform=r.platform
)
SELECT event_id,funnel_id,step_no,platform,ANY_VALUE(event_label) event_label,
 LOGICAL_OR(COALESCE(screen_matches,FALSE)) screen_matches,LOGICAL_OR(COALESCE(value_matches,FALSE)) value_matches,
 LOGICAL_OR(COALESCE(screen_matches AND value_matches,FALSE)) both_match,
 LOGICAL_OR(custom_screen_view IS NULL OR TRIM(custom_screen_view)='') screen_missing,
 MAX(screen_param_occurrences)>1 duplicate_screen_parameter
FROM candidates GROUP BY 1,2,3,4;
CREATE TEMP TABLE label_only_checks AS
WITH inventory AS (SELECT * FROM UNNEST(ARRAY<STRUCT<funnel_id STRING,step_no INT64,event_label STRING,event_name STRING,category STRING,platform STRING,expected_screens ARRAY<STRING>,value_required BOOL,fixed_value STRING,allowed_values ARRAY<STRING>>>[{inv}])), hits AS (
 SELECT e.event_id,e.platform,e.event_label,r.funnel_id,r.step_no,
 e.platform=r.platform AS supported_scope,
 e.platform=r.platform AND e.event_name=r.event_name AS name_matches,
 e.platform=r.platform AND e.event_category=r.category AS category_matches
 FROM raw_keys e JOIN inventory r ON (CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END)=r.event_label
)
SELECT event_id,platform,event_label,funnel_id,step_no,LOGICAL_OR(supported_scope) supported_scope,LOGICAL_OR(COALESCE(name_matches,FALSE)) name_matches,LOGICAL_OR(COALESCE(category_matches,FALSE)) category_matches FROM hits GROUP BY 1,2,3,4,5;
SELECT 'event_vs_parameter' section,TO_JSON_STRING(ARRAY_AGG(t)) detail FROM (
 SELECT platform,event_name,COUNT(*) unique_raw_events,COUNTIF(custom_screen_view IS NOT NULL) with_custom_screen_view FROM raw_keys WHERE event_name IN ('DA1','DA2','screen_view') GROUP BY 1,2) t
UNION ALL SELECT 'snapshot_event_keys',TO_JSON_STRING(STRUCT(
 (SELECT COUNT(*) FROM raw_keys WHERE user_pseudo_id IS NOT NULL) AS raw_eligible_unique,
 (SELECT COUNT(*) FROM silver_scope WHERE user_pseudo_id IS NOT NULL) AS silver_eligible,
 (SELECT COUNT(*) FROM raw_keys r LEFT JOIN silver_scope s USING(event_id) WHERE r.user_pseudo_id IS NOT NULL AND s.event_id IS NULL) AS raw_not_in_silver,
 (SELECT COUNT(*) FROM silver_scope s LEFT JOIN raw_keys r USING(event_id) WHERE s.user_pseudo_id IS NOT NULL AND r.event_id IS NULL) AS silver_not_in_raw))
UNION ALL SELECT 'funnel_field_checks',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT funnel_id,step_no,platform,COUNT(*) observed_events,COUNTIF(NOT screen_matches) screen_mismatch,COUNTIF(screen_missing) screen_missing,COUNTIF(NOT value_matches) value_mismatch,COUNTIF(NOT both_match) any_mismatch,COUNTIF(duplicate_screen_parameter) duplicate_screen_keys
 FROM field_comparison GROUP BY 1,2,3) t
UNION ALL SELECT 'screen_mismatch_labels',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT event_label,platform,COUNT(*) mismatch_events FROM field_comparison WHERE NOT screen_matches GROUP BY 1,2) t
UNION ALL SELECT 'label_only_field_checks',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT funnel_id,step_no,platform,COUNT(*) label_observations,COUNTIF(supported_scope AND NOT name_matches) event_name_mismatch,COUNTIF(supported_scope AND NOT category_matches) category_mismatch,COUNTIF(NOT supported_scope) full_funnel_platform_unavailable FROM label_only_checks GROUP BY 1,2,3) t
UNION ALL SELECT 'label_only_issues',TO_JSON_STRING(ARRAY_AGG(t)) FROM (
 SELECT event_label,platform,COUNTIF(NOT name_matches) event_name_mismatch,COUNTIF(NOT category_matches) category_mismatch FROM label_only_checks WHERE supported_scope AND (NOT name_matches OR NOT category_matches) GROUP BY 1,2) t
UNION ALL SELECT 'source_session_keys',TO_JSON_STRING(STRUCT(COUNT(*) AS keys_checked,COUNTIF(streams>1) AS multi_stream_keys)) FROM (
 SELECT user_pseudo_id,ga_session_id,COUNT(DISTINCT stream_id) streams FROM raw_keys WHERE user_pseudo_id IS NOT NULL AND SAFE_CAST(ga_session_id AS INT64)>0 GROUP BY 1,2);"""
