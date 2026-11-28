# 운영 Gold 자동 갱신

Gold는 `mart_kpi_user_daily` 44열과 `mart_service_metrics_daily` 20열을 유지한다.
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
