# [이력] 새 로깅 Silver·Gold 준비 코드 보완 — 2026-11-08

> 이 문서는 2026-11-08 당시 작업 기록이다. 현행 Gold는 사용자45열·집계20열의 두 테이블이며 아래 당시 스키마·검사 수치를 현재 계약으로 해석하지 않는다.

## 반영 범위

`feat/silver-logging-v1-mapping` 로컬 작업본에 반영했다. Stage/운영 실테이블 재적재, 런타임 매핑 활성화, Airflow 배포, Gold 공개, Superset 변경, 본 문서 작성 당시 Git 커밋·푸시·PR 수정은 하지 않았다. 이후 PR 정리 상태와 Stage 절차는 `stage_new_logging_rollout.md`를 참고한다. Stage-only 및 모든 배포·검증 플래그의 기본 false를 유지한다.

## 코드 변경

- Silver 서비스 카탈로그에 미등록 **102라벨/296플랫폼 계약**을 추가했다. 팀원 모집97라벨/284행, 나머지5라벨/12행이다. 새 분류의 적용 대상에 team_recruit를 포함했다.
- 명시적 매핑은 기존270→**372라벨**, 전체 플랫폼 키는586→**882개**다. 이전500개 서비스 계약과86개 퍼널 계약의 튜플은 전부 그대로다.
- 팀원 모집 헤더·푸터·카테고리 진입과 식단→상점 배너 클릭만 원문의 이동 의미를 근거로 Entry=true다. 나머지 새 계약은 서비스만 분류한다. 추가 계약의 Core는 false, 퍼널 단계·순서는 NULL이며 성공/메인 방문을 합성하지 않는다.
- 로그 원문의 event_name/label/category/value/id·세션·행 수는 유지한다. 보존 동결 라벨6개는 기존 Silver 통과 방식을 유지한다. 동결 로그 자체의 이름·시점·payload는 수정하지 않았다.
- Gold 네이밍 검사에서 현행 동결 품절 로그의 정확한 담당자·라벨·category·플랫폼 조합을 예약 계약으로 처리했다. start/click, photo/click, exit/click, submit/fail 차단 문제를 해결하고, 잘못된 담당자나 category가 일반 문법으로 우회 통과하지 않도록 했다. 레거시 예외는 비어 있는 채로 검증했다.
- Gold 44/20컬럼 구조와 지표 범위는 그대로다. team_recruit 전용 플래그나 퍼널을 추가하지 않았다.

## 검증 결과

- Python 카탈로그7개, 기존 Stage/기간/명세 게이트6개, Gold 공개 보호12개: **25개 통과**.
- 실제 dbt parser/compiler로 격리된 임시 경로에서 활성 Silver 모델, 추가 서비스 카탈로그 검사, 새 Gold 동결 회귀 검사 **3개 컴파일 통과**. 실제 서비스의 프로젝트 파일이나 설정은 교체하지 않았다.
- Silver: 새296플랫폼 계약 + 반복 입력1개 =297행. 서비스/Entry 결과, 단계·Core의 임의 승격 방지, 원문·키·행 수 보존, scope 밖 전체 행 보존, 잘못된 담당자/category·미등록 라벨·기존 WEB 보류2건을 검사해 실패0행. `job_hnc9KJDIX3wpKZsCv11RJSEfvPvO`.
- Gold: 현행 동결·기존 승인 결과형 예외·잘못된 담당자/category·scope 밖·일반 라벨 **56사례**, 기대 결과와 차이0행. `job_UwXBiN1SQmdlV3eqzeiPFo5aRN_8`.
- strict Silver에 미등록 team_recruit 라벨을 실제 SELECT한 검사는 `Silver v1 service contract missing; publication blocked`로 의도대로 거부됐다. 이 오류를 일반 성공 Job으로 기록하지 않는다.
- 최초 목록 추가 중 쉼표 누락과 합성 SQL의 FROM 누락을 로컬/합성 검사에서 발견해 고쳤다. 수정 후 위 결과를 확인했으며 초기 실패를 통과 근거에 넣지 않았다.
- `git diff --check` 통과. 원래 500개 서비스/86개 퍼널 계약의 의미 보존 및 opt-in 기본 false를 재확인했다.

## 378라벨·904계약 대응 상태

고유 라벨378개 = 명시적 서비스 매핑372개 + 보존 동결6개다. 이것은 SDK 검수가 끝났다는 뜻이 아니다.

명세의 고유904플랫폼 계약은 등록된881개 + 동결21개 + 보류2개로 분류된다. 코드882키에는 기존 유지 계약1개가 포함돼 원문904와 숫자를 단순히 더하면 안 된다. 보류는 아래 WEB 경로2개이며, 새 라벨 누락으로 취급하거나 자동 허용하지 않았다.

- main__main__shop_entry__main_entry__click / DA1 / click / WEB
- main__main__notice_entry__navigation_entry__click / DA2 / click / WEB

## 남은 조건

1. 위 WEB2건의 실제 지원 범위와 iOS more·WEB /category 경로 근거 확인.
2. 실제 메인 방문 및 가입4단계 입력/5단계 서버 성공 의미 확인. 가정으로 단계를 만들지 않는다.
3. 새 screen_view 및 filter_scope/filter_post_type/filter_item_type/filter_status를 Raw와 대조하거나 Silver 출력 계약을 별도로 결정. 이번에 출력 스키마는 변경하지 않았다.
4. 개발 배포 후 플랫폼·버전·시점별 수집/단일 전송과 Silver 실제 분류·세션·User·완전 구간 검증. 기본 플래그를 켜기 전에 근거를 채운다.
5. 검증된 Stage 입력으로 Gold 후보/공동 반영·실패 복구·비용을 확인한 뒤 Superset 연결. 리텐션 미관측은 NULL 유지.

새 회귀 SQL: `dbt/tests/assert_gold_44_20_frozen_naming_fixture.sql` (일반 실행에서는 비활성). 변경 구간 검증 SQL 재현: `python scripts/validate_logging_preparation.py --output <임시 산출물 폴더>`. 이 명령은 SQL을 생성할 뿐 데이터베이스를 실행하지 않는다. 검증용 합성 scope는 배포 증거가 아니다.


## Stage 적용 준비

배포·활성화·복구 조건은 [Stage 적용 절차](stage_new_logging_rollout.md)에 정리했다. 특히 시간별 지연 대응 경로의 새 매핑 강제 비활성화와 계약 변경의 signature 반영을 해결하기 전에는 활성화하지 않는다. 체크 기록은 `stage_new_logging_readiness.example.json`을 사용한다. 현재 모든 준비·실수집 확인값은 false/미확정이며 예시를 실행 설정으로 사용하지 않는다.
