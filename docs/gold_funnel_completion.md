# 공식 퍼널 완료 판정

관측 경로와 공식 완료 경로는 구분한다. 기본 설정은 비활성이며 실제 timeout·late-arrival 설정이 없으면 `is_complete`는 FALSE다. `contracts/gold_funnel_completion.example.json`은 운영 정책이 아닌 비활성 템플릿이다.

활성화에는 고정된 Git 명세·퍼널 버전·입력 스냅샷·검증 날짜 및 플랫폼 범위와 배포·매핑·화면·값·원천 키·수집 범위의 근거가 필요하다. 원천/Silver 양방향 누락, 화면·값 불일치, 화면 키 중복과 스트림 혼재가 0인지 검증한다. 근거가 실제 정책을 대신하지 않으며 임의의 30분 등을 채택하지 않는다.

세션 내 엄격한 단계 순서, 모호한 동시 발생 제외, 단일 플랫폼, 유효한 시각 및 실제 inactivity/late-arrival 조건을 검증한다. 완료 판정 코드는 `scripts/gold_funnel_completion.py`, 회귀 검사는 `scripts/tests/test_gold_funnel_completion.py`다. 사용자 마트의 기존 배열과 스키마를 유지한다.

2026-11-29 검증에서 현재 관측 경로는 원천 추적에 통과했지만 Android 진입 로그의 event_name 불일치와 콜밴팟 value 누락이 확인됐다. 실제 종료·지연 정책도 미확정이므로 공식 활성화는 보류한다. 관측값은 진단 목적으로 표시하며 원천 오류를 Gold에서 보정하지 않는다.
