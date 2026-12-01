{% set date_filter = get_filters('metric_dt', remove_filter=True) %}
{% set platforms = filter_values('platform_dominant', remove_filter=True)|unique|list %}
WITH pinned AS (
  SELECT MIN(base.build_id) AS build_id
  FROM `kap-chat.gold.mart_kpi_user_daily` AS base
  HAVING COUNT(DISTINCT base.build_id) = 1
    AND COUNT(DISTINCT base.user_snapshot_at) = 1
    AND COUNT(DISTINCT base.event_complete_start_dt) = 1
    AND COUNT(DISTINCT base.event_complete_dt) = 1
    AND COUNTIF(base.build_id IS NULL OR base.user_snapshot_at IS NULL
      OR base.event_complete_start_dt IS NULL OR base.event_complete_dt IS NULL) = 0
), month_scope AS (
  SELECT DATE_TRUNC(
    {% if from_dttm %}DATE('{{ (from_dttm|string)[:10] }}')
    {% else %}CURRENT_DATE('Asia/Seoul'){% endif %}, MONTH
  ) AS month_start
), daily_activity AS (
  SELECT u.event_dt, u.user_pseudo_id,
    LOGICAL_OR(u.is_new_user = 1 AND u.event_dt = u.first_seen_dt) AS is_new
  FROM `kap-chat.gold.mart_kpi_user_daily` AS u
  JOIN pinned USING (build_id)
  CROSS JOIN month_scope
  WHERE u.event_dt >= month_start
    AND u.event_dt < DATE_ADD(month_start, INTERVAL 1 MONTH)
    AND u.user_pseudo_id IS NOT NULL
    AND u.is_active_any_event = 1
    AND EXISTS (
      SELECT 1 FROM UNNEST(u.platform_activity) AS p
      WHERE p.event_cnt_day > 0
      {% if platforms %}AND p.platform IN {{ platforms|where_in }}{% endif %}
    )
  GROUP BY u.event_dt, u.user_pseudo_id
), first_activity AS (
  SELECT user_pseudo_id, MIN(event_dt) AS first_active_dt,
    MIN(IF(is_new, event_dt, NULL)) AS first_seen_dt
  FROM daily_activity
  GROUP BY user_pseudo_id
), daily_active_increments AS (
  SELECT first_active_dt AS event_dt, COUNT(*) AS new_monthly_active
  FROM first_activity
  GROUP BY first_active_dt
), daily_new_increments AS (
  SELECT first_seen_dt AS event_dt, COUNT(*) AS new_users
  FROM first_activity
  WHERE first_seen_dt IS NOT NULL
  GROUP BY first_seen_dt
)
SELECT d.event_dt AS metric_dt,
  SUM(COALESCE(a.new_monthly_active, 0)) OVER elapsed_days AS monthly_active_users,
  SUM(COALESCE(n.new_users, 0)) OVER elapsed_days AS monthly_new_users,
  CAST(NULL AS STRING) AS platform_dominant
FROM (SELECT DISTINCT event_dt FROM daily_activity) AS d
LEFT JOIN daily_active_increments AS a USING (event_dt)
LEFT JOIN daily_new_increments AS n USING (event_dt)
WINDOW elapsed_days AS (ORDER BY d.event_dt ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
