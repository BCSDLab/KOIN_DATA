"""현행 계약 관측자의 서비스 재관측 계산. 공식 활동 정의와 구분한다.

Any Event/Entry 정책을 임의 통일하지 않는다. 모든 그룹에서 관측 집합의
재관측 수를 진단용으로 계산하며 공식 rate는 별도 검증 전 NULL이다.
"""
import re
def query(source='reporting_activity'):
 if not re.fullmatch(r'[a-z_]+',source):raise ValueError('Unsafe SQL identifier')
 return f"""WITH activity AS (SELECT DISTINCT reporting_service_key,user_pseudo_id,event_dt FROM {source} WHERE user_pseudo_id IS NOT NULL),
windows AS (SELECT 'retention_daily' metric_type,n period_n,n first_day,n last_day FROM UNNEST(GENERATE_ARRAY(0,56)) n
 UNION ALL SELECT 'retention_weekly',n,IF(n=0,0,7*n-6),7*n FROM UNNEST(GENERATE_ARRAY(0,8)) n),
individual AS (
 SELECT a.reporting_service_key,a.user_pseudo_id,a.event_dt AS cohort_dt,w.metric_type,w.period_n,
 DATE_ADD(a.event_dt,INTERVAL w.first_day DAY) AS window_start_dt,DATE_ADD(a.event_dt,INTERVAL w.last_day DAY) AS window_end_dt,
 EXISTS(SELECT 1 FROM activity r WHERE r.reporting_service_key=a.reporting_service_key AND r.user_pseudo_id=a.user_pseudo_id AND r.event_dt BETWEEN DATE_ADD(a.event_dt,INTERVAL w.first_day DAY) AND DATE_ADD(a.event_dt,INTERVAL w.last_day DAY)) AS observed_return
 FROM activity a CROSS JOIN windows w
)
SELECT reporting_service_key,cohort_dt,metric_type,period_n,window_start_dt,window_end_dt,
 COUNT(*) AS observed_cohort_users,COUNTIF(observed_return) AS observed_return_users,
 CAST(NULL AS INT64) AS numerator_users,CAST(NULL AS FLOAT64) AS rate,FALSE AS is_complete,
 'current_contract_any_event_diagnostic' AS activity_basis
FROM individual GROUP BY 1,2,3,4,5,6"""
