import copy,datetime,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_funnel_current import load,candidate_sql
from gold_funnel_completion import validate,expression,GATES,ZERO_CHECKS
BUILD={'logging_start_dt':'2026-11-25','metric_end_dt':'2026-11-27','snapshot_at':'2026-11-28T14:46:53.159121+00:00','funnel_completion_enabled':True}
def fixture_policy():
 return {'schema_version':1,'enabled':True,'policy_id':'synthetic-fixture-not-production','spec_revision':load()['spec_revision'],'funnel_version':load()['version'],'session_inactivity_minutes':30,'late_arrival_hours':2,'evidence_start_dt':'2026-11-25','complete_through_dt':'2026-11-27','source_snapshot_at':BUILD['snapshot_at'],'verified':{g:True for g in GATES},'evidence':{g:'synthetic:'+g for g in GATES},'check_counts':{k:0 for k in ZERO_CHECKS},'scopes':[{'funnel_id':'service_entry_01','platform':'ANDROID'}]}
class CompletionTests(unittest.TestCase):
 def test_no_policy_is_never_complete(self):self.assertEqual(expression(None,BUILD,load()),'FALSE')
 def test_disabled_policy_does_not_invent_durations(self):self.assertEqual(expression({'enabled':False,'session_inactivity_minutes':None},BUILD,load()),'FALSE')
 def test_missing_build_approval_rejected(self):
  b=dict(BUILD);b['funnel_completion_enabled']=False
  with self.assertRaises(ValueError):validate(fixture_policy(),b,load())
 def test_valid_synthetic_policy_generates_predicate(self):
  p=fixture_policy();s=expression(p,BUILD,load());self.assertIn('TIMESTAMP_ADD',s);self.assertIn('q.max_gap_seconds',s);self.assertIn('q.missing_times=0',s);self.assertIn('t.user_pseudo_id IS NULL',s);self.assertIn('service_entry_01',s)
 def test_every_evidence_gate_is_required(self):
  for g in GATES:
   p=fixture_policy();p['verified'][g]=False
   with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_empty_evidence_reference_rejected(self):
  p=fixture_policy();p['evidence']['coverage']=''
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_every_failed_or_missing_counter_rejected(self):
  for k in ZERO_CHECKS:
   for v in [None,1,True]:
    p=fixture_policy();p['check_counts'][k]=v
    with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_unconfirmed_session_values_rejected(self):
  for k in ['session_inactivity_minutes','late_arrival_hours']:
   for v in [None,-1,True,'30']:
    p=fixture_policy();p[k]=v
    with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_zero_inactivity_rejected(self):
  p=fixture_policy();p['session_inactivity_minutes']=0
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_stale_snapshot_rejected(self):
  p=fixture_policy();p['source_snapshot_at']='2026-11-28T12:00:00Z'
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_out_of_scope_dates_rejected(self):
  for k,v in [('evidence_start_dt','2026-11-24'),('complete_through_dt','2026-11-28')]:
   p=fixture_policy();p[k]=v
   with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_changed_spec_rejected(self):
  p=fixture_policy();p['spec_revision']='different'
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_unsupported_platform_rejected(self):
  p=fixture_policy();p['scopes']=[{'funnel_id':'service_entry_23','platform':'IOS'}]
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_duplicate_scope_rejected(self):
  p=fixture_policy();p['scopes']*=2
  with self.assertRaises(ValueError):validate(p,BUILD,load())
 def test_candidate_propagates_explicit_policy(self):
  s=candidate_sql(completion_policy=fixture_policy(),build=BUILD);self.assertIn('q.last_context_at',s);self.assertIn('verified_complete',s)
if __name__=='__main__':unittest.main()
