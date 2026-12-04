SELECT w.metric_dt, w.graph_type, w.service_label, w.platform_dominant,
       w.observation_user_id, w.observation_return_platforms, point.period_n, point.period_label
FROM reporting.service_graph_readiness AS w
CROSS JOIN (VALUES (0, 'W0'), (1, 'W1')) AS point(period_n, period_label)
WHERE w.graph_type = 'curve' AND w.period_n = 1
  AND w.observation_window_available AND w.observation_user_id IS NOT NULL
