# Stage 매핑 실행 계약 통합

이 브랜치는 새 로깅 PR #32 준비 코드와 기존 Stage V2·지연 대응 코드를 격리한 작업 폴더에서 통합한다. 초기 준비 시에는 미배포였으며, 이후 사용자 승인으로 기본 비활성 배포 검증을 완료했다. 실제 범위와 한계는 `stage_mapping_deployment_20261108.md`를 따른다.

## 공통 설정

`KOIN_DATA_STAGE_MAPPING_CONTRACT` JSON 한 개를 DAG 처리기와 모든 worker에 동일하게 제공한다. DAG conf로 매핑·출력·합성 검사 설정을 덮어쓰지 않는다. 환경변수를 지정하지 않으면 Stage는 기존 false/빈 범위를 유지하고 일반 운영 선택 정책은 그대로다. Stage V2가 아닌 환경에 이 JSON을 지정하면 실패한다.

JSON 필드는 `revision`, `evidence`, `vars` 세 개다. revision/evidence는 검토된 버전·승인 근거이며 공백을 허용하지 않는다. vars에는 다음 다섯 항목을 모두 명시해야 한다.

| 변수 | 허용 값 |
|---|---|
| silver_logging_v1_enabled | JSON boolean, 기본 false |
| silver_logging_validation_enabled | false 고정 |
| gold_validation_enabled | false 고정 |
| silver_logging_v1_scopes | 비활성 시 [], 활성 시 승인된 범위 1개 이상 |
| silver_logging_v1_legacy_labels | 기본 [], 필요한 정확한 예외만 승인 근거와 함께 지정 |

scope 필드는 platform(WEB/ANDROID/IOS), event_name(DA1/DA2), start_dt/end_dt(YYYY-MM-DD), evidence다. 예외에는 같은 필드와 정확한 event_label/event_category/source_url(https)을 추가한다. 이는 기존 매핑 매크로 입력 계약과 같다. 예외를 임의로 늘리거나 SDK 검수 없이 범위를 활성화하지 않는다. 키 누락·추가, 문자열 true, 잘못된 날짜·역전 범위·빈 근거는 실패한다.

`create_project_config().dbt_vars`가 Cosmos의 dbt ls에 계약을 제공한다. daily/monthly의 실행 vars와 hourly compile도 같은 모듈을 사용한다. 날짜 및 월간 reconcile_window는 기존 경로별 의미를 유지한다. 일별·월별 날짜 검증은 DAG에 저장된 계약 fingerprint와 실행 환경을 대조하여 재파싱 전의 설정 변경을 차단한다. 작업 사이 설정 변경은 지원하지 않는다. 배포 시 쓰기를 배출한 뒤 모든 프로세스를 같은 버전으로 재파싱해야 한다.

## 재처리 버전과 미완료 Job

시간별 signature에는 Silver 모델·매크로, 실행기·정책·선택/계약 코드와 정규화된 전체 매핑 계약이 들어간다. revision, 플래그, 범위, 예외 또는 근거 변경은 기존 날짜를 재처리 대상으로 만든다. 배열 순서·동일 범위 중복·JSON 들여쓰기만 바꾸면 계약 hash는 바뀌지 않는다. 바뀐 날만 좁히는 기능은 아니며, 기록된 시작일 이후 범위를 제한된 배치로 다시 처리하므로 계획·비용 확인이 필요하다.

새 pending에는 mapping_fingerprint도 기록한다. 코드 signature와 fingerprint가 모두 맞을 때만 SQL 파일 hash를 확인하고 같은 Job ID를 조회·복구한다. 결과 오류/응답 유실은 pending을 보존한다. 원천 버전이 바뀌었으면 성공한 Job이라도 현재 처리 완료로 기록하지 않는다. 계약이 다르면 metadata 조회·Job 조회/제출·Variable 저장 전에 실패한다. plan_only는 불일치를 pending_compatible=false로 보여주며 Job 복구·Variable 저장을 하지 않는다.

기존 pending에 fingerprint가 없어도 자동으로 채우거나 지우지 않는다. 배포 전에 이전 코드/계약에서 같은 Job ID의 종료·SQL hash·커밋 여부와 원천 버전을 확인해 정상 복구한 뒤 코드 교체한다. versions 일괄 초기화로 우회하지 않는다.

## 검증과 배포 경계

로컬 회귀 검사: 지연 대응 20개, 신규 계약 8개, Stage 선택/날짜/풀 13개, 월간 날짜 7개, 합계 48개 통과. Job 복구 검사는 mock이며 실제 BigQuery Job을 제출하지 않는다.

실제 Airflow/Cosmos에서 기본 비활성/합성 활성 두 모드의 daily/monthly/hourly DAG 파싱·공통 변수·pool·모델 선택 검사를 통과했다. 두 모드 모두 일별·월별 각 dbt task 4개다. 동일한 변수로 Silver V2/User 두 모델의 SQL 컴파일 4건도 통과했다. User의 기존 테이블 메타데이터만 합성 객체로 제공했으며 BigQuery 연결·쿼리는 실행하지 않았다. 검증 스크립트의 연결/adapter 호출 오류를 수정한 뒤 최종 통과했으며 초기 실패를 실제 파이프라인 성공으로 해석하지 않는다. 기존 accepted_values deprecation 경고는 남아 있다. 이는 실제 SDK 배포·원천 수집 또는 분류 검수가 아니다. 실데이터 적용 전에는 `stage_new_logging_rollout.md`의 신규 백업, pending 배출, 코드 통합 리뷰, 계획·비용, SDK/입력 의미 검수가 필요하다.

초기 준비 작업의 경계는 로컬 코드 검증이었다. 이후 기본 비활성 Stage 배포와 검증용 처리 버전 갱신은 별도 승인·기록으로 수행했다. 새 매핑 활성화·원본 테이블 재작성·Gold 공개·운영 반영·PR 병합은 수행하지 않았다.

최종 배포 전 리뷰에서 시간별 SQL 검사의 무조건 새 매핑 차단을 보완했다. 검증된 공통 계약의 활성화 boolean이 정확히 true일 때만 새 매핑 CTE를 허용하며, 허용 relation/쓰기 차단 검사는 그대로다. 비활성/문자열/정수 활성화 및 잘못된 source 거부 회귀 1개를 추가했다.
