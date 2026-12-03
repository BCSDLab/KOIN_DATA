import json,os,sys,tempfile,types,unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'airflow/dags'))
import dbt_ga4_gold_refresh as m
class Skip(Exception):pass
class AirflowInputWaitTests(unittest.TestCase):
 def cfg(self):return {'project':'kap-chat','max_bytes':1024**3,'services_enabled':True,'storage_layout':'two_table_v1','input_wait_enabled':True}
 def test_wait_maps_to_explicit_skip(self):
  exceptions=types.ModuleType('airflow.exceptions');exceptions.AirflowSkipException=Skip
  with patch.object(m,'approval',return_value=self.cfg()),patch.object(m.subprocess,'run',return_value=N(returncode=75)) as run,patch.dict(sys.modules,{'airflow.exceptions':exceptions}):
   with self.assertRaises(Skip):m.refresh('daily','20261128')
   self.assertIn('gold_input_readiness.py',run.call_args.args[0][1]);self.assertFalse(run.call_args.kwargs['check'])
 def test_followup_drains_gold_queue_only(self):
  with patch.object(m,'approval',return_value=self.cfg()),patch.object(m.subprocess,'run',return_value=N(returncode=0)) as run:
   m.refresh(drain=True);cmd=run.call_args.args[0];self.assertIn('--drain',cmd);self.assertNotIn('--run-key',cmd);self.assertNotIn('dbt_ga4_daily',cmd)
 def test_real_failure_not_silently_skipped(self):
  with patch.object(m,'approval',return_value=self.cfg()),patch.object(m.subprocess,'run',return_value=N(returncode=1)):
   with self.assertRaises(m.subprocess.CalledProcessError):m.refresh('daily','20261128')
 def test_source_request_and_pending_drain_are_sent_together(self):
  cfg={'project':'kap-chat','max_bytes':1024**3,'services_enabled':True,'storage_layout':'two_table_v1','input_wait_enabled':True}
  with patch.object(m,'approval',return_value=cfg),patch.object(m.subprocess,'run',return_value=N(returncode=0)) as run:
   m.refresh('daily:source','20261128',drain=True);cmd=run.call_args.args[0];self.assertIn('--drain',cmd);self.assertIn('--run-key',cmd);self.assertIn('daily:source',cmd)

class InlineCompletionTests(unittest.TestCase):
 def test_inline_wait_is_false_and_ready_is_true(self):
  cfg={'project':'kap-chat','max_bytes':1024**3,'services_enabled':True,'storage_layout':'two_table_v1','input_wait_enabled':True,'orchestration_mode':'inline_after_silver'}
  for code,expected in ((75,False),(0,True)):
   with self.subTest(code=code),patch.object(m,'approval',return_value=cfg),patch.object(m.subprocess,'run',return_value=N(returncode=code)):
    self.assertIs(m.refresh('source','20261128',drain=True,wait_for_input=True),expected)
 def test_inline_is_sensor_after_all_silver_leaves(self):
  class Dag:
   def __init__(self):self.tasks=[];self.leaves=[]
   def __enter__(self):return self
   def __exit__(self,*args):pass
  class Leaf:
   def __init__(self,name):self.name=name
   def __rshift__(self,t):t.parents.append(self.name)
  class Sensor:
   def __init__(self,**kw):self.kwargs=kw;self.parents=[];dag.tasks.append(self)
  fake=types.ModuleType('airflow.providers.standard.sensors.python');fake.PythonSensor=Sensor
  for mode in ({},{'orchestration_mode':'inline_after_silver'}):
   with self.subTest(mode=mode):
    dag=Dag();dag.leaves=[Leaf('users_test'),Leaf('events_test')]
    cfg={'project':'kap-chat','input_wait_enabled':True,**mode}
    with patch.object(m,'approval',return_value=cfg),patch.dict(sys.modules,{'airflow.providers.standard.sensors.python':fake}):m.attach(dag,'20261128')
    self.assertEqual(len(dag.tasks),1)
    task=dag.tasks[0]
    self.assertEqual(task.parents,['users_test','events_test'])
    self.assertEqual(task.kwargs['mode'],'reschedule')
    self.assertEqual(task.kwargs['task_id'],'refresh_gold')
    self.assertFalse(task.kwargs['soft_fail'])
    self.assertEqual(task.kwargs['timeout'],18*60*60)
    self.assertTrue(task.kwargs['op_kwargs']['wait_for_input'])


class GoldReportingTests(unittest.TestCase):
 def test_sync_requires_explicit_production_approval(self):
  for config in (None, {'project':'kap-chat'}, {'project':'koin-stage-438512','reporting_sync_enabled':True}):
   with self.subTest(config=config),patch.object(m,'approval',return_value=config),patch.object(m.subprocess,'run') as run:
    with self.assertRaises(ValueError):m.sync_reporting()
    run.assert_not_called()
  with patch.object(m,'approval',return_value={'project':'kap-chat','reporting_sync_enabled':True}),patch.object(m.subprocess,'run') as run:
   m.sync_reporting()
   self.assertEqual(run.call_args.args[0][0],m.sys.executable)
   self.assertTrue(run.call_args.args[0][1].endswith('/scripts/gold_reporting_sync.py'))
   self.assertTrue(run.call_args.kwargs['check'])


class GoldBudgetTests(unittest.TestCase):
 def test_production_accepts_two_gib_and_passes_exact_budget(self):
  config = {'enabled': True, 'project': 'kap-chat', 'mode': 'provisional',
            'evidence': 'test', 'max_bytes': 2 * 1024**3, 'input_wait_enabled': True}
  with tempfile.TemporaryDirectory() as directory:
   path = Path(directory) / 'gold_refresh_approval.json'
   path.write_text(json.dumps(config))
   with patch.object(m,'CONFIG',path),patch.dict(os.environ,{'DBT_TARGET':'prod','KOIN_DATA_GCP_PROJECT':'kap-chat'}),patch.object(m.subprocess,'run',return_value=N(returncode=0)) as run:
    m.refresh('daily','20261203',drain=True)
    command=run.call_args.args[0]
    self.assertEqual(command[command.index('--max-bytes')+1],'2147483648')
    path.write_text(json.dumps(dict(config, max_bytes=3*1024**3)))
    with self.assertRaises(ValueError):m.approval()
   path.write_text(json.dumps(dict(config, project='koin-stage-438512')))
   with patch.object(m,'CONFIG',path),patch.dict(os.environ,{'DBT_TARGET':'stage','KOIN_DATA_GCP_PROJECT':'koin-stage-438512'}):
    with self.assertRaises(ValueError):m.approval()

if __name__=='__main__':unittest.main()
