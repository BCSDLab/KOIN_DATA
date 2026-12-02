"""플랫폼 분모와 복귀 플랫폼을 보존하는 Gold 재관측. 공식 수집완료율과 분리한다."""


def activity_ctes():
    return """batch AS (
 SELECT event_complete_start_dt lo,event_complete_dt hi,user_snapshot_at,build_id
 FROM `kap-chat.gold.mart_kpi_user_daily` GROUP BY 1,2,3,4
), scope AS (
 SELECT * FROM batch WHERE (SELECT COUNT(*) FROM batch)=1 AND lo IS NOT NULL AND hi IS NOT NULL AND lo<=hi AND build_id IS NOT NULL AND user_snapshot_at IS NOT NULL
), activity AS (
 SELECT DISTINCT u.event_dt,u.user_pseudo_id,u.build_id,p.platform,s.reporting_service_key,u.first_seen_dt
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id),UNNEST(u.platform_activity) p,UNNEST(p.services) s
 WHERE u.event_dt BETWEEN b.lo AND b.hi AND s.event_cnt_day>0 AND u.user_pseudo_id IS NOT NULL
 UNION DISTINCT
 SELECT u.event_dt,u.user_pseudo_id,u.build_id,p.platform,'__all__',u.first_seen_dt
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id),UNNEST(u.platform_activity) p
 WHERE u.event_dt BETWEEN b.lo AND b.hi AND p.event_cnt_day>0 AND u.user_pseudo_id IS NOT NULL
), observed_dates AS (
 SELECT DISTINCT u.event_dt FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id)
 WHERE u.event_dt BETWEEN b.lo AND b.hi AND u.is_active_any_event=1
)"""


def retention_sql():
    return "WITH "+activity_ctes()+""", windows AS (
 SELECT 'cohort' graph_type,n period_n,n first_day,n last_day FROM UNNEST(ARRAY_CONCAT(GENERATE_ARRAY(0,14), [30])) n
 UNION ALL SELECT 'curve',n,IF(n=0,0,7*n-6),7*n FROM UNNEST(GENERATE_ARRAY(0,8)) n
), dates AS (SELECT DISTINCT event_dt FROM activity), window_days AS (
 SELECT a.event_dt,w.graph_type,w.period_n,DATE_ADD(a.event_dt,INTERVAL w.first_day DAY) start_dt,DATE_ADD(a.event_dt,INTERVAL w.last_day DAY) end_dt,
 COUNT(d.event_dt)=w.last_day-w.first_day+1 observation_window_available
 FROM dates a CROSS JOIN windows w LEFT JOIN observed_dates d ON d.event_dt BETWEEN DATE_ADD(a.event_dt,INTERVAL w.first_day DAY) AND DATE_ADD(a.event_dt,INTERVAL w.last_day DAY)
 GROUP BY 1,2,3,4,5,w.first_day,w.last_day
)
SELECT a.reporting_service_key,a.build_id,a.event_dt AS metric_dt,w.graph_type,w.period_n,
 a.user_pseudo_id AS observation_user_id,a.platform AS platform_dominant,
 w.start_dt AS observation_start_dt,w.end_dt AS observation_end_dt,w.observation_window_available,
 CASE WHEN a.first_seen_dt=a.event_dt THEN 'new' WHEN a.first_seen_dt<a.event_dt THEN 'existing' ELSE 'unknown' END AS observation_user_segment,
 ARRAY_AGG(DISTINCT r.platform IGNORE NULLS ORDER BY r.platform) AS observation_return_platforms
FROM activity a JOIN window_days w ON w.event_dt=a.event_dt
LEFT JOIN activity r ON r.reporting_service_key=a.reporting_service_key AND r.user_pseudo_id=a.user_pseudo_id AND r.build_id=a.build_id AND r.event_dt BETWEEN w.start_dt AND w.end_dt
GROUP BY 1,2,3,4,5,6,7,8,9,10,11"""


def nonreturn_sql(definition_approved=False):
    if type(definition_approved) is not bool:
        raise ValueError('Explicit nonreturn definition approval required')
    approved='TRUE' if definition_approved else 'FALSE'
    return "WITH "+activity_ctes()+""", weeks AS (
 SELECT week_start FROM scope CROSS JOIN UNNEST(GENERATE_DATE_ARRAY(DATE_TRUNC(lo,WEEK(MONDAY)),DATE_TRUNC(hi,WEEK(MONDAY)),INTERVAL 7 DAY)) week_start
), window_days AS (
 SELECT w.week_start,COUNT(d.event_dt)=14 observation_window_available
 FROM weeks w LEFT JOIN observed_dates d ON d.event_dt BETWEEN w.week_start AND DATE_ADD(w.week_start,INTERVAL 13 DAY) GROUP BY 1
), baseline AS (
 SELECT DISTINCT a.reporting_service_key,a.build_id,a.user_pseudo_id,a.platform,w.week_start,w.observation_window_available
 FROM activity a JOIN window_days w ON a.event_dt BETWEEN w.week_start AND DATE_ADD(w.week_start,INTERVAL 6 DAY)
)
SELECT a.reporting_service_key,a.build_id,a.week_start AS metric_dt,
 a.user_pseudo_id AS observation_user_id,a.platform AS platform_dominant,
 DATE_ADD(a.week_start,INTERVAL 7 DAY) AS observation_start_dt,
 DATE_ADD(a.week_start,INTERVAL 13 DAY) AS observation_end_dt,
 ("""+approved+""" OR a.reporting_service_key='__all__') AND a.observation_window_available AS observation_window_available,
 'all' AS observation_user_segment,
 ARRAY_AGG(DISTINCT r.platform IGNORE NULLS ORDER BY r.platform) AS observation_return_platforms
FROM baseline a LEFT JOIN activity r ON r.reporting_service_key=a.reporting_service_key AND r.user_pseudo_id=a.user_pseudo_id AND r.build_id=a.build_id AND r.event_dt BETWEEN DATE_ADD(a.week_start,INTERVAL 7 DAY) AND DATE_ADD(a.week_start,INTERVAL 13 DAY)
GROUP BY 1,2,3,4,5,6,7,a.observation_window_available"""


def range_sql():
    return "WITH "+activity_ctes()+""", anchors AS (
 SELECT DISTINCT u.event_dt metric_dt,u.user_pseudo_id observation_user_id,u.build_id,p.platform platform_dominant
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id),UNNEST(u.platform_activity) p
 WHERE u.event_dt=u.first_seen_dt AND u.is_new_user=1 AND p.event_cnt_day>0 AND u.event_dt BETWEEN b.lo AND b.hi
), window_days AS (
 SELECT a.metric_dt,COUNT(d.event_dt)=7 observation_window_available FROM (SELECT DISTINCT metric_dt FROM anchors) a
 LEFT JOIN observed_dates d ON d.event_dt BETWEEN DATE_ADD(a.metric_dt,INTERVAL 1 DAY) AND DATE_ADD(a.metric_dt,INTERVAL 7 DAY) GROUP BY 1
), entries AS (
 SELECT DISTINCT u.event_dt,u.user_pseudo_id,u.build_id,p.platform
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id),UNNEST(u.platform_activity) p
 WHERE p.entry_event_cnt_day>0 AND u.event_dt BETWEEN b.lo AND b.hi
)
SELECT a.*,DATE_ADD(a.metric_dt,INTERVAL 1 DAY) observation_start_dt,DATE_ADD(a.metric_dt,INTERVAL 7 DAY) observation_end_dt,
 w.observation_window_available,'new' observation_user_segment,ARRAY_AGG(DISTINCT r.platform IGNORE NULLS ORDER BY r.platform) observation_return_platforms
FROM anchors a JOIN window_days w USING(metric_dt) LEFT JOIN entries r
 ON r.user_pseudo_id=a.observation_user_id AND r.build_id=a.build_id AND r.event_dt BETWEEN DATE_ADD(a.metric_dt,INTERVAL 1 DAY) AND DATE_ADD(a.metric_dt,INTERVAL 7 DAY)
GROUP BY 1,2,3,4,5,6,7"""


def append_sql(base_query, definition_approved=False):
    # The old aggregated fields remain available while charts migrate to per-user facts.
    return f"""WITH existing AS (SELECT * EXCEPT(observation_window_available),observation_window_available AS legacy_window_available FROM ({base_query})),
retention AS ({retention_sql()}), nonreturn AS ({nonreturn_sql(definition_approved)}), range_facts AS ({range_sql()}),
monthly_facts AS (
 SELECT u.event_dt metric_dt,u.user_pseudo_id observation_user_id,u.build_id,p.platform platform_dominant,
 IF(u.is_new_user=1 AND u.event_dt=u.first_seen_dt,'new','existing') observation_user_segment
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN (
 SELECT MIN(b.build_id) build_id FROM `kap-chat.gold.mart_kpi_user_daily` b
 HAVING COUNT(DISTINCT b.build_id)=1 AND COUNT(DISTINCT b.user_snapshot_at)=1
 AND COUNT(DISTINCT b.event_complete_start_dt)=1 AND COUNT(DISTINCT b.event_complete_dt)=1
 AND COUNTIF(b.build_id IS NULL OR b.user_snapshot_at IS NULL OR b.event_complete_start_dt IS NULL OR b.event_complete_dt IS NULL)=0
 ) pinned USING(build_id),UNNEST(u.platform_activity) p
 WHERE p.event_cnt_day>0 AND u.is_active_any_event=1
),
template AS (SELECT * FROM existing WHERE graph_type='cohort' LIMIT 1),
funnel_platform AS (
 SELECT u.event_dt,u.user_pseudo_id,u.build_id,session_key,MIN(p.platform) platform
 FROM `kap-chat.gold.mart_kpi_user_daily` u,UNNEST(u.platform_activity) p,UNNEST(p.session_keys) session_key
 GROUP BY 1,2,3,4 HAVING COUNT(DISTINCT p.platform)=1
), combined AS (
 SELECT e.*,r.observation_user_id,r.platform_dominant,r.observation_start_dt,r.observation_end_dt,r.observation_window_available,r.observation_user_segment,r.observation_return_platforms
 FROM existing e LEFT JOIN retention r ON e.graph_type=r.graph_type AND e.reporting_service_key=r.reporting_service_key AND e.metric_dt=r.metric_dt AND e.period_n=r.period_n AND e.build_id=r.build_id
 WHERE e.graph_type IN ('cohort','curve')
 UNION ALL
 SELECT e.*,n.observation_user_id,n.platform_dominant,n.observation_start_dt,n.observation_end_dt,n.observation_window_available,n.observation_user_segment,n.observation_return_platforms
 FROM existing e LEFT JOIN nonreturn n ON e.reporting_service_key=n.reporting_service_key AND e.metric_dt=n.metric_dt AND e.build_id=n.build_id WHERE e.graph_type='churn'
 UNION ALL
 SELECT e.*,e.user_pseudo_id,f.platform,CAST(NULL AS DATE),CAST(NULL AS DATE),FALSE,'all',ARRAY<STRING>[]
 FROM existing e LEFT JOIN funnel_platform f ON f.event_dt=e.metric_dt AND f.user_pseudo_id=e.user_pseudo_id AND f.build_id=e.build_id AND f.session_key=e.diagnostic_session_key WHERE e.graph_type='funnel'
 UNION ALL
 SELECT t.* REPLACE('__all__' AS reporting_service_key,'코인 전체' AS service_label,'kpi_range' AS graph_type,r.metric_dt AS metric_dt,7 AS period_n,'D1~D7' AS period_label,CAST(NULL AS INT64) AS diagnostic_cohort_users,CAST(NULL AS INT64) AS observed_cohort_users,CAST(NULL AS INT64) AS observed_return_users,CAST(NULL AS BOOL) AS legacy_window_available,CAST(NULL AS STRING) AS cohort_observation_label),
 r.observation_user_id,r.platform_dominant,r.observation_start_dt,r.observation_end_dt,r.observation_window_available,r.observation_user_segment,r.observation_return_platforms
 FROM template t JOIN range_facts r ON r.build_id=t.build_id
 UNION ALL
 SELECT t.* REPLACE('__all__' AS reporting_service_key,'코인 전체' AS service_label,'kpi_nonreturn' AS graph_type,n.metric_dt AS metric_dt,1 AS period_n,'다음 주' AS period_label,CAST(NULL AS INT64) AS diagnostic_cohort_users,CAST(NULL AS INT64) AS observed_cohort_users,CAST(NULL AS INT64) AS observed_return_users,CAST(NULL AS BOOL) AS legacy_window_available,CAST(NULL AS STRING) AS cohort_observation_label),
 n.observation_user_id,n.platform_dominant,n.observation_start_dt,n.observation_end_dt,n.observation_window_available,n.observation_user_segment,n.observation_return_platforms
 FROM template t JOIN nonreturn n ON n.build_id=t.build_id AND n.reporting_service_key='__all__'
 UNION ALL
 SELECT t.* REPLACE('__all__' AS reporting_service_key,'코인 전체' AS service_label,'kpi_monthly' AS graph_type,m.metric_dt AS metric_dt,CAST(NULL AS INT64) AS period_n,CAST(NULL AS STRING) AS period_label,CAST(NULL AS INT64) AS diagnostic_cohort_users,CAST(NULL AS INT64) AS observed_cohort_users,CAST(NULL AS INT64) AS observed_return_users,CAST(NULL AS BOOL) AS legacy_window_available,CAST(NULL AS STRING) AS cohort_observation_label),
 m.observation_user_id,m.platform_dominant,m.metric_dt,m.metric_dt,TRUE,m.observation_user_segment,ARRAY<STRING>[]
 FROM template t JOIN monthly_facts m ON m.build_id=t.build_id
)
SELECT combined.*,FALSE AS formal_publication_verified FROM combined"""
