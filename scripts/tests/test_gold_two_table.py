import sys,unittest
from pathlib import Path
from types import SimpleNamespace as F
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_schema import USER_COLUMNS,TWO_TABLE_USER_COLUMNS,SERVICE_ACTIVITY_FIELDS,tables_for_layout
from gold_two_table import pack_sql,usage_view_sql,catalog_select,validate_target_schema
from gold_production_refresh import contract,refresh_sql,NAMES
from gold_service_extension import extend_sql
class TwoTableTests(unittest.TestCase):
 def setUp(self):self.p=contract('2026-11-27','2026-11-28T14:46:53+00:00','two-table-fixture','two_table_v1')
 def test_schema_extension_preserves_base(self):
  self.assertEqual(TWO_TABLE_USER_COLUMNS[:-2],USER_COLUMNS);self.assertEqual(len(TWO_TABLE_USER_COLUMNS),46)
  self.assertEqual(len(tables_for_layout('two_table_v1')['mart_service_metrics_daily'][0]),20)
 def test_unknown_layout_blocked(self):
  with self.assertRaises(ValueError):tables_for_layout('typo')
 def test_only_two_transaction_targets(self):
  s=extend_sql(refresh_sql(self.p,{n:'SELECT 1' for n in NAMES}),self.p)
  self.assertEqual(s.count('TRUNCATE TABLE `kap-chat.gold.'),2)
  self.assertEqual(s.count('BEGIN TRANSACTION;'),1);self.assertEqual(s.count('COMMIT TRANSACTION;'),1)
  for table in ('mart_kpi_user_daily','mart_service_metrics_daily'):
   self.assertIn(f'SELECT COUNT(*) FROM {table}_candidate',s)
   self.assertIn(f"ASSERT @@row_count IS NOT DISTINCT FROM expected_rows AS 'Gold inserted row count {table}';",s)
   self.assertLess(s.index('Gold inserted row count '+table),s.index('COMMIT TRANSACTION;'))
  self.assertNotIn("Gold content ",s)
  self.assertNotIn('TRUNCATE TABLE `kap-chat.gold.mart_service_user_daily`',s)
  self.assertNotIn('TRUNCATE TABLE `kap-chat.gold.dim_logging_services`',s)
  self.assertIn('`service_activity`',s)
  self.assertLess(s.index('Service array full content'),s.index('BEGIN TRANSACTION;'))
 def test_no_source_or_schema_mutation(self):
  s=pack_sql();self.assertNotIn('`kap-chat.silver',s);self.assertNotIn('ALTER TABLE',s);self.assertNotIn('DROP TABLE',s)
 def test_views_have_no_auxiliary_table_dependency(self):
  from gold_service_graphs import view_sql
  for s in [usage_view_sql(),view_sql('two_table_v1')]:
   self.assertNotIn('`kap-chat.gold.dim_logging_services`',s);self.assertNotIn('`kap-chat.gold.mart_service_user_daily`',s)
  self.assertIn('LEFT JOIN activity',usage_view_sql());self.assertNotIn('COALESCE(a.event_cnt_day,0)',usage_view_sql())
 def test_catalog_keeps_unobserved_services(self):
  self.assertIn("'동아리 (WEB)'",catalog_select());self.assertIn("'다국어 지원'",catalog_select())
 def test_migration_required_before_new_refresh(self):
  with self.assertRaises(ValueError):validate_target_schema('mart_kpi_user_daily',[],[])
 def test_valid_and_malformed_nested_schema(self):
  base=[F(name='base')]
  children=[F(name=n,field_type=(t[6:-1] if t.startswith('ARRAY<') else t),mode=('REPEATED' if t.startswith('ARRAY<') else 'NULLABLE')) for n,t in SERVICE_ACTIVITY_FIELDS]
  extra=F(name='service_activity',field_type='RECORD',mode='REPEATED',fields=children)
  leaf=lambda n,t,m='NULLABLE':F(name=n,field_type=t,mode=m,fields=[])
  svc=leaf('services','RECORD','REPEATED');svc.fields=[leaf('reporting_service_key','STRING')]+[leaf(n,'INTEGER') for n in ['event_cnt_day','entry_event_cnt_day','core_action_cnt_day','session_cnt_day','engagement_msec_day']]
  platform=leaf('platform_activity','RECORD','REPEATED');platform.fields=[leaf('platform','STRING')]+[leaf(n,'INTEGER') for n in ['event_cnt_day','entry_event_cnt_day','core_action_cnt_day','session_cnt_day','engagement_msec_day']]+[leaf('session_keys','STRING','REPEATED'),svc]
  validate_target_schema('mart_kpi_user_daily',base+[extra,platform],base)
  extra.fields=children[:-1]
  with self.assertRaises(ValueError):validate_target_schema('mart_kpi_user_daily',base+[extra,platform],base)
 def test_airflow_does_not_inherit_two_table_mode(self):
  import os
  sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'airflow/dags'))
  import dbt_ga4_gold_refresh as m
  with patch.object(m,'approval',return_value={'project':'kap-chat','max_bytes':1024**3}),patch.object(m.subprocess,'run') as run,patch.dict(os.environ,{'KOIN_DATA_GOLD_STORAGE_LAYOUT':'two_table_v1'}):
   m.refresh('one','20261127');self.assertEqual(run.call_args.kwargs['env']['KOIN_DATA_GOLD_STORAGE_LAYOUT'],'four_table_v1')
if __name__=='__main__':unittest.main()
