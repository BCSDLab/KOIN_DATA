"""입력 준비 전에는 Gold를 쓰지 않고, 준비 후 고정 스냅샷의 새 실행만 제출한다."""
from __future__ import annotations
import argparse,datetime as dt,fcntl,hashlib,json,os
from pathlib import Path
from types import SimpleNamespace
from gold_production_refresh import START,REGION,PROD,run,save,validate_byte_budget
from gold_environment import validate_runtime
WAIT=75
KST=dt.timezone(dt.timedelta(hours=9))
def stamp():return dt.datetime.now(dt.timezone.utc).isoformat()
def normalize(value):return dt.date.fromisoformat(value).isoformat()
def probe_inputs(client,end_date,snapshot,config=None,previous=None,*,accept_available_date=False):
    end=normalize(end_date);now=dt.datetime.fromisoformat(snapshot.replace('Z','+00:00'))
    if now.tzinfo is None or end<START or end>=now.astimezone(KST).date().isoformat():raise ValueError('Invalid Gold input date')
    source_project=os.environ.get('KOIN_DATA_GA4_PROJECT',PROD)
    source_dataset=os.environ.get('KOIN_DATA_GA4_DATASET','analytics_432041405')
    if (source_project,source_dataset) not in (('kap-chat','analytics_432041405'),('koin-stage-438512','analytics_427218788')):raise ValueError('Unsupported Gold source metadata scope')
    def daily_exists(day):
        try:client.get_table(f'{source_project}.{source_dataset}.events_'+day.replace('-',''))
        except Exception as exc:
            if getattr(exc,'code',None)!=404:raise
            return False
        return True

    result={'snapshot_at':snapshot,'requested_end_date':end,'status':'waiting_input'}
    requested_daily_exists=daily_exists(end)
    if not requested_daily_exists and not accept_available_date:
        return dict(result,reason='daily_export_missing')
    events=client.get_table(PROD+'.silver.silver_events_v2');users=client.get_table(PROD+'.silver.silver__users')
    signature=hashlib.sha256((events.etag+'|'+users.etag).encode()).hexdigest()
    result['source_signature']=signature
    if not accept_available_date and previous and previous.get('source_signature')==signature and previous.get('reason') in ('silver_not_ready','silver_target_missing'):
        return dict(previous,snapshot_at=snapshot,cached=True)
    sql=f"SELECT MAX(event_dt) latest_dt,COUNTIF(event_dt=DATE '{end}') target_rows FROM `{PROD}.silver.silver_events_v2` FOR SYSTEM_TIME AS OF TIMESTAMP('{snapshot}') WHERE event_dt>=DATE '{START}'"
    row=dict(next(iter(client.query(sql,job_config=config).result(timeout=120))))
    latest=row['latest_dt'].isoformat() if row['latest_dt'] else None
    result.update(latest_silver_dt=latest,target_rows=row['target_rows'])
    if latest is None:return dict(result,reason='silver_not_ready')
    if latest>=now.astimezone(KST).date().isoformat():raise ValueError('Silver contains current/future dates; do not publish')
    if latest<end:
        if not accept_available_date:return dict(result,reason='silver_not_ready')
        if not daily_exists(latest):return dict(result,reason='available_daily_export_missing')
        result.update(requested_date_pending=True)
    elif not requested_daily_exists:return dict(result,reason='daily_export_missing')
    elif row['target_rows']==0:return dict(result,reason='silver_target_missing')
    # The same frozen snapshot is used by the actual candidate calculation.
    if (events.etag,users.etag)!=(client.get_table(PROD+'.silver.silver_events_v2').etag,client.get_table(PROD+'.silver.silver__users').etag):
        return dict(result,reason='silver_changed_during_probe')
    result.update(status='ready',effective_end_date=latest)
    gold=list(client.query(f"SELECT 'user' model,MAX(event_complete_dt) end_dt,MAX(user_snapshot_at) snap,MIN(build_id) build_id,COUNT(DISTINCT build_id) builds FROM `{PROD}.gold.mart_kpi_user_daily` UNION ALL SELECT 'metrics',MAX(event_complete_dt),MAX(user_snapshot_at),MIN(build_id),COUNT(DISTINCT build_id) FROM `{PROD}.gold.mart_service_metrics_daily`",job_config=config).result(timeout=120))
    if len(gold)!=2 or any(x['builds']!=1 for x in gold) or gold[0]['build_id']!=gold[1]['build_id'] or gold[0]['end_dt']!=gold[1]['end_dt']:
        raise ValueError('Published Gold batch mismatch; reconcile before another write')
    gold_end=gold[0]['end_dt'].isoformat()
    if gold_end>latest:raise ValueError('Refusing to overwrite newer Gold with older Silver')
    modified=max(events.modified,users.modified)
    if gold_end==latest and str(gold[0]['build_id']).startswith('gold_provisional_') and min(x['snap'] for x in gold)>=modified:
        result.update(status='covered',covered_build=gold[0]['build_id'])
    return result

def reconcile_jobs(client,state_dir):
    """이미 제출한 Job부터 확인한다. 완료 불명·실행 중·커밋 후 오류는 새 쓰기를 막는다."""
    for path in sorted(state_dir.glob('*.json')):
        state=json.loads(path.read_text())
        if not state.get('submitted') or state.get('committed') or state.get('safe_prepublication_failure'):continue
        job=client.get_job(state['job_id'],location=REGION)
        state.update(job_state=job.state,error=job.error_result,billed_bytes=job.total_bytes_billed,reconciled_at=stamp())
        save(path,state)
        if job.state!='DONE':raise RuntimeError('Original BigQuery Job still active: '+job.job_id)
        if not job.error_result:
            state['committed']=True;save(path,state);continue
        message=str(job.error_result)
        if 'Silver has not caught up' in message:
            children=list(client.list_jobs(parent_job=job.job_id))
            types=[client.get_job(x.job_id,location=REGION).statement_type for x in children]
            if children and set(types)<={'CREATE_TABLE_AS_SELECT','ASSERT'} and 'ASSERT' in types and job.query.startswith('CREATE TEMP TABLE input_events AS') and job.query.index("AS 'Silver has not caught up'")<job.query.index('BEGIN TRANSACTION;'):
                state['safe_prepublication_failure']=True;save(path,state);continue
        raise RuntimeError('Failed Job needs commit reconciliation: '+job.job_id)

def process_request(client,state_dir,request,request_path,config=None,runner=run,now=None,*,accept_available_date=False):
    if request['status'] in ('committed','covered'):return 0
    if request['status']=='needs_review':raise RuntimeError('Existing attempt needs review; do not create a new Job')
    attempt=request.get('attempt')
    if not attempt:
        observation=probe_inputs(client,request['requested_end_date'],now or stamp(),config,request.get('observation'),accept_available_date=accept_available_date)
        request.update(observation=observation,checked_at=stamp());save(request_path,request)
        if observation['status']=='waiting_input':request['status']='waiting_input';save(request_path,request);return WAIT
        reconcile_jobs(client,state_dir)
        if observation['status']=='covered':request['status']='covered';save(request_path,request);return 0
        attempt={'run_key':request['run_key']+':input-ready:v1','snapshot_at':observation['snapshot_at'],'end_date':observation['effective_end_date']}
        request.update(attempt=attempt,status='ready');save(request_path,request)
    else:
        # The original attempt must be resumed at its original snapshot, never replaced.
        reconcile_jobs(client,state_dir)
    args=SimpleNamespace(state_dir=state_dir,run_key=attempt['run_key'],end_date=attempt['end_date'],max_bytes=request['max_bytes'],execute=True,snapshot_at=attempt['snapshot_at'])
    request['status']='running';save(request_path,request)
    try:runner(args)
    except BaseException as exc:
        request.update(status='needs_review',error=type(exc).__name__+': '+str(exc)[:600]);save(request_path,request);raise
    request.update(status='committed',completed_at=stamp());save(request_path,request)
    return 0

def request_file(pending,run_key):
    key=hashlib.sha256(run_key.encode()).hexdigest()[:24]
    return pending/(key+'.json')


def request_paths(pending,run_key,end_date,max_bytes,drain):
    path=None
    if run_key or end_date:
        if not run_key or not end_date:raise ValueError('run-key and end-date required together')
        path=request_file(pending,run_key)
        if not path.exists():save(path,{'version':1,'run_key':run_key,'requested_end_date':normalize(end_date),'max_bytes':max_bytes,'status':'waiting_input','created_at':stamp()})
        old=json.loads(path.read_text())
        if old['requested_end_date']!=normalize(end_date) or old['max_bytes']!=max_bytes:raise ValueError('Existing request changed')
    elif not drain:raise ValueError('Gold request required')
    return sorted(pending.glob('*.json')) if drain else [path]


def request_exit_code(pending,run_key,waiting,handled):
    # 다른 요청을 처리했어도 이번 부모 실행의 입력이 미완료면 성공으로 반환하지 않는다.
    if run_key:
        current=json.loads(request_file(pending,run_key).read_text())
        return 0 if current['status'] in ('committed','covered') else WAIT
    return WAIT if waiting and not handled else 0


def execute(args):
    validate_runtime(PROD)
    validate_byte_budget(args.max_bytes, PROD)
    from google.cloud import bigquery
    from google.auth import load_credentials_from_file
    state_dir=args.state_dir;state_dir.mkdir(parents=True,exist_ok=True);pending=state_dir/'pending';pending.mkdir(exist_ok=True)
    if os.environ.get('KOIN_DATA_GOLD_STORAGE_LAYOUT')!='two_table_v1' or os.environ.get('KOIN_DATA_GOLD_ALL_SERVICES_ENABLED')!='true':raise ValueError('Input waiting requires the approved two-table service path')
    keyfile=Path(os.environ.get('GOOGLE_APPLICATION_CREDENTIALS','/secrets/gcp-service-account.json'))
    credentials=load_credentials_from_file(str(keyfile),scopes=["https://www.googleapis.com/auth/cloud-platform"])[0] if keyfile.is_file() else None
    client=bigquery.Client(project=PROD,location=REGION,credentials=credentials)
    config=bigquery.QueryJobConfig(maximum_bytes_billed=128*1024**2,use_query_cache=False)
    # Queue lock is separate from the existing publisher lock held by run().
    with (state_dir/'input_queue.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        paths=request_paths(pending,args.run_key,args.end_date,args.max_bytes,args.drain)
        waiting=0;handled=0
        for path in paths:
            request=json.loads(path.read_text())
            if request['status']=='needs_review':raise RuntimeError('Pending Gold attempt needs review; no new writes')
            if request['status'] in ('committed','covered'):continue
            # Only the scheduled daily parent may finish at an earlier Silver date.
            # Manual and queued recovery requests keep their original date requirements.
            scheduled_daily=(args.drain and args.run_key==request['run_key']
                             and args.run_key.startswith('dbt_ga4_daily:scheduled__'))
            code=process_request(client,state_dir,request,path,config,accept_available_date=scheduled_daily)
            waiting+=code==WAIT;handled+=code==0
        code=request_exit_code(pending,args.run_key,waiting,handled)
        current=json.loads(request_file(pending,args.run_key).read_text()) if args.run_key else {}
        observation=current.get('observation',{})
        partial=observation.get('requested_date_pending',False)
        status='waiting_input' if code==WAIT else 'checked'
        if code==0 and partial:
            status='available_date_'+current['status']
        print(json.dumps({'status':status,
                          'waiting_requests':waiting,'handled_requests':handled,
                          'source_request_complete':code==0 and not partial,
                          'requested_end_date':current.get('requested_end_date'),
                          'effective_end_date':observation.get('effective_end_date'),
                          'old_gold_preserved_when_waiting':True}))
        return code

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--state-dir',type=Path,required=True);p.add_argument('--run-key');p.add_argument('--end-date');p.add_argument('--drain',action='store_true');p.add_argument('--max-bytes',type=int,default=1024**3);p.add_argument('--execute',action='store_true')
    args=p.parse_args()
    if not args.execute:raise ValueError('Explicit execution required')
    raise SystemExit(execute(args))
if __name__=='__main__':main()
