import datetime as dt,json,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_input_readiness import probe_inputs,process_request,reconcile_jobs,WAIT
SNAP='2026-11-29T01:00:00+00:00'
TIME=dt.datetime(2026,11,29,tzinfo=dt.timezone.utc)
class Missing(Exception):code=404
class Result:
 def __init__(self,rows):self.rows=rows
 def result(self,**kw):return self.rows
class Client:
 def __init__(self,latest='2026-11-28',target=4,daily=True):
  self.daily=daily;self.latest=latest;self.target=target;self.calls=[];self.gold_end='2026-11-27';self.gold_snap=TIME-dt.timedelta(days=1);self.builds=['gold_provisional_same','gold_provisional_same']
 def get_table(self,name):
  if '.analytics_' in name:
   if not self.daily:raise Missing()
   return N()
  return N(etag=name,modified=TIME)
 def query(self,sql,**kw):
  self.calls.append(sql)
  if 'latest_dt' in sql:return Result([{'latest_dt':dt.date.fromisoformat(self.latest) if self.latest else None,'target_rows':self.target}])
  return Result([{'model':n,'end_dt':dt.date.fromisoformat(self.gold_end),'snap':self.gold_snap,'build_id':b,'builds':1} for n,b in zip(['user','metrics'],self.builds)])
class ReadinessTests(unittest.TestCase):
 def test_daily_missing_does_not_scan_or_compile(self):
  c=Client(daily=False);r=probe_inputs(c,'20261128',SNAP);self.assertEqual(r['reason'],'daily_export_missing');self.assertFalse(c.calls)
 def test_permission_error_is_not_input_wait(self):
  c=Client();c.get_table=Mock(side_effect=PermissionError('denied'))
  with self.assertRaises(PermissionError):probe_inputs(c,'2026-11-28',SNAP)
 def test_silver_not_caught_up(self):
  c=Client(latest='2026-11-27',target=0);r=probe_inputs(c,'2026-11-28',SNAP);self.assertEqual(r['reason'],'silver_not_ready')
 def test_missing_requested_day_is_not_zero(self):
  c=Client(target=0);r=probe_inputs(c,'2026-11-28',SNAP);self.assertEqual(r['reason'],'silver_target_missing')
 def test_wait_cache_avoids_repeat_scan(self):
  c=Client(latest='2026-11-27',target=0);r=probe_inputs(c,'2026-11-28',SNAP);n=len(c.calls);b=probe_inputs(c,'2026-11-28',SNAP,previous=r);self.assertTrue(b['cached']);self.assertEqual(len(c.calls),n)
 def test_fresh_snapshot_ready(self):
  r=probe_inputs(Client(),'2026-11-28',SNAP);self.assertEqual(r['status'],'ready');self.assertEqual(r['snapshot_at'],SNAP)
 def test_catchup_uses_latest_silver_not_old_cutoff(self):
  c=Client(latest='2026-11-29');r=probe_inputs(c,'2026-11-28','2026-11-30T01:00:00+00:00');self.assertEqual(r['effective_end_date'],'2026-11-29')
 def test_future_input_rejected(self):
  with self.assertRaises(ValueError):probe_inputs(Client(latest='2026-11-29'),'2026-11-28',SNAP)
 def test_batch_mismatch_rejected(self):
  c=Client();c.builds=['one','two']
  with self.assertRaises(ValueError):probe_inputs(c,'2026-11-28',SNAP)
 def test_newer_gold_not_overwritten(self):
  c=Client();c.gold_end='2026-11-29'
  with self.assertRaises(ValueError):probe_inputs(c,'2026-11-28',SNAP)
 def test_pre_automation_gold_is_rebuilt_once(self):
  c=Client();c.gold_end='2026-11-28';c.gold_snap=TIME;c.builds=['development','development'];self.assertEqual(probe_inputs(c,'2026-11-28',SNAP)['status'],'ready')
 def test_already_current_gold_is_covered(self):
  c=Client();c.gold_end='2026-11-28';c.gold_snap=TIME;r=probe_inputs(c,'2026-11-28',SNAP);self.assertEqual(r['status'],'covered')
class QueueTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'pending').mkdir();self.path=self.root/'pending/one.json';self.req={'run_key':'daily:original','requested_end_date':'2026-11-28','max_bytes':1024**3,'status':'waiting_input'}
 def test_wait_does_not_create_publisher_attempt(self):
  run=Mock();code=process_request(Client(daily=False),self.root,self.req,self.path,runner=run,now=SNAP);self.assertEqual(code,WAIT);run.assert_not_called();self.assertNotIn('attempt',self.req)
 def test_ready_uses_new_key_and_verified_snapshot(self):
  run=Mock();process_request(Client(),self.root,self.req,self.path,runner=run,now=SNAP);a=run.call_args.args[0];self.assertEqual(a.snapshot_at,SNAP);self.assertNotEqual(a.run_key,self.req['run_key']);self.assertEqual(self.req['status'],'committed')
 def test_available_date_is_published_once_and_next_request_reuses_it(self):
  client=Client(latest='2026-11-27',target=0)
  run=Mock()
  def get_table(name):
   if name.endswith('events_20261128'):raise Missing()
   return N(etag=name,modified=TIME)
  with patch.object(client,'get_table',side_effect=get_table):
   self.assertEqual(process_request(client,self.root,self.req,self.path,runner=run,now=SNAP,accept_available_date=True),0)
   self.assertEqual(run.call_args.args[0].end_date,'2026-11-27')
   self.assertTrue(self.req['observation']['requested_date_pending'])
   client.gold_snap=TIME
   next_req={'run_key':'daily:next','requested_end_date':'2026-11-28','max_bytes':1024**3,'status':'waiting_input'}
   self.assertEqual(process_request(client,self.root,next_req,self.root/'pending/two.json',runner=run,now=SNAP,accept_available_date=True),0)
   self.assertEqual(next_req['status'],'covered')
   run.assert_called_once()
 def test_unknown_attempt_never_automatically_replaced(self):
  run=Mock(side_effect=TimeoutError('unknown'))
  with self.assertRaises(TimeoutError):process_request(Client(),self.root,self.req,self.path,runner=run,now=SNAP)
  old=dict(self.req['attempt'])
  with self.assertRaises(RuntimeError):process_request(Client(),self.root,self.req,self.path,runner=run,now=SNAP)
  self.assertEqual(self.req['attempt'],old);self.assertEqual(run.call_count,1)
 def test_active_original_job_blocks_fresh_write(self):
  (self.root/'old.json').write_text(json.dumps({'submitted':True,'job_id':'old'}));c=Client();c.get_job=Mock(return_value=N(state='RUNNING',error_result=None,total_bytes_billed=None,job_id='old'))
  with self.assertRaises(RuntimeError):process_request(c,self.root,self.req,self.path,runner=Mock(),now=SNAP)
 def test_known_guard_failure_is_reconciled(self):
  path=self.root/'old.json';path.write_text(json.dumps({'submitted':True,'job_id':'old'}));c=Client()
  parent=N(state='DONE',error_result={'message':'Silver has not caught up'},total_bytes_billed=10,job_id='old',query="CREATE TEMP TABLE input_events AS SELECT 1; ASSERT FALSE AS 'Silver has not caught up'; BEGIN TRANSACTION;")
  c.get_job=Mock(side_effect=lambda jid,**kw:parent if jid=='old' else N(statement_type='ASSERT'));c.list_jobs=Mock(return_value=[N(job_id='child')]);reconcile_jobs(c,self.root);s=json.loads(path.read_text());self.assertEqual(s['job_state'],'DONE');self.assertTrue(s['safe_prepublication_failure'])
 def test_failed_job_after_commit_is_not_reissued(self):
  (self.root/'old.json').write_text(json.dumps({'submitted':True,'job_id':'old'}));c=Client();c.get_job=Mock(return_value=N(state='DONE',error_result={'message':'post commit failed'},total_bytes_billed=10,job_id='old'))
  with self.assertRaises(RuntimeError):reconcile_jobs(c,self.root)
class JobOutcomeTests(unittest.TestCase):
 def test_stale_running_cache_reloaded_to_actual_failure(self):
  from gold_production_refresh import record_job_outcome
  with tempfile.TemporaryDirectory() as d:
   job=N(state='RUNNING',error_result=None,total_bytes_billed=None)
   def reload():job.state='DONE';job.error_result={'message':'Silver has not caught up'};job.total_bytes_billed=100
   job.reload=reload;path=Path(d)/'job.json';record_job_outcome(job,{},path);state=json.loads(path.read_text());self.assertEqual(state['job_state'],'DONE');self.assertIsNotNone(state['error'])
 def test_failed_observation_does_not_fabricate_success(self):
  from gold_production_refresh import record_job_outcome
  with tempfile.TemporaryDirectory() as d:
   job=N(reload=Mock(side_effect=ConnectionError('unavailable')));path=Path(d)/'job.json'
   with self.assertRaises(RuntimeError):record_job_outcome(job,{'job_state':'RUNNING'},path)
   state=json.loads(path.read_text());self.assertNotIn('committed',state);self.assertIn('observation_error',state)
class SourceEventQueueTests(unittest.TestCase):
 def test_new_source_request_does_not_starve_older_pending_date(self):
  from gold_input_readiness import request_paths
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);request_paths(p,'source:old','20261128',1024**3,False);paths=request_paths(p,'source:new','20261129',1024**3,True)
   self.assertEqual(len(paths),2);self.assertEqual({json.loads(x.read_text())['requested_end_date'] for x in paths},{'2026-11-28','2026-11-29'})
 def test_source_event_retry_reuses_same_request(self):
  from gold_input_readiness import request_paths
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);one=request_paths(p,'source','20261128',1024**3,True);two=request_paths(p,'source','20261128',1024**3,True);self.assertEqual(one,two)
 def test_source_event_cannot_change_existing_date(self):
  from gold_input_readiness import request_paths
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);request_paths(p,'source','20261128',1024**3,True)
   with self.assertRaises(ValueError):request_paths(p,'source','20261129',1024**3,True)
if __name__=='__main__':unittest.main()

class ParentRequestOutcomeTests(unittest.TestCase):
 def test_another_finished_request_cannot_make_current_wait_succeed(self):
  from gold_input_readiness import request_paths,request_exit_code
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);request_paths(p,'current','20261128',1024**3,False)
   self.assertEqual(request_exit_code(p,'current',1,1),WAIT)
 def test_current_covered_can_succeed_with_unrelated_future_wait(self):
  from gold_input_readiness import request_paths,request_exit_code
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);path=request_paths(p,'current','20261127',1024**3,False)[0];x=json.loads(path.read_text());x['status']='covered';path.write_text(json.dumps(x))
   self.assertEqual(request_exit_code(p,'current',1,1),0)
 def test_manual_drain_preserves_partial_progress_behavior(self):
  from gold_input_readiness import request_exit_code
  self.assertEqual(request_exit_code(Path('/unused'),None,1,1),0)
  self.assertEqual(request_exit_code(Path('/unused'),None,1,0),WAIT)
