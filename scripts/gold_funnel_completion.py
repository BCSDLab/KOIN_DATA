"""실측 근거와 확정 정책이 모두 있는 배치에만 공식 세션 완료를 허용한다."""
import datetime as dt,json,os
from pathlib import Path
GATES=('logging_deployed','mapping','screen_values','event_values','session_source_keys','source_reconciled','coverage')
ZERO_CHECKS=('raw_not_in_silver','silver_not_in_raw','screen_mismatches','value_mismatches','duplicate_screen_parameters','multi_stream_session_keys')
KST=dt.timezone(dt.timedelta(hours=9))
def instant(value):
 t=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
 if t.tzinfo is None:raise ValueError('Evidence timestamp needs a timezone')
 return t

def validate(policy,build,definition):
 if policy is None or policy.get('enabled') is not True:return None
 if build is None:raise ValueError('Completion policy needs the fixed Gold build')
 if build.get('funnel_completion_enabled') is not True:raise ValueError('Formal funnel approval is disabled in this build')
 if policy.get('schema_version')!=1 or not policy.get('policy_id'):raise ValueError('Missing policy version/ID')
 if policy.get('spec_revision')!=definition['spec_revision'] or policy.get('funnel_version')!=definition['version']:raise ValueError('Completion evidence specification differs')
 for key in GATES:
  if policy.get('verified',{}).get(key) is not True or not isinstance(policy.get('evidence',{}).get(key),str) or not policy['evidence'][key].strip():raise ValueError('Unverified completion evidence: '+key)
 for key in ZERO_CHECKS:
  value=policy.get('check_counts',{}).get(key)
  if type(value) is not int or value!=0:raise ValueError('Completion evidence contains missing/failed check: '+key)
 for key,minimum in [('session_inactivity_minutes',1),('late_arrival_hours',0)]:
  v=policy.get(key)
  if not isinstance(v,int) or isinstance(v,bool) or v<minimum:raise ValueError('Actual session/late-arrival settings required')
 start=dt.date.fromisoformat(policy['evidence_start_dt']);end=dt.date.fromisoformat(policy['complete_through_dt'])
 if start>end or start<dt.date.fromisoformat(build['logging_start_dt']) or end>dt.date.fromisoformat(build['metric_end_dt']):raise ValueError('Completion scope outside verified build interval')
 if instant(policy['source_snapshot_at'])!=instant(build['snapshot_at']):raise ValueError('Stale/different source snapshot evidence')
 cutoff=dt.datetime.combine(end+dt.timedelta(days=1),dt.time(),KST)
 if cutoff>instant(build['snapshot_at']):raise ValueError('Coverage cutoff is in the future')
 allowed={(f['funnel_id'],p) for f in definition['funnels'] for p in f['supported_platforms']}
 scopes=policy.get('scopes',[])
 if not scopes or len({(s['funnel_id'],s['platform']) for s in scopes})!=len(scopes):raise ValueError('Missing or duplicate completion scope')
 if any((s['funnel_id'],s['platform']) not in allowed for s in scopes):raise ValueError('Unsupported completion platform/funnel')
 return {**policy,'cutoff':cutoff.isoformat(),'start_time':dt.datetime.combine(start,dt.time(),KST).isoformat()}

def from_environment(build,definition):
 value=os.environ.get('KOIN_DATA_GOLD_FUNNEL_COMPLETION_POLICY')
 return validate(json.loads(Path(value).read_text()) if value else None,build,definition)

def expression(policy,build,definition):
 p=validate(policy,build,definition)
 if p is None:return 'FALSE'
 lit=lambda x:json.dumps(x,ensure_ascii=False)
 scopes=' OR '.join('(p.funnel_id='+lit(x['funnel_id'])+' AND p.platform='+lit(x['platform'])+')' for x in p['scopes'])
 return f"""COALESCE((({scopes})
 AND q.platform_count=1 AND q.missing_times=0 AND q.stream_identity_unresolved IS FALSE
 AND q.first_context_at>=TIMESTAMP({lit(p['start_time'])})
 AND SAFE.TIMESTAMP_SECONDS(SAFE_CAST(p.ga_session_id AS INT64))>=TIMESTAMP({lit(p['start_time'])})
 AND SAFE.TIMESTAMP_SECONDS(SAFE_CAST(p.ga_session_id AS INT64))<=q.first_context_at
 AND q.last_context_at>=q.first_context_at AND q.last_context_at<=TIMESTAMP({lit(build['snapshot_at'])})
 AND COALESCE(q.max_gap_seconds,0)<={p['session_inactivity_minutes']}*60
 AND TIMESTAMP_ADD(TIMESTAMP_ADD(q.last_context_at,INTERVAL {p['session_inactivity_minutes']} MINUTE),INTERVAL {p['late_arrival_hours']} HOUR)<TIMESTAMP({lit(p['cutoff'])})
 AND t.user_pseudo_id IS NULL),FALSE)"""
