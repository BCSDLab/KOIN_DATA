"""두 물리 Gold 테이블로의 명시적 전환 경로. 운영 DDL·삭제는 수행하지 않는다."""
from gold_schema import SERVICE_ACTIVITY_FIELDS, PLATFORM_ACTIVITY_TYPE

def pack_sql():
    from gold_service_extension import FACT_COLUMNS
    fields=','.join('s.'+n for n,_ in SERVICE_ACTIVITY_FIELDS)
    rebuilt=','.join(('u.' if n in {'event_dt','user_pseudo_id','user_snapshot_at','build_id'} else 'a.')+n for n in FACT_COLUMNS)
    sql = f"""
ASSERT NOT EXISTS(SELECT 1 FROM mart_service_user_daily_candidate s LEFT JOIN mart_kpi_user_daily_candidate u
 ON u.event_dt=s.event_dt AND u.user_pseudo_id=s.user_pseudo_id AND u.build_id=s.build_id AND u.user_snapshot_at=s.user_snapshot_at
 WHERE u.user_pseudo_id IS NULL) AS 'Service array parent membership';
CREATE TEMP TABLE service_activity_arrays AS
SELECT event_dt,user_pseudo_id,build_id,user_snapshot_at,
 ARRAY_AGG(STRUCT({fields}) ORDER BY s.reporting_service_key) service_activity
FROM mart_service_user_daily_candidate s GROUP BY 1,2,3,4;
CREATE OR REPLACE TEMP TABLE mart_kpi_user_daily_candidate AS
SELECT u.*,IFNULL(a.service_activity,[]) service_activity FROM mart_kpi_user_daily_candidate u
LEFT JOIN service_activity_arrays a USING(event_dt,user_pseudo_id,build_id,user_snapshot_at);
ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate u
 WHERE ARRAY_LENGTH(u.service_activity)!=(SELECT COUNT(DISTINCT a.reporting_service_key) FROM UNNEST(u.service_activity) a)) AS 'Service array key';
ASSERT NOT EXISTS(WITH restored AS (
 SELECT {rebuilt} FROM mart_kpi_user_daily_candidate u,UNNEST(u.service_activity) a
), delta AS (
 SELECT TO_JSON_STRING(t) p,COUNT(*) n FROM mart_service_user_daily_candidate t GROUP BY 1
 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM restored t GROUP BY 1
) SELECT 1 FROM delta GROUP BY p HAVING SUM(n)!=0) AS 'Service array full content';
"""
    from gold_platform_activity import pack_sql as platform_pack_sql
    return sql + platform_pack_sql()


def catalog_select():
    from gold_service_extension import registry,FUNNELS,literal
    rev,groups,_=registry();rows=[]
    for key,g in sorted(groups.items()):
        fid=FUNNELS.get(key)
        vals=[literal(key),literal(g['label']),literal(g['group']),
              'ARRAY<STRING>['+','.join(literal(x) for x in sorted(g['logical']))+']',
              literal(fid),literal('defined_unverified' if fid else 'not_defined'),
              literal('definition_required'),literal(rev)]
        rows.append('STRUCT('+','.join(vals)+')')
    return """SELECT c.*,b.history_start_dt,b.history_end_dt,b.user_snapshot_at,b.build_id,b.computed_at
FROM UNNEST(ARRAY<STRUCT<reporting_service_key STRING,service_label STRING,github_group STRING,logical_service_names ARRAY<STRING>,funnel_id STRING,funnel_status STRING,churn_status STRING,logging_spec_revision STRING>>["""+','.join(rows)+"""]) c CROSS JOIN (
 SELECT DISTINCT event_complete_start_dt history_start_dt,event_complete_dt history_end_dt,user_snapshot_at,build_id,computed_at
 FROM `kap-chat.gold.mart_kpi_user_daily`
) b"""

def service_select():
    from gold_service_extension import FACT_COLUMNS
    fields=','.join(('u.' if n in {'event_dt','user_pseudo_id','user_snapshot_at','build_id'} else 'a.')+n for n in FACT_COLUMNS)
    return 'SELECT '+fields+' FROM `kap-chat.gold.mart_kpi_user_daily` u,UNNEST(u.service_activity) a'

def platform_service_select():
    return """SELECT u.event_dt,u.user_pseudo_id,a.reporting_service_key,a.service_label,
 s.event_cnt_day,s.entry_event_cnt_day,s.core_action_cnt_day,s.session_cnt_day,s.engagement_msec_day,
 a.logical_service_names,p.platform AS platform_dominant,a.first_service_observed_dt,a.first_service_history_verified,
 a.service_user_segment,a.coverage_verified,a.history_start_dt,a.history_end_dt,u.user_snapshot_at,u.build_id,a.logging_spec_revision
FROM `kap-chat.gold.mart_kpi_user_daily` u,UNNEST(u.platform_activity) p,UNNEST(p.services) s
JOIN UNNEST(u.service_activity) a ON a.reporting_service_key=s.reporting_service_key"""


def usage_view_sql():
    return """CREATE OR REPLACE VIEW `kap-chat.gold.vw_service_usage_daily` AS
WITH catalog AS ("""+catalog_select()+"""), activity AS ("""+platform_service_select()+""")
SELECT day AS event_dt,c.reporting_service_key,c.service_label,c.github_group,c.funnel_id,c.funnel_status,c.churn_status,
a.user_pseudo_id,a.event_cnt_day,a.entry_event_cnt_day,a.core_action_cnt_day,a.session_cnt_day,a.engagement_msec_day,
p.platform_dominant,a.first_service_observed_dt,a.service_user_segment,a.first_service_history_verified,
a.user_pseudo_id IS NOT NULL AS is_observed,c.history_start_dt,c.history_end_dt,c.user_snapshot_at,c.build_id,c.logging_spec_revision
FROM catalog c CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(c.history_start_dt,c.history_end_dt)) day
CROSS JOIN `kap-chat.gold.dim_reporting_platforms` p
LEFT JOIN activity a ON a.event_dt=day AND a.reporting_service_key=c.reporting_service_key
 AND a.build_id=c.build_id AND a.platform_dominant=p.platform_dominant"""

def validate_target_schema(name, actual, compiled):
    # 기본 44열에 서비스·플랫폼 배열을 추가한 저장 구조는 46/20이다.
    if name!='mart_kpi_user_daily':
        if list(actual)!=list(compiled):raise ValueError('Target schema changed')
        return
    if len(actual)!=len(compiled)+2 or list(actual[:-2])!=list(compiled):
        raise ValueError('Two-table migration requires preserved 44 columns plus service_activity/platform_activity')
    field=actual[-2]
    if field.name!='service_activity' or field.field_type not in ('RECORD','STRUCT') or field.mode!='REPEATED':
        raise ValueError('Invalid service_activity field')
    aliases={'INTEGER':'INT64','BOOLEAN':'BOOL'}
    found=[]
    for f in field.fields:
        t=aliases.get(f.field_type,f.field_type)
        if f.mode=='REPEATED':t='ARRAY<'+t+'>'
        elif f.mode!='NULLABLE':raise ValueError('Unexpected service field mode')
        found.append((f.name,t))
    if found!=SERVICE_ACTIVITY_FIELDS:raise ValueError('Service activity schema changed')
    platform_field=actual[-1]
    import re
    normalize=lambda s:re.sub(r'\s+','',s).upper()
    if platform_field.name!='platform_activity' or normalize(_schema_type(platform_field))!=normalize(PLATFORM_ACTIVITY_TYPE):
        raise ValueError('Platform activity schema changed')


def _schema_type(field):
    aliases={'INTEGER':'INT64','BOOLEAN':'BOOL','RECORD':'STRUCT'}
    typ=aliases.get(field.field_type,field.field_type)
    if typ=='STRUCT':typ='STRUCT<'+', '.join(f.name+' '+_schema_type(f) for f in field.fields)+'>'
    if field.mode=='REPEATED':typ='ARRAY<'+typ+'>'
    elif field.mode!='NULLABLE':raise ValueError('Unexpected platform field mode')
    return typ
