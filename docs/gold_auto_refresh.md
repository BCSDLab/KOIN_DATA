# Gold 자동 갱신

매일 09:00 KST에 `dbt_ga4_daily`가 시작한다. Silver 적재와 검사가 성공하면 같은 DAG에서 Gold 두 테이블을 갱신한다.

## 같은 일별 DAG에서 완료 확인

승인 파일에 `input_wait_enabled=true`를 설정하면 모든 Silver 말단 작업이 성공한 뒤 PythonSensor가 동작한다. Airflow 표시 이름은 `refresh_gold`이며 기존 작업 ID는 `refresh_provisional_gold`다. 운영 월별 DAG는 Silver 보정을 담당한다.

- 입력 준비: 고정 Event/User 스냅샷의 키·결합·D0·날짜·스키마를 검증하고 두 Gold를 한 트랜잭션에서 반영한다.
- 같은 입력이 이미 반영됨: covered로 확인하고 추가 계산 없이 성공한다.
- 일별 예약 실행에서 전날 입력이 늦으면 정규 원천이 존재하는 최신 Silver 날짜까지 반영하거나 기존 배치를 재사용한다.
- 사용 가능한 입력이 아직 없으면 종료 코드 75를 Sensor의 False로 처리한다. `mode=reschedule`로 15분 뒤 다시 확인한다.
- 대기 제한: 운영은18시간, soft_fail=false다. 시간제한이면 DAG는 성공이 아니다. 정상09시시작 기준 다음03시까지이며 무기한 대기로 다음날 실행을 계속 막지 않기 위한 제한이다.
- 앞 단계 실패: Gold는 실행되지 않는다.
- 다른 오래된 요청이 처리됐더라도 이번 부모 요청이미완료이면False/대기로 유지한다. 반대로 현재 요청이완료됐고 무관한미래요청만대기면 현재부모는완료로판단할수있다.

별도 Gold 후속 DAG는 운영 일별 흐름에서 제거했다. 수동 복구에는 기존 Gold 입력 확인 스크립트를 사용한다.

## 기존 모드와의 호환

입력 대기가 승인된 환경은 명시적으로 `orchestration_mode=inline_after_silver`를 지정하거나 기본값을 사용한다. 입력 대기가 승인되지 않은 환경은 기존 PythonOperator 경로를 사용한다.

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
