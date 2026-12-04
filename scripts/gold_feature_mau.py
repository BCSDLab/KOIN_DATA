"""Qualified feature activity for the monthly active-user KPI."""
import datetime as dt
import hashlib
import json
from pathlib import Path

from gold_service_extension import registry

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / 'contracts/gold_feature_mau_labels.json'


def activity_policy():
    policy = json.loads(POLICY.read_text(encoding='utf8'))
    start = dt.date.fromisoformat(policy['start_date'])
    labels = set(policy['labels'])
    if not labels or len(labels) != len(policy['labels']):
        raise ValueError('Feature MAU labels must be unique')
    _, _, contracts = registry()
    keys = ('service_key', 'label', 'name', 'category', 'platform', 'logical_service', 'route')
    qualified = [dict(zip(keys, rule)) for rule in contracts if rule[1] in labels]
    if {rule['label'] for rule in qualified} != labels:
        raise ValueError('Feature MAU policy contains an unmapped logging label')
    return start, json.dumps(qualified, ensure_ascii=False, separators=(',', ':'))


FEATURE_ACTIVITY_SQL = r"""
WITH contracts AS (
    SELECT JSON_VALUE(rule, '$.label') label, JSON_VALUE(rule, '$.name') event_name,
           JSON_VALUE(rule, '$.category') event_category, JSON_VALUE(rule, '$.platform') platform,
           JSON_VALUE(rule, '$.logical_service') logical_service, JSON_VALUE(rule, '$.route') route
    FROM UNNEST(JSON_QUERY_ARRAY(@feature_contracts)) AS rule
), qualified_events AS (
    SELECT DISTINCT e.event_dt, e.user_pseudo_id, e.platform
    FROM `kap-chat.silver.silver_events_v2` e
    JOIN contracts c ON
        IF(e.platform='ANDROID', REGEXP_REPLACE(e.event_label, r'_debug$', ''), e.event_label)=c.label
        AND e.event_name=c.event_name AND e.event_category=c.event_category
        AND e.platform=c.platform AND e.service_name=c.logical_service
    WHERE e.event_dt>=@feature_start AND e.user_pseudo_id IS NOT NULL
      AND (c.route='any' OR COALESCE(
           REGEXP_CONTAINS(e.page_location, r'^https?://[^/]+/category(?:[/?#]|$)'), FALSE))
), eligible_activity AS (
    SELECT h.event_dt, h.user_pseudo_id, h.platform
    FROM `kap-chat.gold.vw_monthly_kpi_activity` h
    WHERE h.event_dt>=@feature_start AND h.event_dt<DATE '2026-11-25'
    UNION ALL
    SELECT u.event_dt, u.user_pseudo_id, p.platform
    FROM `kap-chat.gold.mart_kpi_user_daily` u
    CROSS JOIN UNNEST(u.platform_activity) p
    WHERE u.event_dt>=GREATEST(@feature_start,DATE '2026-11-25') AND u.event_dt<=u.event_complete_dt
      AND u.is_active_any_event=1 AND p.event_cnt_day>0
)
SELECT DISTINCT e.event_dt, TO_HEX(SHA256(CONCAT(@salt, e.user_pseudo_id))) AS user_pseudo_id, e.platform
FROM qualified_events e JOIN eligible_activity USING (event_dt,user_pseudo_id,platform)
"""


def policy_fingerprint():
    start, rules = activity_policy()
    return hashlib.sha256(f'{start}|{rules}|{FEATURE_ACTIVITY_SQL}'.encode()).hexdigest()
