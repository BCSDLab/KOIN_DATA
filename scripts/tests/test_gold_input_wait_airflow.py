import sys,types,unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'airflow/dags'))
import dbt_ga4_gold_refresh as m
class Skip(Exception):pass
class AirflowInputWaitTests(unittest.TestCase):
 def cfg(self):return {'max_bytes':1024**3,'services_enabled':True,'storage_layout':'two_table_v1','input_wait_enabled':True}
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
if __name__=='__main__':unittest.main()
