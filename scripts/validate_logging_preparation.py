import ast,datetime,json,re
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment,StrictUndefined
import argparse
parser=argparse.ArgumentParser(description='Source-backed Silver delta and exact frozen Gold naming checks; render synthetic SQL only.')
parser.add_argument('--project',type=Path,default=Path(__file__).resolve().parents[1])
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
ROOT=args.project.resolve();OUT=args.output.resolve();OUT.mkdir(parents=True,exist_ok=True)

def catalog(name):
 s=(ROOT/'dbt/macros'/name).read_text();m=re.search(r'{% set rules = (\[[\s\S]*?\]) %}',s);return ast.literal_eval(re.sub(r'\b(none|false|true)\b',lambda m:{'none':'None','false':'False','true':'True'}[m[1]],m[1]))
def failure(message):raise ValueError(message)
scopes=[dict(platform=p,event_name=n,start_dt='2026-11-01',end_dt='2026-11-01',evidence='SYNTHETIC ONLY') for p in ('WEB','ANDROID','IOS') for n in ('DA1','DA2')]
source=(ROOT/'dbt/macros/silver_logging_v1.sql').read_text();source=source[source.index('{% macro silver_logging_v1_classify'):]
base=catalog('silver_logging_v1.sql');service=catalog('silver_logging_v1_catalog.sql')
frozen=['cafeteria__cafeteria__soldout_submit','cafeteria__dining__abtest__exposure','cafeteria__dining__soldout__start','cafeteria__dining__soldout__select','cafeteria__dining__soldout__photo','cafeteria__dining__soldout__submit','cafeteria__dining__soldout__exit']
ctx={'target':SimpleNamespace(name='dev',database='koin-stage-438512'),'var':lambda k,default=None:True if k=='silver_logging_validation_enabled' else default,'exceptions':SimpleNamespace(raise_compiler_error=failure),'modules':SimpleNamespace(datetime=datetime,re=re),'silver_logging_v1_rules':lambda:base,'silver_logging_v1_service_catalog':lambda:service,'silver_logging_v1_frozen_labels':lambda:frozen}
env=Environment(undefined=StrictUndefined,extensions=['jinja2.ext.do']);module=env.from_string(source).make_module(ctx)
def classify(rel,diag=False):return str(module.silver_logging_v1_classify(rel,scopes,[],diag))
def lit(v):return "'"+str(v).replace("'","\\'")+"'"
added=json.loads((ROOT/'docs/silver_logging_v1_delta_20261108.json').read_text())['contracts']
expected=["STRUCT("+','.join([lit(r[k]) for k in ('label','owner','category','service','platform')])+','+str(r['entry']).lower()+','+lit(r['id'])+")" for r in added]
head="CREATE TEMP TABLE expected AS SELECT e.*,n FROM UNNEST(ARRAY<STRUCT<label STRING,owner STRING,category STRING,service STRING,platform STRING,entry_flag BOOL,source_page STRING>>["+','.join(expected)+"]) e WITH OFFSET n;\n"
head+="""CREATE TEMP TABLE inputs AS SELECT CAST(n AS STRING) AS event_id,DATE '2026-11-01' AS event_dt,label AS event_label,owner AS event_name,category AS event_category,platform,'preserve_value' AS event_value,'old_service' AS service_name,'old_stage' AS funnel_stage,9 AS step_order,9 AS service_step_order,TRUE AS is_entry_event,TRUE AS is_core_action,'old_scope' AS stage_scope,CAST(NULL AS STRING) AS page_location,'synthetic_pseudo' AS user_pseudo_id,n FROM expected;
INSERT INTO inputs SELECT * REPLACE('repeated_action' AS event_id) FROM inputs WHERE n=0;
"""
head+='CREATE TEMP TABLE actual AS '+classify('inputs')+';\n'
head+="CREATE TEMP TABLE outside_inputs AS SELECT * REPLACE(DATE '2026-10-31' AS event_dt) FROM inputs;\n"
head+='CREATE TEMP TABLE outside_actual AS '+classify('outside_inputs')+';\n'
# Mutation cases are independent expectations; do not derive expected behavior from the registry.
head+="""CREATE TEMP TABLE bad_inputs AS SELECT * REPLACE('bad_owner' AS event_id,'DA2' AS event_name) FROM inputs WHERE n=0
UNION ALL SELECT * REPLACE('bad_category' AS event_id,'click' AS event_category) FROM inputs WHERE n=0
UNION ALL SELECT * REPLACE('unknown_team_label' AS event_id,'team_recruit__team_list__not_registered__click' AS event_label,'DA1' AS event_name) FROM inputs WHERE n=0
UNION ALL SELECT * REPLACE('held_shop_web' AS event_id,'main__main__shop_entry__main_entry__click' AS event_label,'DA1' AS event_name,'click' AS event_category,'WEB' AS platform) FROM inputs WHERE n=0
UNION ALL SELECT * REPLACE('held_board_web' AS event_id,'main__main__notice_entry__navigation_entry__click' AS event_label,'DA2' AS event_name,'click' AS event_category,'WEB' AS platform) FROM inputs WHERE n=0;
"""
head+='CREATE TEMP TABLE bad_actual AS '+classify('bad_inputs',True)+';\n'
head+="""SELECT 'missing_or_wrong_service' AS violation,COUNT(*) AS failures FROM actual a JOIN expected e USING(n) WHERE a.service_name IS DISTINCT FROM e.service OR a.is_entry_event IS DISTINCT FROM e.entry_flag HAVING failures>0
UNION ALL SELECT 'invented_stage_or_success',COUNT(*) FROM actual WHERE funnel_stage IS NOT NULL OR step_order IS NOT NULL OR service_step_order IS NOT NULL OR is_core_action IS DISTINCT FROM FALSE OR stage_scope!='service' HAVING COUNT(*)>0
UNION ALL SELECT 'row_count_or_key_changed',1 FROM UNNEST([1]) WHERE (SELECT COUNT(*) FROM actual)!=297 OR (SELECT COUNT(DISTINCT event_id) FROM actual)!=297
UNION ALL SELECT 'raw_fields_changed',COUNT(*) FROM actual a JOIN inputs i USING(event_id) WHERE TO_JSON_STRING((SELECT AS STRUCT a.* EXCEPT(service_name,funnel_stage,step_order,service_step_order,is_entry_event,is_core_action,stage_scope))) IS DISTINCT FROM TO_JSON_STRING((SELECT AS STRUCT i.* EXCEPT(service_name,funnel_stage,step_order,service_step_order,is_entry_event,is_core_action,stage_scope))) HAVING COUNT(*)>0
UNION ALL SELECT 'outside_scope_changed',COUNT(*) FROM outside_actual a JOIN outside_inputs i USING(event_id) WHERE TO_JSON_STRING(a) IS DISTINCT FROM TO_JSON_STRING(i) HAVING COUNT(*)>0
UNION ALL SELECT 'negative_or_held_contract_accepted',COUNT(*) FROM bad_actual WHERE service_name IS DISTINCT FROM 'unmapped' HAVING COUNT(*)>0;
"""
(OUT/'silver_delta.sql').write_text(head)
# Gold actual naming macro, with synthetic scopes and no legacy override.
quality=(ROOT/'dbt/macros/gold_quality.sql').read_text();settings={'naming_scopes':scopes,'approved_legacy_labels':[]}
env.globals['gold_settings']=lambda overrides={}:settings;gold=env.from_string(quality).module
pairs={'cafeteria__dining__abtest__exposure':['exposure'],'cafeteria__dining__soldout__start':['click'],'cafeteria__dining__soldout__select':['select'],'cafeteria__dining__soldout__photo':['click'],'cafeteria__dining__soldout__submit':['submit','fail'],'cafeteria__dining__soldout__exit':['click'],'cafeteria__cafeteria__soldout_submit':['submit','fail']}
tests=[]
for label,categories in pairs.items():
 for category in categories:
  for p in ('WEB','ANDROID','IOS'):tests.append((label,'DA1',category,p,'2026-11-01','approved_frozen'))
  tests.extend([(label,'DA2',category,'ANDROID','2026-11-01','invalid'),(label,'DA1','toggle','ANDROID','2026-11-01','invalid')])
 tests.append((label,'DA1',categories[0],'ANDROID','2026-10-31','outside_scope'))
tests += [('team_recruit__team_list__search__click','DA1','click','ANDROID','2026-11-01','general'),('shop__cafeteria__shop_banner__click','DA1','click','ANDROID','2026-11-01','general'),('cafeteria__notification_config__sold_out__toggle','DA1','toggle','ANDROID','2026-11-01','general'),('cafeteria__dining__soldout__photo__click','DA1','click','ANDROID','2026-11-01','general')]
rows=["STRUCT("+','.join(map(lit,t))+')' for t in tests]
goldsql="WITH silver_events AS (SELECT * FROM UNNEST(ARRAY<STRUCT<event_label STRING,event_name STRING,event_category STRING,platform STRING,event_dt_string STRING,expected STRING>>["+','.join(rows)+"]) r CROSS JOIN UNNEST([DATE(event_dt_string)]) AS event_dt),\n"+str(gold.gold_naming_ctes())+"\nSELECT event_label,event_name,event_category,platform,event_dt,naming_status,expected FROM naming_audit WHERE naming_status IS DISTINCT FROM expected;"
(OUT/'gold_delta.sql').write_text(goldsql)
(OUT/'render_summary.json').write_text(json.dumps({'new_labels':102,'new_platform_contracts':len(added),'silver_inputs':297,'negative_cases':5,'gold_cases':len(tests),'legacy_overrides':0,'persistent_writes':False},indent=2))
print('rendered Silver delta and Gold',len(tests),'cases')

# Strict-mode rejection must execute the error branch, not just diagnostics.
strict_input="""WITH inputs AS (SELECT 'unknown' AS event_id,DATE '2026-11-01' AS event_dt,'team_recruit__team_list__not_registered__click' AS event_label,'DA1' AS event_name,'click' AS event_category,'ANDROID' AS platform,'preserved' AS event_value,'old_service' AS service_name,'old_stage' AS funnel_stage,9 AS step_order,9 AS service_step_order,TRUE AS is_entry_event,TRUE AS is_core_action,'old_scope' AS stage_scope,CAST(NULL AS STRING) AS page_location) SELECT service_name FROM ("""
(OUT/'silver_unknown_rejected.sql').write_text(strict_input+classify('inputs')+');\n')
