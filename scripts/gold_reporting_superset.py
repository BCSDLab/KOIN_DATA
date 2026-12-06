"""PostgreSQL expressions for the KOIN Gold charts and dashboard filters."""
import json
from pathlib import Path

SQL_DIR = Path(__file__).resolve().parents[1] / "superset" / "sql"
DAU_WEEKDAY_FILTER_ID = "NATIVE_FILTER-GOLD-DAU-WEEKDAY"
DAU_WEEKDAYS = ("월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일")


def dau_weekday_columns(date_column="event_dt"):
    """Return weekday columns for a KST activity or funnel entry date."""
    if date_column not in ("event_dt", "metric_dt"):
        raise ValueError(f"Unsupported weekday date column: {date_column}")
    columns = []
    for name in ("weekday_ko", "weekday_ordered"):
        labels = DAU_WEEKDAYS
        if name == "weekday_ordered":
            labels = tuple(f"{index}. {day}" for index, day in enumerate(labels, 1))
        cases = " ".join(f"WHEN {index} THEN '{day}'" for index, day in enumerate(labels, 1))
        columns.append(dict(
            column_name=name, verbose_name="요일",
            description=("한국 시간 활동일 기준 요일" if date_column == "event_dt"
                         else "한국 시간 퍼널 진입일 기준 요일"),
            expression=f"CASE EXTRACT(ISODOW FROM {date_column})::int {cases} END",
            type="TEXT", filterable=True, groupby=True, is_dttm=False,
        ))
    return columns


def dau_weekday_filter(position, dataset_id, *, chart_ids=(54, 55, 56)):
    """Scope the multi-select filter to service usage, DAU, and funnel charts."""
    included = set(chart_ids)
    dashboard_charts = {
        node["meta"]["chartId"] for node in position.values()
        if isinstance(node, dict) and "chartId" in node.get("meta", {})
    }
    missing = included - dashboard_charts
    if missing:
        raise ValueError(f"Weekday filter charts missing from the dashboard layout: {sorted(missing)}")
    return dict(
        id=DAU_WEEKDAY_FILTER_ID, name="요일", filterType="filter_select", type="NATIVE_FILTER",
        targets=[dict(datasetId=dataset_id, column=dict(name="weekday_ordered"))],
        cascadeParentIds=[], scope=dict(rootPath=["ROOT_ID"], excluded=sorted(dashboard_charts - included)),
        chartsInScope=sorted(included), tabsInScope=[],
        controlValues=dict(enableEmptyFilter=False, defaultToFirstItem=False, multiSelect=True,
                           searchAllOptions=False, inverseSelection=False, sortAscending=True),
        defaultDataMask=dict(extraFormData={}, filterState=dict(value=None), ownState={}),
        description="서비스별 이용 사용자 수·DAU는 활동일, 퍼널은 첫 단계 진입일의 요일로 조회합니다.",
    )


PLATFORMS = "{% set selected_platforms = filter_values('platform_dominant', remove_filter=True)|unique|list %}\n"
MONTH = """{% set used_time_filters = get_filters('metric_dt', remove_filter=True) %}
{% if from_dttm %}
{% set month_start = "date_trunc('month', DATE '" ~ (from_dttm|string)[:10] ~ "')::date" %}
{% else %}
{% set month_start = "date_trunc('month', now() AT TIME ZONE 'Asia/Seoul')::date" %}
{% endif %}
"""
MONTH_TREND = MONTH + PLATFORMS + """
WITH month_scope AS (SELECT {{ month_start }} AS month_start), daily_activity AS (
  SELECT a.event_dt, a.user_pseudo_id, bool_or(a.is_new) AS is_new
  FROM reporting.monthly_kpi_activity AS a CROSS JOIN month_scope
  WHERE a.event_dt >= GREATEST(month_start, DATE '2026-11-25')
    AND a.event_dt < month_start + INTERVAL '1 month'
  {% if selected_platforms %}AND a.platform IN {{ selected_platforms|where_in }}{% endif %}
  GROUP BY a.event_dt, a.user_pseudo_id
), first_activity AS (
  SELECT user_pseudo_id, MIN(event_dt) AS first_active_dt,
    MIN(event_dt) FILTER (WHERE is_new) AS first_seen_dt
  FROM daily_activity GROUP BY user_pseudo_id
), active_increments AS (
  SELECT first_active_dt AS event_dt, COUNT(*) AS users FROM first_activity GROUP BY 1
), new_increments AS (
  SELECT first_seen_dt AS event_dt, COUNT(*) AS users
  FROM first_activity WHERE first_seen_dt IS NOT NULL GROUP BY 1
)
SELECT d.event_dt AS metric_dt,
  SUM(COALESCE(a.users, 0)) OVER elapsed_days AS monthly_active_users,
  SUM(COALESCE(n.users, 0)) OVER elapsed_days AS monthly_new_users,
  NULL::text AS platform_dominant
FROM (SELECT DISTINCT event_dt FROM daily_activity) AS d
LEFT JOIN active_increments AS a USING (event_dt)
LEFT JOIN new_increments AS n USING (event_dt)
WINDOW elapsed_days AS (ORDER BY d.event_dt ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
"""
PERIOD_CAPTION = """
CASE WHEN count(metric_dt)=0 THEN '미관측'
 ELSE concat(to_char(min(metric_dt), 'MM/DD'), '~', to_char(max(metric_dt), 'DD'),
             chr(10), CASE WHEN count(DISTINCT metric_dt)=
               extract(day FROM date_trunc('month', min(metric_dt)) + INTERVAL '1 month - 1 day')
               THEN '전체 관측' ELSE '부분 관측' END) END
"""
UNREADY = "count(*) FILTER (WHERE observation_window_available)=0"
USAGE = "CASE WHEN bool_or(is_observed) THEN count(DISTINCT user_pseudo_id) END"
FUNNEL = """CASE WHEN count(user_pseudo_id)>0 THEN
    count(DISTINCT user_pseudo_id) FILTER (WHERE max_step_reached>=step_no) END"""


def count_users(condition, user="observation_user_id"):
    return f"count(DISTINCT {user}) FILTER (WHERE {condition})"


def returned_platforms(platforms="filter_values('platform_dominant')|unique|list"):
    return ("{% if " + platforms + " %}("
            "{% for platform in " + platforms + " %}{% if not loop.first %} OR {% endif %}"
            "{{ [platform]|where_in }} = ANY(observation_return_platforms){% endfor %})"
            "{% else %}cardinality(observation_return_platforms)>0{% endif %}")


def ratio(numerator, denominator):
    return f"(({numerator})::numeric / NULLIF(({denominator}),0))"


def cohort(day):
    eligible = f"period_n={day} AND observation_window_available"
    total = count_users(eligible)
    returned = count_users(f"{eligible} AND {returned_platforms()}")
    return (f"CASE WHEN ({total})=0 THEN '' ELSE concat(to_char({returned}, 'FM999,999,999,990'),"
            f" chr(10), to_char(100*{ratio(returned,total)}, 'FM990.00'), '%') END")


def curve():
    user = "jsonb_build_array(metric_dt, observation_user_id)"
    present = "observation_user_id IS NOT NULL"
    total = count_users(present, user)
    returned = count_users(f"{present} AND {returned_platforms()}", user)
    return ("CASE WHEN count(*) FILTER (WHERE observation_user_id IS NOT NULL AND "
            "NOT coalesce(observation_window_available AND formal_publication_verified,false))=0 "
            f"AND ({total})>=30 THEN {ratio(returned,total)} END")


def churn():
    prefix = """{% set used_time_filters = get_filters('metric_dt', remove_filter=True) %}""" + PLATFORMS + """
{% set cutoff = 'history_end_dt' %}
{% if to_dttm %}{% set cutoff = "LEAST(history_end_dt, DATE '" ~ (to_dttm|string)[:10] ~ "' - 1)" %}{% endif %}
"""
    eligible = """metric_dt=date_trunc('week', {{ cutoff }} + 1)::date - 14
        AND observation_user_id IS NOT NULL
        AND observation_window_available AND formal_publication_verified
        {% if from_dttm %}AND metric_dt>=DATE '{{ (from_dttm|string)[:10] }}'{% endif %}
        {% if selected_platforms %}AND platform_dominant IN {{ selected_platforms|where_in }}{% endif %}"""
    total = count_users(eligible)
    returned = count_users(f"{eligible} AND {returned_platforms('selected_platforms')}")
    return prefix + ratio(f"{total} - {returned}", total)


def formal_status(nonreturn):
    if nonreturn:
        scope = ("metric_dt = date_trunc('week', LEAST(history_end_dt, "
                 "({{ month_start }} + INTERVAL '1 month')::date - 1) + 1)::date - 14")
    else:
        scope = "metric_dt >= {{ month_start }} AND metric_dt < {{ month_start }} + INTERVAL '1 month'"
    eligible = f"({scope}) AND observation_window_available AND formal_publication_verified"
    total = count_users(eligible)
    returned = count_users(f"{eligible} AND {returned_platforms()}")
    pct = ratio(f"{total} - {returned}" if nonreturn else returned, total)
    return (MONTH + f"CASE WHEN ({total})>={1 if nonreturn else 30} "
            f"THEN concat(to_char(100*{pct}, 'FM990.00'), '%') "
            f"WHEN {UNREADY} THEN '관측 기간 부족' ELSE '검증 대기' END")


def metric_sql(chart_id, label, current):
    if chart_id == 51 and isinstance(label, str) and label.startswith("D") and label[1:].isdigit():
        return cohort(int(label[1:]))
    if chart_id in (60, 61):
        if label == "상태":
            return formal_status(chart_id == 61)
        if label == "안내":
            message = "D1~D7 관측·완전성 확인이 필요합니다." if chart_id == 60 else "연속 두 주의 관측·완전성 확인이 필요합니다."
            return f"CASE WHEN {UNREADY} THEN '{message}' ELSE '완전 수집·지표 정의 검증 후 공개합니다.' END"
    expressions = {
        (51, "서비스 · 기준일"): "concat(service_label,chr(10),to_char(metric_dt, 'YYYY-MM-DD'))",
        (52, "리텐션"): curve(),
        (53, "이탈률"): churn(),
        (54, "관측 사용자 수"): USAGE,
        (55, "관측 사용자 수"): USAGE,
        (56, "관측 사용자 수"): FUNNEL,
        (50, "기간"): PERIOD_CAPTION,
        (57, "기간"): PERIOD_CAPTION,
    }
    return expressions.get((chart_id, label), current)


def migrate(value, chart_id, source_ids, *, metric_overrides=None):
    if isinstance(value, list):
        return [migrate(item, chart_id, source_ids, metric_overrides=metric_overrides) for item in value]
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "datasource" and isinstance(item, str) and item.endswith("__table"):
            item = f"{source_ids[int(item.split('__')[0])]}__table"
        elif key == "datasource" and isinstance(item, dict) and item.get("type") == "table":
            item = {**item, "id": source_ids[item["id"]]}
        elif key == "datasource_id" and item in source_ids:
            item = source_ids[item]
        elif key == "sqlExpression":
            label = value.get("label")
            if metric_overrides and label in metric_overrides:
                item = metric_overrides[label]
            else:
                item = metric_sql(chart_id, label, item)
        elif key == "order_by_cols":
            item = [json.dumps(migrate(json.loads(expression), chart_id, source_ids, metric_overrides=metric_overrides)) for expression in item]
        else:
            item = migrate(item, chart_id, source_ids, metric_overrides=metric_overrides)
        result[key] = item
    return result


def observed_weekly_curve_chart(params, query_context, source_id, preview_id):
    """Configure chart 52 to show available weekly retention observations."""
    preview_metric = (SQL_DIR / "gold_retention_curve_observed_metric.sql").read_text(encoding="utf-8").strip()
    remap = {source_id: preview_id}
    options = {"metric_overrides": {"리텐션": preview_metric}}
    params = migrate(params, 52, remap, **options)
    context = migrate(query_context, 52, remap, **options)
    params["y_axis_title"] = "관측 재방문율"
    context["form_data"]["y_axis_title"] = "관측 재방문율"
    return {
        "slice_name": '리텐션 커브 · 관측값',
        "description": 'W0는 첫 주를 관측한 코호트의 기준값 100%입니다. W1은 D1~D7, W2는 D8~D14에 같은 서비스를 다시 이용한 비율입니다. 주차별로 관측을 마친 기준일·사용자 조합이 30개 이상일 때 표시하며, 주차별 집계 대상은 달라질 수 있습니다.',
        "datasource_id": preview_id,
        "datasource_type": "table",
        "params": json.dumps(params, ensure_ascii=False),
        "query_context": json.dumps(context, ensure_ascii=False),
    }


def enforce_dashboard_history(params, query_context, chart_id):
    """Apply the reporting start date beneath the editable time filter."""
    column = "event_dt" if chart_id in (54, 55) else "metric_dt"
    clause = f"{column} >= DATE '2026-11-25'"
    fixed_filter = {
        "clause": "WHERE", "expressionType": "SQL", "sqlExpression": clause,
        "filterOptionName": "adhoc_filter_gold_observation_start",
    }
    for form in (params, query_context["form_data"]):
        filters = form.setdefault("adhoc_filters", [])
        if not any(item.get("sqlExpression") == clause for item in filters):
            filters.append(fixed_filter)
    for query in query_context["queries"]:
        extras = query.setdefault("extras", {})
        current = extras.get("where")
        if not current:
            extras["where"] = clause
        elif clause not in current:
            extras["where"] = f"({current}) AND ({clause})"
    return {"params": json.dumps(params, ensure_ascii=False),
            "query_context": json.dumps(query_context, ensure_ascii=False)}
