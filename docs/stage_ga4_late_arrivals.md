# Stage GA4 지연 도착 대응
2026-11-08. 운영·Gold 배포 및 새 라벨 활성화는 범위 밖이다.

## 구현
- dbt_ga4_stage_late_arrivals: Stage(dev/V2/output project)에서만 등록. 매시 30분, 최초 paused.
- 정책: 승인 원천의 daily 테이블 생성/수정 시각·행 수와 계산 코드 버전으로 처리 버전을 판정.
- 시작일 이후 미처리/변경 날짜를 추적하며 이전날 15분 lookback 영향을 다음날 판정에 포함.
- 시작일 이전 날짜는 자동 범위 밖이다. 초기 시작일을 검토해 지정한다.
- 미도착·빈 원천은 대기, intraday는 확정 입력으로 사용하지 않는다.
- 기존 Stage daily/monthly 앞에 15분 reschedule 센서 추가. 미도착 상태에서 dbt 쓰기 금지.
- 한 실행 전체가 koin_stage_silver_writes의 1슬롯을 유지.
- 기존 dbt User/Event 모델을 compile하고 승인된 Stage Silver 입력·출력 및 스키마를 검사.
- 후보 검사 후 두 Stage Silver를 한 트랜잭션으로 반영. Gold는 참조/수정하지 않는다.
- 빈 overwrite, 키·관계·KST·D0 오류, User 이력 감소, 동시 변경은 차단.
- 처리 중 원천이 변경되면 성공한 최신 원천 버전으로 표시하지 않고 재처리 대상으로 남긴다.

## 상태와 재실행
Airflow Variable koin_stage_ga4_late_v1에 시작일·원천 계약·완료 버전·진행 Job을 저장한다.
Job ID와 SQL 해시를 제출 전 기록. 응답 유실 시 동일 Job ID 조회/동일 SQL로 복구.
실패한 Job, SQL 변경, 코드가 바뀐 진행 Job은 자동 덮어쓰기 없이 검토 대기한다.
plan_only는 진행 Job을 재제출하거나 Variable을 수정하지 않는다.
마지막 결과의 caught_up_to_observed_daily는 관측한 daily 원천을 따라잡았다는 뜻이다.
coverage_verified는 false로 유지한다. 이 기능이 수집 전체의 완전성을 인증하지 않는다.
과거 first_seen이 늦게 도착해 User 일반 증분으로 보정되지 않으면 관계 검사로 중단한다.
가입 속성은 기존 모델을 사용하며 월간 보정의 저장값 유지 정책과 구분한다.

## 검증한 범위
- 실제 Stage Linux 컨테이너에서 지연 대응 19개·Silver 선택 13개·월간 날짜 7개, 합계 39개 회귀 통과(2026-11-08 02:19 KST). tzdata 대체 shim 없이 실행했다.
- diff --check 통과.
- 새 SQL 생성기로 Stage 11/3~6 기존 Event 대조 성공(TEMP/SELECT).
- 같은 생성기의 11/6 Stage User/Event 트랜잭션 반영 성공.
- time travel 사후 대조에서 User 전체 및 11/6 Event 내용 변화 각각 0건.
- 운영 Event/User와 Stage Gold의 전후 메타데이터 변화 없음.
위 SQL 검증과 실제 스케줄러 검증은 아래처럼 구분한다.

## 실제 Airflow 검증 결과
초기 Docker 연결 문제 및 dag.test 실행 실패 후 실제 Stage 스케줄러를 통한 수동 검증으로 전환했다. 실패 이력을 성공으로 덮어쓰지 않았다.

- 수동 검증 DAG의 plan_only → verify_existing → plan_only 세 실행 성공. 11/3~6 Event 각각 41,730/38,434/35,929/31,137건 대조 후 Variable 체크포인트 저장, 재탐지에서 변경 날짜 및 미완료 Job 없음.
- 사용자 승인 후 2026-11-08 01:56 KST 시간별 DAG 활성화. 스케줄러가 이미 지난 01:30 예약분을 처리했고 DagRun/Task 성공. 이 실행에는 새 지연분이 없어 영구 재적재가 발생하지 않았다.
- 02:19 KST 직접 Docker/메타데이터 재조회: DAG import 오류 0, 일별·월별 입력 센서 등록 확인, 두 DAG의 dbt 작업 8개와 지연 대응 작업 모두 공통 1-slot pool 사용 확인.
- 11/3~6 체크포인트 유지, pending Job 없음. 11/7 daily 원천은 아직 없고 입력 대기 상태다. 관측 완전성은 미인증이며 Gold 공개 조건으로 사용하지 않는다.
- 기존 일별 09시·월별 1일 12시 유지. 시간별 지연 대응 DAG는 활성 상태이며 Stage Docker/PC가 실행 중이어야 동작한다.
- 운영 Event/User 및 Stage Gold 메타데이터를 읽기만 했으며 변경하지 않았다. Git 커밋·푸시·병합은 하지 않았다.

로컬 실행 증거는 `outputs/stage_late_arrivals_implementation_2026-11-08/`의 `scheduler_validation_evidence.json`, `automatic_schedule_evidence.json`, `direct_stage_audit.json`에 보관한다. 앞의 두 파일은 당시 사용자 제공 실행 로그를 근거로 하며, 마지막 파일은 이번 도구의 직접 재조회 결과다.

## 제한
- 승인된 시작일 이후만 추적. 그 이전 과거 변경은 별도 조사.
- 정당한 0건 원천도 기본은 자동 교체하지 않고 수동 검토.
- 실패 Job은 보수적으로 진행 상태를 보존. 커밋 판정 전 무조건 재제출하지 않음.
- 새 지연분의 실제 Airflow 영구 재적재는 2026-11-08 13:20 KST 성공 실행으로 확인했다(아래 재개 기록). 응답 유실·작업 실패 복구 및 동시 실행을 포함한 전체 통합 시험은 아직 미확인이다.


## 다음 예약분 직접 관측 — 2026-11-08 02:30 KST

02:25부터 조회만으로 대기해 실제 02:30 예약분을 관측했다. `scheduled__2026-11-07T17:30:00+00:00`은 02:30:00.424988 시작, 02:30:04.520688 성공 종료했다. XCom results는 빈 목록이며 11/7 daily 미도착을 입력 대기로 유지했다. 새 지연 데이터 재적재는 발생하지 않았다. 11/3~6 체크포인트 유지, pending Job 없음. 다음 예약은 03:30 KST다. 운영 Silver 두 테이블 및 Stage Gold 두 테이블의 전후 갱신 시각·행 수가 동일하다. 수동 trigger·체크포인트 초기화·스케줄 변경은 하지 않았다. 근거: `next_scheduled_run_evidence.json` 및 관측 로그.

## 관련 Stage 과거 테이블 정리 — 2026-11-08

아래는 당시 이력이다. 이후 사용자 요청으로 `silver_archive`의 보관본과 데이터셋을 삭제했으므로 현재 복구 경로로 사용하면 안 된다. 추가로 repair_candidate 2개를 삭제해 현재 Silver는 핵심2+legacy1+11/13만료 복구 스냅샷4, 총7개다.

현재 실행이 참조하지 않는 `silver__users_backup_20261103`, `silver__users_candidate_20261103`, `silver__users_temp`, `silver_events_temp` 네 개는 사용자 승인으로 `koin-stage-438512.silver_archive`에 같은 이름의 스냅샷으로 보관했다. 보존 목적은 각 테이블 설명에 있고 만료는 2026-12-08 03:00 KST다. 스키마·건수·전체 행/중복 횟수 대조를 통과한 뒤 silver의 원본만 제거했다. 현재 모델 두 개·기존 silver_events·6개 복구본·DAG 코드는 변경하지 않았다. 작업용 silver13→9, 남은9개 및 운영/Gold의 건수·갱신 시각 동일. 보관본은 현재 입력으로 연결하지 않는다. `archive_20261108_completion.json`에 검증과 Job 근거를 남겼다.


## Stage Silver 재개 및 실제 지연분 자동 반영 — 2026-11-08 13:20 KST

사용자가 이전 Silver 작업 재개를 요청했다. 현황 조회 시 Stage Silver 7개 유지, 복구 스냅샷 4개는 기존 11/13 만료 유지였다. 기존 legacy silver_events는 19,189행, 키 중복 893건(과거 자료이며 신규 V2 품질과 구분). 추가 삭제는 하지 않았다. main checkout에는 legacy dbt ref가 있으나 Stage V2 선택 코드 및 실제 DagBag의 daily/monthly task는 V2+User만 포함한다. Stage+운영 서울 리전 13개 데이터셋의 View/routine에서 fully qualified Stage legacy 참조 0. 외부/휴면 소비자·롤백 필요는 아직 완결 확인하지 않았으므로 legacy 삭제 완료나 삭제 안전 확정으로 보고하지 않는다.

로컬 Docker Desktop이 꺼져 있어서 시작했다. 기존 Stage 서비스 자동 복귀, 활성 스케줄러가 밀린 예약분을 스스로 처리했다. 수동 trigger, 체크포인트 초기화, 스케줄 변경, DAG 코드 변경 없음. scheduled__2026-11-07T18:30:00+00:00은 실제 13:16:56~13:20:24 KST 성공. 실제 영구 반영 verify_only=false, source_stable=true: 11/5 35,929→35,938(+9), 11/6 31,137→31,258(+121), 11/7 신규 13,483. 체크포인트 11/3~7, pending_job=null, last_plan.pending=[]/remaining=0. 다음 hourly와 daily는 13:20:46 감사 당시 running이었으므로 이들까지 성공했다고 주장하지 않는다.

직접 BQ 사후 SELECT: 11/3~7 Event 41,730/38,434/35,938/31,258/13,483. 날짜별 event_id NULL·중복·유효 Event→User 결합 누락 모두0. 이전에 미확인이던 '새 지연분 실제 Airflow 영구 재적재' 경로는 이번 성공으로 검증됐다. 응답 유실/실패 복구/동시성 전체 시험 또는 데이터 수집 완전성 인증은 아니다(coverage_verified=false). 운영 Silver2 및 Stage Gold2 메타데이터는 13:20 감사에서 재개 전과 동일. 운영 스케줄러 자체의 정상 갱신과 이 작업의 쓰기를 혼동하지 않는다. upstream GA4 조회만 했으며 Stage Silver 외 테이블 쓰기 없음.

근거: silver_resume_20261108_132047.json(UTC04:20:46 감사), silver_resume_evidence.json, silver_resume_post_quality.json. 사후 품질 job_z_p5GlE-KENXjcEC2QkbOmK8BmfX. 원천은 kap-chat.analytics_432041405, daily11/7 도착 확인. 기존 thread01a17b84-13d0-7620-b48b-7f4124510f2b는 직접 read_thread에서 thread not loaded였으나 정확한 로컬 rollout 파일로 읽었고 마지막 계획은 repair_candidate2정리→snapshot4Nov13만료유지→legacy참조/롤백검토였다. 추가적인 thread 실행이나 메시지 전송 없음.



## Stage legacy silver_events 삭제 완료 — 2026-11-08 13:25 KST

사용자 '해봐'로 기존 legacy의 사용처·롤백 조사 후 조건 충족 시 정리를 승인받아 koin-stage-438512.silver.silver_events 1개만 tables.delete 성공. 기존19,189행은 현재 V2의 중복본이 아님(전체/핵심 payload 및 event_id 매칭 모두0). Job 계보 확인으로 원천은 과거 Stage analytics_427218788, 현재 V2 원천 kap-chat.analytics_432041405와 다름. 과거 Stage 테스트 출력으로 현재 V2 롤백본 아님. 모든19,189행의 timestamp/name/pseudo/platform 식별은 원래Stage raw에서 존재 확인(불일치0, 식별17,079종). 이는 정확한 과거 변환값/중복횟수 복원이 보장된다는 뜻은 아니다. 신규archive/backup 생성 없음.

현재 Stage 실제 DagBag에서 daily/monthly V2+User만 선택, legacy 제외. 두 hourly 및 daily 예정실행 성공13:21확인. BQ Stage+운영13개 서울 데이터셋 View/routine에서 bare legacy명 참조0, Superset14datasets/15charts/5savedqueries/14metrics/135columns에서0 및SQLLab0, Stage/운영 transfer0/24와 현재Dataform release24actions에서0. 두프로젝트 pending/runningJob0. 역사적StageJob 조회에는 과거MERGE/점검SELECT가 있으므로 '과거사용없음'으로 표현금지. 현재 저장소 일반/운영용 legacy dbt모델은 그대로 유지하며 StageV2모드만 삭제대상과분리. 임의외부/휴면참조 부재를 보장하지는 않음.

삭제 직전 legacy metadata19,189rows/modified1793959924101 재확인. 삭제 후 inventory6 = active silver_events_v2(21,798,221),silver__users(58,150)+복구SNAPSHOT4. 남은6개의행수/modified/만료설정은삭제전과정확히동일. 스냅샷4는11/13기존만료유지→이후2개. 사후 11/3~7 Event160,843행 및 User58,150행 검사: 키중복/누락,UserfirstseenNULL,유효Event→User누락모두0. 운영Silver2+StageGold2metadata전후동일. DAG/config/data다른쓰기없음,Gitcommit/push없음. 삭제후예약실행성공까지확인한것은아님.

근거 outputs/stage_late_arrivals_implementation_2026-11-08/legacy_review_before.json,legacy_cleanup_completion.json,legacy_scheduler_checks.json,legacy_superset_readonly.log. 품질 job_FtRAoRaBqlS77dicNFgtnmaxm7SD,사후inventory job_xfcly-yg_95-_yGf8khJtpP9KQfF,원천identity대조 job_NpvmluQCGmQRGLqOSN7rX8vNG0mY. 새로운삭제요청없이스냅샷4를서둘러삭제하지않는다.
