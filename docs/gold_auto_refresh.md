# Gold 자동 갱신

목표는 매일09:00 KST `dbt_ga4_daily` 시작 → 기존 Silver 실행·검사 성공 → 같은 DAG의 마지막 Gold 작업 성공이다. Gold45/20 두 테이블과 잠정 지표 정책은 유지한다. Stage 검증 후 2026-11-29 운영 일별 DAG(v24)에 직접 연결을 반영했다. 다음 새 예약 실행은 2026-11-30 09:00 KST이며 이 첫 예약 실행의 완료까지 관측한 것은 아니다.

## 같은 일별 DAG에서 완료 확인

승인 파일에 `input_wait_enabled=true`, `orchestration_mode=inline_after_silver`를 명시하면 모든 기존 Silver leaf 뒤에 PythonSensor `refresh_provisional_gold`가 붙는다. Gold가 끝나기 전 일별 DAG가 성공으로 종료되지 않는다. 운영의 월별 DAG는 원래 Gold 작업이 없으므로 기존 Silver 보정 전용 흐름을 유지한다. 일별·월별 Silver 모델·검사·조회범위·09시/월별 일정은 변경하지 않는다.

- 입력 준비: 고정 Event/User 스냅샷의 키·결합·D0·날짜·스키마를 검증하고 두 Gold를 한 트랜잭션에서 반영한다.
- 같은 입력이 이미 반영됨: covered로 확인하고 추가 계산 없이 성공한다.
- 정규 원천 또는 Silver 대상 날짜 미준비: 종료코드75를 Sensor의False로 처리한다. `mode=reschedule`,15분 간격이며 대기 중pool슬롯을반환한다. 미도착을skipped/성공으로 표시하지 않는다.
- 대기 제한: 운영은18시간, soft_fail=false다. 시간제한이면 DAG는 성공이 아니다. 정상09시시작 기준 다음03시까지이며 무기한 대기로 다음날 실행을 계속 막지 않기 위한 제한이다.
- 앞 단계 실패: Gold는 실행되지 않는다.
- 다른 오래된 요청이 처리됐더라도 이번 부모 요청이미완료이면False/대기로 유지한다. 반대로 현재 요청이완료됐고 무관한미래요청만대기면 현재부모는완료로판단할수있다.

`dbt_ga4_gold_followup`은 직접 연결 모드에서 수동 복구용이며 별도시간표가없고paused유지한다. Silver가 실제로 갱신되지 않으면 Gold가 Silver를 대신 재적재하지 않는다. Stage의 Silver중지 상태를 Gold연결작업에서 임의해제하지 않는다.

## 기존 모드와의 호환

새mode가없는input-wait승인은이전별도GoldDAG호출경로를유지한다. input-wait미승인환경은기존PythonOperator경로를유지한다. 운영전환시파일복사뿐아니라명시적mode설정과실제DAG그래프검사가필요하다. Stage성공만으로운영배포를자동승인하지않는다.

## 입력·저장 계약

- Gold는2026-11-25부터요청일까지의현재Silver입력을같은스냅샷으로읽는다. 요청일보다Silver가앞서면검증된최신Silver범위까지계산하고두날짜를각각기록한다. 더오래된Gold로덮지않는다.
- event_label·플랫폼·서비스분류는Silver를읽으며Gold에서원문을재매핑하거나원천으로직접보충하지않는다.
- 원천테이블이존재하고Silver대상날짜가있다는것은SDK수집완전성인증이아니다. 공식coverage/가입/세션/메인방문/퍼널관련gate는false,미검증분자는NULL을유지한다.
- 후보2개계산과입력·활동·행수·배치·NULL검사후한트랜잭션으로두대상내용을교체한다. 중복을포함한전체내용비교후커밋한다.
- Source/GitHub계약,실제로그필드·세션정책·관측기간문제는배포스위치만으로해결되지않는다.

## 환경·비용·실패 처리

운영은project=kap-chat/target=prod,Stage는project=koin-stage-438512/target=dev또는stage를명시적으로함께검증한다. 운영Gold패키지는dbt/_gold_refresh,Stage는dbt/_gold_refresh_stage다. 승인파일은기본checkout에없으며enabled,project,mode=provisional,max_bytes,evidence,services_enabled,storage_layout=two_table_v1을명시한다. 비밀키를저장소에복사하지않는다.

같은환경의Silver/Gold1-slot writer pool을유지하고Gold영속상태는logs/gold-refresh에보관한다. 후보SELECT dry-run합계가1GiB상한의1/4을넘으면중단하고실제GoldJob도1GiB상한을유지한다. 입력준비SELECT는128MiB다. 실제요금은무료잔여량과청구조건에따라별도다.

이전Job실행중·커밋불명·사후실패는원래Job부터확인하며새ID로자동재제출하지않는다. result예외후실제Job을reload한다. 트랜잭션실패는두대상롤백,커밋후알림오류는이미반영됐을수있으므로자동복원/재적재하지않는다. 원래실패이력·대기요청을삭제하여성공처럼만들지않는다.

## Stage 검증 범위

Gold회귀118개통과. 실제Stage검증DAG에서기존Silver입력검사→같은DAG의Gold마지막작업→전체성공을확인했다. 반복도성공/추가쓰기없음,입력미준비는6회reschedule후검증용45초timeout으로실패(정상본보존),앞단계실패는Gold차단이었다.45초는검증용DAG에만적용하며daily/monthly는18시간이다.

Silver테이블수정·실제Silver재적재는하지않았다. 기존StageSilver전체일별실행은미검증이며재실행시분류변경위험과적재공백이남아있다. Stage·운영Silver/Gold8테이블etag불변을확인했다. 기존StageDAG와검증용DAG는최종paused로보존했다. 이후사용자의명시적운영반영요청으로Gold5파일과mode만배포했다. 운영실등록v24/09시유지/후속DAGpaused+scheduleNone/importerror0을확인했다. 준비된현재Silver입력covered→True,원래28미준비요청→False를실제운영코드로확인했고테이블쓰기없이코드만반영했다. 운영SilverSQL·일별월별DAG소스·테이블etag는전후동일하다. 실제새예약일별실행완료는다음09시별도확인한다.
