# Phase 78 — 전략 권한·딥바이 탄약·레짐 경계 감사

> 기준일: 2026-08-28
> 범위: `adaptive_growth_v2`, 딥바이 실행 계보, 레짐 상태, 어드바이저 주입 문맥

## 채택한 결정

1. Layer 0 비활성·Layer 1 1점·Layer 2 비활성은 Green을 유지한다.
   `SINGLE_CONFIRMATION_WATCH`만 표시하며 밴드·주문·강제매매는 바꾸지 않는다.
2. 딥바이 최초 탄약은 사용자 승인 시점의 검증된 CASH_EQUIV와 같은 canonical plan의
   승인된 방어자산 매도 순대금으로 고정한다. 결제현금은 중복 가산하지 않는다.
3. 40/30/30은 같은 `cycle_id`와 `ammo_snapshot_hash`를 사용한다. 스냅샷이 없거나
   해시가 틀리면 `NEEDS_AMMO_SNAPSHOT`으로 수량을 차단한다.
4. 이후 적립·배당·미승인 매도는 최초 분모를 늘리지 않는다. 추가 자금은 사용자 승인
   `SUPPLEMENTAL_AMMO` 사건으로 별도 기록한다.
5. `adaptive_growth_v1`, 구 Yellow 탄약 스냅샷, 팩터 순환은
   `ARCHIVED_REFERENCE`이며 현재 전술·판단·주문 권한이 없다.
6. 나스닥 환산노출은 확인된 위성을 1.0 정책 프록시로 포함한다. 이는 실증 beta가
   아니며 미분류 위성이 있으면 증거 상태를 `INCOMPLETE`로 내린다.
7. 성장·MDD·회복·비용·회전율 수치 수용 기준은 `UNSET`으로 보존한다. M1 수동 전환은
   허용하지만 `FULLY_LIVE`와 자동 주문은 차단한다.

## 구현 경계

- DB schema v7: `deep_buy_ammo_cycle`, `deep_buy_ammo_event`.
- 앱에서 사이클 생성·보충·종료는 구조화 입력과 명시 승인으로만 가능하다.
- ASK와 MCP는 활성 탄약 스냅샷을 DecisionPacket/Provider brief에 주입한다.
- 호환성용 자연어 금액은 최초 분모를 바꾸지 않는다.
- 생산 판단은 계속 v2이며 자동 주문은 OFF다.

## 향후 과제

- 충분한 OOS·롤링·실제 비용 증거 뒤 수치 수용 기준을 사용자와 확정한다.
- 위성별 실증 beta는 별도 연구할 수 있으나 검증 전 1.0 정책 프록시를 자동 대체하지
  않는다.
- 실제 딥바이 교전 때 사이클 생성·단계 체결·보충 사건의 전 구간 replay를 감사한다.

## 검증 결과

- Python 285개 compile, `pytest -m "not live_api"`: 1,211 passed / 17 deselected.
- 공용 DB 백업 뒤 schema migration 7/7, `PRAGMA quick_check=ok`.
- 건강검사: OK 110 / WARN 7 / FAIL 0. 경고는 최근 수집 FRED 5개 일시 누락,
  RSSB·KMLM 상관 관찰, M1 구조 미충족이며 시스템 실패로 숨기지 않는다.
- 크로노스 어드바이저: 읽기 전용 MCP 11개 schema/live 통과, 전용 프로젝트 격리·
  모델 고정·context-first·패킷 결속·semantic coverage 통과.
- 실제 live 패킷은 `adaptive_growth_v2 / M1_POLICY_TRANSITION_LIVE`, 실행 게이트
  READY, 일지 1-1-1을 `TRUNCATED`로 명시하면서 계산을 계속했다.
- 기존 앱 provider 감사 원장은 2026-08-11 TIMEOUT 5건만 있어 구조화 graded 표본은
  0건이다. 이는 현재 native MCP 연결 실패는 아니지만 provider 승격 증거는 아니다.
