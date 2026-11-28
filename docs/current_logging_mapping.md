# 현행 로깅 매핑

기준: BCSDLab/KOIN_DATA_LOGGING `c11f07d9b89ed4fa465dcc704b11c6baa19f4037`.

- 원문 계약 474행, 라벨 464종. 필수 계약이 확정된 450종·플랫폼 키 1,025개를 준비했다.
- 기존 의미가 같은 퍼널 정책 71개와 서비스 전용 954개다. 서비스 Entry를 퍼널 단계·Core·실제 메인 방문으로 승격하지 않는다.
- 품절/AB 동결 6종은 기존 분류에 맡기고 신규 카탈로그에서 제외한다. 미확정 8라벨은 `contracts/mapping_review.json`에 남기며 자동 허용하지 않는다. screen/platform 미기재 등 원문 확인이 먼저다.
- 원문 `event_label`은 보존하고 Android 끝 `_debug`만 비교용으로 제거한다. photo swipe는 최신 명세에 따른 IOS/ANDROID 예외, 나머지 swipe는 IOS다.
- `scripts/sync_logging_contracts.py`는 고정한 원문 스냅샷에서 명시적 계약을 재생성한다. 날짜·플랫폼별 적용 범위는 여전히 별도로 승인해야 한다.
- 과거 CASE와 품절/AB 동결 규칙은 보존한다. 이전 준비 목록은 `contracts/previous_silver_mapping.json`과 기존 docs 이력에 남긴다.
- 빈/행 수 미확인 daily 원천은 대기한다. 후보/정상본 비교는 전체 행과 중복 개수를 함께 비교한다.
- 지연 처리 쿼리에 기본 1GiB 상한을 두고 후보 dry run이 상한을 넘으면 쓰기 전에 중단한다. 필요한 증액은 예상 비용 확인 후 `KOIN_DATA_STAGE_MAX_BYTES_BILLED` 또는 실행 설정으로 명시한다. 전체 실행의 합산 비용 상한은 아니다.
- 런타임/정책 변경으로 기존 pending 서명이 달라진다. 기존 Job 결과·SQL 저널을 대조해 별도 정리하기 전에는 자동 재개하지 않는다. pending을 지우거나 실패 Job ID를 임의 재사용하지 않는다.
- 기본 매핑/검증 플래그 false와 범위 []를 유지한다. Production은 승인 계약·동일 범위 검증이 있는 선택적 매핑만 허용한다. 미등록·과거 행은 보존하고 감사 결과로 구분한다.

## Stage 수동 반영 기록

2026-11-25~26 정상 계약 22,610건 중 22,606건의 분류를 Stage에 수동 반영했다. 자동화 배포·활성화와 전체 입력 검증은 별도다. [적용 범위·검증·복구 기록](stage_silver_mapping_pilot.md)을 확인한다.

## 운영 반영 기록

11/25~27 운영 User/Event 후보를 검증한 뒤 반영했다. [전환·검증 기록](production_silver_transfer.md)에 활성 범위와 한계가 있다. 이후 날짜는 자동 확대하지 않는다.
