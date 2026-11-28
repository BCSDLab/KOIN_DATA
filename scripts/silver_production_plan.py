"""운영 원천의 격리 후보와 검증 SQL을 생성한다. 클라우드 실행은 하지 않는다.

분류 계산은 기존 Stage 전용 매크로의 엄격 모드를 재사용한다.
운영 반영 SQL은 대상 사용자 결합·후보 검증·운영 실행 경로 확인 후에만 생성한다.
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace

from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION = 'kap-chat.silver.silver_events_v2'
CLASSIFICATION = ('service_name', 'funnel_stage', 'step_order', 'is_entry_event',
                  'is_core_action', 'stage_scope', 'service_step_order')


def validate(plan, root=ROOT):
    if plan.get('source_table') != PRODUCTION:
        raise ValueError('운영 Event V2 원천만 허용합니다.')
    if not re.fullmatch(r'koin-stage-438512\.qa_production_silver_[0-9]+', plan.get('qa_dataset', '')):
        raise ValueError('격리된 Stage QA 데이터셋이 필요합니다.')
    for key in ('start_dt', 'end_dt'):
        value = plan[key]
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            raise ValueError('날짜는 YYYY-MM-DD여야 합니다.')
        dt.date.fromisoformat(value)
    if plan['start_dt'] > plan['end_dt']:
        raise ValueError('날짜 범위가 역전됐습니다.')
    snapshot = dt.datetime.fromisoformat(plan['snapshot_at'].replace('Z', '+00:00'))
    if snapshot.tzinfo is None:
        raise ValueError('스냅샷 시간대가 필요합니다.')
    if plan['end_dt'] > snapshot.date().isoformat():
        raise ValueError('미래 범위를 승인할 수 없습니다.')
    spec = json.loads((root / 'contracts/logging_spec_snapshot.json').read_text())
    if plan.get('spec_revision') != spec['revision'] or not re.fullmatch(r'[a-f0-9]{40}', spec['revision']):
        raise ValueError('고정 명세 버전이 다릅니다.')
    if not isinstance(plan.get('evidence'), str) or not plan['evidence'].strip():
        raise ValueError('대상 범위의 검토 근거가 필요합니다.')
    return plan


def records(root, name, var='rules'):
    text = (root / 'dbt/macros' / name).read_text()
    raw = re.search(r'{% set ' + var + r' = (\[[\s\S]*?\]) %}', text)[1]
    raw = re.sub(r'\b(none|true|false)\b', lambda m: {'none': 'None', 'true': 'True', 'false': 'False'}[m[1]], raw)
    return ast.literal_eval(raw)


def inventory(root=ROOT):
    expected = records(root, 'silver_logging_v1_expected.sql', 'expected')
    result = [tuple(r) for r in expected]
    result += [(r[0], r[1], r[2], r[4], r[3], None, None, r[5], False, r[7], r[6])
               for r in records(root, 'silver_logging_v1_catalog.sql')]
    if len({r[:4] for r in result}) != len(result):
        raise ValueError('플랫폼 계약 키가 중복됐습니다.')
    return result


def literal(value):
    if value is None:
        return 'NULL'
    if type(value) is bool:
        return str(value).upper()
    if type(value) is int:
        return str(value)
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_:/.-]+', value):
        raise ValueError('안전하지 않은 계약 리터럴입니다.')
    return "'" + value + "'"


def expected_cte(root=ROOT):
    fields = 'label STRING,owner STRING,category STRING,platform STRING,service STRING,stage STRING,step INT64,entry_flag BOOL,core BOOL,route STRING,source_page STRING'
    values = ','.join('STRUCT(' + ','.join(literal(v) for v in row) + ')' for row in inventory(root))
    return 'WITH expected AS (SELECT * FROM UNNEST(ARRAY<STRUCT<' + fields + '>>[' + values + ']))'


def candidate_sql(plan, root=ROOT):
    validate(plan, root)
    qa = plan['qa_dataset']
    relation = '`' + qa + '.rebuilt_events`'
    label = "CASE WHEN e.platform='ANDROID' THEN REGEXP_REPLACE(e.event_label,r'_debug$','') ELSE e.event_label END"
    match = f'({label})=x.label AND e.platform=x.platform AND e.event_name=x.owner AND e.event_category=x.category'
    route = "(x.route='any' OR COALESCE(REGEXP_CONTAINS(e.page_location,r'^https?://[^/]+/category(?:[/?#]|$)'),FALSE))"
    eligible = expected_cte(root) + f' SELECT e.* FROM {relation} e JOIN expected x ON {match} WHERE {route}'
    scopes = [dict(platform=p, event_name=n, start_dt=plan['start_dt'], end_dt=plan['end_dt'], evidence=plan['evidence'])
              for p in ('ANDROID', 'IOS', 'WEB') for n in ('DA1', 'DA2')]
    frozen = ['cafeteria__cafeteria__soldout_submit', 'cafeteria__dining__abtest__exposure',
              'cafeteria__dining__soldout__start', 'cafeteria__dining__soldout__select',
              'cafeteria__dining__soldout__photo', 'cafeteria__dining__soldout__submit', 'cafeteria__dining__soldout__exit']
    def fail(message):
        raise ValueError(message)
    env = Environment(undefined=StrictUndefined, extensions=['jinja2.ext.do'])
    text = (root / 'dbt/macros/silver_logging_v1.sql').read_text()
    module = env.from_string(text[text.index('{% macro silver_logging_v1_classify'):]).make_module({
        'target': SimpleNamespace(name='dev', database='koin-stage-438512'),
        'var': lambda n, default=None: default,
        'modules': SimpleNamespace(datetime=dt, re=re),
        'exceptions': SimpleNamespace(raise_compiler_error=fail),
        'silver_logging_v1_rules': lambda: records(root, 'silver_logging_v1.sql'),
        'silver_logging_v1_service_catalog': lambda: records(root, 'silver_logging_v1_catalog.sql'),
        'silver_logging_v1_frozen_labels': lambda: frozen,
    })
    mapped = str(module.silver_logging_v1_classify('`' + qa + '.eligible_events`', scopes, [], False))
    candidate = f'WITH mapped AS ({mapped}) SELECT * FROM mapped UNION ALL SELECT r.* FROM {relation} r LEFT JOIN `{qa}.eligible_events` e USING(event_id) WHERE e.event_id IS NULL'
    return eligible, candidate


def release_sql(plan, checks, columns, root=ROOT):
    """검증·운영 writer 확인이 끝난 후보만 두 날짜 경계 안에서 교체한다."""
    validate(plan, root)
    if not checks or any(type(v) is not int or v != 0 for v in checks.values()):
        raise ValueError('모든 필수 검사가 0건이어야 합니다.')
    required = {'key_duplicates', 'raw_changes', 'held_changes', 'missing_users', 'removed_existing_events', 'mapping_differences'}
    if not required <= set(checks):
        raise ValueError('필수 검증 결과가 빠졌습니다.')
    if plan.get('runtime_deployment_verified') is not True or plan.get('active_writers_drained') is not True:
        raise ValueError('운영 실행 코드·동시 writer 중단 확인 전에는 반영 SQL을 생성하지 않습니다.')
    if not columns or len(columns) != len(set(columns)) or any(not re.fullmatch(r'[a-z][a-z0-9_]*', x) for x in columns):
        raise ValueError('검증된 원본 스키마가 필요합니다.')
    qa = plan['qa_dataset']; target = '`' + PRODUCTION + '`'
    fields = ','.join('`' + name + '`' for name in columns)
    where = f"event_dt BETWEEN DATE '{plan['start_dt']}' AND DATE '{plan['end_dt']}'"
    return f'''ASSERT NOT EXISTS(SELECT 1 FROM `{qa}.candidate_events` WHERE event_dt IS NULL OR NOT ({where})) AS 'Candidate outside approved scope';
ASSERT NOT EXISTS(SELECT 1 FROM `{qa}.candidate_events` e LEFT JOIN `kap-chat.silver.silver__users` u USING(user_pseudo_id) WHERE e.user_pseudo_id IS NOT NULL AND u.user_pseudo_id IS NULL) AS 'Event/User gap';
BEGIN TRANSACTION;
ASSERT NOT EXISTS(WITH compared AS (SELECT TO_JSON_STRING(t) payload,COUNT(*) n FROM {target} t WHERE {where} GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM `{qa}.original_events` t GROUP BY 1) SELECT payload FROM compared GROUP BY 1 HAVING SUM(n)!=0) AS 'Production changed after review';
DELETE FROM {target} WHERE {where};
INSERT INTO {target} ({fields}) SELECT {fields} FROM `{qa}.candidate_events`;
ASSERT NOT EXISTS(WITH compared AS (SELECT TO_JSON_STRING(t) payload,COUNT(*) n FROM {target} t WHERE {where} GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM `{qa}.candidate_events` t GROUP BY 1) SELECT payload FROM compared GROUP BY 1 HAVING SUM(n)!=0) AS 'Candidate differs';
COMMIT TRANSACTION;'''


def joint_release_sql(plan, checks, event_columns, user_columns, root=ROOT):
    """일반 증분 User 후보를 먼저 반영하고 Event를 같은 트랜잭션에서 교체한다."""
    event_sql = release_sql(plan, checks, event_columns, root)
    if ('user_pseudo_id' not in user_columns or len(user_columns) != len(set(user_columns))
            or any(not re.fullmatch(r'[a-z][a-z0-9_]*', n) for n in user_columns)):
        raise ValueError('검증된 User 스키마가 필요합니다.')
    qa = plan['qa_dataset']
    target = '`kap-chat.silver.silver__users`'
    fields = ','.join('`' + n + '`' for n in user_columns)
    updates = ','.join('t.`' + n + '`=s.`' + n + '`' for n in user_columns if n != 'user_pseudo_id')
    values = ','.join('s.`' + n + '`' for n in user_columns)
    prefix, body = event_sql.split('BEGIN TRANSACTION;', 1)
    body = body.rsplit('COMMIT TRANSACTION;', 1)[0]
    return f'''BEGIN TRANSACTION;
ASSERT NOT EXISTS(WITH compared AS (SELECT TO_JSON_STRING(t) payload,COUNT(*) n FROM {target} t GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM `{qa}.original_users` t GROUP BY 1) SELECT payload FROM compared GROUP BY 1 HAVING SUM(n)!=0) AS 'Production User changed after review';
MERGE {target} t USING `{qa}.candidate_users` s ON t.user_pseudo_id=s.user_pseudo_id
WHEN MATCHED AND TO_JSON_STRING(t) IS DISTINCT FROM TO_JSON_STRING(s) THEN UPDATE SET {updates}
WHEN NOT MATCHED THEN INSERT ({fields}) VALUES ({values});
{prefix}
{body}
ASSERT NOT EXISTS(WITH compared AS (SELECT TO_JSON_STRING(t) payload,COUNT(*) n FROM {target} t GROUP BY 1 UNION ALL SELECT TO_JSON_STRING(t),-COUNT(*) FROM `{qa}.candidate_users` t GROUP BY 1) SELECT payload FROM compared GROUP BY 1 HAVING SUM(n)!=0) AS 'User candidate differs';
COMMIT TRANSACTION;'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads(args.plan.read_text())
    eligible, candidate = candidate_sql(plan)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, sql in [('eligible_events', eligible), ('candidate_events', candidate)]:
        (args.output / (name + '.sql')).write_text(sql)
    (args.output / 'candidate_manifest.json').write_text(json.dumps({
        'spec_revision': plan['spec_revision'], 'production_execution': False,
        'sha256': {n: hashlib.sha256(s.encode()).hexdigest() for n, s in [('eligible_events', eligible), ('candidate_events', candidate)]},
    }, indent=2))


if __name__ == '__main__':
    main()
