SELECT w.metric_dt, w.graph_type, w.service_label, w.platform_dominant,
       w.observation_user_id, w.observation_return_platforms,
       CASE WHEN point.is_baseline THEN 0 ELSE w.period_n END AS period_n,
       CASE WHEN point.is_baseline THEN 'W0' ELSE concat('W', w.period_n) END AS period_label
FROM reporting.service_graph_readiness AS w
CROSS JOIN (VALUES (false), (true)) AS point(is_baseline)
WHERE w.graph_type = 'curve' AND w.period_n BETWEEN 1 AND 8
  AND w.observation_window_available AND w.observation_user_id IS NOT NULL
  AND (NOT point.is_baseline OR w.period_n = 1)
