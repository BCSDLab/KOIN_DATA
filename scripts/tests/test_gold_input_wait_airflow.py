import sys,types,unittest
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
class TriggerAttachmentTests(unittest.TestCase):
 def test_silver_leaves_trigger_one_gold_dag_without_waiting(self):
  class Dag:
   def __init__(self):self.tasks=[];self.leaves=[]
   def __enter__(self):return self
   def __exit__(self,*args):pass
  class Leaf:
   def __init__(self,name):self.name=name
   def __rshift__(self,task):task.parents.append(self.name)
  class Trigger:
   def __init__(self,**kwargs):self.kwargs=kwargs;self.parents=[];dag.tasks.append(self)
  dag=Dag();dag.leaves=[Leaf('silver_user_done'),Leaf('silver_event_done')]
  fake=types.ModuleType('airflow.providers.standard.operators.trigger_dagrun');fake.TriggerDagRunOperator=Trigger
  with patch.object(m,'approval',return_value={'input_wait_enabled':True,'project':'kap-chat'}),patch.dict(sys.modules,{'airflow.providers.standard.operators.trigger_dagrun':fake}):m.attach(dag,'20261128')
  self.assertEqual(len(dag.tasks),1);t=dag.tasks[0];self.assertEqual(t.parents,['silver_user_done','silver_event_done']);self.assertEqual(t.kwargs['task_id'],'trigger_gold_refresh');self.assertEqual(t.kwargs['trigger_dag_id'],'dbt_ga4_gold_followup');self.assertFalse(t.kwargs['wait_for_completion']);self.assertTrue(t.kwargs['skip_when_already_exists']);self.assertEqual(t.kwargs['trigger_rule'],'all_success')
 def test_source_request_and_pending_drain_are_sent_together(self):
  cfg={'project':'kap-chat','max_bytes':1024**3,'services_enabled':True,'storage_layout':'two_table_v1','input_wait_enabled':True}
  with patch.object(m,'approval',return_value=cfg),patch.object(m.subprocess,'run',return_value=N(returncode=0)) as run:
   m.refresh('daily:source','20261128',drain=True);cmd=run.call_args.args[0];self.assertIn('--drain',cmd);self.assertIn('--run-key',cmd);self.assertIn('daily:source',cmd)
if __name__=='__main__':unittest.main()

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
  dag=Dag();dag.leaves=[Leaf('users_test'),Leaf('events_test')]
  fake=types.ModuleType('airflow.providers.standard.sensors.python');fake.PythonSensor=Sensor
  cfg={'project':'kap-chat','input_wait_enabled':True,'orchestration_mode':'inline_after_silver'}
  with patch.object(m,'approval',return_value=cfg),patch.dict(sys.modules,{'airflow.providers.standard.sensors.python':fake}):m.attach(dag,'20261128')
  t=dag.tasks[0];self.assertEqual(t.parents,['users_test','events_test']);self.assertEqual(t.kwargs['mode'],'reschedule');self.assertEqual(t.kwargs['task_id'],'refresh_provisional_gold');self.assertFalse(t.kwargs['soft_fail']);self.assertEqual(t.kwargs['timeout'],18*60*60);self.assertTrue(t.kwargs['op_kwargs']['wait_for_input'])
