CREATE OR REPLACE VIEW `kap-chat.gold.vw_monthly_kpi_activity` AS
WITH snapshot AS (
  SELECT MIN(base.build_id) AS build_id, MIN(base.event_complete_start_dt) AS gold_start
  FROM `kap-chat.gold.mart_kpi_user_daily` AS base
  HAVING COUNT(DISTINCT base.build_id) = 1
    AND COUNT(DISTINCT base.user_snapshot_at) = 1
    AND COUNT(DISTINCT base.event_complete_start_dt) = 1
    AND COUNT(DISTINCT base.event_complete_dt) = 1
    AND COUNTIF(base.build_id IS NULL OR base.user_snapshot_at IS NULL
      OR base.event_complete_start_dt IS NULL OR base.event_complete_dt IS NULL) = 0
), historical_activity AS (
  SELECT DISTINCT e.event_dt, e.user_pseudo_id, e.platform
  FROM `kap-chat.silver.silver_events_v2` AS e
  CROSS JOIN snapshot AS s
  WHERE e.event_dt BETWEEN DATE '2026-11-01' AND DATE '2026-11-24'
    AND e.event_dt < s.gold_start
    AND e.user_pseudo_id IS NOT NULL
), first_seen AS (
  SELECT user_pseudo_id, MIN(DATE(first_seen_at)) AS first_seen_dt
  FROM `kap-chat.silver.silver__users`
  WHERE user_pseudo_id IS NOT NULL
  GROUP BY user_pseudo_id
)
-- Only monthly user KPIs use the pre-launch activity. Service facts stay in Gold.
SELECT h.event_dt, h.user_pseudo_id, h.platform,
  COALESCE(h.event_dt = f.first_seen_dt, FALSE) AS is_new
FROM historical_activity AS h
LEFT JOIN first_seen AS f USING (user_pseudo_id)
UNION ALL
SELECT u.event_dt, u.user_pseudo_id, p.platform,
  u.is_new_user = 1 AND u.event_dt = u.first_seen_dt AS is_new
FROM `kap-chat.gold.mart_kpi_user_daily` AS u
JOIN snapshot AS s USING (build_id)
CROSS JOIN UNNEST(u.platform_activity) AS p
WHERE u.event_dt >= GREATEST(s.gold_start, DATE '2026-11-01')
  AND u.user_pseudo_id IS NOT NULL
  AND u.is_active_any_event = 1
  AND p.event_cnt_day > 0
