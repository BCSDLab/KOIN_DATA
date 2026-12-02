import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gold_dashboard_platforms import (
    monthly_trend_caption_chart, monthly_trend_chart, pending_cards, prepare,
    service_card_heights, service_churn_table_chart,
    service_cohort_chart,
)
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

    def test_cohort_uses_contiguous_first_week_and_keeps_later_checkpoints(self):
        chart = self.snapshot()['charts']['51']
        update = service_cohort_chart(chart)
        params = json.loads(update['params'])
        query = json.loads(update['query_context'])['queries'][0]
        self.assertEqual([m['label'] for m in params['metrics']],
                         [*(f'D{n}' for n in range(8)), 'D14', 'D30'])
        self.assertEqual(query['metrics'], params['metrics'])
        self.assertEqual(query['filters'][-1], {
            'col': 'period_n', 'op': 'IN', 'val': [*range(8), 14, 30],
        })
        self.assertEqual(params['adhoc_filters'][-1]['comparator'], query['filters'][-1]['val'])
        self.assertIn('period_n=30 AND observation_window_available', params['metrics'][-1]['sqlExpression'])
        self.assertEqual(view_sql('two_table_v1').count('ARRAY_CONCAT(GENERATE_ARRAY(0,14), [30])'), 3)

    def test_service_churn_uses_native_table_with_null_eligibility(self):
        forms = self.snapshot()['charts']
        chart = forms['53']
        params = json.loads(chart['params'])
        params['adhoc_filters'] = [{'subject': 'graph_type', 'comparator': 'churn'},
                                   {'subject': 'metric_ready', 'comparator': True}]
        chart['params'] = json.dumps(params)
        chart['query_context'] = json.dumps({'queries': [{'filters': [{'col': 'graph_type', 'val': 'churn'},
                                                                      {'col': 'metric_ready', 'val': True}]}]})
        template = forms['54']
        template['params'] = json.dumps({'viz_type': 'table', 'show_cell_bars': True})
        result = service_churn_table_chart(chart, template)
        form = json.loads(result['params'])
        self.assertEqual(result['viz_type'], 'table')
        self.assertTrue(form['show_cell_bars'])
        self.assertNotIn('metric_ready', [f['subject'] for f in form['adhoc_filters']])
        self.assertIn('formal_publication_verified', form['metrics'][0]['sqlExpression'])

    def test_six_service_cards_match_tallest_card(self):
        layout = {str(cid): {'meta': {'chartId': cid, 'height': cid - 10, 'width': 6}}
                  for cid in range(51, 57)}
        layout['47'] = {'meta': {'chartId': 47, 'height': 21}}
        result = json.loads(service_card_heights(json.dumps(layout)))
        for cid in range(51, 57):
            self.assertEqual(result[str(cid)]['meta'], {'chartId': cid, 'height': 46, 'width': 6})
        self.assertEqual(result['47'], layout['47'])

    def test_monthly_caption_uses_same_dataset_and_time_scope_as_trend(self):
        chart = self.snapshot()['charts']['50']
        date_filter = {'col': 'metric_dt', 'op': 'TEMPORAL_RANGE', 'val': '2026-11-25 : now'}
        params = json.loads(chart['params'])
        temporal_filter = {'subject': 'metric_dt', 'operator': 'TEMPORAL_RANGE',
                           'comparator': date_filter['val']}
        params['adhoc_filters'] = [{'subject': 'graph_type'}, temporal_filter]
        chart['params'] = json.dumps(params)
        chart['query_context'] = json.dumps({
            'queries': [{'filters': [{'col': 'graph_type'}, date_filter]}],
        })

        update = monthly_trend_caption_chart(chart, 38)
        params = json.loads(update['params'])
        context = json.loads(update['query_context'])
        self.assertEqual(update['datasource_id'], 38)
        self.assertEqual(params['datasource'], '38__table')
        self.assertEqual(context['datasource'], {'id': 38, 'type': 'table'})
        self.assertEqual(params['adhoc_filters'], [temporal_filter])
        self.assertEqual(context['queries'][0]['filters'], [date_filter])
        self.assertEqual(context['queries'][0]['metrics'], params['metrics'])
        self.assertIn('COUNT(DISTINCT metric_dt)', params['metrics'][0]['sqlExpression'])

    def test_monthly_trend_preserves_time_range_and_uses_one_metric_per_day(self):
        charts = self.snapshot()['charts']
        response = monthly_trend_chart(charts['47'], charts['49'], 456,
                                       'monthly_active_users', 'MAU')
        params = json.loads(response['params'])
        query = json.loads(response['query_context'])['queries'][0]
        self.assertEqual(params['viz_type'], 'big_number')
        self.assertTrue(params['show_trend_line'])
        self.assertEqual(params['time_range'], '2026-11-25 : now')
        self.assertEqual(query['columns'][0]['sqlExpression'], 'metric_dt')
        self.assertEqual(query['metrics'][0]['sqlExpression'], 'MAX(monthly_active_users)')


if __name__ == '__main__':
    unittest.main()
