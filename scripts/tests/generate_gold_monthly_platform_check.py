import sys,json
from pathlib import Path
from jinja2 import Environment,StrictUndefined
root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'scripts'))
from gold_dashboard_metrics import monthly_metric,cohort_cell

def render(s,platforms=()):
 e=Environment(undefined=StrictUndefined)
 e.filters['where_in']=lambda xs:'('+','.join("'"+x.replace("'","''")+"'" for x in xs)+')'
 return e.from_string(s).render(get_filters=lambda *a,**kw:[],filter_values=lambda *a,**kw:list(platforms),from_dttm='2026-11-25T00:00:00')
p=Path(__file__).parent
parts=[]
for label,platforms in [('all',[]),('IOS',['IOS']),('ANDROID',['ANDROID']),('WEB',['WEB']),('apps',['IOS','ANDROID'])]:
 parts.append(f"SELECT '{label}' selection,({render(monthly_metric('mau'),platforms)}) mau,({render(monthly_metric('new'),platforms)}) new_users FROM `koin-stage-438512.gold.mart_kpi_user_daily`")
s='CREATE TEMP TABLE measured AS '+' UNION ALL '.join(parts)+';\n'
s+="""ASSERT (SELECT mau FROM measured WHERE selection='all')=(SELECT COUNT(DISTINCT user_pseudo_id) FROM `koin-stage-438512.gold.mart_kpi_user_daily` WHERE event_dt BETWEEN DATE('2026-11-01') AND DATE('2026-11-30') AND is_active_any_event=1) AS 'Whole MAU unchanged';
ASSERT (SELECT new_users FROM measured WHERE selection='all')=(SELECT COUNT(DISTINCT IF(is_new_user=1,user_pseudo_id,NULL)) FROM `koin-stage-438512.gold.mart_kpi_user_daily` WHERE event_dt BETWEEN DATE('2026-11-01') AND DATE('2026-11-30') AND is_active_any_event=1) AS 'Whole new users unchanged';
ASSERT NOT EXISTS(SELECT 1 FROM measured WHERE selection!='all' AND (mau>(SELECT mau FROM measured WHERE selection='all') OR new_users>(SELECT new_users FROM measured WHERE selection='all'))) AS 'Platform counts bounded by whole';
CREATE TEMP TABLE synthetic AS
SELECT DATE('2026-11-25') event_dt,'same' user_pseudo_id,1 is_active_any_event,1 is_new_user,DATE('2026-11-25') first_seen_dt,[STRUCT('IOS' AS platform,1 AS event_cnt_day),STRUCT('ANDROID' AS platform,1 AS event_cnt_day)] platform_activity
UNION ALL SELECT DATE('2026-11-26'),'same',1,0,DATE('2026-11-25'),[STRUCT('WEB',1)]
UNION ALL SELECT DATE('2026-11-25'),'other',1,0,DATE('2026-09-01'),[STRUCT('WEB',1)];
"""
for label,platforms,expected_ma,expected_new in [('all',[],2,1),('IOS',['IOS'],1,1),('apps',['IOS','ANDROID'],1,1),('WEB',['WEB'],2,0)]:
 s+=f"ASSERT (SELECT ({render(monthly_metric('mau'),platforms)})={expected_ma} AND ({render(monthly_metric('new'),platforms)})={expected_new} FROM synthetic) AS 'Synthetic identity {label}';\n"
s+='SELECT * FROM measured ORDER BY selection;'
if __name__=='__main__':
 import argparse
 parser=argparse.ArgumentParser(description='Stage read-only monthly platform checks')
 parser.add_argument('--output',type=Path,required=True)
 args=parser.parse_args();args.output.write_text(s)
