import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gold_dashboard_platforms import prepare, pending_cards
from gold_service_graphs import view_sql


class DashboardPlatformPlanTests(unittest.TestCase):
    def snapshot(self):
        filters = [{'id': key} for key in [
            'NATIVE_FILTER-GOLD-TIME', 'NATIVE_FILTER-GOLD-PLATFORM-ALL',
            'NATIVE_FILTER-GOLD-SERVICE-ALL', 'NATIVE_FILTER-GOLD-ANALYSIS-SERVICE-SINGLE']]
        p = {'metric': {}, 'metrics': [{'sqlExpression': 'COUNTIF(is_active_any_event=1)'}], 'time_range':'2026-11-25 : now'}
        q = {'queries': [{}]}
        return {'dashboard': {'json_metadata': json.dumps({'native_filter_configuration': filters}),
                             'position_json': json.dumps({k: {'parents': ['ROOT_ID']} for k in [
                                 'MARKDOWN-FRAME-RANGE', 'MARKDOWN-FRAME-NONRETURN']})},
                'charts': {str(i): {'params': json.dumps(p), 'query_context': json.dumps(q)}
                           for i in [47, 49, 50, 51, 52, 53, 54, 55, 56, 57]}}

    def test_platform_all_ten_service_filters_leave_kpis_alone(self):
        snapshot = self.snapshot(); before = copy.deepcopy(snapshot)
        result = prepare(snapshot, [101, 102])
        self.assertEqual(snapshot, before)
        fs = {f['id']: f for f in json.loads(result['dashboard']['json_metadata'])['native_filter_configuration']}
        kpis = {47, 49, 101, 102}
        self.assertEqual(len(result['business_chart_ids']), 10)
        self.assertTrue(set(result['business_chart_ids']) <= set(fs['NATIVE_FILTER-GOLD-PLATFORM-ALL']['chartsInScope']))
        for key in ['NATIVE_FILTER-GOLD-SERVICE-ALL', 'NATIVE_FILTER-GOLD-ANALYSIS-SERVICE-SINGLE']:
            self.assertTrue(kpis.isdisjoint(fs[key]['chartsInScope']))
            self.assertTrue(kpis <= set(fs[key]['scope']['excluded']))

    def test_reject_stale_snapshot_or_colliding_ids(self):
        snapshot = self.snapshot()
        with self.assertRaises(ValueError): prepare(snapshot, [47, 101])
        m = json.loads(snapshot['dashboard']['json_metadata']);m['native_filter_configuration'].pop()
        snapshot['dashboard']['json_metadata'] = json.dumps(m)
        with self.assertRaises(ValueError): prepare(snapshot, [101, 102])

    def test_pending_native_cards_do_not_publish_unverified_rates(self):
        cards = pending_cards(self.snapshot()['charts']['47'])
        self.assertEqual(len(cards), 2)
        for card in cards:
            p = json.loads(card['params'])
            self.assertEqual(p['datasource'], '34__table')
            self.assertIn('formal_publication_verified', p['metric']['sqlExpression'])
            self.assertEqual(card['viz_type'], 'table')
            self.assertIn('관측 기간 부족',p['metrics'][0]['sqlExpression'])

    def test_monthly_cards_avoid_automatic_selected_day_filter(self):
        plan=prepare(self.snapshot(),[101,102])
        for cid in ['47','49','50','57']:
            p=json.loads(plan['charts'][cid]['params']);q=json.loads(plan['charts'][cid]['query_context'])
            self.assertIsNone(q['queries'][0]['granularity'])
            self.assertEqual(p['datasource'],'34__table')
            self.assertEqual(sum(f['operator']=='TEMPORAL_RANGE' for f in p['adhoc_filters']),1)

    def test_old_four_table_layout_does_not_require_platform_array(self):
        self.assertNotIn('platform_activity', view_sql('four_table_v1'))
        self.assertIn('platform_activity', view_sql('two_table_v1'))


if __name__ == '__main__':
    unittest.main()
