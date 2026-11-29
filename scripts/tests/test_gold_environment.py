import os,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from gold_environment import output_project,validate_runtime,STAGE,PRODUCTION
class GoldEnvironmentTests(unittest.TestCase):
 def test_default_production_unchanged(self):
  with patch.dict(os.environ,{},clear=True):self.assertEqual(validate_runtime(output_project()),PRODUCTION)
 def test_stage_explicit_target_required(self):
  with patch.dict(os.environ,{'KOIN_DATA_GOLD_OUTPUT_PROJECT':STAGE},clear=True):
   with self.assertRaises(ValueError):validate_runtime(STAGE)
 def test_stage_cannot_use_production_profile(self):
  with patch.dict(os.environ,{'KOIN_DATA_GOLD_OUTPUT_PROJECT':STAGE,'DBT_TARGET':'prod','KOIN_DATA_GCP_PROJECT':PRODUCTION},clear=True):
   with self.assertRaises(ValueError):validate_runtime(STAGE)
 def test_production_cannot_use_stage_profile(self):
  with patch.dict(os.environ,{'DBT_TARGET':'dev','KOIN_DATA_GCP_PROJECT':STAGE},clear=True):
   with self.assertRaises(ValueError):validate_runtime(PRODUCTION)
 def test_approved_stage_pair(self):
  with patch.dict(os.environ,{'KOIN_DATA_GOLD_OUTPUT_PROJECT':STAGE,'DBT_TARGET':'dev','KOIN_DATA_GCP_PROJECT':STAGE},clear=True):self.assertEqual(validate_runtime(STAGE),STAGE)
 def test_unknown_output_rejected(self):
  with patch.dict(os.environ,{'KOIN_DATA_GOLD_OUTPUT_PROJECT':'anything'},clear=True):
   with self.assertRaises(ValueError):output_project()
