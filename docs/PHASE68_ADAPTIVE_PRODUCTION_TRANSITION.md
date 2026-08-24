# Phase 68 — adaptive v2 생산 판단 전환

> 적용일: 2026-08-24 KST  
> 생산 판단: `adaptive_growth_v2`  
> 단계: `M1_POLICY_TRANSITION_LIVE`  
> 자동 주문: OFF

## 1. 전환 이유

기존 구조는 보유가 목적지 밴드에 먼저 들어와야 신전략이 생산 권한을 얻는데, 그동안
구전략이 반대 방향의 복원 주문을 계속 만들 수 있었다. 이는 사용자가 새 전략 전환을
결정해도 시스템이 스스로 전환을 방해하는 순환 조건이다.

전 시스템 감사에서 운영 DB·보유·시장 핵심 데이터는 판단에 사용할 수 있었지만 현재
보유는 v2 구조에 아직 정렬되지 않았다. 이 두 사실을 분리한다. 정책 방향은 지금 v2로
전환하고, 보유구조는 승인형 주문을 통해 단계적으로 옮긴다.

## 2. 권한 계약

| 계층 | 현재 권한 | 의미 |
|---|---|---|
| 상태·밴드·전술·전환 방향 | `adaptive_growth_v2` | 유일한 생산 판단 |
| 역사 replay·회귀 감사 | `legacy_v5` | 현재 판단·fallback 금지 |
| 정수 수량 계산 | canonical planner | 최신 입력과 plan ID/hash 필요 |
| 실제 주문 승인 | 사용자 | 자동 입금·매도·주문 없음 |
| 자동 주문 | OFF | FULLY_LIVE 증거와 별도 승격 전 금지 |

v2 정책 스냅샷·코드·DB 권한이 불일치하면 구전략으로 조용히 복귀하지 않고
`BLOCKED_POLICY_AUTHORITY`로 닫는다.

## 3. 현재 구조 과제

감사 시점 보유는 RSSB·CTA·RSSY가 v2 Hard Cap을 벗어나고, QQQM+위성 통합 성장
버킷은 전환선에 못 미치며 CASH_EQUIV도 상태 목표보다 낮았다. 이 값은 주문 수량이
아니며 최신 스냅샷마다 다시 계산한다.

M1 계산기는 모든 Hard Cap, 통합 성장 버킷, 현금 목표를 함께 보고 다음 중 사용자가
선택한 재원만 사용한다.

- 신규 자금
- 승인된 매도
- 최근 확인된 결제가능 현금
- 전환 보류

구조 갭 초안도 CTA를 별도 하드코딩하지 않는다. 정책 사전에 등록된 모든 영구 코어를
순회하고 Hard Cap 초과는 각각 Soft Max까지 축소 검토로 올린다. Soft Max만 넘은
자산은 신규매수를 멈추고 자연 희석하며, 실제 매도는 지속성·2%p 즉시 초과·위험
override와 canonical M1 계산을 별도로 통과해야 한다.

## 4. 주문 안전선

방향을 수량으로 바꾸려면 데이터·보유·가격·환율 신선도, 비용·세금, 결제현금,
canonical `plan_id/hash`, 사용자 승인이 필요하다. 하나라도 없으면 방향만 설명하고
수량·사후비중을 보류한다. 모델 자체 산술, 미래 적립 가정, 자동 짝매도는 금지한다.

## 5. DB 전환

`activate_adaptive_strategy.py`는 기본적으로 검사만 한다. `--apply`는 지정 기록자,
schema 사전검사, 원자 백업을 통과한 뒤 최신 정책 스냅샷과 migration state를
`M1_POLICY_TRANSITION_LIVE / adaptive_transition_live`로 바꾼다. readiness 플래그와
`fully_live`를 조작하지 않고 `orders_enabled=false`를 강제한다.

## 6. 완료 판정

- 화면·ASK·DecisionPacket·계산기의 생산 정책이 모두 v2
- v5는 보관 참고로만 표시
- 실제 보유 이탈과 자금 부족을 정상으로 은폐하지 않음
- 자동 주문 OFF
- Python 전체 compile과 비-live 회귀 통과
- 로컬 master, GitHub, Drive 인수인계 미러 SHA 일치

FULLY_LIVE는 이 Phase의 완료 조건이 아니다. 구조 체결·사후 검증·모멘텀·집행 증거와
별도 사용자 승인이 쌓인 뒤 자동 주문 권한을 따로 심사한다.
