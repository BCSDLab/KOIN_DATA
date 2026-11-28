"""Render current synthetic checks only. No cloud connection or persistent writes."""
import argparse,ast,datetime,json,re
from pathlib import Path
from types import SimpleNamespace
from jinja2 import Environment,StrictUndefined

def tuples(root,name,var='rules'):
    text=(root/'dbt/macros'/name).read_text()
    raw=re.search(r'{% set '+var+r' = (\[[\s\S]*?\]) %}',text)[1]
    return ast.literal_eval(re.sub(r'\b(none|false|true)\b',lambda m:{'none':'None','false':'False','true':'True'}[m[1]],raw))

def render(root,out):
    out.mkdir(parents=True,exist_ok=True)
    scopes=[dict(platform=p,event_name=n,start_dt='2026-11-01',end_dt='2026-11-01',evidence='SYNTHETIC ONLY')
            for p in ('WEB','ANDROID','IOS') for n in ('DA1','DA2')]
    def failure(message):raise ValueError(message)
    base=tuples(root,'silver_logging_v1.sql');catalog=tuples(root,'silver_logging_v1_catalog.sql')
    frozen=['cafeteria__dining__abtest__exposure','cafeteria__dining__soldout__start','cafeteria__dining__soldout__select','cafeteria__dining__soldout__photo','cafeteria__dining__soldout__submit','cafeteria__dining__soldout__exit','cafeteria__cafeteria__soldout_submit']
    env=Environment(undefined=StrictUndefined,extensions=['jinja2.ext.do'])
    env.globals.update(target=SimpleNamespace(name='dev',database='koin-stage-438512'),var=lambda n,d=None:True if n=='silver_logging_validation_enabled' else d,
        modules=SimpleNamespace(datetime=datetime,re=re),exceptions=SimpleNamespace(raise_compiler_error=failure),
        silver_logging_v1_rules=lambda:base,silver_logging_v1_service_catalog=lambda:catalog,silver_logging_v1_frozen_labels=lambda:frozen)
    source=(root/'dbt/macros/silver_logging_v1.sql').read_text()
    module=env.from_string(source[source.index('{% macro silver_logging_v1_classify'):]).module
    def classify(relation,diagnostic=False):return str(module.silver_logging_v1_classify(relation,scopes,[],diagnostic))
    def lit(v):
        if v is None:return 'NULL'
        if type(v) is bool:return str(v).upper()
        if type(v) is int:return str(v)
        return "'"+v.replace("'","''")+"'"
    cases=[]
    for r in tuples(root,'silver_logging_v1_expected.sql','expected'):
        cases.append((r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8],r[9],r[0]))
    for r in catalog:
        cases.append((r[0],r[1],r[2],r[4],r[3],None,None,r[5],False,r[7],r[0]))
    # Comparison-only Android suffix and the boundary on WEB.
    cases.extend([('shop__shop_list__shop_detail__entry__click_debug','DA1','click','ANDROID','shop','shop_view',2,False,False,'any','shop__shop_list__shop_detail__entry__click_debug')])
    structs=','.join('STRUCT('+','.join(map(lit,r))+')' for r in cases)
    head='WITH expected AS (SELECT c.*,n FROM UNNEST(ARRAY<STRUCT<label STRING,owner STRING,category STRING,platform STRING,service STRING,stage STRING,step INT64,entry_flag BOOL,core BOOL,route STRING,raw_label STRING>>['+structs+']) c WITH OFFSET n),\n'
    head+="""inputs AS (SELECT CAST(n AS STRING) AS event_id,DATE '2026-11-01' AS event_dt,
 label AS event_label,owner AS event_name,category AS event_category,platform,
 'raw value' AS event_value,'old' AS service_name,'old' AS funnel_stage,9 AS step_order,
 9 AS service_step_order,FALSE AS is_entry_event,FALSE AS is_core_action,'service' AS stage_scope,
 IF(route='mobile_web_category','https://stage.koreatech.in/category',NULL) AS page_location,n FROM expected),
actual AS ("""+classify('inputs')+''')
SELECT 'classification' AS violation,a.event_id FROM actual a JOIN expected e USING(n)
WHERE a.service_name IS DISTINCT FROM e.service OR a.funnel_stage IS DISTINCT FROM e.stage
OR a.step_order IS DISTINCT FROM e.step OR a.service_step_order IS DISTINCT FROM e.step
OR a.is_entry_event IS DISTINCT FROM e.entry_flag OR a.is_core_action IS DISTINCT FROM e.core
OR a.event_label IS DISTINCT FROM e.raw_label OR a.event_value IS DISTINCT FROM 'raw value'
UNION ALL SELECT 'row_count_or_duplicate',NULL FROM UNNEST([1])
WHERE (SELECT COUNT(*) FROM actual)!=(SELECT COUNT(*) FROM expected)
OR EXISTS(SELECT event_id FROM actual GROUP BY 1 HAVING COUNT(*)!=1);
'''
    (out/'silver_current_contracts.sql').write_text(head)
    negative=[('unknown','team_recruit__team_list__not_registered__click','DA1','ANDROID',None),
              ('wrong_platform','cafeteria__cafeteria__share__kakao__click','DA1','WEB',None),
              ('wrong_route','timetable__main_category__category_navigation__timetable_entry__click','DA1','WEB','https://stage.koreatech.in/')]
    for name,label,owner,platform,path in negative:
        query="WITH inputs AS (SELECT 'bad' AS event_id,DATE '2026-11-01' AS event_dt,"+lit(label)+" AS event_label,"+lit(owner)+" AS event_name,'click' AS event_category,"+lit(platform)+" AS platform,'old' AS service_name,'old' AS funnel_stage,9 AS step_order,9 AS service_step_order,FALSE AS is_entry_event,FALSE AS is_core_action,'service' AS stage_scope,CAST("+lit(path)+" AS STRING) AS page_location) SELECT service_name,funnel_stage FROM ("+classify('inputs')+');\n'
        (out/('silver_'+name+'_rejected.sql')).write_text(query)
    quality=(root/'dbt/macros/gold_quality.sql').read_text()
    env.globals['gold_settings']=lambda overrides={}:dict(naming_scopes=scopes,approved_legacy_labels=[])
    gold=env.from_string(quality).module
    tests=[('bus__bus__search__click_debug','DA1','click','ANDROID','general'),('bus__bus__search__click_debug','DA1','click','WEB','invalid'),('bus__bus__search__click_debug','DA1','submit','ANDROID','invalid')]
    for label,category in zip(frozen,['exposure','click','select','click','submit','click','submit']):
        for platform in ('WEB','ANDROID','IOS'):
            tests.append((label+('_debug' if platform=='ANDROID' else ''),'DA1',category,platform,'approved_frozen'))
    rows=','.join('STRUCT('+','.join(map(lit,r))+')' for r in tests)
    query="WITH silver_events AS (SELECT c.*,DATE '2026-11-01' AS event_dt FROM UNNEST(ARRAY<STRUCT<event_label STRING,event_name STRING,event_category STRING,platform STRING,expected STRING>>["+rows+']) c),\n'+str(gold.gold_naming_ctes())+"\nSELECT event_label,naming_status,expected FROM naming_audit WHERE naming_status IS DISTINCT FROM expected;\n"
    (out/'gold_current_naming.sql').write_text(query)
    summary=dict(spec_revision=json.loads((root/'contracts/logging_spec_snapshot.json').read_text())['revision'],platform_contracts=len(cases)-1,silver_cases=len(cases),negative_cases=len(negative),gold_cases=len(tests),persistent_writes=False,cloud_calls=False)
    (out/'render_summary.json').write_text(json.dumps(summary,indent=2)+'\n');return summary

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--project',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    print(json.dumps(render(args.project.resolve(),args.output.resolve()),indent=2))
