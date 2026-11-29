"""Prepare dashboard 8 updates from a fresh authenticated snapshot.

This module has no API client and performs no writes. Apply only after the
46-column Gold runtime and platform views have been deployed and verified.
"""
import copy
import json

from gold_dashboard_metrics import (
    cohort_cell, formal_kpi, dashboard_monthly_metric,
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


def monthly_time_scope(params, context):
    # get_filters removes the explicit date filter; no automatic outer range
    # may shrink a monthly KPI to just the selected days.
    params['granularity_sqla'] = None
    context['queries'][0]['granularity'] = None
    value = params['time_range']
    params['adhoc_filters'].append({'expressionType':'SIMPLE','subject':'metric_dt',
                                   'operator':'TEMPORAL_RANGE','comparator':value,'clause':'WHERE'})
    context['queries'][0]['filters'].append({'col':'metric_dt','op':'TEMPORAL_RANGE','val':value})


def pending_cards(base_chart):
    cards = []
    for kind, title in [('range', 'D1~D7 범위 리텐션'),
                        ('nonreturn', '이탈률 · 주간 미복귀')]:
        p = json.loads(base_chart['params'])
        q = json.loads(base_chart['query_context'])
        rate = formal_kpi(kind)
        status = "CASE WHEN COUNTIF(observation_window_available)=0 THEN '관측 기간 부족' ELSE '검증 대기' END"
        m = metric('상태', f"CASE WHEN ({rate}) IS NULL THEN {status} ELSE CONCAT(FORMAT('%.2f',100*({rate})),CHR(37)) END")
        detail = 'D1~D7 관측·완전성 확인이 필요합니다.' if kind=='range' else '연속 두 주의 관측·완전성 확인이 필요합니다.'
        note = metric('안내',"IF(COUNTIF(observation_window_available)=0,'"+detail+"','완전 수집·지표 정의 검증 후 공개합니다.')")
        graph_type = 'kpi_' + kind
        p.update(datasource='34__table', metric=m, subheader='관측·공개 검증 대기',
                 viz_type='table',query_mode='aggregate',groupby=[],metrics=[m,note],all_columns=[],percent_metrics=[],
                 row_limit=1,page_length=0,show_table_header=False,show_cell_bars=False,show_totals=False,table_filter=False,
                 header_font_size=.42, y_axis_format='.2%',
                 granularity_sqla='metric_dt',
                 adhoc_filters=[{'expressionType': 'SIMPLE', 'subject': 'graph_type',
                                 'operator': '==', 'comparator': graph_type,
                                 'clause': 'WHERE'}])
        q['datasource'] = {'id': 34, 'type': 'table'}
        q['queries'][0].update(metrics=[m,note],columns=[],post_processing=[],row_limit=1,orderby=[], granularity='metric_dt',
                               filters=[{'col': 'graph_type', 'op': '==', 'val': graph_type}])
        monthly_time_scope(p, q)
        data = chart_update(base_chart, p, q)
        data.update(slice_name=title, viz_type='table', cache_timeout=60,
                    datasource_id=34, datasource_type='table', dashboards=[8],
                    description='전체 코인 KPI. 플랫폼 선택만 반영하며 서비스 필터는 적용하지 않습니다. 검증 전 N/A를 유지합니다.')
        cards.append(data)
    return cards


def pending_css(ids):
    rules=[]
    for cid in ids:
        if type(cid) is not int:raise ValueError('Native chart ID required')
        scope=f'[data-test-chart-id="{cid}"]'
        rules.append(f'''{scope} thead {{display:none!important;}}
{scope} [style*="visibility: hidden"] {{visibility:visible!important;}}
{scope} .header-title,{scope} .header-title a {{font-size:20px!important;}}
{scope} table {{width:100%;}}
{scope} tbody tr {{display:flex;flex-direction:column;}}
{scope} td {{display:block!important;width:100%!important;white-space:normal!important;border:0!important;}}
{scope} td:first-child {{font-size:22px!important;font-weight:600;padding:30px 8px 10px!important;}}
{scope} td:last-child {{font-size:13px!important;color:#69757f;padding:4px 8px!important;line-height:1.6;}}''')
    return '\n'.join(rules)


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
        p['metric'] = metric('MAU' if kind == 'mau' else '신규 유저 수', dashboard_monthly_metric(kind))
        p.update(datasource='34__table',granularity_sqla='metric_dt',adhoc_filters=[{'expressionType':'SIMPLE','subject':'graph_type','operator':'==','comparator':'kpi_monthly','clause':'WHERE'}])
        q['datasource']={'id':34,'type':'table'}
        q['queries'][0].update(granularity='metric_dt',filters=[{'col':'graph_type','op':'==','val':'kpi_monthly'}])
        q['queries'][0]['metrics'] = [p['metric']]
        monthly_time_scope(p, q)
        updates[str(cid)] = chart_update(c, p, q)
        updates[str(cid)].update(datasource_id=34,datasource_type='table')
    for cid in [50, 57]:
        c = charts[str(cid)]; p = json.loads(c['params']); q = json.loads(c['query_context'])
        m = p['metrics'][0]
        if 'is_active_any_event=1' not in m['sqlExpression']:
            raise ValueError('Unexpected date-caption SQL')
        m['sqlExpression'] = m['sqlExpression'].replace('event_dt','metric_dt').replace('is_active_any_event=1','observation_user_id IS NOT NULL')
        p.update(datasource='34__table',granularity_sqla='metric_dt',adhoc_filters=[{'expressionType':'SIMPLE','subject':'graph_type','operator':'==','comparator':'kpi_monthly','clause':'WHERE'}])
        q['datasource']={'id':34,'type':'table'}
        q['queries'][0].update(granularity='metric_dt',filters=[{'col':'graph_type','op':'==','val':'kpi_monthly'}])
        q['queries'][0]['metrics'] = p['metrics']
        monthly_time_scope(p, q)
        updates[str(cid)] = chart_update(c, p, q)
        updates[str(cid)].update(datasource_id=34,datasource_type='table')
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
    css = (d.get('css') or '') + '\n[data-test-chart-id="51"] td {font-size:11px!important;padding:4px 2px!important;}\n'+pending_css(new_card_ids)
    return {'charts': updates,
            'dashboard': {'position_json': json.dumps(layout, ensure_ascii=False),
                          'json_metadata': json.dumps(meta, ensure_ascii=False), 'css': css},
            'business_chart_ids': business,
            'publication_verified': False}
