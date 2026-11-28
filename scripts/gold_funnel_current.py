"""현행 명세 기반 서비스 진입 클릭 퍼널. 공개 승인은 별도다."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def load():
 from gold_service_extension import registry
 rev,groups,inventory=registry();p=json.loads((ROOT/'contracts/gold_funnel_steps.json').read_text())
 if p['spec_revision']!=rev:raise ValueError('Funnel specification revision changed')
 if p.get('one_funnel_per_service') and len({f['reporting_service_key'] for f in p['funnels']})!=len(p['funnels']):raise ValueError('One funnel per service required')
 for f in p['funnels']:
  if f['reporting_service_key'] not in groups or len(f['steps'])<2:raise ValueError('Invalid funnel service')
  seen={};platforms=[]
  for n,s in enumerate(f['steps'],1):
   if s['step_no']!=n or not s['contracts']:raise ValueError('Invalid funnel step')
   platforms.append({c['platform'] for c in s['contracts']})
   for c in s['contracts']:
    tup=(f['reporting_service_key'],c['label'],c['event_name'],c['category'],c['platform'],c['logical_service'],c['route_policy'])
    if tup not in inventory:raise ValueError('Funnel uses a noncurrent contract')
    token=(c['label'],c['event_name'],c['category'],c['platform'])
    if token in seen and seen[token]!=n:raise ValueError('Same contract assigned to multiple steps')
    seen[token]=n
  if set(f['supported_platforms'])!=set.intersection(*platforms):raise ValueError('Unsupported funnel platform')
 return p

def q(s):return json.dumps(s,ensure_ascii=False)
def candidate_sql(source='input_events',target='current_funnel_candidate',completion_policy=None,build=None):
 import re
 if any(not re.fullmatch(r'[a-z_]+',x) for x in [source,target]):raise ValueError('Unsafe SQL identifier')
 p=load();rows=[]
 from gold_funnel_completion import expression
 complete=expression(completion_policy,build,p)

 for f in p['funnels']:
  for s in f['steps']:
   for c in s['contracts']:
    if c['platform'] not in f['supported_platforms']:continue
    values=[f['funnel_id'],f['reporting_service_key'],c['label'],c['event_name'],c['category'],c['platform'],c['logical_service'],c['route_policy']]
    rows.append('STRUCT('+','.join(q(x) for x in values)+','+str(s['step_no'])+','+str(len(f['steps']))+','+('TRUE' if c['value_required'] else 'FALSE')+','+(q(c['fixed_value']) if c['fixed_value'] is not None else 'CAST(NULL AS STRING)')+')')
 inv=','.join(rows)
 paths=[]
 for n in range(2,6):
  paths.append(f"path_{n} AS (SELECT p.*,MIN(m.event_time) AS t{n} FROM path_{n-1} p LEFT JOIN {target}_matched m ON m.user_pseudo_id=p.user_pseudo_id AND m.ga_session_id=p.ga_session_id AND m.platform=p.platform AND m.funnel_id=p.funnel_id AND m.step_no={n} AND m.event_time>p.t{n-1} GROUP BY ALL)")
 return f"""CREATE TEMP TABLE {target}_matched AS
WITH inventory AS (SELECT * FROM UNNEST(ARRAY<STRUCT<funnel_id STRING,reporting_service_key STRING,event_label STRING,event_name STRING,event_category STRING,platform STRING,expected_service STRING,route_policy STRING,step_no INT64,total_steps INT64,value_required BOOL,fixed_value STRING>>[{inv}])),
matched AS (
 SELECT DISTINCT e.user_pseudo_id,e.ga_session_id,e.platform,r.funnel_id,r.reporting_service_key,r.step_no,r.total_steps,TIMESTAMP_MICROS(e.event_ts) AS event_time
 FROM {source} e JOIN inventory r
 ON (CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END)=r.event_label
 AND e.event_name=r.event_name AND e.event_category=r.event_category AND e.platform=r.platform AND e.service_name=r.expected_service
 WHERE e.user_pseudo_id IS NOT NULL AND SAFE_CAST(e.ga_session_id AS INT64)>0 AND e.event_ts IS NOT NULL
 AND (r.route_policy='any' OR COALESCE(REGEXP_CONTAINS(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),FALSE))
 AND (NOT r.value_required OR NULLIF(TRIM(e.event_value),'') IS NOT NULL)
 AND (r.fixed_value IS NULL OR e.event_value=r.fixed_value)
)
SELECT * FROM matched;
CREATE TEMP TABLE {target} AS
WITH context AS (
 SELECT *,LAG(event_ts) OVER(PARTITION BY user_pseudo_id,ga_session_id ORDER BY event_ts,event_id) previous_ts
 FROM {source} WHERE SAFE_CAST(ga_session_id AS INT64)>0
), quality AS (SELECT user_pseudo_id,ga_session_id,COUNT(DISTINCT platform) platform_count,
 COUNTIF(event_ts IS NULL) missing_times,MIN(TIMESTAMP_MICROS(event_ts)) first_context_at,MAX(TIMESTAMP_MICROS(event_ts)) last_context_at,
 MAX((event_ts-previous_ts)/1000000) max_gap_seconds,
 -- Silver has no stream discriminator. A scoped source-key attestation is mandatory before TRUE.
 FALSE AS stream_identity_unresolved
 FROM context GROUP BY 1,2),
ties AS (SELECT DISTINCT user_pseudo_id,ga_session_id,platform,funnel_id FROM {target}_matched GROUP BY 1,2,3,4,event_time HAVING COUNT(DISTINCT step_no)>1),
path_1 AS (SELECT user_pseudo_id,ga_session_id,platform,funnel_id,reporting_service_key,total_steps,MIN(event_time) t1 FROM {target}_matched WHERE step_no=1 GROUP BY 1,2,3,4,5,6),
{','.join(paths)}
SELECT p.user_pseudo_id,p.ga_session_id,p.platform,p.funnel_id,p.reporting_service_key,p.total_steps,
 DATE(t1,'Asia/Seoul') anchor_dt,
 ARRAY_LENGTH(ARRAY(SELECT t FROM UNNEST([t1,t2,t3,t4,t5]) t WHERE t IS NOT NULL)) max_step_reached,
 ARRAY(SELECT t FROM UNNEST([t1,t2,t3,t4,t5]) t WITH OFFSET n WHERE t IS NOT NULL ORDER BY n) step_reached_at,
 q.platform_count!=1 OR t.user_pseudo_id IS NOT NULL AS evidence_ambiguous,
 {complete} AS is_complete,IF({complete},'verified_complete','coverage_session_end_and_screen_evidence_pending') AS validation_status
FROM path_5 p JOIN quality q USING(user_pseudo_id,ga_session_id) LEFT JOIN ties t USING(user_pseudo_id,ga_session_id,platform,funnel_id);"""
