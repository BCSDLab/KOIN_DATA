"""GitHub 현행 문서 그룹의 서비스 관측 Gold 확장. 기존 Silver 분류는 보존한다."""
import ast,json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FACT='mart_service_user_daily'
CATALOG='dim_logging_services'
VIEW='vw_service_usage_daily'
FACT_COLUMNS=['event_dt','user_pseudo_id','reporting_service_key','service_label','event_cnt_day','entry_event_cnt_day','core_action_cnt_day','session_cnt_day','engagement_msec_day','logical_service_names','platform_dominant','first_service_observed_dt','first_service_history_verified','service_user_segment','coverage_verified','history_start_dt','history_end_dt','user_snapshot_at','build_id','logging_spec_revision']
CAT_COLUMNS=['reporting_service_key','service_label','github_group','logical_service_names','funnel_id','funnel_status','churn_status','logging_spec_revision','history_start_dt','history_end_dt','user_snapshot_at','build_id','computed_at']
FUNNELS={'01':'shop','06':'cafeteria','07':'bus','08':'board','15':'signup','16':'timetable'}
class _Values(ast.NodeTransformer):
 def visit_Name(self,n):
  if n.id not in {'true','false','none'}:raise ValueError('Unexpected catalog expression')
  return ast.copy_location(ast.Constant({'true':True,'false':False,'none':None}[n.id]),n)
def literal(v):
 if v is None:return 'CAST(NULL AS STRING)'
 if "'" in v or '\\' in v:raise ValueError('Unsupported catalog quote')
 return "'"+v+"'"
def _rules(file,var):
 s=(ROOT/'dbt/macros'/file).read_text();x=re.search(r'{% set '+var+r' = (\[.*?\])\s*%}',s,re.S)
 if x is None:raise ValueError('Mapping catalog structure changed')
 return ast.literal_eval(_Values().visit(ast.parse(x.group(1),mode='eval')))
def registry():
 snapshot=json.loads((ROOT/'contracts/logging_spec_snapshot.json').read_text())
 policy=json.loads((ROOT/'contracts/gold_service_ownership.json').read_text())
 if policy['spec_revision']!=snapshot['revision']:raise ValueError('Service ownership specification changed; review required')
 lookup={}
 for r in _rules('silver_logging_v1_catalog.sql','rules'):lookup.setdefault(r[0],set()).add((r[1],r[2],r[4],r[3],r[7]))
 for r in _rules('silver_logging_v1_expected.sql','expected'):lookup.setdefault(r[0],set()).add((r[1],r[2],r[3],r[4],r[9]))
 current=[c for c in snapshot['contracts'] if c['status']=='current']
 home={c['label'] for c in current if c['service']==policy['source_group']}
 owners={r['label']:r['reporting_service_key'] for r in policy['home_ownership']}
 if home!=set(owners):raise ValueError('Current home labels require explicit reviewed ownership')
 groups={}
 for c in current:
  group=c['service'];key=group.split('-',1)[0]
  if not re.fullmatch(r'\d{2}',key):raise ValueError('Invalid source service group')
  if group in policy['excluded_source_groups'] or group==policy['source_group']:continue
  groups.setdefault(key,{'key':key,'label':group.split('-',1)[1].replace('-',' '),'group':group,'logical':set()})
 for key,entry in policy['additional_groups'].items():groups[key]={'key':key,'label':entry['label'],'group':entry['group'],'logical':set()}
 for key,label in policy.get('display_labels',{}).items():
  if key not in groups:raise ValueError('Display service not in catalog')
  groups[key]['label']=label
 contracts=set()
 for c in current:
  group=c['service']
  if group in policy['excluded_source_groups']:continue
  key=owners[c['label']] if c['label'] in owners else group.split('-',1)[0]
  if key is None:continue
  if key not in groups:raise ValueError('Ownership target not in current catalog')
  for name,category,platform,logical,route in lookup.get(c['label'],set()):
   if logical in policy['excluded_logical_services']:continue
   if key in policy.get('allowed_platforms',{}) and platform not in policy['allowed_platforms'][key]:continue
   groups[key]['logical'].add(logical);contracts.add((key,c['label'],name,category,platform,logical,route))
 if not groups or not contracts:raise ValueError('Empty current service inventory')
 for label,key in owners.items():
  assigned={r[0] for r in contracts if r[1]==label}
  if assigned!=(set() if key is None else {key}):raise ValueError('Home label has ambiguous reporting ownership')
 return snapshot['revision'],groups,sorted(contracts)
def candidate_sql(p):
 rev,groups,contracts=registry();snap=literal(p['snapshot_at']);start=literal(p['logging_start_dt']);end=literal(p['metric_end_dt']);build=literal(p['build_id'])
 cat=[]
 for key,g in sorted(groups.items()):
  fid=FUNNELS.get(key);arr='ARRAY<STRING>['+','.join(literal(x) for x in sorted(g['logical']))+']'
  cat.append('SELECT '+','.join([literal(key)+' reporting_service_key',literal(g['label'])+' service_label',literal(g['group'])+' github_group',arr+' logical_service_names',literal(fid)+' funnel_id',literal('defined_unverified' if fid else 'not_defined')+' funnel_status',"'definition_required' churn_status",literal(rev)+' logging_spec_revision',f'DATE({start}) history_start_dt',f'DATE({end}) history_end_dt',f'TIMESTAMP({snap}) user_snapshot_at',build+' build_id',f'TIMESTAMP({snap}) computed_at']))
 inventory=','.join('STRUCT('+','.join(literal(x) for x in row)+')' for row in contracts)
 return f"""
CREATE TEMP TABLE {CATALOG}_candidate AS {' UNION ALL '.join(cat)};
CREATE TEMP TABLE service_eligible_events AS
SELECT DISTINCT e.event_id,e.event_dt,e.event_at,e.user_pseudo_id,e.platform,e.service_name,
e.ga_session_id,e.custom_session_id,e.is_entry_event,e.is_core_action,e.engagement_time_msec,r.reporting_service_key
FROM input_events e JOIN UNNEST(ARRAY<STRUCT<reporting_service_key STRING,event_label STRING,event_name STRING,event_category STRING,platform STRING,expected_logical_service STRING,route_policy STRING>>[{inventory}]) r
ON (CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END)=r.event_label
AND e.event_name=r.event_name AND e.event_category=r.event_category AND e.platform=r.platform AND e.service_name=r.expected_logical_service
WHERE e.user_pseudo_id IS NOT NULL AND e.event_dt BETWEEN DATE({start}) AND DATE({end})
AND (r.route_policy='any' OR COALESCE(REGEXP_CONTAINS(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),FALSE));
CREATE TEMP TABLE {FACT}_candidate AS
WITH days AS (
 SELECT event_dt,user_pseudo_id,reporting_service_key,COUNT(*) event_cnt_day,
 COUNTIF(is_entry_event IS TRUE) entry_event_cnt_day,COUNTIF(is_core_action IS TRUE) core_action_cnt_day,
 COUNT(DISTINCT COALESCE(custom_session_id,ga_session_id)) session_cnt_day,
 SUM(COALESCE(engagement_time_msec,0)) engagement_msec_day,
 ARRAY_AGG(DISTINCT service_name IGNORE NULLS ORDER BY service_name) logical_service_names
 FROM service_eligible_events GROUP BY 1,2,3
), first_observed AS (
 SELECT user_pseudo_id,reporting_service_key,MIN(event_dt) first_service_observed_dt
 FROM service_eligible_events GROUP BY 1,2
), platforms AS (
 SELECT event_dt,user_pseudo_id,reporting_service_key,platform,
 ROW_NUMBER() OVER(PARTITION BY event_dt,user_pseudo_id,reporting_service_key ORDER BY COUNT(*) DESC,MAX(event_at) DESC,platform) n
 FROM service_eligible_events GROUP BY 1,2,3,4
)
SELECT d.event_dt,d.user_pseudo_id,d.reporting_service_key,c.service_label,d.event_cnt_day,d.entry_event_cnt_day,
d.core_action_cnt_day,d.session_cnt_day,d.engagement_msec_day,d.logical_service_names,p.platform platform_dominant,
f.first_service_observed_dt,FALSE first_service_history_verified,'unverified' service_user_segment,FALSE coverage_verified,
c.history_start_dt,c.history_end_dt,c.user_snapshot_at,c.build_id,c.logging_spec_revision
FROM days d JOIN first_observed f USING(user_pseudo_id,reporting_service_key)
JOIN {CATALOG}_candidate c USING(reporting_service_key)
JOIN platforms p USING(event_dt,user_pseudo_id,reporting_service_key) WHERE p.n=1;
ASSERT (SELECT COUNT(*)={len(groups)} FROM {CATALOG}_candidate) AS 'Service catalog inventory';
ASSERT NOT EXISTS(SELECT reporting_service_key FROM {CATALOG}_candidate GROUP BY 1 HAVING COUNT(*)!=1) AS 'Duplicate service catalog';
ASSERT NOT EXISTS(SELECT event_dt,user_pseudo_id,reporting_service_key FROM {FACT}_candidate GROUP BY 1,2,3 HAVING COUNT(*)!=1 OR user_pseudo_id IS NULL) AS 'Service activity key';
ASSERT (SELECT COUNT(*) FROM service_eligible_events)=(SELECT COALESCE(SUM(event_cnt_day),0) FROM {FACT}_candidate) AS 'Service event conservation';
ASSERT NOT EXISTS(SELECT 1 FROM {FACT}_candidate WHERE first_service_history_verified OR coverage_verified OR service_user_segment!='unverified') AS 'Unverified service history';
"""
def publish_sql():
 s=[]
 for name,cols in [(CATALOG,CAT_COLUMNS),(FACT,FACT_COLUMNS)]:
  fields=','.join('`'+x+'`' for x in cols)
  s += [f'DELETE FROM `kap-chat.gold.{name}` WHERE TRUE;',f'INSERT INTO `kap-chat.gold.{name}` ({fields}) SELECT {fields} FROM {name}_candidate;',f"ASSERT NOT EXISTS(WITH delta AS (SELECT TO_JSON_STRING(t) p,COUNT(*) n FROM `kap-chat.gold.{name}` t GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM {name}_candidate t GROUP BY 1) SELECT 1 FROM delta GROUP BY p HAVING SUM(n)!=0) AS 'Service target content {name}';"]
 return '\n'.join(s)
def extend_sql(sql,p):
 if sql.count('BEGIN TRANSACTION;')!=1 or sql.count('COMMIT TRANSACTION;')!=1:raise ValueError('Expected one Gold transaction')
 from gold_reporting_extension import candidate_updates
 if p.get('storage_layout','four_table_v1')=='two_table_v1':
  from gold_two_table import pack_sql
  return sql.replace('BEGIN TRANSACTION;',candidate_sql(p)+'\n'+candidate_updates(p)+'\n'+pack_sql()+'\nBEGIN TRANSACTION;',1)
 return sql.replace('BEGIN TRANSACTION;',candidate_sql(p)+'\n'+candidate_updates(p)+'\nBEGIN TRANSACTION;',1).replace('COMMIT TRANSACTION;',publish_sql()+'\nCOMMIT TRANSACTION;',1)
def view_sql(layout='four_table_v1'):
 if layout=='two_table_v1':
  from gold_two_table import usage_view_sql
  return usage_view_sql()
 if layout!='four_table_v1':raise ValueError('Unknown Gold storage layout')
 return f"""CREATE OR REPLACE VIEW `kap-chat.gold.{VIEW}` AS
SELECT day AS event_dt,c.reporting_service_key,c.service_label,c.github_group,c.funnel_id,c.funnel_status,c.churn_status,
a.user_pseudo_id,a.event_cnt_day,a.entry_event_cnt_day,a.core_action_cnt_day,a.session_cnt_day,a.engagement_msec_day,
p.platform_dominant,a.first_service_observed_dt,a.service_user_segment,a.first_service_history_verified,
a.user_pseudo_id IS NOT NULL AS is_observed,c.history_start_dt,c.history_end_dt,c.user_snapshot_at,c.build_id,c.logging_spec_revision
FROM `kap-chat.gold.{CATALOG}` c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(c.history_start_dt,c.history_end_dt)) day
CROSS JOIN `kap-chat.gold.dim_reporting_platforms` p
LEFT JOIN `kap-chat.gold.{FACT}` a ON a.event_dt=day AND a.reporting_service_key=c.reporting_service_key AND a.build_id=c.build_id AND a.platform_dominant=p.platform_dominant"""
