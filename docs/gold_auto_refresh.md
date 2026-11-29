# 운영 Gold 자동 갱신

Gold는 `mart_kpi_user_daily` 45열과 `mart_service_metrics_daily` 20열을 유지한다.
기존 User·Event 갱신과 검사에 모두 성공한 경우에만 일별 DAG의
`refresh_provisional_gold`가 실행된다. 기본 저장소에는 활성 승인 파일이 없으므로
운영 쓰기 작업이 자동 추가되지 않는다.

## 실행 범위

- Silver 일별 재처리는 기존 최근 3일 정책을 유지한다.
- Gold는 2026-11-25부터 실행 기준일의 전날까지 전체 입력을 같은 시점으로 고정해 집계한다.
- 원문 라벨·플랫폼·서비스 분류는 Silver를 신뢰하며 Gold에서 재매핑하지 않는다.
- 가입 정보만 있는 과거 사용자 날짜 행은 기존 Gold 계약에 따라 유지한다.
- 현재는 잠정 분석 모드다. 리텐션·가입·세션·메인 방문·퍼널 관련 승인 게이트는 모두 false다.
- 미검증 가입 리텐션·집계 분자는 NULL, `is_complete`는 false를 유지한다.
- 과거 날짜만 수동 재처리해 현재 Silver 최신일과 기준일이 맞지 않으면 Gold는 중단한다.
  원래 Job을 확인하고 현재 기준일로 Gold를 별도 실행한다. 과거 기준으로 현재 Gold를 덮지 않는다.

## 처리·실패 계약

1. Airflow의 모든 Silver/Gold 작업을 같은 `koin_prod_silver_writes` 1-slot pool로 직렬화한다.
2. 고정된 Event/User 입력의 키·결합·D0·최신 날짜를 검사한다.
3. 기존 GitHub Gold 매크로를 실제 dbt 컴파일러로 컴파일하고 입력 두 관계만 운영으로 지정한다.
4. 임시 후보 2개를 계산해 키·활동·행 수·배치·NULL 유지·전체 사용자 날짜를 검사한다.
5. 한 트랜잭션에서 두 대상 내용을 교체하고, 후보와 중복을 포함한 전체 내용을 비교한 뒤 커밋한다.
6. 후보 실패는 기존 정상본을 바꾸지 않는다. 트랜잭션 실패는 두 대상 모두 롤백된다.
7. 커밋 이후 오류 또는 제출 연결 단절 시 실제 Job을 먼저 확인한다.
   같은 실행 ID의 Job을 조회하며 다른 ID로 자동 재제출하지 않는다. Gold task 재시도는 0이다.

## 운영 설정

`airflow/dags/gold_refresh_approval.json`에 `enabled=true`, `project=kap-chat`,
`mode=provisional`, `max_bytes=1073741824`, `evidence`를 명시한다.
이는 운영 전용 설정이며 비밀 키를 포함하지 않는다. 기본 checkout에서는 만들지 않는다.
실행 도구와 고정된 dbt 코드는 DAG 탐색 경로 밖의 dbt `_gold_refresh`에 둔다.
Job ID·SQL 해시·실행 상태는 영속 로그 볼륨 `gold-refresh`에 기록한다.
비밀 키는 기존 dbt 서비스 계정을 사용하며 저장소에 복사하지 않는다.

후보 SELECT dry-run 합계가 설정한 상한의 1/4을 넘으면 중단한다. BigQuery Job에도
`maximum_bytes_billed=1073741824`를 설정한다. 실제 비용은 Job의 청구 바이트와
계정의 무료 잔여량·과금 정책에 따라 달라지므로 실행 기록을 확인한다.

실제 예약 실행의 첫 성공은 다음 오전 9시 파이프라인 결과로 별도 확인해야 한다.
Superset 대시보드 등록·필터·캐시는 이 갱신 코드와 별개다.

## 입력 대기와 후속 처리

`input_wait_enabled=true`인 운영 승인 파일에서만 새 대기 경로를 사용한다. 오전 9시 Silver 뒤의 Gold 태스크는 정규 일별 원천 존재와 Silver 대상 날짜를 확인한다. 미도착은 종료 코드75와 명시적 입력대기로 남기며 Airflow 태스크는 skipped다. 정상 데이터가 갱신됐다는 뜻이 아니며 기존 Gold는 유지한다. 단순 Python 버전 경고는 실패 판정 근거로 사용하지 않는다.

요청은 영속 `gold-refresh/pending` 파일에 보관한다. 입력 준비 전에는 계산 계약·스냅샷·쓰기 Job을 만들지 않는다. 준비 후에만 새 실행키와 관측에 사용한 고정 스냅샷으로 두 테이블을 공동 갱신한다. 오래된 요청보다 Silver가 더 앞서 있으면 준비된 최신 Silver 날짜까지 계산하고 요청일과 실제 집계 종료일을 각각 기록한다. 기존보다 오래된 Gold로 덮지 않는다. 이미 같은 최신 입력을 반영한 Gold이면 중복 계산 없이 covered로 처리한다.

`dbt_ga4_gold_followup`은 매시간30분에 대기 요청을 확인한다. 기본 생성은 paused이고 운영 배포 후 명시적으로 활성화한다. 기존 1-slot pool과 Gold writer 잠금을 사용한다. **Silver를 실행하거나 수정하지 않으므로, 원천이 도착했어도 Silver에 반영되기 전에는 기다린다.** 향후 Silver 갱신 정책 변경은 별도 범위다. 일별·월별 Silver 일정은 바꾸지 않는다.

이전 제출 Job이 실행 중이거나 반영 여부가 불명확하면 다른 Job을 만들지 않는다. `result()` 예외 이후에도 실제 Job을 다시 조회해 DONE/오류를 기록한다. 관측 자체가 실패하면 observation_error를 남기고 재제출을 차단한다. 실패한 입력 날짜 ASSERT의 자식 작업이 임시 CTAS/ASSERT뿐임을 확인한 경우에만 과거 실행을 안전한 사전 차단으로 구분한다. 그 외 실패·커밋 후 오류는 검토가 필요하며 새 스냅샷으로 자동 재실행하지 않는다.

원래 실패한 Airflow 실행 이력은 지우지 않는다. 예전 실행의 고정 스냅샷을 바꿔 성공으로 꾸미지 않고 별도 대기 요청과 후속 실행으로 추적한다. 대기 확인은 메타데이터 조회 위주이며, Silver 버전이 변하지 않은 미도착 상태는 이전 확인을 재사용한다. 준비 확인 SELECT는128MiB, 실제 Gold Job은기존1GiB상한을 유지한다. 관측완전성·공식퍼널/리텐션게이트는 계속false/NULL이다.

운영 설정 예: 기존 `services_enabled=true`, `storage_layout=two_table_v1`에 `input_wait_enabled=true`를 명시한다. 새 BigQuery 테이블·복구 데이터셋·버킷·외부 AI API를 만들지 않는다.
