{% set dates = get_filters('metric_dt', remove_filter=True) %}
{% set platforms = filter_values('platform_dominant', remove_filter=True)|unique|list %}
WITH scope AS (
  SELECT date_trunc('month',
    {% if from_dttm %} DATE '{{ (from_dttm|string)[:10] }}'
    {% else %} now() AT TIME ZONE 'Asia/Seoul' {% endif %}
  )::date AS month_start
), observed_days AS (
  SELECT DISTINCT event_dt
  FROM reporting.monthly_kpi_activity CROSS JOIN scope
  WHERE event_dt>=GREATEST(month_start, DATE '2026-11-25')
    AND event_dt<month_start+INTERVAL '1 month'
    {% if platforms %}AND platform IN {{ platforms|where_in }}{% endif %}
), feature_uses AS (
  SELECT f.event_dt, f.user_pseudo_id
  FROM reporting.feature_mau_activity f
  JOIN observed_days d USING (event_dt)
  {% if platforms %}WHERE f.platform IN {{ platforms|where_in }}{% endif %}
), first_feature_uses AS (
  SELECT user_pseudo_id, MIN(event_dt) AS first_dt
  FROM feature_uses GROUP BY user_pseudo_id
), feature_days AS (
  SELECT DISTINCT event_dt FROM feature_uses
), daily_increments AS (
  SELECT first_dt, COUNT(*) AS users
  FROM first_feature_uses GROUP BY first_dt
)
SELECT d.event_dt AS metric_dt,
       SUM(COALESCE(i.users, 0)) OVER (ORDER BY d.event_dt ROWS UNBOUNDED PRECEDING) AS monthly_active_users,
       NULL::text AS platform_dominant
FROM feature_days d
LEFT JOIN daily_increments i ON i.first_dt=d.event_dt
