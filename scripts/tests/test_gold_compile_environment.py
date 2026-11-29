"""Offline dbt compilation must not redirect subsequent Production probes."""
import json,os,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import gold_stage
class CompileEnvironmentTests(unittest.TestCase):
 def compile(self,fail=False):
  def invoke(*args,**kwargs):
   self.assertEqual(os.environ['KOIN_DATA_GA4_PROJECT'],'koin-stage-438512')
   if fail:raise RuntimeError('synthetic parser failure')
   return types.SimpleNamespace(success=True,result=types.SimpleNamespace(nodes={}))
  modules={n:types.ModuleType(n) for n in ('dbt','dbt.cli','dbt.cli.main','dbt.flags','dbt.config','dbt.config.runtime','dbt.compilation')}
  modules['dbt.cli.main'].dbtRunner=Mock(return_value=types.SimpleNamespace(invoke=invoke))
  modules['dbt.flags'].get_flags=Mock()
  modules['dbt.config.runtime'].RuntimeConfig=types.SimpleNamespace(from_args=Mock())
  modules['dbt.compilation'].Compiler=Mock()
  prod={'KOIN_DATA_GCP_PROJECT':'kap-chat','KOIN_DATA_GA4_PROJECT':'kap-chat','KOIN_DATA_GA4_DATASET':'analytics_432041405','DBT_TARGET':'prod','PRESERVED_KEY':'keep'}
  with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,prod,clear=True),patch.dict(sys.modules,modules):
   target=Path(d);(target/'manifest.json').write_text(json.dumps({'nodes':{},'sources':{}}));stub=target/'stub.sql';stub.write_text('select 1')
   with patch.object(gold_stage,'validate_contract'),patch.object(gold_stage,'require_validation_inventory'),patch.object(gold_stage,'TABLES',()),patch.object(gold_stage,'ARTIFACTS',{}),patch.object(gold_stage,'generic_test_names',return_value=['generic:x']),patch.object(gold_stage,'compiled_path',return_value=stub):
    if fail:
     with self.assertRaisesRegex(RuntimeError,'synthetic parser failure'):gold_stage.compile_models({'event_complete_start_dt':'2026-11-25','event_complete_dt':'2026-11-27'},'dbt',target,offline=True)
    else:gold_stage.compile_models({'event_complete_start_dt':'2026-11-25','event_complete_dt':'2026-11-27'},'dbt',target,offline=True)
   self.assertEqual(dict(os.environ),prod)
 def test_success_keeps_production_probe_environment(self):self.compile()
 def test_parser_failure_restores_production_environment(self):self.compile(True)
if __name__=='__main__':unittest.main()
