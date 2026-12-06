# 코인 Gold 리포팅 DB 배포

운영 코인 대시보드는 PostgreSQL의 `koin_reporting`을 조회한다. Airflow는 매일 오전 9시(KST)에 시작하는 `dbt_ga4_daily`에서 `refresh_gold`가 성공하면 `sync_gold_reporting`을 실행한다. 새로고침과 필터 조회는 PostgreSQL에서 처리한다. BigQuery는 기존 Silver·Gold 처리와 새 스냅샷 동기화에 사용한다.

## Airflow와 PostgreSQL

1. 기존 PostgreSQL 인스턴스에 `koin_reporting`을 생성하고 현재 Airflow Postgres 연결 역할에 소유권을 설정한다. 이 DB의 `CONNECT`에서 `PUBLIC`을 제외한다.
2. 리포팅 스크립트를 기존 운영 Gold 배포본의 `scripts/`에 포함한다. 현재 DAG는 `/opt/airflow/dbt/_gold_refresh/scripts/gold_reporting_sync.py`를 실행한다. Airflow 기본 Python에 설치된 BigQuery 클라이언트와 psycopg2를 사용한다. BigQuery에는 기존 Gold 서비스 계정 파일을 사용한다. 리포팅 태스크는 전용 PostgreSQL 접속 파일을 사용한다.
3. Airflow 컨테이너에서 기본 Python으로 `gold_reporting_sync.py --initialize`를 한 번 실행한다. 그 뒤 같은 명령에서 `--initialize`를 빼고 첫 스냅샷을 동기화한다.
4. 전용 PostgreSQL 쓰기 역할을 만든다. 대상 DB의 `CONNECT`·`TEMP`, 두 스키마의 `USAGE`, 리포팅 테이블의 `SELECT`·`INSERT`·`DELETE`, 동기화 상태의 필요한 컬럼에 한해 `SELECT`·`UPDATE`를 부여한다. 해당 역할의 DSN을 태스크 사용자만 읽을 수 있는 파일로 마운트한다. 기본 경로는 `/secrets/koin-gold-reporting-postgres.dsn`이며 `KOIN_DATA_GOLD_REPORTING_DSN_FILE`로 바꿀 수 있다. 초기화할 때만 컨테이너의 운영자용 Airflow PostgreSQL 연결을 사용한다.
5. Superset 전용 로그인 역할에 해당 DB의 `CONNECT`, `reporting` 스키마의 `USAGE`, 그 안 리포팅 테이블의 `SELECT`를 부여한다. 역할의 기본 트랜잭션은 읽기 전용으로 설정하고 별도 비밀번호는 운영 연결 설정에 보관한다. `reporting_internal`은 동기화 상태와 해시 키를 담으므로 동기화 쓰기 역할과 프로비저닝 운영자만 사용한다.
6. 운영 `gold_refresh_approval.json`에서 기존 설정을 유지하고 `reporting_sync_enabled`를 `true`로 지정한다. 리포팅 설정 예시는 기본값 `false`를 사용한다. 운영 Gold의 작업당 상한은 `2147483648`바이트(2 GiB)이며, Stage는 1 GiB를 유지한다. DAG에서 Gold의 바로 다음 태스크가 `sync_gold_reporting`인지 확인한다.

동기화는 입력의 버전이 동일하면 BigQuery 데이터 조회를 건너뛴다. 데이터를 가져올 때는 BigQuery 조회마다 128 MiB 상한을 적용한다. 복제 중 원본이 바뀌거나 단계가 실패하면 PostgreSQL에서 이전 정상본을 유지한다. 최초 복제에서 BigQuery 과금 집계량은 약 68 MiB였으며, 이후 사용량은 입력 규모에 따라 달라진다.

## 기능 이용 MAU

- 운영 Gold 배포본에 `scripts/gold_feature_mau.py`와 `contracts/gold_feature_mau_labels.json`을 함께 포함한다. 신규 테이블 `reporting.feature_mau_activity`를 `--initialize`로 만든 뒤 쓰기 역할에 `SELECT`·`INSERT`·`DELETE`, Superset 읽기 역할에 `SELECT`를 부여한다. 첫 동기화가 성공한 후 차트를 전환한다.
- 기존 리포팅 동기화가 2026-11-25 이후 Gold 완료 범위에서 명세에 맞는 기능 이용을 복제한다. 그 이전에는 새 명세로 확인되는 서비스가 제한적이므로 공식 MAU 추이에서 제외한다. 11월 1~30일 전 기간을 조회한 1,868명은 수집 범위를 비교하기 위한 참고값이다. 날짜·플랫폼별 이용을 저장하고 월 집계에서 동일 사용자 ID를 한 번만 센다.
- PostgreSQL 연결에 `superset/sql/gold_feature_mau_trend.sql`로 가상 데이터셋을 등록하고 `metric_dt`를 시간 컬럼으로 설정한다. 운영 대시보드의 MAU 차트(47)와 관측 기간 차트(50)에 연결한다. 기간 표기는 선택한 범위에서 기능 이용 로그가 관측된 날짜를 사용한다. 날짜 필터 시작일이 속한 한국 시간 기준 달력 월을 사용한다. 기능 이용 로그가 없는 월·플랫폼은 미관측, 해당 로그가 관측되지 않은 날짜가 월에 있으면 부분 관측으로 표시한다. 신규 유저 수 카드는 기존 최초 관측 판정을 보존하고 같은 2026-11-25 이후 기간을 사용한다.

## GA4 지연 도착분 수동 재처리

1. 차이가 난 한국 시간 기준 날짜를 먼저 확인한다. GA4 확정 일별 테이블의 갱신 시각과 Silver 대상 파티션의 적재 시각을 비교한다. 자정 경계를 포함하는 전날 GA4 테이블도 확인한다.
2. 대상 날짜의 확정 일별 입력이 모두 도착했고 운영 쓰기 작업이 실행 중이지 않은지 확인한다. 운영 `dbt_ga4_daily`를 수동 실행할 때 `start_date`와 `end_date`를 함께 지정한다. 예시는 `{"start_date":"20261127","end_date":"20261202"}`다.
3. `silver__users.test`와 `silver_events_v2.test`, `refresh_gold`, `sync_gold_reporting` 순서로 성공을 확인한다. 실행 중이거나 결과가 불명확하면 같은 범위의 작업을 다시 제출하기 전에 기존 Airflow 실행과 BigQuery Job 상태부터 확인한다.
4. GA4와 Silver의 이벤트 키·중복·주요 필드, 최초 관측일, Gold와 Superset의 월별 및 서비스별 집계를 대조한다. 로깅 명세와 KPI 정의는 기존 배포 설정을 사용한다.

**2026-12-04 운영 검증** · 11/27~12/2를 재처리한 뒤 GA4와 Silver의 이벤트 키 차이가 1,247건에서 0건이 됐다. Superset에서 11/25~30 MAU 1,715명·신규 유저 49명, 12/1~2 MAU 1,245명·신규 유저 13명을 확인했다. 두 구간 모두 부분 관측이다. 운영 예약은 오전 9시를 유지한다. GA4 원천 변경 감지에 따른 자동 재처리는 Stage에만 구성되어 있다.

## Superset

- 읽기 전용 역할을 사용하는 PostgreSQL 연결을 등록한다. SQL Lab 노출과 쓰기 권한을 끈다.
- 물리 데이터셋 `reporting.service_usage_daily`와 `reporting.service_graph_readiness`를 등록한다. 시간 컬럼은 각각 `event_dt`, `metric_dt`를 사용한다.
- 월간 KPI 가상 데이터셋은 `scripts/gold_reporting_superset.py`의 `MONTH_TREND`를 사용한다. 신규 유저 수와 기간 카드가 사용하며 시간 컬럼은 `metric_dt`다. 서비스 이용·퍼널·리텐션·이탈률 차트에는 `enforce_dashboard_history`로 수정 가능한 기간 필터 아래에 2026-11-25 관측 하한을 적용한다. 주간 이탈은 11/30 시작 주부터 집계하며 다음 주까지 관측을 완료해야 공개한다. 플랫폼 필터 데이터셋은 고정 선택지 `WEB`, `ANDROID`, `IOS`를 반환한다.
- 같은 스크립트의 `migrate`로 운영 코인 대시보드의 저장된 차트 설정과 조회 컨텍스트를 변환한다. 소스 데이터셋 ID는 배포 대상의 실제 ID로 매핑한다. 대시보드 필터 대상도 전환한 데이터셋으로 맞춘다.
- 전환 전에 기존 차트와 필터 설정을 백업한다. 기간과 플랫폼·서비스를 바꿔 조회 결과를 비교하고, 운영 코인 대시보드에서 차트와 필터가 새 연결을 사용하는지 확인한다.

### 서비스 이용·DAU·퍼널 요일 필터

- PostgreSQL 데이터셋 `reporting.service_usage_daily`에 `dau_weekday_columns()`를, `reporting.service_graph_readiness`에 `dau_weekday_columns("metric_dt")`를 등록한다. 두 데이터셋의 필터 컬럼 이름은 동일하다. 이미 등록된 컬럼의 정의를 확인한다. 이전 필터 링크는 `weekday_ko`를 사용하며 현재 선택지는 `weekday_ordered`를 사용한다.
- `dau_weekday_filter(position, dataset_id)`에 대시보드 레이아웃과 `reporting.service_usage_daily`의 데이터셋 ID를 넘긴다. 반환값을 같은 ID의 `native_filter_configuration` 항목에 적용한다. 서비스별 이용 사용자 수(54), DAU(55), 퍼널(56)에 적용하고 다른 필터를 유지한다.
- 요일 순서와 복수 선택을 브라우저에서 확인한다. 이용 사용자 수·DAU는 한국 시간 활동일로 필터링하고, 이용 사용자 수는 선택 요일 전체에서 사용자를 중복 제거한다. 퍼널은 한국 시간 첫 단계 진입일로 세션을 고른 후 동일 세션의 기존 단계 결과를 사용한다.

### 리텐션 커브 관측값

- PostgreSQL 연결에 서비스별 리텐션 관측 가상 데이터셋을 등록한다. SQL은 `superset/sql/gold_retention_curve_observed_dataset.sql`이며 시간 컬럼은 `metric_dt`다. 기존 가상 데이터셋을 전환할 때는 ID를 유지하고 SQL을 갱신한다.
- 차트 52의 기존 `params`와 `query_context`를 JSON으로 읽고, `observed_weekly_curve_chart`에 원래 데이터셋 ID와 관측 데이터셋 ID를 전달한다. 반환값을 차트에 저장하고 대시보드 레이아웃의 차트 52 제목을 맞춘다. 날짜·플랫폼·분석 서비스 필터의 범위를 유지한다.
- W0는 W1 관측 코호트의 기준값이다. W1~W8 각각에 대해 해당 주차의 관측을 마친 기준일·사용자 조합이 30개 이상일 때 동일 서비스 재방문율을 표시한다. 이후 날짜가 적재되면 주차가 자동으로 늘어난다. 주차별 집계 대상은 달라질 수 있다. 공식 리텐션 승인 상태는 별도로 관리한다.

복구가 필요하면 기존 Superset 차트·필터 설정을 함께 복원한다. 동기화 중지가 필요하면 운영 승인 파일의 `reporting_sync_enabled`를 끈다.
