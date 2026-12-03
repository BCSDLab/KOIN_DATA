"""실패 전 공개 차단·공동 반영·NULL 유지 및 원천 제한의 실행 계약 검사."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from gold_production_refresh import contract, refresh_sql, production_select, validate_byte_budget, NAMES, GATES

class GoldProductionTests(unittest.TestCase):
    def setUp(self):
        self.p=contract('2026-11-27','2026-11-28T12:00:00+00:00','daily:one')
        self.q={n:"SELECT * FROM `kap-chat.silver.silver_events_v2` for system_time as of timestamp('2026-11-28T12:00:00+00:00') CROSS JOIN `kap-chat.silver.silver__users` for system_time as of timestamp('2026-11-28T12:00:00+00:00')" for n in NAMES}
    def test_candidates_and_validation_precede_transaction(self):
        s=refresh_sql(self.p,self.q)
        self.assertLess(s.index('User day membership'),s.index('BEGIN TRANSACTION'))
        self.assertEqual(s.count('BEGIN TRANSACTION;'),1)
        self.assertEqual(s.count('COMMIT TRANSACTION;'),1)
        self.assertEqual(s.count('DELETE FROM `kap-chat.gold.'),2)
        self.assertNotIn('CREATE TABLE',s)
    def test_atomic_content_checks_precede_commit(self):
        s=refresh_sql(self.p,self.q)
        for n in NAMES:self.assertLess(s.index('Gold content '+n),s.index('COMMIT TRANSACTION'))
    def test_budget_limit_is_two_gib_only_in_production(self):
        validate_byte_budget(2 * 1024**3, 'kap-chat')
        validate_byte_budget(1024**3, 'koin-stage-438512')
        for limit, project in ((2 * 1024**3, 'kap-chat'), (1024**3, 'koin-stage-438512')):
            with self.subTest(project=project), self.assertRaises(ValueError):
                validate_byte_budget(limit + 1, project)

    def test_gates_cannot_be_enabled(self):
        for g in GATES:
            p=dict(self.p);p[g]=True
            with self.assertRaises(ValueError):refresh_sql(p,self.q)
    def test_all_reads_reuse_snapshot(self):
        s=refresh_sql(self.p,self.q)
        self.assertEqual(s.lower().count('for system_time'),2)
        self.assertEqual(s.count('CREATE TEMP TABLE input_'),2)
    def test_bad_source_rejected(self):
        with self.assertRaises(ValueError):production_select('SELECT * FROM `kap-chat.raw.events`')
    def test_airflow_compact_date_normalized(self):
        p=contract('20261127','2026-11-28T12:00:00+00:00','one')
        self.assertEqual(p['metric_end_dt'],'2026-11-27')
    def test_today_and_bad_dates_rejected(self):
        for end in ('2026-11-28','2026-11-24'):
            with self.assertRaises(ValueError):contract(end,'2026-11-28T12:00:00+00:00','one')
    def test_unbound_source_rejected(self):
        q=dict(self.q);q[NAMES[0]]=q[NAMES[0]].replace('2026-11-28T12:00:00+00:00','2026-11-28T11:00:00+00:00')
        with self.assertRaises(ValueError):refresh_sql(self.p,q)
    def test_null_guards_present(self):
        s=refresh_sql(self.p,self.q)
        self.assertIn('is_signup_retained_d30 IS NOT NULL',s)
        self.assertIn('numerator_users IS NOT NULL',s)
        self.assertIn('Silver newer than requested run',s)

class AirflowEnvironmentTests(unittest.TestCase):
    def test_airflow_path_not_inherited_by_dbt(self):
        from unittest.mock import patch
        import os
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'airflow/dags'))
        import dbt_ga4_gold_refresh as module
        with patch.object(module,'approval',return_value={'project':'kap-chat','max_bytes':1024**3}), patch.object(module.subprocess,'run') as run, patch.dict(os.environ,{'PYTHONPATH':'/opt/airflow/dags'}):
            module.refresh('one','20261127')
            self.assertNotIn('PYTHONPATH',run.call_args.kwargs['env'])
            self.assertIn('PYTHONPATH',os.environ)

if __name__=='__main__':unittest.main()
