"""운영 범위 오지정·검증 누락·실행 환경 미확인을 반영 전에 차단한다."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import silver_production_plan as plan


def settings():
    return dict(source_table=plan.PRODUCTION,
                qa_dataset='koin-stage-438512.qa_production_silver_20261128',
                start_dt='2026-11-25', end_dt='2026-11-27',
                snapshot_at='2026-11-28T00:00:00Z',
                spec_revision=json.loads((ROOT / 'contracts/logging_spec_snapshot.json').read_text())['revision'],
                evidence='synthetic scope only')


class ProductionPlanTests(unittest.TestCase):
    def test_production_source_and_isolated_stage_output_are_fixed(self):
        for key, value in [('source_table', 'kap-chat.gold.mart_kpi_user_daily'),
                           ('qa_dataset', 'kap-chat.silver'),
                           ('qa_dataset', 'koin-stage-438512.gold'),
                           ('qa_dataset', 'koin-stage-438512.qa_production_silver_1`')]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                plan.validate(dict(settings(), **{key: value}))

    def test_invalid_ranges_and_source_revision_are_blocked(self):
        for changes in [dict(start_dt='2026-11-29'), dict(end_dt='2026-02-30'),
                        dict(snapshot_at='2026-11-28T00:00:00'),
                        dict(spec_revision='0' * 40), dict(evidence='')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                plan.validate(dict(settings(), **changes))

    def test_exact_contracts_and_strict_classifier_are_reused(self):
        eligible, candidate = plan.candidate_sql(settings())
        self.assertEqual(len(plan.inventory()), 1025)
        self.assertIn('e.event_name=x.owner', eligible)
        self.assertIn('e.event_category=x.category', eligible)
        self.assertIn('e.platform=x.platform', eligible)
        self.assertIn('mobile_web_category', eligible)
        self.assertIn('Silver v1 service contract missing; publication blocked', candidate)
        self.assertIn('WHERE e.event_id IS NULL', candidate)
        self.assertNotIn('UPDATE ', candidate)
        self.assertNotIn('DELETE ', candidate)

    def test_missing_checks_or_missing_users_block_release(self):
        checks = dict(key_duplicates=0, raw_changes=0, held_changes=0, missing_users=0,
                      removed_existing_events=0, mapping_differences=0)
        for bad in [{}, dict(checks, missing_users=1), dict(checks, missing_users=False)]:
            with self.subTest(checks=bad), self.assertRaises(ValueError):
                plan.release_sql(settings(), bad, ['event_id'])

    def test_runtime_confirmation_cannot_be_skipped(self):
        checks = dict(key_duplicates=0, raw_changes=0, held_changes=0, missing_users=0,
                      removed_existing_events=0, mapping_differences=0)
        with self.assertRaisesRegex(ValueError, '운영 실행 코드'):
            plan.release_sql(settings(), checks, ['event_id'])

    def test_release_has_atomic_scope_and_stale_original_checks(self):
        checks = dict(key_duplicates=0, raw_changes=0, held_changes=0, missing_users=0,
                      removed_existing_events=0, mapping_differences=0)
        p = dict(settings(), runtime_deployment_verified=True, active_writers_drained=True)
        sql = plan.release_sql(p, checks, ['event_id', 'event_dt'])
        self.assertIn('BEGIN TRANSACTION;', sql)
        self.assertIn('COMMIT TRANSACTION;', sql)
        self.assertIn('Production changed after review', sql)
        self.assertIn("event_dt BETWEEN DATE '2026-11-25' AND DATE '2026-11-27'", sql)
        self.assertEqual(sql.count('DELETE FROM `kap-chat.silver.silver_events_v2`'), 1)
        self.assertNotIn('DROP ', sql)

    def test_joint_release_merges_users_before_event_in_one_transaction(self):
        checks = dict(key_duplicates=0, raw_changes=0, held_changes=0, missing_users=0,
                      removed_existing_events=0, mapping_differences=0)
        p = dict(settings(), runtime_deployment_verified=True, active_writers_drained=True)
        sql = plan.joint_release_sql(p, checks, ['event_id', 'event_dt'], ['user_pseudo_id', 'first_seen_at'])
        self.assertEqual(sql.count('BEGIN TRANSACTION;'), 1)
        self.assertEqual(sql.count('COMMIT TRANSACTION;'), 1)
        self.assertLess(sql.index('MERGE `kap-chat.silver.silver__users`'), sql.index('Event/User gap'))
        self.assertLess(sql.index('Event/User gap'), sql.index('DELETE FROM `kap-chat.silver.silver_events_v2`'))


if __name__ == '__main__':
    unittest.main()
