import json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_funnel_current import load,candidate_sql
from gold_reporting_retention import query
from gold_production_refresh import contract
class CurrentFunnelTests(unittest.TestCase):
 def test_pinned_current_contracts(self):
  p=load();self.assertEqual(len(p['funnels']),15);self.assertEqual(sum(len(f['steps']) for f in p['funnels']),40)
 def test_entry_not_main_visit(self):
  for f in load()['funnels']:self.assertEqual(f['anchor'],'first_step_click');self.assertNotEqual(f['steps'][0]['label'],'메인 방문')
 def test_one_funnel_per_service_search_optional(self):
  p=load();self.assertEqual(len({f['reporting_service_key'] for f in p['funnels']}),len(p['funnels']));self.assertFalse(any(f['funnel_id'].endswith('_search') for f in p['funnels']))
  fs={f['funnel_id']:f for f in p['funnels']};self.assertEqual(len(fs['service_entry_16']['steps']),2);self.assertEqual(len(fs['service_entry_08']['steps']),2)
  self.assertIn('board__notice_search__notice_detail__entry__click',{c['label'] for c in fs['service_entry_08']['steps'][1]['contracts']})
 def test_signup_button_is_not_server_success(self):
  f=next(f for f in load()['funnels'] if f['reporting_service_key']=='15');self.assertEqual(f['steps'][-1]['label'],'가입 신청 버튼 클릭');self.assertFalse(f['publication_verified'])
 def test_club_web_only_owner_banner_excluded(self):
  for f in load()['funnels']:
   self.assertNotIn(f['reporting_service_key'],['03','09'])
   if f['reporting_service_key']=='23':self.assertEqual(f['supported_platforms'],['WEB'])
 def test_session_and_fields_are_strict(self):
  s=candidate_sql();self.assertIn("REGEXP_REPLACE(e.event_label,r'_debug$','')",s);self.assertIn('e.event_category=r.event_category',s);self.assertIn('e.event_name=r.event_name',s);self.assertIn('e.service_name=r.expected_service',s);self.assertIn('r.fixed_value IS NULL OR e.event_value=r.fixed_value',s);self.assertIn('m.event_time>p.t',s);self.assertIn('p.ga_session_id',s);self.assertIn('evidence_ambiguous',s);self.assertIn('FALSE AS is_complete',s)
 def test_gold_refresh_uses_current_funnel_only(self):
  p=contract('2026-11-27','2026-11-28T12:00:00+00:00','strict');self.assertIs(p['current_funnel_contract_only'],True);self.assertIs(p['funnel_completion_enabled'],False)
 def test_unsafe_sql_identifier_rejected(self):
  for fn in [candidate_sql,query]:
   with self.assertRaises(ValueError):fn('input;DELETE')
 def test_reporting_retention_is_diagnostic_until_definition_verified(self):
  s=query();self.assertIn('SELECT DISTINCT',s);self.assertIn('r.reporting_service_key=a.reporting_service_key',s);self.assertIn('GENERATE_ARRAY(0,56)',s);self.assertIn('7*n-6',s);self.assertIn('CAST(NULL AS FLOAT64) AS rate',s);self.assertIn('FALSE AS is_complete',s)
if __name__=='__main__':unittest.main()
