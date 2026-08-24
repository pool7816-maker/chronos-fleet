# Phase 72 — 성공 계획 신선도 증거와 M1 재원 정렬

> 기준일: 2026-08-25  
> 범위: 크로노스 어드바이저 스트레스 대화 18턴 감사, canonical 실행 증거, M1 재원 선택

## 확인된 결함

1. stale 계획은 `execution_freshness`를 보존했지만 성공 계획은 같은 증거를 버렸다.
   따라서 AI가 판단시각, 완료 XNYS 세션, 가격 관측일과 경과세션을 canonical plan만으로
   설명할 수 없었다.
2. M1은 전체 우선순위에서 RSSY를 즉시 Hard Cap 축소 검토로 올리면서도 실제 정수
   수량은 고정 CTA→QQQM 브리지로만 계산했다. 설명 우선순위와 수량 권위가 달랐다.
3. 사용자가 RSSY 우선안과 CTA 브리지안을 같은 입력으로 비교해도 M1 계산기에 재원
   대안 입력이 없어 모델이 비교를 거부할 수밖에 없었다.

## 수정 계약

- 성공·차단 계획 모두 `execution_freshness`에 판단 생성시각, 뉴욕 시장시각,
  마지막 완료 세션, 포트폴리오 관측일·경과세션, 실제 사용 가격 관측일·경과세션,
  포트폴리오·가격 허용세션을 보존한다.
- M1 기본 재원은 `immediate_hard_cap_actions`의 첫 항목이다. 없을 때만 CTA를 기본
  전환 브리지로 쓴다. Hard Cap 축소액은 엔진이 정한 `indicative_proceeds_usd`와
  분할 횟수를 그대로 사용한다.
- 명시적인 재원 비교는 기존 11개 도구 수를 늘리지 않고
  `chronos_plan_m1_transition.bridge_source_tickers`로 받는다. 허용된 즉시 Hard Cap
  재원과 CTA를 같은 동결 입력·비용·신선도 관문에서 계산하고
  `bridge_alternatives`로 반환한다.
- 비교 종목 하나라도 stale이면 전체 비교 수량을 보류한다. 비교를 요청하지 않은
  평상시 M1은 실제 선택 재원과 QQQM만 검사해 미사용 가격 때문에 막히지 않는다.
- 모든 결과는 REVIEW_ONLY, orders OFF다. 전략 목표·밴드·자동주문 권한은 바꾸지
  않는다.

## 회귀 기준

- RSSY 즉시 조치가 있는 문맥에서 선택 브리지와 첫 매도 주문은 RSSY다.
- 같은 M1에서 RSSY·CTA 비교를 요청하면 하나의 plan ID/hash 안에 두 대안이 있다.
- 성공한 ORDER, CONTRIBUTION, PAIRED_REBALANCE, 비교, M1, 딥바이 수량 계획은
  `execution_freshness.state=FRESH`를 보존한다.
- stale 비교는 부분 수량을 노출하지 않는다.

