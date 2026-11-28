# Stage 기본 비활성 배포 검증 — 2026-11-08

사용자 승인 후 최종 리뷰·작업 배출·직전 복구본 확보·기본 비활성 코드 배포·실제 스케줄러 검증·스케줄 복원을 수행했다. 배포 코드는 a177bb2cdcde44e060d357581025d4dedbd49a1f다. PR #32는 Draft·미병합이며 검토한 Stage DAG/Silver 매크로10파일만 반영했다. Gold 코드·테이블과 운영 환경은 배포 대상에서 제외했다.

## 최종 리뷰와 변경

시간별 check_select가 새 매핑 CTE를 무조건 거부하던 조건을 보완했다. 검증된 공통 계약의 활성화 값이 정확한 boolean true일 때만 허용하며, 기본 거부·source 허용 목록·쓰기 SQL 차단은 유지한다. 회귀 1개 추가 후 지연/계약 검사28개 통과, 변경 없는 Stage선택13·월간날짜7과 합계48개다. 기존 47개와 격리 Cosmos/dbt4건 검증을 실제 SDK 검수로 간주하지 않는다.

## 실제 배포 순서

1. Stage 네 DAG를 일시 정지하고 실행/대기 task·DagRun·BigQuery Job 및 checkpoint pending이 모두 없음을 확인했다.
2. Stage Silver 두 테이블의 동일 snapshot_time(2026-11-08 06:28:55.118260 UTC) 복구 스냅샷2개를 기존 silver 데이터셋에 생성했다. 복구본은 현재 mart 입력에 연결하지 않았으며 7일 뒤(11/15) 자동 만료한다. silver_archive를 다시 만들지 않았다.
3. 이전10파일과 상태를 로컬 근거 폴더에 보관한 뒤 Stage DAG/매크로만 배포하고 로컬 스케줄러·DAG 처리기를 재시작했다. 새 매핑 환경변수는 지정하지 않았고 모든 naming/합성검사 플래그는 false다.
4. 실제 Stage 스케줄러의 plan_only가 성공했다. 코드 signature 변경으로11/3~7이 재처리 대상에 올랐으며 pending/입력 대기는 없었다.
5. 배포된 User/Event SQL 실제 compile·dry-run에서 스키마가 기존 테이블과 일치했다.11/3 예상 스캔은 User40,386,355bytes, Event98,660,404bytes였다.
6. 기존 bounded 수동 검증 DAG에서 verify_existing을4일+1일로 실행했다. 아래 Event 재계산의 전체 내용·건수 일치 및 User 키/필드·Event관계·D0 검사를 모두 통과했다. source_stable=true, verify_only=true다. 테이블 재작성 없이 확인된 날짜의 처리 버전만 갱신했다.
7. 동일 계약의 계획에서5일 모두 unchanged, 잔여/pending0을 확인했다. 실제 DAG 공통 vars·fingerprint·1-slot pool·import 오류0과 보호 테이블을 확인한 뒤 기존 스케줄 활성 상태를 복원했다. 최신 Scheduler/DagProcessor/Triggerer heartbeat가 정상이다. 당시 다음 시간별 예약은16:30 KST였다. 배포 후 다음 자동 실행 성공까지 관측한 것은 아니다.

| 날짜 | 대조 Event 행 수 |
|---|---:|
|11/3|41,730|
|11/4|38,434|
|11/5|35,938|
|11/6|31,258|
|11/7|13,483|
|합계|160,843|

복구본은 silver_events_v2_precontract_20261108_062855(21,798,221행), silver__users_precontract_20261108_062855(58,150행)다. 만료는 각각11/15 15:28:56/15:29:09 KST다. 과거11/13만료 스냅샷은 변경하지 않았다.

## 데이터 보존과 검증 한계

Stage Silver2, 운영 Silver2, Stage Gold2의 rows/modified/etag/schema 전체 메타데이터가 전후 정확히 같았다. 실제 검증 Job5개도 모두 성공했고 MERGE/BEGIN TRANSACTION 경로가 없는 검증 SQL임을 확인했다. 새 데이터로 맞추거나 원본을 보정하지 않았다.

처리 버전 갱신은 해당 Event 재계산 대조의 성공 기록이다. 새 SDK 로그의 수집·분류 검수나 데이터 수집 완전성 인증이 아니다. verify_existing은 User 계산 후보 대신 현재 User를 검사하므로 User 재계산·트랜잭션 쓰기 경로를 새로 실행했다고 보고하지 않는다. User 모델은 이번 배포에서 변경하지 않았으며 컴파일/스키마 확인과 현재 User 키·관계 검사를 수행했다.

raw_logging_verified/silver_mapping_verified/coverage_verified는 false다. 개발자 배포 후 실제904계약의 플랫폼·날짜·파라미터·누락/중복 및 미결 입력 의미를 확인해야 새 매핑 활성화를 판단할 수 있다. Gold 공개·Superset 연결은 후속 별도 검증 대상이다. 실패/timeout 복구는 mock 회귀 근거이며 이번 실제 배포에서 장애를 주입한 것은 아니다.

근거는 로컬 outputs/stage_deploy_2026-11-08/의 before/paused/backup/deployment_manifest/plan/cost/verify_first/verify_last/after/job_stats/resumed/final_status/completion/readiness_actual JSON과 실행 로그에 보관한다. 비밀값·런타임 상태·로그를 Git에 커밋하지 않는다.
