"""Prepare dashboard 8 updates from a fresh authenticated snapshot.

This module has no API client and performs no writes. Apply only after the
46-column Gold runtime and platform views have been deployed and verified.
"""
import copy
import json

from gold_dashboard_metrics import (
    PLATFORM_PREFIX, cohort_cell, formal_kpi, monthly_metric, platform_membership,
)


def metric(label, expression):
    return {'expressionType': 'SQL', 'sqlExpression': expression, 'column': None,
            'aggregate': None, 'datasourceWarning': False, 'hasCustomLabel': True,
            'label': label, 'optionName': 'metric_' + label}


def chart_update(chart, params, context):
    context['form_data'] = copy.deepcopy(params)
    context['force'] = True
    return {'params': json.dumps(params, ensure_ascii=False),
            'query_context': json.dumps(context, ensure_ascii=False)}


def pending_cards(base_chart):
    cards = []
    for kind, title in [('range', 'D1~D7 범위 리텐션'),
                        ('nonreturn', '이탈률 · 주간 미복귀')]:
        p = json.loads(base_chart['params'])
        q = json.loads(base_chart['query_context'])
        m = metric(title, formal_kpi(kind))
        graph_type = 'kpi_' + kind
        p.update(datasource='34__table', metric=m, subheader='관측·공개 검증 대기',
                 header_font_size=.42, y_axis_format='.2%',
                 granularity_sqla='metric_dt',
                 adhoc_filters=[{'expressionType': 'SIMPLE', 'subject': 'graph_type',
                                 'operator': '==', 'comparator': graph_type,
                                 'clause': 'WHERE'}])
        q['datasource'] = {'id': 34, 'type': 'table'}
        q['queries'][0].update(metrics=[m], granularity='metric_dt',
                               filters=[{'col': 'graph_type', 'op': '==', 'val': graph_type}])
        data = chart_update(base_chart, p, q)
        data.update(slice_name=title, viz_type='big_number_total',
                    datasource_id=34, datasource_type='table', dashboards=[8],
                    description='전체 코인 KPI. 플랫폼 선택만 반영하며 서비스 필터는 적용하지 않습니다. 검증 전 N/A를 유지합니다.')
        cards.append(data)
    return cards


def prepare(snapshot, new_card_ids):
    """New IDs must be returned by native chart creation; never guess them."""
    if len(new_card_ids) != 2 or len(set(new_card_ids)) != 2 or any(type(x) is not int for x in new_card_ids):
        raise ValueError('Two confirmed native KPI chart IDs required')
    d = copy.deepcopy(snapshot['dashboard'])
    meta = json.loads(d['json_metadata'])
    filters = meta['native_filter_configuration']
    ids = {f['id'] for f in filters}
    required = {'NATIVE_FILTER-GOLD-TIME', 'NATIVE_FILTER-GOLD-PLATFORM-ALL',
                'NATIVE_FILTER-GOLD-SERVICE-ALL', 'NATIVE_FILTER-GOLD-ANALYSIS-SERVICE-SINGLE'}
    if not required.issubset(ids):
        raise ValueError('Fresh four-filter dashboard snapshot required')
    charts = snapshot['charts']
    if set(new_card_ids) & {int(x) for x in charts}:
        raise ValueError('New KPI IDs collide with existing charts')
    updates = {}
    for cid, kind in [(47, 'mau'), (49, 'new')]:
        c = charts[str(cid)]; p = json.loads(c['params']); q = json.loads(c['query_context'])
        p['metric'] = metric('MAU' if kind == 'mau' else '신규 유저 수', monthly_metric(kind))
        q['queries'][0]['metrics'] = [p['metric']]
        updates[str(cid)] = chart_update(c, p, q)
    for cid in [50, 57]:
        c = charts[str(cid)]; p = json.loads(c['params']); q = json.loads(c['query_context'])
        m = p['metrics'][0]
        if 'is_active_any_event=1' not in m['sqlExpression']:
            raise ValueError('Unexpected date-caption SQL')
        m['sqlExpression'] = PLATFORM_PREFIX + m['sqlExpression'].replace(
            'is_active_any_event=1', 'is_active_any_event=1 AND ' + platform_membership())
        q['queries'][0]['metrics'] = p['metrics']
        updates[str(cid)] = chart_update(c, p, q)
    c = charts['51']; p = json.loads(c['params']); q = json.loads(c['query_context'])
    p['metrics'] = [metric('D'+str(n), cohort_cell(n)) for n in [0, 1, 2, 7, 14]]
    p['timeseries_limit_metric'] = metric('기준일 정렬', 'MIN(metric_dt)')
    p['order_desc'] = False
    q['queries'][0].update(metrics=p['metrics'], orderby=[[p['timeseries_limit_metric'], True]])
    updates['51'] = chart_update(c, p, q)

    business = [47, 49, 51, 52, 53, 54, 55, 56, *new_card_ids]
    all_charts = sorted(set(business + [50, 57]))
    scopes = {
        'NATIVE_FILTER-GOLD-TIME': all_charts,
        'NATIVE_FILTER-GOLD-PLATFORM-ALL': all_charts,
        'NATIVE_FILTER-GOLD-SERVICE-ALL': [53, 54, 55],
        'NATIVE_FILTER-GOLD-ANALYSIS-SERVICE-SINGLE': [51, 52, 56],
    }
    for f in filters:
        if f['id'] in scopes:
            allowed = scopes[f['id']]
            f['chartsInScope'] = allowed
            f['scope'] = {'rootPath': ['ROOT_ID'], 'excluded': [i for i in all_charts if i not in allowed]}
    layout = json.loads(d['position_json'])
    for key, cid, title in [('MARKDOWN-FRAME-RANGE', new_card_ids[0], 'D1~D7 범위 리텐션'),
                            ('MARKDOWN-FRAME-NONRETURN', new_card_ids[1], '이탈률 · 주간 미복귀')]:
        node = layout[key]
        node['type'] = 'CHART'
        node['meta'] = {'chartId': cid, 'sliceName': title, 'width': 3, 'height': 35}
    css = (d.get('css') or '') + '\n[data-test-chart-id="51"] td {font-size:11px!important;padding:4px 2px!important;}\n'
    return {'charts': updates,
            'dashboard': {'position_json': json.dumps(layout, ensure_ascii=False),
                          'json_metadata': json.dumps(meta, ensure_ascii=False), 'css': css},
            'business_chart_ids': business,
            'publication_verified': False}
