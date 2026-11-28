import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_service_extension import registry,candidate_sql,extend_sql,FACT,CATALOG,view_sql
class ServiceExtensionTests(unittest.TestCase):
 def setUp(self):self.p={'snapshot_at':'2026-11-28T12:00:00+00:00','logging_start_dt':'2026-11-25','metric_end_dt':'2026-11-27','build_id':'test_service'}
 def test_current_github_groups(self):
  rev,groups,rules=registry();self.assertEqual(len(groups),19);self.assertIn('23',groups);self.assertIn('21',groups);self.assertEqual(len(rules),len(set(rules)))
 def test_shared_feature_preserves_logical_services(self):
  _,groups,_=registry();self.assertGreater(len(groups['21']['logical']),1);self.assertEqual(groups['18']['logical'],{'main'})
 def test_unresolved_not_approved(self):
  _,_,rows=registry();self.assertNotIn('board__main__keyword_manage__banner_entry',{r[1] for r in rows})
 def test_frozen_not_promoted(self):
  _,_,rows=registry();self.assertNotIn('cafeteria__dining__soldout__submit',{r[1] for r in rows})
 def test_source_snapshot_and_raw_preserved(self):
  s=candidate_sql(self.p);self.assertIn('FROM input_events e',s);self.assertIn('e.service_name=r.expected_logical_service',s);self.assertIn("REGEXP_REPLACE(e.event_label,r'_debug$','')",s)
 def test_atomic_extension(self):
  s=extend_sql('CREATE TEMP TABLE input_events AS SELECT 1;\nBEGIN TRANSACTION;\nCOMMIT TRANSACTION;',self.p)
  self.assertEqual(s.count('BEGIN TRANSACTION;'),1);self.assertEqual(s.count('COMMIT TRANSACTION;'),1)
  self.assertLess(s.index('Service event conservation'),s.index('BEGIN TRANSACTION;'))
  for n in [FACT,CATALOG]:self.assertLess(s.index('Service target content '+n),s.index('COMMIT TRANSACTION;'))
 def test_history_unknown(self):
  s=candidate_sql(self.p);self.assertIn('FALSE first_service_history_verified',s);self.assertIn("'unverified' service_user_segment",s)
 def test_selector_view_keeps_unobserved_null(self):
  s=view_sql();self.assertIn('LEFT JOIN',s);self.assertIn('a.user_pseudo_id IS NOT NULL AS is_observed',s);self.assertNotIn('COALESCE(a.event_cnt_day,0)',s)
class HomeOwnershipTests(unittest.TestCase):
 def test_home_and_banner_buckets_removed(self):
  _,groups,rows=registry();self.assertNotIn('10',groups);self.assertNotIn('09',groups);self.assertNotIn('banner',{r[5] for r in rows})
 def test_home_labels_have_single_owner(self):
  import json
  from gold_service_extension import ROOT
  _,_,rows=registry();p=json.loads((ROOT/'contracts/gold_service_ownership.json').read_text())
  for item in p['home_ownership']:
   actual={r[0] for r in rows if r[1]==item['label']};expected=set() if item['excluded'] else {item['reporting_service_key']}
   self.assertEqual(actual,expected,item['label'])
 def test_callvan_not_bus(self):
  _,_,rows=registry();label='callvan__main__callvan_entry__recruitment_list_entry__click';self.assertEqual({r[0] for r in rows if r[1]==label},{'11'})
 def test_category_and_profile_route_to_service(self):
  _,_,rows=registry()
  for label,key in [('timetable__main_profile__timetable_entry__entry__click','16'),('main__main__navigation__profile_entry__click','15'),('facility__main_category__category_navigation__facility_entry__click','facility')]:self.assertEqual({r[0] for r in rows if r[1]==label},{key})
 def test_corner_stays_selection_and_preserves_silver(self):
  _,_,rows=registry();data=[r for r in rows if r[1]=='main__main__corner__select'];self.assertTrue(data);self.assertTrue(all(r[0]=='06' and r[3]=='select' and r[5]=='cafeteria' for r in data))
 def test_common_actions_not_inferred_from_notification_value(self):
  _,groups,rows=registry();self.assertIn('notifications',groups);self.assertEqual({r[0] for r in rows if r[1]=='main__notification_list__notification_list__item_entry__click'},{'notifications'})
class PlatformAndExclusionTests(unittest.TestCase):
 def test_owner_excluded_from_all_reporting_groups(self):
  _,groups,rows=registry();self.assertNotIn('03',groups);self.assertNotIn('owner',{r[5] for r in rows});self.assertNotIn('owner__main_category__category_navigation__owner_entry__click',{r[1] for r in rows})
 def test_club_web_only(self):
  _,groups,rows=registry();club=[r for r in rows if r[0]=='23'];self.assertTrue(club);self.assertEqual({r[4] for r in club},{'WEB'});self.assertEqual(groups['23']['label'],'동아리 (WEB)')
if __name__=='__main__':unittest.main()
