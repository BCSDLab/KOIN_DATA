"""Gold 서비스 활동일별 재관측 인원. 공식 리텐션·수집 완료 판정과 분리한다."""


def observation_sql():
    """단일 빌드만 허용하며 미관측 날짜를 0명으로 만들지 않는다."""
    return """WITH batch AS (
 SELECT event_complete_start_dt lo,event_complete_dt hi,user_snapshot_at,build_id
 FROM `kap-chat.gold.mart_kpi_user_daily` GROUP BY 1,2,3,4
), scope AS (
 SELECT * FROM batch WHERE (SELECT COUNT(*) FROM batch)=1
   AND lo IS NOT NULL AND hi IS NOT NULL AND lo<=hi AND build_id IS NOT NULL
   AND user_snapshot_at IS NOT NULL
), active_days AS (
 SELECT DISTINCT u.event_dt,u.user_pseudo_id,a.reporting_service_key,a.service_label,u.build_id
 FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id),UNNEST(u.service_activity) a
 WHERE u.event_dt BETWEEN b.lo AND b.hi AND a.event_cnt_day>0 AND u.user_pseudo_id IS NOT NULL
), observed_dates AS (
 SELECT DISTINCT u.event_dt FROM `kap-chat.gold.mart_kpi_user_daily` u JOIN scope b USING(build_id)
 WHERE u.event_dt BETWEEN b.lo AND b.hi AND u.is_active_any_event=1
)
SELECT a.reporting_service_key,a.build_id,a.event_dt AS metric_dt,n AS period_n,
 COUNT(DISTINCT a.user_pseudo_id) AS observed_cohort_users,
 IF(o.event_dt IS NOT NULL,COUNT(DISTINCT r.user_pseudo_id),NULL) AS observed_return_users,
 o.event_dt IS NOT NULL AS observation_window_available,
 CONCAT(a.service_label,' · ',CAST(a.event_dt AS STRING)) AS cohort_observation_label
FROM active_days a CROSS JOIN UNNEST(ARRAY_CONCAT(GENERATE_ARRAY(0,14), [30])) n
LEFT JOIN observed_dates o ON o.event_dt=DATE_ADD(a.event_dt,INTERVAL n DAY)
LEFT JOIN active_days r ON r.reporting_service_key=a.reporting_service_key AND r.build_id=a.build_id
 AND r.user_pseudo_id=a.user_pseudo_id AND r.event_dt=DATE_ADD(a.event_dt,INTERVAL n DAY)
GROUP BY a.reporting_service_key,a.service_label,a.build_id,a.event_dt,n,o.event_dt"""


def append_observation_columns(base_query):
    """기존 공개 게이트·컬럼·행을 유지하고 진단 전용 컬럼만 추가한다."""
    return f"""WITH existing AS ({base_query}), observations AS ({observation_sql()})
SELECT e.*,o.observed_cohort_users,o.observed_return_users,
 COALESCE(o.observation_window_available,FALSE) AS observation_window_available,
 o.cohort_observation_label
FROM existing e LEFT JOIN observations o ON e.graph_type='cohort'
 AND e.reporting_service_key=o.reporting_service_key AND e.build_id=o.build_id
 AND e.metric_dt=o.metric_dt AND e.period_n=o.period_n"""
