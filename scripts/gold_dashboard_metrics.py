"""Superset metrics with actual platform membership and distinct pseudo IDs.

Platform membership and return membership use the same selection. Service
filters belong to service charts only; whole-app KPI filters never use them.
"""

MONTH_PREFIX = """{% set used_time_filters = get_filters('event_dt', remove_filter=True) %}
{% if from_dttm %}{% set month_start = "DATE_TRUNC(DATE('" ~ (from_dttm|string)[:10] ~ "'), MONTH)" %}{% else %}{% set month_start = "DATE_TRUNC(CURRENT_DATE('Asia/Seoul'), MONTH)" %}{% endif %}
"""

PLATFORM_PREFIX = """{% set selected_platforms = filter_values('platform_dominant', remove_filter=True)|unique|list %}
"""


def platform_membership():
    # EXISTS keeps one user-day row even when multiple selected platforms match.
    return """EXISTS(SELECT 1 FROM UNNEST(platform_activity) p WHERE p.event_cnt_day>0
{% if selected_platforms %}AND p.platform IN {{ selected_platforms|where_in }}{% endif %})"""


def monthly_metric(kind):
    if kind not in ('mau', 'new'):
        raise ValueError('Unknown monthly KPI')
    scope = "event_dt >= {{ month_start }} AND event_dt < DATE_ADD({{ month_start }}, INTERVAL 1 MONTH) AND is_active_any_event=1 AND " + platform_membership()
    condition = scope + (' AND is_new_user=1 AND event_dt=first_seen_dt' if kind == 'new' else '')
    return MONTH_PREFIX + PLATFORM_PREFIX + f"CASE WHEN COUNTIF({scope})=0 THEN NULL ELSE COUNT(DISTINCT IF({condition},user_pseudo_id,NULL)) END"


def return_membership():
    # Do not remove the anchor-platform WHERE filter for fact charts.
    return """{% if filter_values('platform_dominant') %}(
{% for p in filter_values('platform_dominant')|unique|list %}{% if not loop.first %} OR {% endif %}{{ [p]|where_in }} IN UNNEST(observation_return_platforms){% endfor %})
{% else %}ARRAY_LENGTH(observation_return_platforms)>0{% endif %}"""


def dashboard_monthly_metric(kind):
    """The physical Gold view exposes facts, so custom SQL needs no subquery."""
    if kind not in ('mau', 'new'):
        raise ValueError('Unknown monthly KPI')
    scope = "metric_dt >= {{ month_start }} AND metric_dt < DATE_ADD({{ month_start }},INTERVAL 1 MONTH) AND observation_user_id IS NOT NULL"
    condition = scope + (" AND observation_user_segment='new'" if kind == 'new' else '')
    return MONTH_PREFIX.replace("get_filters('event_dt'", "get_filters('metric_dt'") + f'CASE WHEN COUNTIF({scope})=0 THEN NULL ELSE COUNT(DISTINCT IF({condition},observation_user_id,NULL)) END'


def cohort_cell(day):
    if type(day) is not int or not (0 <= day <= 14 or day == 30):
        raise ValueError('Invalid cohort day')
    eligible = f'period_n={day} AND observation_window_available'
    denominator = f'COUNT(DISTINCT IF({eligible},observation_user_id,NULL))'
    numerator = f'COUNT(DISTINCT IF({eligible} AND {return_membership()},observation_user_id,NULL))'
    return f"CASE WHEN {denominator}=0 THEN '' ELSE CONCAT(FORMAT(\"%'d\",{numerator}),CHR(10),FORMAT('%.2f',100*SAFE_DIVIDE({numerator},{denominator})),CHR(37)) END"


def observed_rate(minimum_users=30, nonreturn=False, formal=False):
    if type(minimum_users) is not int or minimum_users < 1:
        raise ValueError('Invalid minimum population')
    eligible = 'observation_window_available' + (' AND formal_publication_verified' if formal else '')
    denominator = f'COUNT(DISTINCT IF({eligible},observation_user_id,NULL))'
    returned = f'COUNT(DISTINCT IF({eligible} AND {return_membership()},observation_user_id,NULL))'
    numerator = f'({denominator}-{returned})' if nonreturn else returned
    return f'CASE WHEN {denominator}>={minimum_users} THEN SAFE_DIVIDE({numerator},{denominator}) ELSE NULL END'


def service_curve_rate():
    """One observation per service, anchor day and user, even on multiple platforms."""
    anchor = 'TO_JSON_STRING(STRUCT(metric_dt, observation_user_id))'
    present = 'observation_user_id IS NOT NULL'
    ready = 'COALESCE(observation_window_available AND formal_publication_verified, FALSE)'
    denominator = f'COUNT(DISTINCT IF({present}, {anchor}, NULL))'
    numerator = f'COUNT(DISTINCT IF({present} AND {return_membership()}, {anchor}, NULL))'
    # A point represents all selected cohorts. A recent or unverified cohort
    # must not silently disappear from the denominator for a later week.
    return (f'CASE WHEN COUNTIF({present} AND NOT {ready})=0 AND {denominator}>=30 '
            f'THEN SAFE_DIVIDE({numerator}, {denominator}) END')


def service_weekly_nonreturn_counts(keep_empty_services=False):
    """Select one complete Monday-to-Sunday pair within the dashboard period."""
    prefix = """{% set cutoff = 'history_end_dt' %}
{% if to_dttm %}{% set cutoff = "LEAST(history_end_dt, DATE('"
  ~ (to_dttm|string)[:10] ~ "') - 1)" %}{% endif %}
"""
    anchor = 'DATE_SUB(DATE_TRUNC(DATE_ADD({{ cutoff }}, INTERVAL 1 DAY), WEEK(MONDAY)), INTERVAL 14 DAY)'
    eligible = (f'metric_dt={anchor} AND observation_user_id IS NOT NULL '
                'AND observation_window_available AND formal_publication_verified')
    returns = return_membership()
    if keep_empty_services:
        # Keep the service groups even without observations in the selected period.
        # Apply filters inside the aggregate so only eligible observations count.
        prefix = "{% set label_dates = get_filters('metric_dt', remove_filter=True) %}\n" + PLATFORM_PREFIX + prefix
        eligible += """{% if from_dttm %} AND metric_dt >= DATE('{{ (from_dttm|string)[:10] }}'){% endif %}
{% if selected_platforms %} AND platform_dominant IN {{ selected_platforms|where_in }}{% endif %}"""
        returns = returns.replace("filter_values('platform_dominant')", 'selected_platforms')
    denominator = f'COUNT(DISTINCT IF({eligible},observation_user_id,NULL))'
    returned = f'COUNT(DISTINCT IF({eligible} AND {returns},observation_user_id,NULL))'
    return prefix, denominator, f'({denominator}-{returned})'


def service_weekly_nonreturn_rate(keep_empty_services=False):
    prefix, denominator, numerator = service_weekly_nonreturn_counts(keep_empty_services)
    return prefix + f'SAFE_DIVIDE({numerator}, {denominator})'


def formal_kpi(kind):
    """Query-backed pending KPIs; publication stays blocked without evidence."""
    if kind not in ('range', 'nonreturn'):
        raise ValueError('Unknown retention KPI')
    prefix = MONTH_PREFIX.replace("get_filters('event_dt'", "get_filters('metric_dt'")
    if kind == 'range':
        scope = 'metric_dt >= {{ month_start }} AND metric_dt < DATE_ADD({{ month_start }},INTERVAL 1 MONTH)'
    else:
        # Latest complete pair of calendar weeks by month/data cutoff.
        scope = "metric_dt=DATE_SUB(DATE_TRUNC(DATE_ADD(LEAST(history_end_dt,LAST_DAY({{ month_start }})),INTERVAL 1 DAY),WEEK(MONDAY)),INTERVAL 14 DAY)"
    ready = f'({scope}) AND observation_window_available AND formal_publication_verified'
    denominator = f'COUNT(DISTINCT IF({ready},observation_user_id,NULL))'
    returned = f'COUNT(DISTINCT IF({ready} AND {return_membership()},observation_user_id,NULL))'
    numerator = f'({denominator}-{returned})' if kind == 'nonreturn' else returned
    return prefix + f'CASE WHEN {denominator}>={30 if kind == "range" else 1} THEN SAFE_DIVIDE({numerator},{denominator}) ELSE NULL END'
