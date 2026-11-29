"""45/20 Gold의 기존 내용·스냅샷을 보존하며 플랫폼 배열만 추가하는 SQL 생성기."""
from gold_platform_activity import pack_sql
from gold_service_extension import candidate_sql
from gold_schema import PLATFORM_ACTIVITY_TYPE
import datetime as dt,json


def sql(project, start, end, snapshot, build, existing_platform=False, execute=False):
    if project not in ('kap-chat','koin-stage-438512'):
        raise ValueError('Unsupported Gold project')
    for day in (start,end):dt.date.fromisoformat(day)
    if start>end or dt.datetime.fromisoformat(snapshot.replace('Z','+00:00')).tzinfo is None:
        raise ValueError('Invalid fixed migration scope')
    q=lambda v:json.dumps(v,ensure_ascii=False)
    table=f'`{project}.gold.mart_kpi_user_daily`'
    p={'snapshot_at':snapshot,'build_id':build,'logging_start_dt':start,'metric_end_dt':end}
    script=f"""ASSERT (SELECT COUNT(DISTINCT build_id)=1 AND MIN(build_id)={q(build)} AND MIN(user_snapshot_at)=TIMESTAMP({q(snapshot)}) AND MAX(user_snapshot_at)=TIMESTAMP({q(snapshot)}) FROM {table}) AS 'Pinned Gold migration build';
CREATE TEMP TABLE input_events AS SELECT * FROM `{project}.silver.silver_events_v2` FOR SYSTEM_TIME AS OF TIMESTAMP({q(snapshot)}) WHERE event_dt BETWEEN DATE({q(start)}) AND DATE({q(end)});
CREATE TEMP TABLE mart_kpi_user_daily_candidate AS SELECT * {('EXCEPT(platform_activity)' if existing_platform else '')} FROM {table};
CREATE TEMP TABLE original_gold AS SELECT TO_JSON_STRING(t) row_value,COUNT(*) row_count FROM mart_kpi_user_daily_candidate t GROUP BY 1;
"""+candidate_sql(p)+pack_sql()
    script+="""ASSERT NOT EXISTS(SELECT 1 FROM mart_kpi_user_daily_candidate u,UNNEST(funnel_session_facts) f WHERE f.funnel_version='github_current_service_entry_v1' AND (SELECT COUNT(*) FROM UNNEST(u.platform_activity) p WHERE f.session_key IN UNNEST(p.session_keys))!=1) AS 'Actual funnel platform mapping';
"""
    if execute:
        script+=f"""ALTER TABLE {table} ADD COLUMN IF NOT EXISTS platform_activity {PLATFORM_ACTIVITY_TYPE};
BEGIN TRANSACTION;
ASSERT (SELECT COUNT(DISTINCT build_id)=1 AND MIN(build_id)={q(build)} FROM {table}) AS 'Gold unchanged before platform enrichment';
UPDATE {table} u SET platform_activity=c.platform_activity FROM mart_kpi_user_daily_candidate c WHERE u.event_dt=c.event_dt AND u.user_pseudo_id=c.user_pseudo_id AND u.build_id=c.build_id;
ASSERT NOT EXISTS(WITH after_gold AS (
 SELECT TO_JSON_STRING(t) row_value,COUNT(*) row_count FROM (SELECT * EXCEPT(platform_activity) FROM {table}) t GROUP BY 1
) SELECT 1 FROM original_gold b FULL JOIN after_gold a USING(row_value) WHERE b.row_count IS DISTINCT FROM a.row_count) AS 'Previous 45 columns and rows preserved';
ASSERT NOT EXISTS(SELECT 1 FROM {table} u WHERE COALESCE((SELECT SUM(p.event_cnt_day) FROM UNNEST(u.platform_activity) p),0)!=u.event_cnt_day) AS 'Published platform conservation';
COMMIT TRANSACTION;
"""
    script+="""SELECT COUNT(*) user_rows,SUM(event_cnt_day) source_events,SUM(ARRAY_LENGTH(platform_activity)) platform_days,COUNTIF(ARRAY_LENGTH(platform_activity)>1) multi_platform_days FROM mart_kpi_user_daily_candidate;
"""
    return script
