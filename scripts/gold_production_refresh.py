"""운영 잠정 Gold 공동 갱신. 검증되지 않은 KPI 게이트는 항상 비활성이다.

실행 ID별 SQL/Job 의도를 제출 전에 보관한다. 커밋 여부가 불명확하면 같은
Job을 조회하고, 새 Job으로 자동 재제출하지 않는다. 테이블 DDL은 수행하지 않는다.
"""
from __future__ import annotations
import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from gold_stage import GATES, TABLES, STAGE, compile_models, compiled_path
from gold_schema import tables_for_layout

from gold_environment import PRODUCTION,output_project,validate_runtime
PROD = output_project()
NAMES = tuple(TABLES)
START = '2026-11-25'
REGION = 'asia-northeast3'


def contract(end_date, snapshot, run_key, storage_layout='four_table_v1'):
    tables_for_layout(storage_layout)
    end = dt.date.fromisoformat(end_date)
    end_date = end.isoformat()
    instant = dt.datetime.fromisoformat(snapshot.replace('Z', '+00:00'))
    if instant.tzinfo is None or end < dt.date.fromisoformat(START):
        raise ValueError('Invalid Gold interval or snapshot')
    if end >= instant.astimezone(dt.timezone(dt.timedelta(hours=9))).date():
        raise ValueError('Gold end must precede snapshot KST date')
    key = hashlib.sha256(run_key.encode()).hexdigest()[:24]
    p = dict(storage_layout=storage_layout, build_id='gold_provisional_'+key, snapshot_at=snapshot, computed_at=snapshot,
             logging_start_dt=START, event_complete_start_dt=START, event_complete_dt=end_date,
             metric_start_dt=START, metric_end_dt=end_date, funnel_version='new_logging_v1_draft',
             session_inactivity_minutes=0, late_arrival_hours=0, current_funnel_contract_only=True, funnel_completion_enabled=False,
             main_visit_platforms=[], naming_scopes=[], approved_legacy_labels=[])
    p.update({g:False for g in GATES})
    p.update({g+'_evidence':'' for g in GATES})
    return p


def production_select(sql):
    # dbt emits either a single quoted fully qualified name or three components.
    for n in ('silver_events_v2','silver__users'):
        sql = sql.replace(f'`{STAGE}`.`silver`.`{n}`', f'`{PROD}.silver.{n}`')
        sql = sql.replace(f'`{STAGE}.silver.{n}`', f'`{PROD}.silver.{n}`')
    refs = set(re.findall(r'`([^`]+)`',sql))
    if refs != {f'{PROD}.silver.silver_events_v2',f'{PROD}.silver.silver__users'}:
        raise ValueError('Gold must read exactly the two Production Silver relations')
    return sql.strip().rstrip(';')


def refresh_sql(p, queries):
    if set(queries)!=set(NAMES) or any(p.get(g) is not False for g in GATES):
        raise ValueError('Provisional refresh requires two models and disabled gates')
    e = f"`{PROD}.silver.silver_events_v2` FOR SYSTEM_TIME AS OF TIMESTAMP('{p['snapshot_at']}')"
    u = f"`{PROD}.silver.silver__users` FOR SYSTEM_TIME AS OF TIMESTAMP('{p['snapshot_at']}')"
    pred=f"event_dt>=DATE '{START}'"
    sql=[f'CREATE TEMP TABLE input_events AS SELECT * FROM {e} WHERE {pred};',
         f'CREATE TEMP TABLE input_users AS SELECT * FROM {u};',
         "ASSERT (SELECT MAX(event_dt)>=DATE '"+p['metric_end_dt']+"' FROM input_events) AS 'Silver has not caught up';",
         "ASSERT (SELECT MAX(event_dt)<=DATE '"+p['metric_end_dt']+"' FROM input_events) AS 'Silver newer than requested run';",
         "ASSERT NOT EXISTS(SELECT event_id FROM input_events GROUP BY 1 HAVING event_id IS NULL OR COUNT(*)!=1) AS 'Event key';",
         "ASSERT NOT EXISTS(SELECT user_pseudo_id FROM input_users GROUP BY 1 HAVING user_pseudo_id IS NULL OR COUNT(*)!=1) AS 'User key';",
         "ASSERT NOT EXISTS(SELECT 1 FROM input_events e LEFT JOIN input_users u USING(user_pseudo_id) WHERE e.user_pseudo_id IS NOT NULL AND (u.user_pseudo_id IS NULL OR u.first_seen_at IS NULL)) AS 'Event User relationship';"]
    for n in NAMES:
        q=queries[n]
        # All candidate reads reuse the same immutable source snapshot above.
        q=re.sub(re.escape(e), 'input_events', q, flags=re.IGNORECASE)
        q=re.sub(re.escape(u), 'input_users', q, flags=re.IGNORECASE)
        if 'FOR SYSTEM_TIME' in q.upper() or re.search(r'`[^`]*silver[^`]*`',q):
            raise ValueError('Unbound Silver reference')
        sql.append(f'CREATE TEMP TABLE {n}_candidate AS (\n{q}\n);')
    a=NAMES[0]+'_candidate';b=NAMES[1]+'_candidate'
    checks=[
      (f'SELECT event_dt,user_pseudo_id FROM {a} GROUP BY 1,2 HAVING COUNT(*)!=1','Duplicate user day'),
      (f'SELECT metric_row_id FROM {b} GROUP BY 1 HAVING COUNT(*)!=1','Duplicate metric'),
      (f'SELECT 1 FROM {a} WHERE event_dt IS NULL OR user_pseudo_id IS NULL OR first_seen_dt IS NULL','Required user fields'),
      (f'SELECT 1 FROM {b} WHERE metric_row_id IS NULL OR metric_dt IS NULL','Required metric fields'),
      (f'SELECT 1 FROM {a} WHERE is_active_any_event IS DISTINCT FROM IF(event_cnt_day>0,1,0) OR is_active_entry IS DISTINCT FROM IF(entry_event_cnt_day>0,1,0) OR event_cnt_day<0 OR entry_event_cnt_day<0 OR core_action_cnt_day<0 OR entry_event_cnt_day>event_cnt_day OR core_action_cnt_day>event_cnt_day','Activity invariants'),
      (f'SELECT 1 FROM {a} WHERE is_signup_retained_d1 IS NOT NULL OR is_signup_retained_d7 IS NOT NULL OR is_signup_retained_d14 IS NOT NULL OR is_signup_retained_d30 IS NOT NULL','Unverified signup retention'),
      (f'SELECT 1 FROM {b} WHERE numerator_users IS NOT NULL OR is_complete IS DISTINCT FROM FALSE OR denominator_users IS NULL OR denominator_users<=0','Unverified metrics'),
      (f'SELECT 1 FROM {a},UNNEST(funnel_session_facts) f WHERE f.is_complete IS DISTINCT FROM FALSE','Unverified funnel'),
      (f"SELECT 1 FROM (SELECT build_id,user_snapshot_at FROM {a} UNION ALL SELECT build_id,user_snapshot_at FROM {b}) WHERE build_id IS DISTINCT FROM '{p['build_id']}' OR user_snapshot_at IS DISTINCT FROM TIMESTAMP('{p['snapshot_at']}')",'Batch identity'),
    ]
    for q,msg in checks:sql.append(f"ASSERT NOT EXISTS({q}) AS '{msg}';")
    sql.append("ASSERT NOT EXISTS(SELECT 1 FROM input_users u LEFT JOIN input_events e ON u.user_pseudo_id=e.user_pseudo_id AND DATE(u.first_seen_at)=e.event_dt WHERE DATE(u.first_seen_at) BETWEEN DATE '"+START+"' AND DATE '"+p['metric_end_dt']+"' AND e.event_id IS NULL) AS 'New user D0 event';")
    sql += [f"ASSERT (SELECT COUNT(*)>0 FROM {a}) AND (SELECT COUNT(*)>0 FROM {b}) AS 'Empty Gold candidate';",
            f"ASSERT (SELECT SUM(event_cnt_day) FROM {a})=(SELECT COUNT(*) FROM input_events WHERE user_pseudo_id IS NOT NULL) AS 'Event total';",
            f"ASSERT NOT EXISTS(WITH expected AS (SELECT event_dt,user_pseudo_id FROM input_events WHERE user_pseudo_id IS NOT NULL UNION DISTINCT SELECT DATE(signup_completed_at,'Asia/Seoul'),user_pseudo_id FROM input_users WHERE signup_completed_at IS NOT NULL) SELECT 1 FROM expected e FULL JOIN {a} g USING(event_dt,user_pseudo_id) WHERE e.user_pseudo_id IS NULL OR g.user_pseudo_id IS NULL) AS 'User day membership';",
            'BEGIN TRANSACTION;']
    layout=p.get('storage_layout','four_table_v1')
    for n,(columns,_,_) in tables_for_layout(layout).items():
        cols=','.join('\x60'+c+'\x60' for c,_ in columns)
        target=f'\x60{PROD}.gold.{n}\x60'
        candidate=f'{n}_candidate'
        if layout=='two_table_v1':
            # The validated candidate is the exact INSERT source. Match its row count
            # immediately after INSERT, without rescanning both full tables.
            sql.append(f"""BEGIN
  DECLARE expected_rows INT64 DEFAULT (SELECT COUNT(*) FROM {candidate});
  TRUNCATE TABLE {target};
  INSERT INTO {target} ({cols}) SELECT {cols} FROM {candidate};
  ASSERT @@row_count IS NOT DISTINCT FROM expected_rows AS 'Gold inserted row count {n}';
END;""")
        else:
            sql += [f'DELETE FROM {target} WHERE TRUE;',
                    f'INSERT INTO {target} ({cols}) SELECT {cols} FROM {candidate};',
                    f"ASSERT NOT EXISTS(WITH delta AS (SELECT TO_JSON_STRING(t) p,COUNT(*) n FROM {target} t GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM {candidate} t GROUP BY 1) SELECT 1 FROM delta GROUP BY p HAVING SUM(n)!=0) AS 'Gold content {n}';"]
    sql+=['COMMIT TRANSACTION;']
    for n in NAMES:
        source=f'{n}_candidate' if layout=='two_table_v1' else f'\x60{PROD}.gold.{n}\x60'
        sql.append(f"SELECT '{n}' AS table_name,COUNT(*) AS row_count FROM {source};")
    return '\n\n'.join(sql)+'\n'


def save(path, value):
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    os.replace(temp,path)


def record_job_outcome(job,state,path):
    # result() 예외 뒤에도 실제 Job을 다시 조회한다. 확인 실패는 불명 상태로 남긴다.
    try:
        job.reload()
    except Exception as exc:
        state['observation_error']=type(exc).__name__+': '+str(exc)[:400]
        save(path,state)
        raise RuntimeError('Cannot confirm original Job outcome; do not resubmit') from exc
    state.update(job_state=job.state,error=job.error_result,billed_bytes=job.total_bytes_billed)
    save(path,state)


def validate_byte_budget(max_bytes, project):
    limit_gib = 2 if project == PRODUCTION else 1
    if not 10 * 1024**2 <= max_bytes <= limit_gib * 1024**3:
        raise ValueError(f'Gold budget must be between 10 MiB and {limit_gib} GiB')


def run(args):
    validate_runtime(PROD)
    validate_byte_budget(args.max_bytes, PROD)
    from google.cloud import bigquery
    from google.api_core.exceptions import NotFound
    layout=os.environ.get('KOIN_DATA_GOLD_STORAGE_LAYOUT','four_table_v1')
    tables_for_layout(layout)
    if layout=='two_table_v1' and os.environ.get('KOIN_DATA_GOLD_ALL_SERVICES_ENABLED')!='true':
        raise ValueError('Two-table storage requires the reviewed service pipeline')
    args.state_dir.mkdir(parents=True,exist_ok=True)
    # The installed Airflow executor is single-host; the same one-slot writer pool
    # also serializes dbt and Gold. This filesystem lock is an additional guard.
    with (args.state_dir/'refresh.lock').open('a') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        key=hashlib.sha256(args.run_key.encode()).hexdigest()[:24]
        path=args.state_dir/(key+'.json')
        state=json.loads(path.read_text()) if path.exists() else {
          'contract':contract(args.end_date,getattr(args,'snapshot_at',None) or dt.datetime.now(dt.timezone.utc).isoformat(),args.run_key,layout),
          'job_id':'gold_refresh_'+key,'end_date':args.end_date}
        if state['end_date']!=args.end_date:raise ValueError('Run ID reused for different dates')
        p=state['contract']
        if p.get('storage_layout','four_table_v1')!=layout:
            raise ValueError('Run ID storage layout changed; reconcile original Job')
        save(path,state)
        with tempfile.TemporaryDirectory(prefix='gold_compile_') as temp:
            target=Path(temp)
            compile_models(p,'dbt',target,offline=True)
            queries={n:production_select(compiled_path(target,n).read_text()) for n in NAMES}
            sql=refresh_sql(p,queries)
            if os.environ.get('KOIN_DATA_GOLD_ALL_SERVICES_ENABLED')=='true':
                from gold_service_extension import extend_sql
                sql=extend_sql(sql,p)
            if PROD==STAGE and 'kap-chat' in sql:raise ValueError('Stage SQL contains Production reference')
            digest=hashlib.sha256(sql.encode()).hexdigest()
            if 'sql_sha256' in state and state['sql_sha256']!=digest:
                raise ValueError('Existing run SQL changed; reconcile original Job')
            state['sql_sha256']=digest
            sqlfile=args.state_dir/(key+'.sql');sqlfile.write_text(sql);save(path,state)
            from google.auth import load_credentials_from_file
            keyfile=Path(os.environ.get('GOOGLE_APPLICATION_CREDENTIALS','/secrets/gcp-service-account.json'))
            credentials=load_credentials_from_file(str(keyfile),scopes=["https://www.googleapis.com/auth/cloud-platform"])[0] if keyfile.is_file() else None
            client=bigquery.Client(project=PROD,location=REGION,credentials=credentials)
            dry=[]
            for n,q in queries.items():
                j=client.query(q,job_config=bigquery.QueryJobConfig(dry_run=True,use_query_cache=False))
                expected=[c for c,_ in TABLES[n][0]]
                if [f.name for f in j.schema]!=expected:raise ValueError('Candidate schema changed')
                actual=client.get_table(f'{PROD}.gold.{n}')
                if layout=='two_table_v1':
                    from gold_two_table import validate_target_schema
                    validate_target_schema(n,actual.schema,j.schema)
                elif list(actual.schema)!=list(j.schema):raise ValueError('Target schema changed')
                dry.append({'model':n,'bytes':j.total_bytes_processed})
            state['model_dry_runs']=dry;save(path,state)
            if sum(d['bytes'] for d in dry)>args.max_bytes//4:
                raise ValueError('Candidate estimates exceed conservative refresh budget')
            if not args.execute:
                print(json.dumps({'mode':'plan','job_id':state['job_id'],'dry_runs':dry,'sql':str(sqlfile)}));return
            # Submitted state is durable before contacting BigQuery. If a submission
            # was interrupted, look up that Job; never invent a second identifier.
            try:job=client.get_job(state['job_id'],location=REGION)
            except NotFound:
                if state.get('submitted'):
                    raise RuntimeError('Original Job not found after ambiguous submission; manual reconciliation required')
                state['submitted']=True;save(path,state)
                job=client.query(sql,job_id=state['job_id'],job_retry=None,
                    job_config=bigquery.QueryJobConfig(maximum_bytes_billed=args.max_bytes,
                        use_query_cache=False,labels={'purpose':'gold-provisional-refresh'}))
            if job.query!=sql:raise ValueError('Job SQL differs from durable intent')
            try:list(job.result(timeout=900))
            finally:
                record_job_outcome(job,state,path)
            if job.error_result:raise RuntimeError('Gold transaction failed; inspect original Job')
            state['committed']=True;save(path,state)
            print(json.dumps({k:state[k] for k in ('job_id','job_state','committed','billed_bytes')}))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--state-dir',type=Path,required=True)
    p.add_argument('--run-key',required=True)
    p.add_argument('--end-date',required=True)
    p.add_argument('--max-bytes',type=int,default=1024**3)
    p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    run(args)

if __name__=='__main__':main()
